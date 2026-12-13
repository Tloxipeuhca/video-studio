"""Collects YouTube and TikTok statistics, keeps a dated history and builds the summary page.

    .venv/bin/python tools/stats/collect.py              # collect + stats/index.html
    .venv/bin/python tools/stats/collect.py --render     # rebuild the page without calling the APIs
    .venv/bin/python tools/stats/collect.py --no-comments

Runs on the publishing server (where the tokens are), every 6 hours via the systemd timer
video-studio-stats. Every account declared in .env is collected. Output files (stats/ folder,
excluded from Git), one folder per platform account, stats/<platform>/<account>/:
  history.jsonl   one line per video and per collection: counters at that time
  latest.json     last full state: videos, counters, YouTube comments
  analytics.json  last YouTube Analytics reading (YouTube accounts)
  studio.json     figures typed by hand from the platform studio
and, for the default accounts, stats/index.html: the summary page (self-contained).
A "scope" ({"youtube": "ChannelA", "tiktok": "default"}) picks one account per platform: load_state()
and load_history() give the same merged shape the page has always used. Files written before accounts
existed are moved by migrate_legacy() (run by --migrate and at the start of a collection).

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

import accounts as registry  # noqa: E402
from common import PublishError, entry_key, gave_up, log, read_json  # noqa: E402
from render import ACCOUNT_ID, render  # noqa: E402
from secrets_store import DEFAULT_ACCOUNT  # noqa: E402

STATS = ROOT / "stats"
P = "stats"
RECENT_HOURS = 72    # a YouTube video this young is sampled every 15 minutes (--recent)
RECENT_UPLOADS = 10  # latest uploads looked at by --recent


STAT_PLATFORMS = ("youtube", "tiktok")  # Instagram has no statistics here


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


# ----------------------------------------------------------------- accounts, files
def scope_of(scope: dict | None = None) -> dict[str, str]:
    """One account per platform: those asked (case free), the default account for the others."""
    out = {p: registry.default_account(p) for p in registry.PLATFORMS}
    for platform, account in (scope or {}).items():
        out[platform] = registry.resolve(platform, account)
    return out


def slice_file(platform: str, account: str, name: str) -> Path:
    """stats/<platform>/<account>/<name>: the account name was checked by the registry."""
    return STATS / platform / account / name


def _write_text(path: Path, text: str) -> None:
    """Atomic: the timer and the web page may read a file while it is being written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_slice_json(platform: str, account: str, name: str, data, indent: int | None = None) -> None:
    _write_text(slice_file(platform, account, name), json.dumps(data, ensure_ascii=False, indent=indent))


def read_slice_json(platform: str, account: str, name: str) -> dict:
    return read_json(slice_file(platform, account, name), {}) or {}


def _platform_of(message) -> str:
    return "tiktok" if str(message).lower().startswith("tiktok") else "youtube"


def _split(state: dict, platform: str) -> dict:
    """The part of a merged state that belongs to one platform."""
    part = {"collected_at": state.get("collected_at"),
            "videos": [v for v in state.get("videos", []) if v["platform"] == platform],
            "accounts": {k: v for k, v in (state.get("accounts") or {}).items() if k == platform},
            "errors": [e for e in state.get("errors", []) if _platform_of(e) == platform],
            "failed": [f for f in state.get("failed", []) if f == platform]}
    if platform == "youtube":
        part |= {"comments": state.get("comments", []), "channel_id": state.get("channel_id")}
    return part


def load_state(scope: dict | None = None, platforms=STAT_PLATFORMS) -> dict:
    """Last state of the accounts of the scope, merged ({} before the first collection)."""
    scope = scope_of(scope)
    parts = {p: read_slice_json(p, scope[p], "latest.json") for p in platforms}
    parts = {p: part for p, part in parts.items() if part}
    if not parts:
        return {}
    dates = [d for d in (part.get("collected_at") for part in parts.values()) if d]
    far = datetime.max.replace(tzinfo=timezone.utc)
    state = {"collected_at": min(dates, key=lambda d: parse_iso(d) or far) if dates else None,
             "videos": [], "comments": [], "accounts": {}, "errors": [], "failed": [], "channel_id": None}
    for part in parts.values():
        state["videos"] += part.get("videos", [])
        state["comments"] += part.get("comments", [])
        state["accounts"] |= part.get("accounts") or {}
        state["errors"] += part.get("errors", [])
        state["failed"] += part.get("failed", [])
        state["channel_id"] = part.get("channel_id") or state["channel_id"]
    return state


def write_state(state: dict, scope: dict | None = None, platforms=STAT_PLATFORMS) -> None:
    """Writes a merged state back, each platform in the folder of its account."""
    scope = scope_of(scope)
    for platform in platforms:
        write_slice_json(platform, scope[platform], "latest.json", _split(state, platform), indent=1)


# ------------------------------------------------------------------ local videos
def local_videos(scope: dict | None = None) -> list[dict]:
    """Project videos: folder, title, and publication ids already known (published.json).

    "published" holds what happened on the accounts of the scope, under the plain platform names.
    """
    scope = scope_of(scope)
    out = []
    for meta_path in sorted((ROOT / "videos").glob("*/publish.json")):
        meta = read_json(meta_path, {}) or {}
        logged = read_json(meta_path.with_name("published.json"), {}) or {}
        pub = {p: logged[entry_key(p, scope[p])] for p in registry.PLATFORMS
               if entry_key(p, scope[p]) in logged}
        video = meta_path.parent / (meta.get("video") or "")
        try:  # the platforms this video goes to on the accounts of the scope
            targets = [p for p, a in registry.targets(meta, list(STAT_PLATFORMS)) if a == scope[p]]
        except PublishError:  # unknown account in publish.json: the publisher reports it
            targets = list(STAT_PLATFORMS)
        targets += [p for p in registry.PLATFORMS if p in pub and p not in targets]
        if not targets:  # a video of other accounts only: not part of this scope
            continue
        given_up = [p for p in STAT_PLATFORMS
                    if meta.get("video") and gave_up(video, meta, p, scope[p]) is not None]
        out.append({"folder": meta_path.parent.name, "title": meta.get("title", ""),
                    "gave_up": given_up, "targets": targets,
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


def youtube_collect(with_comments: bool = True, svc=None,
                    account: str | None = None) -> tuple[list[dict], list[dict], str | None]:
    if svc is None:
        import youtube
        svc = youtube.service(account)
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


def youtube_account(svc=None, account: str | None = None) -> dict:
    """Channel counters; "followers" are the subscribers (same history field as TikTok)."""
    if svc is None:
        import youtube
        svc = youtube.service(account)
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


def tiktok_collect(account: str | None = None) -> list[dict]:
    import tiktok
    videos, cursor = [], None
    for _ in range(20):  # at most 20 pages of 20 videos
        body = {"max_count": 20} | ({"cursor": cursor} if cursor else {})
        data = tiktok.api(f"video/list/?fields={TIKTOK_FIELDS}", body, account)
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


def tiktok_account(account: str | None = None) -> dict:
    import tiktok
    user = tiktok.user_info(",".join(TIKTOK_ACCOUNT_FIELDS), account)
    return {"followers": int(user.get("follower_count", 0)), "following": int(user.get("following_count", 0)),
            "likes": int(user.get("likes_count", 0)), "videos": int(user.get("video_count", 0))}


# ------------------------------------------------------------------------ history
def append_history(videos: list[dict], ts: str, accounts: dict | None = None,
                   scope: dict | None = None) -> None:
    """One line per video, plus one per account (id ACCOUNT_ID) for the follower history."""
    scope = scope_of(scope)
    lines: dict[str, list[dict]] = {p: [] for p in STAT_PLATFORMS}
    for v in videos:
        if v.get("stale"):  # previous values kept after a failed call: not a new sample
            continue
        lines[v["platform"]].append({"ts": ts, "platform": v["platform"], "id": v["id"], "views": v["views"],
                                     "likes": v["likes"], "comments": v["comments"], "shares": v["shares"]})
    for platform, counters in (accounts or {}).items():
        if not counters.get("stale"):
            lines[platform].append({"ts": ts, "platform": platform, "id": ACCOUNT_ID} | counters)
    for platform, entries in lines.items():
        if entries:
            path = slice_file(platform, scope[platform], "history.jsonl")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.writelines(json.dumps(e) + "\n" for e in entries)


def load_history(scope: dict | None = None, platforms=STAT_PLATFORMS) -> list[dict]:
    scope = scope_of(scope)
    out = []
    for platform in platforms:
        path = slice_file(platform, scope[platform], "history.jsonl")
        if path.exists():
            out += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


# --------------------------------------------------------------------- migration
def migrate_legacy() -> bool:
    """Moves the files written before accounts existed into the folders of the "default" accounts.

    stats/latest.json, history.jsonl, analytics.json and studio.json are split by platform; the
    originals go to stats/before-accounts/ (kept, never deleted). Does nothing if there is nothing
    to move, or if an account folder already holds data (then nothing is overwritten).
    """
    names = ("latest.json", "history.jsonl", "analytics.json", "studio.json")
    found = [n for n in names if (STATS / n).is_file()]
    if not found:
        return False
    taken = [slice_file(p, DEFAULT_ACCOUNT, n) for p in STAT_PLATFORMS for n in names
             if slice_file(p, DEFAULT_ACCOUNT, n).exists()]
    if taken:
        log(P, f"Old statistics files left in place, {taken[0].parent} already holds data.")
        return False
    scope = {p: DEFAULT_ACCOUNT for p in STAT_PLATFORMS}
    if "latest.json" in found:
        write_state(read_json(STATS / "latest.json", {}) or {}, scope)
    if "history.jsonl" in found:
        lines: dict[str, list[str]] = {p: [] for p in STAT_PLATFORMS}
        for raw in (STATS / "history.jsonl").read_text(encoding="utf-8").splitlines():
            if raw.strip():
                lines[json.loads(raw).get("platform") if json.loads(raw).get("platform") in lines
                      else "youtube"].append(raw)
        for platform, entries in lines.items():
            if entries:
                _write_text(slice_file(platform, DEFAULT_ACCOUNT, "history.jsonl"), "\n".join(entries) + "\n")
    if "analytics.json" in found:
        write_slice_json("youtube", DEFAULT_ACCOUNT, "analytics.json", read_json(STATS / "analytics.json", {}))
    if "studio.json" in found:
        typed = read_json(STATS / "studio.json", {}) or {}
        for platform in STAT_PLATFORMS:
            mine = {k: v for k, v in typed.items() if k.split(":", 1)[0] == platform}
            if mine:
                write_slice_json(platform, DEFAULT_ACCOUNT, "studio.json", mine, indent=1)
    backup = STATS / "before-accounts"
    backup.mkdir(exist_ok=True)
    for name in found:
        os.replace(STATS / name, backup / name)
    log(P, f"Statistics moved to the account folders ({', '.join(found)}); originals in {backup}.")
    return True


def collect(with_comments: bool = True, history: bool = True, svc=None, scope: dict | None = None,
            platforms=STAT_PLATFORMS) -> dict:
    """Collects the accounts of the scope (one per platform); returns their merged state.

    history=False: only refreshes latest.json (web page); history.jsonl keeps its 6 h rhythm.
    A platform that fails keeps its previous videos, flagged "stale", and is listed in "failed".
    svc: YouTube service of the scope's YouTube account (tests, web page).
    """
    scope = scope_of(scope)
    ts = now_utc().isoformat()
    local = local_videos(scope)
    previous = load_state(scope, platforms)
    videos, comments, errors, failed = [], [], [], []
    channel_id = previous.get("channel_id")
    if "youtube" in platforms:
        try:
            yv, comments, channel_id = youtube_collect(with_comments, svc, scope["youtube"])
            if not with_comments:
                comments = previous.get("comments", [])
            for v in yv:
                v["folder"] = match_youtube(v, local)
            videos += yv
            log(P, f"YouTube {scope['youtube']}: {len(yv)} video(s), {len(comments)} comment(s).")
        except Exception as e:  # noqa: BLE001 - one failing platform must not stop the other
            errors.append(f"YouTube: {error_text(e)}")
            failed.append("youtube")
            comments = previous.get("comments", [])
            log(P, f"YouTube {scope['youtube']}: ERROR {e}")
    if "tiktok" in platforms:
        try:
            tv = tiktok_collect(scope["tiktok"])
            for v in tv:
                v["folder"] = match_tiktok(v, local)
            videos += tv
            log(P, f"TikTok {scope['tiktok']}: {len(tv)} video(s).")
        except PublishError as e:
            msg = str(e)
            if "scope" in msg.lower():
                msg = ("video.list scope missing: add it to the TikTok app Scopes and to "
                       "VS_TIKTOK_SCOPES, then run auth_tunnel.ps1 tiktok")
            errors.append(f"TikTok: {msg}")
            failed.append("tiktok")
            log(P, f"TikTok {scope['tiktok']}: {msg}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"TikTok: {e}")
            failed.append("tiktok")
            log(P, f"TikTok {scope['tiktok']}: ERROR {e}")
    videos += [v | {"stale": True} for v in previous.get("videos", []) if v["platform"] in failed]

    counters = {}
    if "youtube" in platforms and "youtube" not in failed:
        try:
            counters["youtube"] = youtube_account(svc, scope["youtube"])
            log(P, f"YouTube {scope['youtube']}: {counters['youtube']['followers']} subscriber(s).")
        except Exception as e:  # noqa: BLE001
            errors.append(f"YouTube account: {error_text(e)}")
            log(P, f"YouTube account: ERROR {e}")
    if "tiktok" in platforms:
        try:
            counters["tiktok"] = tiktok_account(scope["tiktok"])
            log(P, f"TikTok {scope['tiktok']}: {counters['tiktok']['followers']} follower(s).")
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

    for platform, saved in (previous.get("accounts") or {}).items():
        counters.setdefault(platform, saved | {"stale": True})  # shown, but not a new sample
    if history and (counters or any(not v.get("stale") for v in videos)):
        append_history(videos, ts, counters, scope)
    state = {"collected_at": ts, "videos": videos, "comments": comments, "accounts": counters, "errors": errors,
             "failed": failed, "channel_id": channel_id}
    write_state(state, scope, platforms)
    return state


def collect_recent(svc=None, account: str | None = None) -> int:
    """Counters of the latest YouTube videos (published less than RECENT_HOURS ago), nothing else.

    Cheap (2 quota units): run every 15 minutes, it gives the views per hour of a new video, which the
    API Analytics (2 to 3 days late) cannot. Comments, TikTok and the older videos wait for the full run.
    """
    scope = scope_of({"youtube": account} if account else None)
    if svc is None:
        import youtube
        svc = youtube.service(scope["youtube"])
    previous = load_state(scope, ("youtube",))
    if not previous.get("videos"):
        # a new account has nothing to refresh until its first full run: not a failure of the timer
        log(P, f"No full collection yet for {scope['youtube']}: nothing to refresh.")
        return 0
    uploads = svc.channels().list(part="contentDetails", mine=True).execute()["items"][0][
        "contentDetails"]["relatedPlaylists"]["uploads"]
    page = svc.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=RECENT_UPLOADS).execute()
    fresh = youtube_videos_of(svc, [it["contentDetails"]["videoId"] for it in page.get("items", [])])
    ts = now_utc()
    limit = ts - timedelta(hours=RECENT_HOURS)
    fresh = [v for v in fresh if (parse_iso(v["published"]) or ts) >= limit]
    if not fresh:
        return 0
    local = local_videos(scope)
    by_id = {v["id"]: v for v in fresh}
    for v in fresh:
        v["folder"] = match_youtube(v, local)
    videos = [by_id.pop(v["id"], v) if v["platform"] == "youtube" else v for v in previous["videos"]]
    videos += list(by_id.values())  # published since the last full collection
    errors = [e for e in previous.get("errors", []) if "authorization needed" not in str(e)]
    state = previous | {"collected_at": ts.isoformat(), "videos": videos, "errors": errors}
    append_history(fresh, ts.isoformat(), None, scope)
    write_state(state, scope, ("youtube",))
    log(P, f"Recent {scope['youtube']}: {len(fresh)} YouTube video(s) sampled.")
    return 0


def parse_iso(text: str | None) -> datetime | None:
    try:
        moment = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def all_accounts() -> list[tuple[str, str]]:
    """Every (platform, account) declared in .env, the platforms with statistics only."""
    return [(p, a) for p in STAT_PLATFORMS for a in registry.configured(p)]


def main() -> int:
    ap = argparse.ArgumentParser(description="YouTube + TikTok statistics")
    ap.add_argument("--render", action="store_true", help="rebuild the page from the last state, no network call")
    ap.add_argument("--no-comments", action="store_true")
    ap.add_argument("--recent", action="store_true",
                    help="only sample the counters of the YouTube videos of the last 72 h (every 15 min)")
    ap.add_argument("--account", action="append", default=[], metavar="PLATFORM=ACCOUNT",
                    help="only this account (repeatable); default: every account declared in .env")
    ap.add_argument("--migrate", action="store_true", help="only move the files written before accounts existed")
    a = ap.parse_args()
    try:
        asked = registry.parse_override(a.account)
        targets = ([(p, registry.resolve(p, n)) for p, names in asked.items() for n in names]
                   if asked else all_accounts())
    except PublishError as e:
        log(P, f"ERROR: {e}")
        return 1
    migrate_legacy()
    if a.migrate:
        return 0
    if a.recent:
        codes = []
        for platform, account in targets:
            if platform != "youtube":
                continue
            try:
                codes.append(collect_recent(account=account))
            except Exception as e:  # noqa: BLE001 - a channel without token must not stop the others
                log(P, f"Recent {account}: ERROR {error_text(e)}")
                codes.append(1)
        return max(codes or [0])
    if not a.render:
        for platform, account in targets:
            collect(with_comments=not a.no_comments, scope={platform: account}, platforms=(platform,))
    state = load_state()
    if not state:
        log(P, "No collection recorded yet: run without --render first.")
        return 1
    out = STATS / "index.html"  # the page of the default accounts
    out.write_text(render(state, load_history()), encoding="utf-8")
    log(P, f"Page: {out}")
    return 1 if state.get("errors") and all(v.get("stale") for v in state.get("videos", [])) else 0


if __name__ == "__main__":
    raise SystemExit(main())
