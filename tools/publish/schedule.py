"""Schedules a video already on YouTube, still private, to go public at a given time.

    python tools/publish/schedule.py videos/<folder> --at 2026-12-13T10:00+01:00 [--dry-run]

YouTube makes the video public by itself at that time (status.publishAt). The video id and the channel
come from published.json and publish.json. "schedule" in publish.json is another thing: the server
timer uploads the video at that time. Cancel before the time in YouTube Studio (set it private).
"""
from __future__ import annotations

import argparse
import time
from datetime import datetime, timezone
from pathlib import Path

import accounts
import youtube
from common import PublishError, die, load_meta, log, published_entry, video_for

P = "schedule"
# videos.update(part="status") replaces every writable setting: those left out go back to "off"
KEPT = ("license", "embeddable", "publicStatsViewable", "selfDeclaredMadeForKids", "containsSyntheticMedia")


def publish_time(value: str, now: datetime | None = None) -> datetime:
    """The time asked, in UTC. It needs a time zone (the server's is not the user's) and to be ahead."""
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise PublishError(f"Invalid date: {value!r} (expected 2026-11-28T18:00+01:00)") from None
    if at.tzinfo is None:
        raise PublishError(f"{value}: the time zone is missing (e.g. +01:00).")
    if at <= (now or datetime.now(timezone.utc)):
        raise PublishError(f"{value} is past.")
    return at.astimezone(timezone.utc)


def _status(svc, video_id: str) -> dict:
    items = svc.videos().list(part="status", id=video_id).execute().get("items") or []
    if not items:
        raise PublishError(f"No video {video_id} on this channel.")
    return items[0]["status"]


def schedule(svc, video_id: str, at: datetime, *, dry_run: bool = False, tries: int = 12, wait: float = 5) -> None:
    before = _status(svc, video_id)
    if before["privacyStatus"] != "private":
        raise PublishError(f"{video_id} is {before['privacyStatus']}: only a private video can be scheduled.")
    stamp = at.strftime("%Y-%m-%dT%H:%M:%SZ")
    if dry_run:
        log(P, f"{video_id}: would go public at {stamp} (now: publishAt={before.get('publishAt')}).")
        return
    status = {k: before[k] for k in KEPT if k in before}
    status.update(privacyStatus="private", publishAt=stamp)
    svc.videos().update(part="status", body={"id": video_id, "status": status}).execute()
    for _ in range(tries):  # what is read back lags a few seconds behind the update
        time.sleep(wait)
        seen = _status(svc, video_id)
        value = seen.get("publishAt")
        if value and datetime.fromisoformat(value.replace("Z", "+00:00")) == at.replace(microsecond=0):
            log(P, f"{video_id}: goes public at {value}. https://youtu.be/{video_id}")
            return
    raise PublishError(f"{video_id}: YouTube does not show the new time yet, check it in Studio.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Makes a private YouTube video public at a given time")
    ap.add_argument("video", type=Path)
    ap.add_argument("--at", required=True, help="ISO 8601 with time zone, e.g. 2026-11-28T18:00+01:00")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        at = publish_time(a.at)
        video = video_for(a.video)
        for _, account in accounts.targets(load_meta(video), ["youtube"], {}):
            entry = published_entry(video, "youtube", account)
            if not entry or not entry.get("id"):
                raise PublishError(f"Not on YouTube yet (account \"{account}\"): publish the video first.")
            svc = youtube.service(account)
            youtube._check_channel(svc, account)
            schedule(svc, entry["id"], at, dry_run=a.dry_run)
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")


if __name__ == "__main__":
    main()
