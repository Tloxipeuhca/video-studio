"""Estimate of the YouTube Data API units used today.

Google gives no call to read the quota left, so every call made through `build()` is written to
stats/youtube_quota.jsonl with its cost (the table of the official quota calculator). The day starts at
midnight Pacific time (09:00 in Paris in winter). It is an estimate: calls made elsewhere (Studio, other
tools, another project sharing the same Google Cloud project) are not counted, and a refusal for quota
sets the day to "used up" whatever the sum says.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "stats" / "youtube_quota.jsonl"
LIMIT = 10000
KEEP_LINES = 4000

# units per call; a method not listed costs 50 if it writes, 1 if it reads
COSTS = {
    "youtube.search.list": 100, "youtube.captions.list": 50, "youtube.captions.insert": 400,
    "youtube.captions.update": 450, "youtube.captions.delete": 50, "youtube.thumbnails.set": 50,
    "youtube.videos.insert": 0,  # its own daily allowance, not these units
}


def cost_of(method_id: str) -> int:
    if method_id in COSTS:
        return COSTS[method_id]
    if not method_id.startswith("youtube."):
        return 0  # YouTube Analytics has its own quota
    return 1 if method_id.endswith(".list") or method_id.endswith(".get") else 50


def pacific_offset(at: datetime) -> timedelta:
    """-7 h in summer time (second Sunday of March to first Sunday of November), -8 h otherwise."""
    y = at.year
    march = datetime(y, 3, 8, 10, tzinfo=timezone.utc)  # 02:00 PST on the second Sunday
    march += timedelta(days=(6 - march.weekday()) % 7)
    nov = datetime(y, 11, 1, 9, tzinfo=timezone.utc)  # 02:00 PDT on the first Sunday
    nov += timedelta(days=(6 - nov.weekday()) % 7)
    return timedelta(hours=-7) if march <= at < nov else timedelta(hours=-8)


def day_start(at: datetime | None = None) -> datetime:
    """Midnight Pacific of the day `at` falls in, as a UTC time."""
    at = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    local = at + pacific_offset(at)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight - pacific_offset(at)
    return start if start <= at else start - timedelta(days=1)


def record(method_id: str, account: str | None = None, *, refused: bool = False, path: Path = FILE) -> None:
    cost = cost_of(method_id)
    if not cost and not refused:
        return
    line = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "m": method_id, "u": 0 if refused else cost,
            "a": account or "", "refused": refused}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
        if path.stat().st_size > 400_000:
            lines = path.read_text(encoding="utf-8").splitlines()[-KEEP_LINES:]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass  # counting must never stop a publication


def status(now: datetime | None = None, path: Path = FILE) -> dict:
    now = now or datetime.now(timezone.utc)
    start = day_start(now)
    used, refused_at, by_method = 0, None, {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = ""
    for raw in text.splitlines():
        try:
            e = json.loads(raw)
            t = datetime.fromisoformat(e["t"])
        except (ValueError, KeyError):
            continue
        if t < start:
            continue
        used += int(e.get("u", 0))
        by_method[e["m"]] = by_method.get(e["m"], 0) + int(e.get("u", 0))
        if e.get("refused"):
            refused_at = e["t"]
    used_up = refused_at is not None
    shown = LIMIT if used_up else min(used, LIMIT)
    return {"limit": LIMIT, "used": shown, "left": LIMIT - shown, "counted": used, "exhausted": used_up,
            "refused_at": refused_at, "resets_at": (start + timedelta(days=1)).isoformat(timespec="seconds"),
            "main": sorted(by_method.items(), key=lambda kv: -kv[1])[:5], "estimate": True}


def enough(units: int, now: datetime | None = None, path: Path | None = None) -> bool:
    """True when `units` still fit in today's estimate (a day already refused for quota is never enough)."""
    return status(now, path or FILE)["left"] >= units


# ------------------------------------------------------------------ googleapiclient hook
def request_class(account: str | None):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import HttpRequest

    class Counting(HttpRequest):
        def execute(self, *args, **kwargs):
            try:
                result = super().execute(*args, **kwargs)
            except HttpError as e:
                body = str(getattr(e, "content", b"")) + str(e)
                record(self.methodId or "", account, refused="quotaExceeded" in body)
                raise
            record(self.methodId or "", account)
            return result

    return Counting


def build(name: str, version: str, creds, account: str | None = None):
    from googleapiclient.discovery import build as google_build
    return google_build(name, version, credentials=creds, cache_discovery=False,
                        requestBuilder=lambda *a, **k: request_class(account)(*a, **k))
