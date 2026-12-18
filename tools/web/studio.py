"""Data and actions behind the web page (server.py): videos with their visibility, comments, edits.

Statistics come from tools/stats (latest.json, history.jsonl), refreshed on demand; comments are read
live from the YouTube Data API. Everything that changes something goes through the Studio class.
"""
from __future__ import annotations

import hashlib
import glob
import json
import contextlib
import os
import re
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "publish"))
sys.path.insert(0, str(ROOT / "tools" / "stats"))

import accounts  # noqa: E402
import collect  # noqa: E402
import diagnose  # noqa: E402
import reply  # noqa: E402
import watch  # noqa: E402
from caption import HASHTAG, limit_hashtags  # noqa: E402
from common import (MAX_ATTEMPTS, PublishError, caption_for, entry_key, log, parse_schedule,  # noqa: E402
                    now_iso, read_json, resolve_cover, lock_path, single_instance, write_json)
from schedule import publish_time  # noqa: E402
from render import ACCOUNT_ID, delta_24h, hourly_views, series  # noqa: E402
from watch import end_ratio, report_rows  # noqa: E402,F401

P = "web"
MEDIA_TYPES = {"video": {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
                         ".mov": "video/quicktime", ".mkv": "video/x-matroska"},
               "thumbnail": {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                             ".webp": "image/webp"}}
REFRESH_AUTO = 300   # seconds: automatic refresh of the counters (YouTube quota)
REFRESH_FORCE = 15   # seconds: minimum delay between two manual refreshes
ANALYTICS_TTL = 3600  # seconds: watch statistics move slowly (days of delay)
ANALYTICS_RETRY = 60
TIMER_PLATFORMS = ("youtube", "tiktok")  # platforms published by the systemd timer (run.py default)
YOUTUBE_LINK = re.compile(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|shorts/))([A-Za-z0-9_-]{11})")
TAGS_LIMIT = 500  # characters of all the tags of a YouTube video together
TRAILING_HASHTAGS = re.compile(rf"(?:\s*{HASHTAG.pattern})+\s*$")
PRIVACY = ("public", "unlisted", "private")
TIKTOK_PRIVACY = {"PUBLIC_TO_EVERYONE": ("public", "Public"), "SELF_ONLY": ("private", "Only me"),
                  "MUTUAL_FOLLOW_FRIENDS": ("restricted", "Friends"),
                  "FOLLOWER_OF_CREATOR": ("restricted", "Followers")}


class NeedsConfirmation(PublishError):
    """The change has a consequence that the user must accept first."""


class AnalyticsUnavailable(PublishError):
    """Watch statistics cannot be read (missing permission or API)."""


def is_recent(video: dict, now: datetime) -> bool:
    """Published less than 72 hours ago: sampled every 15 minutes, so its hours can be drawn."""
    published = parse_date(video.get("published"))
    return bool(published) and now - published < timedelta(hours=collect.RECENT_HOURS)


def thin(values: list, size: int = 40) -> list:
    """At most `size` values spread over the whole list, the last one kept."""
    if len(values) <= size:
        return values
    return [values[round(i * (len(values) - 1) / (size - 1))] for i in range(size)]


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone() if dt.tzinfo is None else dt


# ------------------------------------------------------------------- visibility
def visibility(platform: str, entry: dict | None, video: dict | None, meta: dict | None,
               platform_ok: bool, now: datetime, given_up: bool = False) -> dict:
    """Who can see a video on a platform.

    entry: line of published.json; video: what the platform API returned; meta: publish.json;
    given_up: the server stopped retrying (attempts.json).
    state: public | unlisted | private | restricted | scheduled | draft | planned | none | unknown
    """
    def out(state: str, label: str, detail: str = "") -> dict:
        return {"state": state, "label": label, "detail": detail}

    if video:
        if platform == "youtube":
            privacy, at = video.get("privacy"), parse_date(video.get("publish_at"))
            if privacy == "private" and at and at > now:
                return out("scheduled", "Scheduled", f"private until {at.astimezone():%Y-%m-%d %H:%M}")
            labels = {"public": "Public", "unlisted": "Unlisted", "private": "Private"}
            if privacy in labels:
                return out(privacy, labels[privacy], "link only" if privacy == "unlisted" else "")
            return out("unknown", "Unknown visibility")
        return out("public", "Public")  # TikTok video.list returns public videos only

    if entry:
        if platform == "youtube":
            if entry.get("deleted"):  # removed from YouTube, the line is kept so that the publisher does not send it again
                return out("deleted", "Deleted", "removed from YouTube")
            if not platform_ok:
                return out("unknown", "Published", "YouTube could not be read")
            if entry.get("id"):
                return out("unknown", "Not found", "deleted, or not listed yet")
            return out("unknown", "Published", "by hand, not matched on the channel")
        if platform == "tiktok":
            if entry.get("mode") == "inbox":
                return out("draft", "Draft sent",
                           "not public: finish in the TikTok app" if platform_ok else "TikTok could not be read")
            if entry.get("privacy") in TIKTOK_PRIVACY:
                state, label = TIKTOK_PRIVACY[entry["privacy"]]
                return out(state, label, "as sent; not in the public list" if state == "public" else "")
            return out("unknown", "Published", "not in the public list")
        return out("unknown", "Published", "visibility not tracked")

    meta = meta or {}
    pm = meta.get(platform) or {}
    if platform == "youtube":
        planned = f"will be {pm.get('privacy', 'public')}"
    elif pm.get("mode", "direct") == "inbox":
        planned = "will arrive as a draft"
    else:
        planned = f"will be {TIKTOK_PRIVACY.get(pm.get('privacy', 'SELF_ONLY'), ('', 'Only me'))[1].lower()}"
    if not meta.get("schedule") or platform not in TIMER_PLATFORMS:
        return out("none", "Local", f"no schedule, {planned}")
    try:
        at = parse_schedule(meta["schedule"])
    except PublishError:
        return out("unknown", "Not published", "invalid schedule date")
    if at <= now:
        if given_up:
            return out("none", "Gave up",
                       f"{MAX_ATTEMPTS} failed attempts: change the schedule to try again")
        return out("planned", "Local · due", f"the server publishes within 5 min, {planned}")
    return out("planned", "Local · planned", f"{at:%Y-%m-%d %H:%M}, {planned}")


def row_time(platform: str, state: str, entry: dict | None, video: dict | None, meta: dict | None) -> str | None:
    """When a video goes out (or went out) on a platform, for the planning; None without a date.

    A video uploaded in private without a release time has none: it waits to be scheduled.
    """
    if video:
        if state == "scheduled":
            return video.get("publish_at")
        return None if platform == "youtube" and state == "private" else video.get("published")
    if entry:
        return entry.get("publishAt") or entry.get("uploadedAt")
    if (meta or {}).get("schedule") and platform in TIMER_PLATFORMS:
        try:
            return parse_schedule(meta["schedule"]).isoformat()
        except PublishError:
            return None
    return None


def linked_videos(meta: dict) -> list[str]:
    """YouTube videos the texts send the viewer to (a Short and its full lesson)."""
    texts = [meta.get("description"), meta.get("caption"), (meta.get("youtube") or {}).get("description")]
    return list(dict.fromkeys(i for t in texts if isinstance(t, str) for i in YOUTUBE_LINK.findall(t)))


def tag_list(value) -> list[str]:
    """Tags typed on the page (commas) or sent as a list, checked."""
    tags = value if isinstance(value, list) else str(value or "").split(",")
    tags = [str(t).strip() for t in tags if str(t).strip()]
    if len(",".join(tags)) > TAGS_LIMIT or any("<" in t or ">" in t for t in tags):
        raise PublishError(f"The tags are limited to {TAGS_LIMIT} characters in all, without < or >.")
    return tags


def same_instant(a: str | None, b: str | None) -> bool:
    return parse_date(a) == parse_date(b)


SHORT_MAX_S = 180  # a YouTube Short: vertical or square, three minutes at most


def video_format(rows: list[dict], meta: dict, title: str | None) -> str:
    """"short" or "long", from what a platform measured; before publication, from the #Shorts of the texts."""
    if meta.get("kind") in ("short", "lesson"):  # said by the author in publish.json: nothing to guess
        return "short" if meta["kind"] == "short" else "long"
    for row in rows:
        if row.get("duration"):
            return "short" if row["duration"] <= SHORT_MAX_S and (row.get("ratio") or 0) <= 1 else "long"
    texts = [title, meta.get("description"), meta.get("caption"), (meta.get("youtube") or {}).get("description")]
    return "short" if any("#shorts" in t.lower() for t in texts if isinstance(t, str)) else "long"


# ------------------------------------------------------------------- video info
def platform_texts(meta: dict, published: dict) -> list[dict]:
    """What each platform receives, YouTube first, and what differs from YouTube on the others.

    "body" is the text without the hashtags that end it. Line breaks and the order or case of the
    hashtags do not count as differences.
    """
    names = ["youtube", "tiktok"]
    if "instagram" in meta or "instagram" in published:
        names.append("instagram")
    rows = []
    for name in names:
        pm = meta.get(name) or {}
        row = {"platform": name, "dropped": []}
        if name == "youtube":
            row |= {"title": pm.get("title") or meta.get("title", ""),
                    "tags": pm.get("tags") or meta.get("tags", [])}
            text = pm.get("description") or meta.get("description", "")
        elif name == "tiktok":
            text, row["dropped"] = limit_hashtags(caption_for(meta, name))
        else:
            text = caption_for(meta, name)
        row |= {"text": text, "body": TRAILING_HASHTAGS.sub("", text).strip(),
                "hashtags": list(dict.fromkeys(HASHTAG.findall(text)))}
        if rows:
            youtube = rows[0]
            row["differs"] = {
                "text": row["body"].split() != youtube["body"].split(),
                "hashtags": {t.lower() for t in row["hashtags"]} != {t.lower() for t in youtube["hashtags"]}}
        rows.append(row)
    return rows


# -------------------------------------------------------------------- dashboard
def read_quiz(path: Path) -> dict | None:
    """quiz.md of a video: the questions to type in YouTube Studio and the comment to pin.

    A table "| time | question | answer · **right answer** · answer |", then a second "# " title
    followed by the comment. None without the file or without a question.
    """
    if not path.is_file():
        return None
    questions, comment, titles = [], [], 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        row = re.match(r"\|\s*(\d+(?::\d\d){1,2})\s*\|([^|]+)\|(.+)\|\s*$", line)
        if row:
            answers = [a.strip() for a in row[3].split(" · ") if a.strip()]
            questions.append({"at": row[1], "question": row[2].strip(), "answers": [
                {"text": a.strip("*"), "right": a.startswith("**") and a.endswith("**")} for a in answers]})
        elif line.startswith("# "):
            titles += 1
        elif titles >= 2:
            comment.append(line)
    return {"questions": questions, "comment": "\n".join(comment).strip()} if questions else None


def edit_texts(meta: dict) -> dict:
    """The text each platform will receive, as written in publish.json (its own value, else the common one)."""
    youtube, tiktok = meta.get("youtube") or {}, meta.get("tiktok") or {}
    return {"youtube": {"title": youtube.get("title") or meta.get("title", ""),
                        "description": youtube.get("description") or meta.get("description", ""),
                        "tags": youtube.get("tags") or meta.get("tags", [])},
            "tiktok": {"caption": tiktok.get("caption") or meta.get("caption", ""),
                       "hashtags": meta.get("hashtags", [])}}


def subtitle_tracks(folder: Path, meta: dict) -> list[tuple[str, Path]]:
    """[(language, file)] beside the video: <video>.srt in the language of publish.json, first, then
    <video>.<language>.srt."""
    name = meta.get("video")
    if not name:
        return []
    video = folder / name
    if not video.resolve().is_relative_to(folder.resolve()):
        return []
    main = video.with_suffix(".srt")
    found = [(str(meta.get("language") or "fr"), main)] if main.is_file() else []
    for path in sorted(video.parent.glob(f"{glob.escape(video.stem)}.*.srt")):
        code = path.name[len(video.stem) + 1:-len(".srt")]
        if re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]{2,4})?", code):
            found.append((code, path))
    return found


def build_dashboard(state: dict, history: list[dict], local: list[dict], now: datetime) -> dict:
    """One item per video project (plus the platform videos matched to no project)."""
    failed = set(state.get("failed", []))
    comments = state.get("comments", [])
    pending = [c for c in comments if not c.get("answered")]
    matched: dict[tuple[str, str], list[dict]] = {}
    orphans = []
    for v in state.get("videos", []):
        match = collect.match_youtube if v["platform"] == "youtube" else collect.match_tiktok
        folder = match(v, local) or v.get("folder")
        if folder and any(lv["folder"] == folder for lv in local):
            matched.setdefault((folder, v["platform"]), []).append(v)
        else:
            orphans.append(v)

    def platform_row(platform: str, entry, video, meta, given_up=False) -> dict:
        row = {"platform": platform,
               **visibility(platform, entry, video, meta, platform not in failed, now, given_up)}
        row["at"] = row_time(platform, row["state"], entry, video, meta)
        if not video:
            return row | {"url": (entry or {}).get("url")}
        pts = series(history, platform, video["id"])
        collected = parse_date(state.get("collected_at"))
        if collected and not video.get("stale") and (not pts or pts[-1][0] < collected):
            pts.append((collected, video))
        hourly = hourly_views(pts) if is_recent(video, now) else []
        return row | {
            "ratio": video.get("ratio"), "duration": video.get("duration"),
            "id": video["id"], "url": video.get("url"), "title": video.get("title"),
            "published": video.get("published"), "views": video.get("views"), "likes": video.get("likes"),
            "comments": video.get("comments"), "shares": video.get("shares"), "stale": bool(video.get("stale")),
            "delta24": delta_24h(pts, "views"), "trend": thin([p[1]["views"] for p in pts]),
            "hourly": hourly if len([x for x in hourly if x is not None]) >= 3 else [],
            "pending": sum(1 for c in pending if platform == "youtube" and c["video_id"] == video["id"])}

    known = {lv["folder"] for lv in local}
    items = []
    for lv in local:
        meta, published = lv.get("meta") or {}, lv.get("published") or {}
        rows = []
        for platform in ("youtube", "tiktok", "instagram"):
            videos = matched.get((lv["folder"], platform), [])
            entry = published.get(platform)
            if platform == "instagram" and not entry:
                continue
            if platform not in lv.get("targets", ("youtube", "tiktok", "instagram")) and not entry and not videos:
                continue  # this video does not go to the account shown
            for video in videos or [None]:
                rows.append(platform_row(platform, entry, video, meta,
                                         platform in lv.get("gave_up", ())))
        # a platform the video was never sent to, with nothing planned, is left out (unless nothing else is shown)
        unsent = [r for r in rows if r["state"] == "none" and r["label"] == "Local"]
        if unsent and len(unsent) < len(rows):
            rows = [r for r in rows if r not in unsent]
        youtube_id = next((r.get("id") for r in rows if r["platform"] == "youtube" and r.get("id")), None)
        dates = [r["published"] for r in rows if r.get("published")]
        text, _ = limit_hashtags(caption_for(meta, "tiktok"))
        items.append({
            "folder": lv["folder"], "title": lv["title"] or lv["folder"], "youtube_id": youtube_id,
            "date": min(dates) if dates else (meta.get("schedule") or lv["folder"][:10]),
            "schedule": meta.get("schedule"), "tiktok_caption": text, "links": linked_videos(meta),
            "related_to": meta.get("related_to") if meta.get("related_to") in known else None,
            "unpublished": any(not published.get(p) for p in TIMER_PLATFORMS
                               if p in lv.get("targets", TIMER_PLATFORMS)),
            "format": video_format(rows, meta, lv["title"]),
            "deleted": bool(rows) and all(r["state"] == "deleted" for r in rows),  # hidden unless "Deleted" is shown
            "platforms": rows})
    for v in orphans:
        row = platform_row(v["platform"], None, v, None)
        items.append({
            "folder": None, "title": v.get("title") or "(untitled)", "date": v.get("published"),
            "youtube_id": v["id"] if v["platform"] == "youtube" else None, "schedule": None,
            "tiktok_caption": None, "unpublished": False, "links": [], "related_to": None,
            "format": video_format([row], {}, v.get("title")),
            "platforms": [row]})
    items.sort(key=lambda i: i["date"] or "", reverse=True)

    videos = state.get("videos", [])
    totals = {}
    for platform in ("youtube", "tiktok"):
        vs = [v for v in videos if v["platform"] == platform]
        if vs:
            deltas = [r.get("delta24") for i in items for r in i["platforms"]
                      if r["platform"] == platform and r.get("delta24")]
            totals[platform] = {"views": sum(v["views"] for v in vs), "likes": sum(v["likes"] for v in vs),
                                "videos": len(vs), "delta24": sum(deltas)}
    accounts = {}
    for platform, counters in (state.get("accounts") or {}).items():
        points = series(history, platform, ACCOUNT_ID)
        accounts[platform] = counters | {
            "delta24": delta_24h(points, "followers"),
            "history": [p[1]["followers"] for p in points[-40:]],
            "since": points[-40:][0][1]["ts"] if points else None}
    titles = {v["id"]: v.get("title") for v in videos if v["platform"] == "youtube"}
    todo = [c | {"video_title": titles.get(c["video_id"], c["video_id"])}
            for c in sorted(pending, key=lambda c: c.get("published") or "", reverse=True)]
    return {"collected_at": state.get("collected_at"), "errors": state.get("errors", []),
            "totals": totals, "accounts": accounts, "videos": items, "pending": todo,
            "comments_total": len(comments), "timezone": now.astimezone().tzname()}


# --------------------------------------------------------------------- comments
def comment_view(resource: dict, channel_id: str) -> dict:
    s = resource["snippet"]
    return {"id": resource["id"], "author": s.get("authorDisplayName", "?"),
            "avatar": s.get("authorProfileImageUrl"),
            "text": s.get("textDisplay") or s.get("textOriginal", ""),
            "published": s.get("publishedAt"), "edited": s.get("updatedAt") != s.get("publishedAt"),
            "likes": int(s.get("likeCount", 0)),
            "mine": (s.get("authorChannelId") or {}).get("value") == channel_id}


def check_text(text) -> str:
    if not isinstance(text, str):
        raise PublishError("Missing text.")
    return reply.check_text(text)


def studio_value(field: str, raw):
    """A figure typed on the page, checked; None if left empty. A comma may separate the decimals."""
    text = "" if raw is None else str(raw).strip().replace(",", ".").rstrip("%").strip()
    if not text:
        return None
    count = field == "favourites"
    limit = 1_000_000_000 if count else 36_000 if field == "avgWatchSeconds" else 100
    try:
        value = int(text) if count else float(text)
    except ValueError:
        raise PublishError(f"{field}: {'a whole number' if count else 'a number'} is expected.") from None
    if not 0 <= value <= limit:  # also refuses "nan" and "inf"
        raise PublishError(f"{field}: between 0 and {limit}.")
    return value


def media_file(folder: Path, meta: dict, kind: str) -> tuple[Path, str] | None:
    """(file, content type) of the video or thumbnail of a project, only inside its folder."""
    name = meta.get(kind)
    if not name or not isinstance(name, str):
        return None
    try:
        path = (folder / name).resolve()
        content_type = MEDIA_TYPES[kind].get(path.suffix.lower())
        if content_type and path.is_relative_to(folder.resolve()) and path.is_file():
            return path, content_type
    except OSError:
        pass
    return None


def check_meta(meta, folder: Path, current: dict) -> None:
    """Refuses a publish.json that the publisher could not use, or that points outside the folder."""
    def fail(message: str):
        raise PublishError(f"Invalid publish.json: {message}.")

    if not isinstance(meta, dict):
        fail("a JSON object is expected")
    title = meta.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 100:
        fail('"title" needs 1 to 100 characters')
    for key in ("description", "caption", "language", "schedule", "video", "thumbnail", "cover_url"):
        if key in meta and not isinstance(meta[key], str):
            fail(f'"{key}" must be a text')
    if "kind" in meta and meta["kind"] not in ("short", "lesson"):
        fail('"kind" must be short or lesson')
    related = meta.get("related_to")
    if related is not None and (not isinstance(related, str) or not related or "/" in related or "\\" in related
                                or related in (".", "..")):
        fail('"related_to" must be the name of a video folder')
    for key in ("tags", "hashtags"):
        if key in meta and not (isinstance(meta[key], list) and all(isinstance(x, str) for x in meta[key])):
            fail(f'"{key}" must be a list of texts')
    try:  # the shape, and that every name is an account declared in .env (a typo would never publish)
        accounts.targets(meta, list(accounts.PLATFORMS))
    except PublishError as e:
        fail(str(e).rstrip("."))
    sections = [meta]
    for platform in ("youtube", "tiktok", "instagram"):
        if platform in meta:
            if not isinstance(meta[platform], dict):
                fail(f'"{platform}" must be an object')
            sections.append(meta[platform])
    if (meta.get("youtube") or {}).get("privacy", "public") not in PRIVACY:
        fail('"youtube.privacy" must be public, unlisted or private')
    if not meta.get("video"):
        fail('"video" is missing')
    # the publisher uploads these files: they must belong to the video folder
    for section in sections:
        for key in ("video", "thumbnail"):
            name = section.get(key)
            if name is None:
                continue
            if not isinstance(name, str) or not (folder / name).resolve().is_relative_to(folder.resolve()):
                fail(f'"{key}" must be a file of the video folder')
    if meta["video"] != current.get("video") and not (folder / meta["video"]).is_file():
        fail(f'video file not found: {meta["video"]}')


def file_version(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def write_meta(path: Path, meta: dict) -> None:
    """Writes publish.json atomically, marked as modified on the server."""
    # push_video.ps1 refuses to overwrite a file carrying a mark it does not have
    meta["edited_on_server"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def project_slots(meta: dict) -> list[tuple[str, str]]:
    """(platform, account) pairs the publisher sends this video to."""
    platforms = list(TIMER_PLATFORMS) + (["instagram"] if "instagram" in meta else [])
    try:
        return accounts.targets(meta, platforms)
    except PublishError:  # unknown account: refused when saved, nothing to compare
        return []


def check_schedule(schedule: str, meta: dict, published: dict, confirmed) -> None:
    """published: the whole log of the video; the timer publishes on every account the video goes to."""
    at = parse_schedule(schedule)
    try:
        targets = accounts.targets(meta, list(TIMER_PLATFORMS))
    except PublishError:  # unknown account: the publisher reports it
        targets = [(p, "default") for p in TIMER_PLATFORMS]
    missing = [entry_key(p, a) for p, a in targets if entry_key(p, a) not in published]
    if missing and at <= datetime.now(timezone.utc) and not confirmed:
        raise NeedsConfirmation(f"This date has passed: the server will publish on {', '.join(missing)} "
                                "within 5 minutes.")


class Studio:
    def __init__(self, youtube_factory=None, analytics_factory=None):
        """The factories return API services (tests); real APIs by default."""
        self._factory = youtube_factory
        self._analytics_factory = analytics_factory
        self._analytics_cache: dict[str, tuple[float, dict]] = {}
        self._analytics_lock = threading.Lock()
        self._credentials: dict[str, object] = {}  # per YouTube account
        self._channel_ids: dict[str, str] = {}
        self._local = threading.local()  # the accounts the current request works on (see using)
        self._auth_lock = threading.Lock()
        self._collect_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._figures_lock = threading.Lock()

    # ------------------------------------------------------------- accounts
    @contextlib.contextmanager
    def using(self, scope: dict | None = None, readable=None, can_write=None):
        """Everything called inside works on these accounts (one per platform), for this thread only.

        readable: the platforms the user may see; the others are left out of every state and report.
        can_write(platform, account): whether the user may change that account (None: no limit).
        """
        names = ("scope", "platforms", "can_write")
        before = tuple(getattr(self._local, n, None) for n in names)
        self._local.scope = collect.scope_of(scope)
        self._local.platforms = None if readable is None else frozenset(readable)
        self._local.can_write = can_write
        try:
            yield self
        finally:
            for n, value in zip(names, before):
                setattr(self._local, n, value)

    def _check_project_rights(self, old: dict, new: dict) -> None:
        """A video is changed only by someone who may write on every account it goes to, before and
        after the change (otherwise a right on one account would steer the publication of another)."""
        can_write = getattr(self._local, "can_write", None)
        if can_write is None:
            return
        for meta in (old, new):
            for platform, account in project_slots(meta):
                if not can_write(platform, account):
                    raise PublishError(f"You may not change this video: it goes to the {platform} account "
                                       f"\"{account}\", which you can only look at or not see.")

    def scope(self) -> dict:
        return collect.scope_of(getattr(self._local, "scope", None))

    def account(self, platform: str) -> str:
        return self.scope()[platform]

    def platforms(self) -> tuple:
        """Platforms with statistics that the current user may see."""
        allowed = getattr(self._local, "platforms", None)
        return tuple(p for p in collect.STAT_PLATFORMS if allowed is None or p in allowed)

    # ------------------------------------------------------------------ YouTube
    def youtube(self):
        """A new service per call (httplib2 is not thread-safe), with credentials kept in memory."""
        if self._factory:
            return self._factory()
        import quota
        return quota.build("youtube", "v3", self._creds(), self.account("youtube"))

    def _creds(self, permission: str | None = None):
        """Credentials of the YouTube account in use, in memory; reloaded when expired, or when they
        lack a permission granted since."""
        import youtube
        account = self.account("youtube")
        with self._auth_lock:
            creds = self._credentials.get(account)
            if not (creds and creds.valid) or (permission and permission not in (creds.scopes or [])):
                creds = self._credentials[account] = youtube.get_credentials(account=account)
            return creds

    def channel_id(self, svc) -> str:
        account = self.account("youtube")
        if account not in self._channel_ids:
            self._channel_ids[account] = svc.channels().list(part="id", mine=True).execute()["items"][0]["id"]
        return self._channel_ids[account]

    def _require_video(self, video_id: str, platform: str = "youtube") -> None:
        """A video of another account is refused, whatever the credentials could reach."""
        if not any(v["platform"] == platform and v["id"] == video_id for v in self.state().get("videos", [])):
            raise PublishError(f"Video not found on the {platform} account \"{self.account(platform)}\".")

    # ---------------------------------------------------------------- dashboard
    def state(self) -> dict:
        return collect.load_state(self.scope(), self.platforms())

    def write_state(self, state: dict) -> None:
        collect.write_state(state, self.scope(), self.platforms())

    def refresh(self, max_age: int) -> None:
        with self._collect_lock:  # simultaneous requests share one collection
            last = parse_date(self.state().get("collected_at"))
            if last and (datetime.now(timezone.utc) - last).total_seconds() < max_age:
                return
            svc = None
            if "youtube" in self.platforms():
                try:
                    svc = self.youtube()
                except Exception as e:  # noqa: BLE001 - collect() reports it, TikTok is still read
                    log(P, f"YouTube unavailable: {e}")
            collect.collect(history=False, svc=svc, scope=self.scope(), platforms=self.platforms())

    def dashboard(self, refresh: str = "cached") -> dict:
        if refresh == "force":
            self.refresh(REFRESH_FORCE)
        elif refresh == "auto" or not self.state():
            self.refresh(REFRESH_AUTO)
        local = collect.local_videos(self.scope())
        data = build_dashboard(self.state(), collect.load_history(self.scope(), self.platforms()), local,
                               datetime.now(timezone.utc))
        metas = {lv["folder"]: lv.get("meta") or {} for lv in local}
        for item in data["videos"]:  # what can be played or shown from the server files
            folder = item["folder"]
            item["files"] = {kind: bool(folder and media_file(collect.ROOT / "videos" / folder,
                                                             metas[folder], kind))
                             for kind in MEDIA_TYPES}
            item["files"]["cover"] = item["files"]["video"] or item["files"]["thumbnail"]
            if folder:
                path = collect.ROOT / "videos" / folder
                item["subtitles"] = [code for code, _ in subtitle_tracks(path, metas[folder])]
                item["quiz"] = len((read_quiz(path / "quiz.md") or {}).get("questions", []))
        return data

    def _cover(self, path: Path, meta: dict) -> tuple[Path, str] | None:
        """The YouTube thumbnail as the publisher sends it: the "thumbnail" file, otherwise the frame taken from the
        video at "cover_time_ms" (kept next to the video, taken again when publish.json is newer)."""
        found = media_file(path.parent, meta, "thumbnail")
        if found:
            return found
        video = media_file(path.parent, meta, "video")
        if not video:
            return None
        image = video[0].with_suffix(".cover.jpg")
        if not image.is_file() or image.stat().st_mtime < path.stat().st_mtime:
            try:  # the web container has no ffmpeg: the frame kept by the last dry run or publication is served then
                image = resolve_cover(video[0], meta | {"_dir": path.parent}, "youtube")["image"] or image
            except OSError:
                pass
        return (image, "image/jpeg") if image and image.is_file() else None

    def media(self, folder: str, kind: str) -> tuple[Path, str]:
        path, meta, _ = self._project(folder)
        if kind == "cover":
            found = self._cover(path, meta)
        else:
            found = media_file(path.parent, meta, kind) if kind in MEDIA_TYPES else None
        if not found:
            raise PublishError("No such file on the server.")
        return found

    # ----------------------------------------------------------------- comments
    def comments(self, video_id: str) -> dict:
        """Every comment thread of a video, read live."""
        self._require_video(video_id)
        svc = self.youtube()
        channel = self.channel_id(svc)
        threads, entries, token = [], [], None
        for _ in range(10):
            page = svc.commentThreads().list(part="snippet,replies", videoId=video_id, maxResults=100,
                                             order="time", textFormat="plainText", pageToken=token).execute()
            for th in page.get("items", []):
                replies = (th.get("replies") or {}).get("comments", [])
                if int(th["snippet"].get("totalReplyCount", 0)) > len(replies):
                    replies = collect.all_replies(svc, th["snippet"]["topLevelComment"]["id"])
                    th["replies"] = {"comments": replies}
                entry = collect.youtube_thread(th, channel)
                entries.append(entry)
                top = th["snippet"]["topLevelComment"]
                threads.append({
                    "id": top["id"], "answered": entry["answered"],
                    "can_reply": th["snippet"].get("canReply", True),
                    "comment": comment_view(top, channel),
                    "replies": sorted((comment_view(r, channel) for r in replies),
                                      key=lambda c: c["published"] or "")})
            token = page.get("nextPageToken")
            if not token:
                break
        self._store_comments(video_id, entries)
        return {"video_id": video_id, "threads": threads, "truncated": bool(token)}

    def _store_comments(self, video_id: str, entries: list[dict]) -> None:
        """Keeps latest.json (pending counters, reply.py) in line with what was just read."""
        with self._state_lock:
            state = self.state()
            if not any(v["id"] == video_id for v in state.get("videos", [])):
                return
            others = [c for c in state.get("comments", []) if c["video_id"] != video_id]
            state["comments"] = others + entries
            self.write_state(state)

    def reply(self, thread_id: str, text) -> dict:
        text = check_text(text)
        res = reply.post_reply(thread_id, text, self.youtube())
        with self._state_lock:
            state = self.state()
            for c in state.get("comments", []):
                if c["id"] == thread_id:
                    c["answered"] = True
                    c["replies"] = int(c.get("replies") or 0) + 1
                    self.write_state(state)
        return {"id": res.get("id")}

    def _own_comment(self, svc, comment_id: str) -> None:
        items = svc.comments().list(part="snippet", id=comment_id).execute().get("items", [])
        if not items:
            raise PublishError("Comment not found.")
        author = (items[0]["snippet"].get("authorChannelId") or {}).get("value")
        if author != self.channel_id(svc):
            raise PublishError("Only the comments of your own channel can be changed.")

    def edit_comment(self, comment_id: str, text) -> dict:
        text = check_text(text)
        svc = self.youtube()
        self._own_comment(svc, comment_id)
        svc.comments().update(part="snippet", body={"id": comment_id,
                                                    "snippet": {"textOriginal": text}}).execute()
        return {"id": comment_id}

    def delete_comment(self, comment_id: str) -> dict:
        svc = self.youtube()
        self._own_comment(svc, comment_id)
        svc.comments().delete(id=comment_id).execute()
        return {"id": comment_id}

    # ----------------------------------------------------------- YouTube videos
    def _video_resource(self, svc, video_id: str) -> dict:
        items = svc.videos().list(part="snippet,status", id=video_id).execute().get("items", [])
        if not items or items[0]["snippet"].get("channelId") != self.channel_id(svc):
            raise PublishError("Video not found on your channel.")
        return items[0]

    def video(self, video_id: str) -> dict:
        self._require_video(video_id)
        v = self._video_resource(self.youtube(), video_id)
        return {"id": video_id, "title": v["snippet"].get("title", ""),
                "description": v["snippet"].get("description", ""), "tags": v["snippet"].get("tags", []),
                "privacy": v["status"].get("privacyStatus"), "publish_at": v["status"].get("publishAt")}

    def update_video(self, video_id: str, changes: dict) -> dict:
        """Title, description, tags, visibility and release time. Only the modified part is sent: the API
        replaces it whole.

        "expected" holds the values the page was showing: if YouTube has others (changed in YouTube
        Studio meanwhile), nothing is written without "overwrite".
        """
        self._require_video(video_id)
        svc = self.youtube()
        current = self._video_resource(svc, video_id)
        snippet = {k: current["snippet"][k] for k in
                   ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
                   if k in current["snippet"]}
        status = {k: current["status"][k] for k in
                  ("privacyStatus", "publishAt", "embeddable", "license", "publicStatsViewable",
                   "selfDeclaredMadeForKids", "containsSyntheticMedia") if k in current["status"]}
        parts = {}
        expected = changes.get("expected") or {}
        if expected and not changes.get("overwrite"):
            seen = {"title": snippet.get("title", ""), "description": snippet.get("description", ""),
                    "tags": snippet.get("tags", []), "privacy": status.get("privacyStatus")}
            moved = [k for k, v in seen.items() if k in expected and expected[k] != v]
            if "publish_at" in expected and not same_instant(expected["publish_at"], status.get("publishAt")):
                moved.append("release time")
            if moved:
                raise NeedsConfirmation(f"Changed on YouTube since it was read: {', '.join(moved)}. "
                                        "Replace it with your version?")
        if changes.get("tags") is not None:
            tags = tag_list(changes["tags"])
            if tags != snippet.get("tags", []):
                snippet["tags"] = tags
                parts["snippet"] = snippet
        title = changes.get("title")
        if title is not None:
            title = str(title).strip()
            if not title or len(title) > 100 or "<" in title or ">" in title:
                raise PublishError("The title needs 1 to 100 characters, without < or >.")
            if title != snippet.get("title"):
                snippet["title"] = title
                parts["snippet"] = snippet
        description = changes.get("description")
        if description is not None:
            description = str(description).replace("\r\n", "\n")
            if len(description.encode("utf-8")) > 5000 or "<" in description or ">" in description:
                raise PublishError("The description is limited to 5000 bytes, without < or >.")
            if description != snippet.get("description", ""):
                snippet["description"] = description
                parts["snippet"] = snippet
        privacy = changes.get("privacy")
        if privacy is not None:
            if privacy not in PRIVACY:
                raise PublishError("Unknown visibility.")
            if privacy != status.get("privacyStatus"):
                status["privacyStatus"] = privacy
                status.pop("publishAt", None)  # a manual change cancels the scheduled release
                parts["status"] = status
        if "publish_at" in changes:
            if changes["publish_at"]:
                if status.get("privacyStatus") != "private":
                    raise PublishError("Only a private video can be scheduled.")
                at = publish_time(str(changes["publish_at"]))
                if not same_instant(at.isoformat(), status.get("publishAt")):
                    status["publishAt"] = at.strftime("%Y-%m-%dT%H:%M:%SZ")
                    parts["status"] = status
            elif status.pop("publishAt", None):
                parts["status"] = status
        if not parts:
            return {"changed": []}
        svc.videos().update(part=",".join(parts), body={"id": video_id, **parts}).execute()
        with self._state_lock:
            state = self.state()
            for v in state.get("videos", []):
                if v["platform"] == "youtube" and v["id"] == video_id:
                    v["title"] = snippet.get("title", v["title"])
                    if "status" in parts:
                        v["privacy"], v["publish_at"] = status["privacyStatus"], status.get("publishAt")
                    self.write_state(state)
        return {"changed": sorted(parts)}

    # --------------------------------------------------------- watch statistics
    def analytics_service(self):
        if self._analytics_factory:
            return self._analytics_factory()
        from googleapiclient.discovery import build

        import youtube
        creds = self._creds(youtube.ANALYTICS_SCOPE)
        if youtube.ANALYTICS_SCOPE not in (creds.scopes or []):
            raise AnalyticsUnavailable(
                "Watch statistics need one more YouTube permission: enable \"YouTube Analytics API\" in "
                "Google Cloud, then run tools\\deploy\\auth_tunnel.ps1 youtube on the PC.")
        return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)

    def _cached(self, key: str, read) -> dict:
        """One collection per hour; a refusal is explained and retried after a minute."""
        key = f"{self.account('youtube')}:{key}"  # one reading per YouTube account
        with self._analytics_lock:
            expires, value = self._analytics_cache.get(key, (0, {}))
            if time.monotonic() < expires:
                return value
            try:
                value = {"available": True, **read(self.analytics_service())}
                ttl = ANALYTICS_TTL
            except Exception as e:  # noqa: BLE001 - the page stays usable without these figures
                status = getattr(getattr(e, "resp", None), "status", None)
                if status:
                    reason = f"YouTube Analytics refused (HTTP {status}): {getattr(e, 'reason', '')}"
                elif isinstance(e, PublishError):
                    reason = str(e)
                else:
                    reason = "Watch statistics could not be read: see the server log."
                log(P, f"analytics: {e}")
                value, ttl = {"available": False, "reason": reason}, ANALYTICS_RETRY
            self._analytics_cache[key] = (time.monotonic() + ttl, value)
            return value

    def _youtube_videos(self) -> tuple[list[str], dict]:
        return watch.youtube_videos(self.state())

    def analytics_videos(self) -> dict:
        """Summary of every YouTube video: percentage watched, hook, end and biggest drop of the curve."""
        def read(svc):
            ids, durations = self._youtube_videos()
            videos = watch.summaries(svc, ids, durations)
            if videos:
                watch.save_snapshot(videos, self.account("youtube"))
            return {"videos": videos}
        return self._cached("*", read)

    def analytics(self, video_id: str) -> dict:
        """Detailed watch statistics of one video."""
        ids, durations = self._youtube_videos()
        if video_id not in ids:
            raise PublishError(f"Video not found on the youtube account \"{self.account('youtube')}\".")

        def read(svc):
            summary = watch.report(svc, watch.METRICS, "video", video_id, sort="-views", maxResults=1)
            curve = watch.retention(svc, video_id)

            def optional(what: str, get):
                try:  # YouTube gives nothing below a minimum audience, and may refuse a report
                    return get()
                except Exception as e:  # noqa: BLE001
                    log(P, f"analytics, {what} of {video_id}: {e}")
                    return None

            viewers = optional("age and gender", lambda: watch.report(
                svc, ("viewerPercentage",), "ageGroup,gender", video_id))
            days = optional("days", lambda: watch.report(svc, ("views",), "day", video_id))
            return {
                "summary": summary[0] if summary else None, **watch.curve_figures(curve, durations.get(video_id)),
                "retention": curve, "viewers": viewers,
                "until": max((d["day"] for d in days), default=None) if days else None,
                "sources": watch.report(svc, ("views", "estimatedMinutesWatched"),
                                        "insightTrafficSourceType", video_id, sort="-views"),
                "countries": watch.report(svc, ("views", "estimatedMinutesWatched", "averageViewPercentage"),
                                          "country", video_id, sort="-views")[:10]}
        return self._cached(video_id, read)

    # ---------------------------------------------------------------- diagnosis
    def reports(self) -> dict:
        """Verdict of every video and lessons for the next one, from what is already stored."""
        scope = self.scope()
        snapshot = watch.load_snapshot(scope["youtube"]) if "youtube" in self.platforms() else {}
        videos = diagnose.build_reports(self.state(), collect.load_history(scope, self.platforms()),
                                        collect.local_videos(scope), snapshot, diagnose.load_studio(scope),
                                        collect.ROOT)
        brief = diagnose.lessons(videos, datetime.now(timezone.utc))
        return {"videos": videos, "brief": brief, "markdown": diagnose.markdown(brief),
                "watched_at": snapshot.get("fetched_at"),
                "rules": {"minViews": diagnose.MIN_VIEWS, "peerViews": diagnose.PEER_VIEWS,
                          "minPeers": diagnose.MIN_PEERS}}

    def save_figures(self, platform: str, video_id: str, changes: dict) -> dict:
        """Figures copied from TikTok Studio or YouTube Studio; an empty value removes one.

        Each figure keeps the date and the views of the day it was typed: a number of favourites is
        compared with those views, not with later ones.
        """
        video = next((v for v in self.state().get("videos", [])
                      if v["platform"] == platform and v["id"] == video_id), None)
        if not video:
            raise PublishError("Video not found in the last collection.")
        unknown = set(changes) - set(diagnose.STUDIO_FIELDS[platform])
        if unknown or not changes:
            raise PublishError(f"Unknown figure: {', '.join(sorted(unknown)) or 'nothing to save'}.")
        values = {field: studio_value(field, raw) for field, raw in changes.items()}
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._figures_lock:
            figures = diagnose.load_studio(self.scope())
            key = f"{platform}:{video_id}"
            entry = figures.get(key, {})
            changed = []
            for field, value in values.items():
                if value is None:
                    if entry.pop(field, None) is not None:
                        changed.append(field)
                elif (entry.get(field) or {}).get("value") != value:
                    entry[field] = {"value": value, "views": video.get("views"), "at": now}
                    changed.append(field)
            if changed:
                figures[key] = entry
                if not entry:
                    del figures[key]
                diagnose.save_studio(platform, figures, self.scope())
        return {"changed": sorted(changed)}

    def audience(self) -> dict:
        """Who watches and subscribes to the channel (YouTube gives no figure about TikTok)."""
        def read(svc):
            def report(metrics: str, dimensions: str, **extra) -> list[dict]:
                return report_rows(svc.reports().query(
                    ids="channel==MINE", startDate=watch.START, endDate=date.today().isoformat(),
                    metrics=metrics, dimensions=dimensions, **extra).execute())

            def optional(what: str, get):
                try:
                    return get()
                except Exception as e:  # noqa: BLE001 - YouTube refuses some reports: keep the others
                    log(P, f"audience, {what}: {e}")
                    return None

            days = sorted(report("views,subscribersGained,subscribersLost", "day"), key=lambda r: r["day"])
            videos = optional("videos", lambda: report("subscribersGained,views", "video",
                                                       sort="-subscribersGained", maxResults=10))
            titles = {v["id"]: v.get("title") for v in self.state().get("videos", []) if v["platform"] == "youtube"}
            countries = optional("countries", lambda: report("views,subscribersGained", "country", sort="-views"))
            return {
                "until": days[-1]["day"] if days else None,
                "changes": [d for d in days if d["subscribersGained"] or d["subscribersLost"]][::-1][:8],
                "videos": None if videos is None else [
                    {"title": titles.get(r["video"]) or r["video"], "gained": r["subscribersGained"]}
                    for r in videos if r["subscribersGained"] > 0],
                "viewers": optional("viewers", lambda: report("viewerPercentage", "ageGroup,gender")),
                "countries": None if countries is None else countries[:8],
                # only the subscribers whose subscriptions are public are listed by YouTube
                "names": optional("names", lambda: [
                    item["subscriberSnippet"]["title"] for item in self.youtube().subscriptions().list(
                        part="subscriberSnippet", mySubscribers=True, maxResults=50).execute().get("items", [])]),
            }
        return self._cached("audience", read)

    # ----------------------------------------------------------------- projects
    def _project(self, folder: str) -> tuple[Path, dict, dict]:
        # compared with the existing folders: a name from the browser never builds a path by itself
        for lv in collect.local_videos(self.scope()):
            if lv["folder"] == folder:
                path = collect.ROOT / "videos" / folder / "publish.json"
                return path, lv["meta"], lv["published"]
        raise PublishError("Unknown video folder.")

    def project(self, folder: str) -> dict:
        path, meta, published = self._project(folder)
        return {"platforms": platform_texts(meta, published),
                "json": path.read_text(encoding="utf-8-sig"), "version": file_version(path),
                "published_json": published, "folder": folder,
                "quiz": read_quiz(path.with_name("quiz.md")),
                "subtitles": [{"lang": code, "file": file.name, "text": file.read_text(encoding="utf-8-sig")}
                              for code, file in subtitle_tracks(path.parent, meta)], "title": meta.get("title", ""), "description": meta.get("description", ""),
                "caption": meta.get("caption", ""), "hashtags": meta.get("hashtags", []),
                "schedule": meta.get("schedule", ""),
                "youtube_privacy": (meta.get("youtube") or {}).get("privacy", "public"),
                "published": sorted(published), "edit": edit_texts(meta)}

    def update_project(self, folder: str, changes: dict) -> dict:
        """Planned publication (publish.json). Videos already published are not modified by this."""
        with single_instance(lock_path("publish.lock", collect.ROOT)) as got:
            if not got:
                raise PublishError("A publishing run is in progress: try again in a few minutes.")
            path, _, published = self._project(folder)
            meta = read_json(path)
            before = json.dumps(meta, sort_keys=True)
            # "platform": the text goes where that platform reads it (its own value when it has one)
            own = meta.get(changes.get("platform") or "")
            own = own if isinstance(own, dict) else {}
            for key, limit in (("title", 100), ("description", 5000), ("caption", 2200)):
                if key in changes:
                    value = str(changes[key]).replace("\r\n", "\n").strip()
                    if len(value) > limit or (key == "title" and not value):
                        raise PublishError(f"Invalid {key} ({limit} characters at most"
                                           f"{', not empty' if key == 'title' else ''}).")
                    target = own if own.get(key) else meta
                    if value != target.get(key, ""):
                        target[key] = value
            if "tags" in changes:
                tags, target = tag_list(changes["tags"]), own if own.get("tags") else meta
                if tags != target.get("tags", []):
                    target["tags"] = tags
            if "hashtags" in changes:
                tags = [t if t.startswith("#") else f"#{t}"
                        for t in str(changes["hashtags"]).replace(",", " ").split()]
                if tags != meta.get("hashtags", []):
                    meta["hashtags"] = tags
            if "youtube_privacy" in changes:
                privacy = changes["youtube_privacy"]
                if privacy not in PRIVACY:
                    raise PublishError("Unknown visibility.")
                if privacy != (meta.get("youtube") or {}).get("privacy", "public"):
                    meta.setdefault("youtube", {})["privacy"] = privacy
            if "schedule" in changes:
                schedule = str(changes["schedule"] or "").strip()
                if schedule != meta.get("schedule", ""):
                    if not schedule:
                        meta.pop("schedule", None)
                    else:
                        check_schedule(schedule, meta, read_json(path.with_name("published.json"), {}) or {},
                                       changes.get("confirm_past"))
                        meta["schedule"] = schedule
            if json.dumps(meta, sort_keys=True) == before:
                return {"changed": False}
            self._check_project_rights(json.loads(before), meta)
            write_meta(path, meta)
            return {"changed": True}

    def mark_publication(self, folder: str, body: dict) -> dict:
        """A video removed from YouTube. "delete": its line of published.json stays, marked "deleted" (the publisher
        still skips it, the page hides it). "republish": the line goes, the publisher sends the video again at its date."""
        platform, action = body.get("platform"), body.get("action")
        if platform != "youtube" or action not in ("delete", "republish"):
            raise PublishError("Unknown action.")
        with single_instance(lock_path("publish.lock", collect.ROOT)) as got:
            if not got:
                raise PublishError("A publishing run is in progress: try again in a few minutes.")
            path, meta, published = self._project(folder)
            account = self.account(platform)
            can_write = getattr(self._local, "can_write", None)
            if can_write is not None and not can_write(platform, account):
                raise PublishError(f"You may not change this video: the {platform} account \"{account}\" is read only for you.")
            entry = published.get(platform)
            if not entry:
                raise PublishError("This video was never sent to this channel.")
            state = self.state()
            if platform in state.get("failed", []):
                raise PublishError("YouTube could not be read: try again when the figures are back.")
            if entry.get("id") and any(v["platform"] == platform and v["id"] == entry["id"] for v in state.get("videos", [])):
                raise PublishError("The video is still on YouTube: delete it there first.")
            sent = parse_date(entry.get("uploadedAt"))
            if sent and datetime.now(timezone.utc) - sent < timedelta(minutes=30):
                raise PublishError("Uploaded a few minutes ago: YouTube may not list it yet.")
            log_path, key = path.with_name("published.json"), entry_key(platform, account)
            data = read_json(log_path, {}) or {}
            if key not in data:
                raise PublishError("This video was never sent to this channel.")
            if action == "delete":
                data[key] = {**data[key], "deleted": True, "deletedAt": now_iso()}
            else:
                rest = {k: v for k, v in data.items() if k != key}
                if meta.get("schedule"):
                    check_schedule(meta["schedule"], meta, rest, body.get("confirm_past"))
                data = rest
            write_json(log_path, data)
            return {"changed": True, "action": action}

    def update_project_json(self, folder: str, changes: dict) -> dict:
        """Whole publish.json typed on the page. "version" is the one that was displayed."""
        with single_instance(lock_path("publish.lock", collect.ROOT)) as got:
            if not got:
                raise PublishError("A publishing run is in progress: try again in a few minutes.")
            path, current, published = self._project(folder)
            if changes.get("version") != file_version(path):
                raise PublishError("publish.json changed since it was opened: reload it before saving.")
            try:
                meta = json.loads(changes.get("json") or "")
            except (TypeError, json.JSONDecodeError) as e:
                raise PublishError(f"Not valid JSON: {e}.") from None
            check_meta(meta, path.parent, current)
            if meta == current:
                return {"changed": False}
            self._check_project_rights(current, meta)
            if meta.get("schedule"):
                schedule_changed = meta["schedule"] != current.get("schedule")
                check_schedule(meta["schedule"], meta, read_json(path.with_name("published.json"), {}) or {},
                               changes.get("confirm_past") or not schedule_changed)
            write_meta(path, meta)
            return {"changed": True}
