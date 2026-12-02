"""Collects YouTube and TikTok statistics, keeps a dated history and builds the summary page.

    .venv/bin/python tools/stats/collect.py              # collect + stats/index.html
    .venv/bin/python tools/stats/collect.py --render     # rebuild the page without calling the APIs
    .venv/bin/python tools/stats/collect.py --no-comments

Runs on the publishing server (where the tokens are), every 6 hours via the systemd timer
video-studio-stats. Output files (stats/ folder, excluded from Git):
  history.jsonl   one line per video and per collection: counters at that time
  latest.json     last full state: videos, counters, YouTube comments
  index.html      the summary page (self-contained, no external resource)

YouTube: subscribers, statistics and comments with the current token (youtube.readonly / force-ssl).
TikTok : videos need the video.list scope, account counters (followers) need user.info.stats;
each part is skipped with a message otherwise.
TikTok comment contents are not available through the public API: only their number is collected.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from itertools import takewhile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "publish"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import PublishError, gave_up, log, read_json  # noqa: E402
from render import ACCOUNT_ID, render  # noqa: E402

STATS = ROOT / "stats"
P = "stats"
RECENT_HOURS = 72    # a YouTube video this young is sampled every 15 minutes (--recent)
RECENT_UPLOADS = 10  # latest uploads looked at by --recent


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


# ------------------------------------------------------------------ local videos
def local_videos() -> list[dict]:
    """Project videos: folder, title, and publication ids already known (published.json)."""
    out = []
    for meta_path in sorted((ROOT / "videos").glob("*/publish.json")):
        meta = read_json(meta_path, {}) or {}
        pub = read_json(meta_path.with_name("published.json"), {}) or {}
        video = meta_path.parent / (meta.get("video") or "")
        given_up = [p for p in ("youtube", "tiktok")
                    if meta.get("video") and gave_up(video, meta, p) is not None]
        out.append({"folder": meta_path.parent.name, "title": meta.get("title", ""),
                    "gave_up": given_up,
                    "caption": meta.get("caption") or meta.get("title", ""),
                    "meta": meta, "published": pub,
                    "youtube_id": (pub.get("youtube") or {}).get("id"),
                    "tiktok_id": (pub.get("tiktok") or {}).get("id"),
                    "tiktok_at": (pub.get("tiktok") or {}).get("uploadedAt")})
    return out


def _norm(text: str) -> str:
    return "".join(ch for ch in (text or "").lower() if ch.isalnum())[:40]


def match_tiktok(video: dict, local: list[dict]) -> str | None:
    """Links a TikTok video to a project folder: by id, otherwise by the start of the caption.

    In draft (inbox) mode, TikTok does not return the id of the final video, so the first 20
    alphanumeric characters of the caption are compared, or of the title: the caption is finished
    by hand in the TikTok app, which may start it with the YouTube title instead. Among several
    matches (episodes of a series start alike), the longest common start wins, then the upload
    date breaks ties.
    """
    for lv in local:
        if lv["tiktok_id"] and lv["tiktok_id"] == video["id"]:
            return lv["folder"]
    desc = _norm(video.get("title", ""))

    def common(lv) -> int:
        """Longest start shared with the caption or the title, 0 under 20 characters (or the text)."""
        best = 0
        for text in map(_norm, (lv["caption"], lv.get("title"))):
            n = sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], zip(desc, text)))
            best = max(best, n if text and n >= min(20, len(text)) else 0)
        return best

    shared = {lv["folder"]: common(lv) for lv in local} if desc else {}
    candidates = [lv for lv in local if shared.get(lv["folder"])]
    if len(candidates) > 1:
        candidates = [lv for lv in candidates if shared[lv["folder"]] == max(shared.values())]
    if len(candidates) > 1 and video.get("published"):
        when = datetime.fromisoformat(video["published"])

        def gap(lv):
            try:
                return abs(datetime.fromisoformat(lv["tiktok_at"]) - when) if lv["tiktok_at"] else timedelta.max
            except ValueError:
                return timedelta.max
        candidates.sort(key=gap)
    return candidates[0]["folder"] if candidates else None


def match_youtube(video: dict, local: list[dict]) -> str | None:
    """Links a YouTube video to a project folder: by id, otherwise (published by hand, no id) by title."""
    for lv in local:
        if lv["youtube_id"] == video["id"]:
            return lv["folder"]
    title = "".join(ch for ch in video.get("title", "").lower() if ch.isalnum())
    for lv in local:
        entry = (lv.get("published") or {}).get("youtube")
        if title and entry and not entry.get("id"):
            if title == "".join(ch for ch in lv["title"].lower() if ch.isalnum()):
                return lv["folder"]
    return None


# ------------------------------------------------------------------------ YouTube
def all_replies(svc, thread_id: str) -> list[dict]:
    """Every reply of a thread: commentThreads only returns a few of them."""
    replies, token = [], None
    for _ in range(10):
        page = svc.comments().list(part="snippet", parentId=thread_id, maxResults=100,
                                   textFormat="plainText", pageToken=token).execute()
        replies += page.get("items", [])
        token = page.get("nextPageToken")
        if not token:
            break
    return replies


def aspect_ratio(width, height) -> float | None:
    """Width / height of a video, to size the player."""
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError):
        return None
    return round(width / height, 4) if width > 0 and height > 0 else None


def iso_seconds(text: str | None) -> int | None:
    """Seconds of an ISO 8601 duration of the YouTube API ("PT1M5S"); None if unknown or zero."""
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", text or "")
    if not match:
        return None
    days, hours, minutes, seconds = (int(g or 0) for g in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds or None


def youtube_videos_of(svc, ids: list[str]) -> list[dict]:
    videos = []
    for i in range(0, len(ids), 50):
        resp = svc.videos().list(part="snippet,statistics,status,player,contentDetails", maxHeight=720,
                                 id=",".join(ids[i:i + 50])).execute()
        for v in resp.get("items", []):
            st = v.get("statistics", {})
            videos.append({
                "platform": "youtube", "id": v["id"], "title": v["snippet"]["title"],
                "published": v["snippet"]["publishedAt"].replace("Z", "+00:00"),
                "privacy": v.get("status", {}).get("privacyStatus"),
                "publish_at": v.get("status", {}).get("publishAt"),
                "ratio": aspect_ratio((v.get("player") or {}).get("embedWidth"),
                                      (v.get("player") or {}).get("embedHeight")),
                "url": f"https://www.youtube.com/watch?v={v['id']}",
                "duration": iso_seconds((v.get("contentDetails") or {}).get("duration")),
                "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0)), "shares": None})
    return videos


def youtube_collect(with_comments: bool = True, svc=None) -> tuple[list[dict], list[dict], str | None]:
    if svc is None:
        import youtube
        svc = youtube.service()
    ch = svc.channels().list(part="id,contentDetails,snippet", mine=True).execute()["items"][0]
    channel_id = ch["id"]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]

    ids, token = [], None
    while True:
        page = svc.playlistItems().list(part="contentDetails", playlistId=uploads,
                                        maxResults=50, pageToken=token).execute()
        ids += [it["contentDetails"]["videoId"] for it in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break

    videos = youtube_videos_of(svc, ids)

    comments = []
    if with_comments and ids:
        token = None
        for _ in range(10):  # at most 10 pages of 100 per collection
            page = svc.commentThreads().list(part="snippet,replies", allThreadsRelatedToChannelId=channel_id,
                                             maxResults=100, order="time", textFormat="plainText",
                                             pageToken=token).execute()
            for th in page.get("items", []):
                entry = youtube_thread(th, channel_id)
                included = len((th.get("replies") or {}).get("comments", []))
                if not entry["answered"] and entry["replies"] > included:
                    th["replies"] = {"comments": all_replies(svc, entry["id"])}
                    entry = youtube_thread(th, channel_id)
                comments.append(entry)
            token = page.get("nextPageToken")
            if not token:
                break
    return videos, comments, channel_id


def youtube_thread(thread: dict, channel_id: str) -> dict:
    """A comment thread: the top-level comment, and whether the channel already answered it."""
    top = thread["snippet"]["topLevelComment"]["snippet"]
    replies = (thread.get("replies") or {}).get("comments", [])
    answered = any((r["snippet"].get("authorChannelId") or {}).get("value") == channel_id for r in replies)
    mine = (top.get("authorChannelId") or {}).get("value") == channel_id
    vid = thread["snippet"].get("videoId")
    cid = thread["snippet"]["topLevelComment"]["id"]
    return {"video_id": vid, "id": cid, "author": top.get("authorDisplayName", "?"),
            "text": top.get("textDisplay") or top.get("textOriginal", ""),
            "published": top.get("publishedAt", "").replace("Z", "+00:00"),
            "likes": int(top.get("likeCount", 0)),
            "replies": int(thread["snippet"].get("totalReplyCount", 0)),
            "answered": answered or mine,
            "url": f"https://www.youtube.com/watch?v={vid}&lc={cid}"}


def youtube_account(svc=None) -> dict:
    """Channel counters; "followers" are the subscribers (same history field as TikTok)."""
    if svc is None:
        import youtube
        svc = youtube.service()
    counters = svc.channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    return {"followers": int(counters.get("subscriberCount", 0)), "videos": int(counters.get("videoCount", 0)),
            "views": int(counters.get("viewCount", 0))}


# ------------------------------------------------------------------------- TikTok
TIKTOK_FIELDS = ("id,title,video_description,create_time,share_url,view_count,like_count,comment_count,share_count,"
                 "width,height,duration")


def clean_url(url: str | None) -> str | None:
    """Link to share: TikTok adds tracking parameters, among them the client key of the app."""
    return url.split("?", 1)[0] if url else url


def error_text(error: Exception) -> str:
    """One readable line: an HttpError of the Google libraries prints the whole request."""
    status = getattr(getattr(error, "resp", None), "status", None)
    if status:
        return f"HTTP {status}: {getattr(error, 'reason', '') or 'no detail'}"
    return str(error)


def tiktok_collect() -> list[dict]:
    import tiktok
    videos, cursor = [], None
    for _ in range(20):  # at most 20 pages of 20 videos
        body = {"max_count": 20} | ({"cursor": cursor} if cursor else {})
        data = tiktok.api(f"video/list/?fields={TIKTOK_FIELDS}", body)
        for v in data.get("videos", []):
            videos.append({
                "platform": "tiktok", "id": str(v["id"]),
                "title": v.get("title") or v.get("video_description") or "",
                "published": datetime.fromtimestamp(int(v.get("create_time", 0)), timezone.utc).isoformat(),
                "privacy": None, "url": clean_url(v.get("share_url")),
                "ratio": aspect_ratio(v.get("width"), v.get("height")), "duration": v.get("duration"),
                "views": int(v.get("view_count", 0)), "likes": int(v.get("like_count", 0)),
                "comments": int(v.get("comment_count", 0)), "shares": int(v.get("share_count", 0))})
        if not data.get("has_more"):
            break
        cursor = data.get("cursor")
    return videos


TIKTOK_ACCOUNT_FIELDS = ("follower_count", "following_count", "likes_count", "video_count")


def tiktok_account() -> dict:
    import tiktok
    user = tiktok.user_info(",".join(TIKTOK_ACCOUNT_FIELDS))
    return {"followers": int(user.get("follower_count", 0)), "following": int(user.get("following_count", 0)),
            "likes": int(user.get("likes_count", 0)), "videos": int(user.get("video_count", 0))}


# ------------------------------------------------------------------------ history
def append_history(videos: list[dict], ts: str, accounts: dict | None = None) -> None:
    """One line per video, plus one per account (id ACCOUNT_ID) for the follower history."""
    STATS.mkdir(exist_ok=True)
    with (STATS / "history.jsonl").open("a", encoding="utf-8") as fh:
        for v in videos:
            if v.get("stale"):  # previous values kept after a failed call: not a new sample
                continue
            fh.write(json.dumps({"ts": ts, "platform": v["platform"], "id": v["id"], "views": v["views"],
                                 "likes": v["likes"], "comments": v["comments"], "shares": v["shares"]}) + "\n")
        for platform, counters in (accounts or {}).items():
            if counters.get("stale"):
                continue
            fh.write(json.dumps({"ts": ts, "platform": platform, "id": ACCOUNT_ID} | counters) + "\n")


def load_history() -> list[dict]:
    path = STATS / "history.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_state(state: dict) -> None:
    """Atomic: the timer and the web page may read latest.json while it is being written."""
    STATS.mkdir(exist_ok=True)
    tmp = STATS / f"latest.json.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATS / "latest.json")


def collect(with_comments: bool = True, history: bool = True, svc=None) -> dict:
    """history=False: only refreshes latest.json (web page); history.jsonl keeps its 6 h rhythm.

    A platform that fails keeps its previous videos, flagged "stale", and is listed in "failed".
    """
    ts = now_utc().isoformat()
    local = local_videos()
    previous = read_json(STATS / "latest.json", {}) or {}
    videos, comments, errors, failed = [], [], [], []
    channel_id = previous.get("channel_id")
    try:
        yv, comments, channel_id = youtube_collect(with_comments, svc)
        if not with_comments:
            comments = previous.get("comments", [])
        for v in yv:
            v["folder"] = match_youtube(v, local)
        videos += yv
        log(P, f"YouTube: {len(yv)} video(s), {len(comments)} comment(s).")
    except Exception as e:  # noqa: BLE001 - one failing platform must not stop the other
        errors.append(f"YouTube: {error_text(e)}")
        failed.append("youtube")
        comments = previous.get("comments", [])
        log(P, f"YouTube: ERROR {e}")
    try:
        tv = tiktok_collect()
        for v in tv:
            v["folder"] = match_tiktok(v, local)
        videos += tv
        log(P, f"TikTok: {len(tv)} video(s).")
    except PublishError as e:
        msg = str(e)
        if "scope" in msg.lower():
            msg = ("video.list scope missing: add it to the TikTok app Scopes and to "
                   "VS_TIKTOK_SCOPES, then run auth_tunnel.ps1 tiktok")
        errors.append(f"TikTok: {msg}")
        failed.append("tiktok")
        log(P, f"TikTok: {msg}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"TikTok: {e}")
        failed.append("tiktok")
        log(P, f"TikTok: ERROR {e}")
    videos += [v | {"stale": True} for v in previous.get("videos", []) if v["platform"] in failed]

    accounts = {}
    if "youtube" not in failed:
        try:
            accounts["youtube"] = youtube_account(svc)
            log(P, f"YouTube: {accounts['youtube']['followers']} subscriber(s).")
        except Exception as e:  # noqa: BLE001
            errors.append(f"YouTube account: {error_text(e)}")
            log(P, f"YouTube account: ERROR {e}")
    try:
        accounts["tiktok"] = tiktok_account()
        log(P, f"TikTok: {accounts['tiktok']['followers']} follower(s).")
    except PublishError as e:
        msg = str(e)
        if "scope" in msg.lower():
            msg = ("user.info.stats scope missing: add it to the TikTok app Scopes and to "
                   "VS_TIKTOK_SCOPES, then run auth_tunnel.ps1 tiktok")
        errors.append(f"TikTok account: {msg}")
        log(P, f"TikTok account: {msg}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"TikTok account: {e}")
        log(P, f"TikTok account: ERROR {e}")

    for platform, counters in (previous.get("accounts") or {}).items():
        accounts.setdefault(platform, counters | {"stale": True})  # shown, but not a new sample
    if history and (accounts or any(not v.get("stale") for v in videos)):
        append_history(videos, ts, accounts)
    state = {"collected_at": ts, "videos": videos, "comments": comments, "accounts": accounts, "errors": errors,
             "failed": failed, "channel_id": channel_id}
    write_state(state)
    return state


def collect_recent(svc=None) -> int:
    """Counters of the latest YouTube videos (published less than RECENT_HOURS ago), nothing else.

    Cheap (2 quota units): run every 15 minutes, it gives the views per hour of a new video, which the
    API Analytics (2 to 3 days late) cannot. Comments, TikTok and the older videos wait for the full run.
    """
    if svc is None:
        import youtube
        svc = youtube.service()
    previous = read_json(STATS / "latest.json", {}) or {}
    if not previous.get("videos"):
        log(P, "No full collection yet: nothing to refresh.")
        return 1
    uploads = svc.channels().list(part="contentDetails", mine=True).execute()["items"][0][
        "contentDetails"]["relatedPlaylists"]["uploads"]
    page = svc.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=RECENT_UPLOADS).execute()
    fresh = youtube_videos_of(svc, [it["contentDetails"]["videoId"] for it in page.get("items", [])])
    ts = now_utc()
    limit = ts - timedelta(hours=RECENT_HOURS)
    fresh = [v for v in fresh if (parse_iso(v["published"]) or ts) >= limit]
    if not fresh:
        return 0
    local = local_videos()
    by_id = {v["id"]: v for v in fresh}
    for v in fresh:
        v["folder"] = match_youtube(v, local)
    videos = [by_id.pop(v["id"], v) if v["platform"] == "youtube" else v for v in previous["videos"]]
    videos += list(by_id.values())  # published since the last full collection
    state = previous | {"collected_at": ts.isoformat(), "videos": videos}
    append_history(fresh, ts.isoformat())
    write_state(state)
    log(P, f"Recent: {len(fresh)} YouTube video(s) sampled.")
    return 0


def parse_iso(text: str | None) -> datetime | None:
    try:
        moment = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def main() -> int:
    ap = argparse.ArgumentParser(description="YouTube + TikTok statistics")
    ap.add_argument("--render", action="store_true", help="rebuild the page from latest.json, no network call")
    ap.add_argument("--no-comments", action="store_true")
    ap.add_argument("--recent", action="store_true",
                    help="only sample the counters of the YouTube videos of the last 72 h (every 15 min)")
    a = ap.parse_args()
    if a.recent:
        return collect_recent()
    if a.render:
        state = read_json(STATS / "latest.json")
        if not state:
            log(P, "No collection recorded yet: run without --render first.")
            return 1
    else:
        state = collect(with_comments=not a.no_comments)
    out = STATS / "index.html"
    out.write_text(render(state, load_history()), encoding="utf-8")
    log(P, f"Page: {out}")
    return 1 if state.get("errors") and all(v.get("stale") for v in state.get("videos", [])) else 0


if __name__ == "__main__":
    raise SystemExit(main())
