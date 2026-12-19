"""Gives a video already on YouTube the title and description of its publish.json (snippet only).

    python tools/publish/retitle.py videos/<folder> [--dry-run]

Costs about 51 quota units (one read, one update). The other snippet fields (tags, category, language) are kept:
videos.update(part="snippet") replaces the whole snippet, so it is read first and only title and description change.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import accounts
import youtube
from common import PublishError, die, load_meta, log, published_entry, video_for

P = "retitle"


def retitle(svc, video_id: str, title: str, description: str, *, dry_run: bool = False) -> None:
    items = svc.videos().list(part="snippet", id=video_id).execute().get("items") or []
    if not items:
        raise PublishError(f"No video {video_id} on this channel.")
    snippet = items[0]["snippet"]
    if snippet.get("title") == title and snippet.get("description") == description:
        log(P, f"{video_id}: already up to date.")
        return
    log(P, f"{video_id}: \"{snippet.get('title')}\" -> \"{title}\"")
    if dry_run:
        return
    snippet.update(title=title, description=description)
    svc.videos().update(part="snippet", body={"id": video_id, "snippet": snippet}).execute()
    seen = svc.videos().list(part="snippet", id=video_id).execute()["items"][0]["snippet"]
    if seen.get("title") != title:
        raise PublishError(f"{video_id}: YouTube does not show the new title yet, check it in Studio.")
    log(P, f"{video_id}: renamed. https://youtu.be/{video_id}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Renames a video already on YouTube from its publish.json")
    ap.add_argument("video", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        video = video_for(a.video)
        meta = load_meta(video)
        for _, account in accounts.targets(meta, ["youtube"], {}):
            entry = published_entry(video, "youtube", account)
            if not entry or not entry.get("id"):
                raise PublishError(f"Not on YouTube yet (account \"{account}\"): publish the video first.")
            svc = youtube.service(account)
            youtube._check_channel(svc, account)
            retitle(svc, entry["id"], meta["title"], meta.get("description", ""), dry_run=a.dry_run)
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")


if __name__ == "__main__":
    main()
