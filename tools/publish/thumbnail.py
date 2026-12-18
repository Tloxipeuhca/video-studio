"""Applies the thumbnail of videos already on YouTube (thumbnails.set, 50 units each).

    python tools/publish/thumbnail.py videos/<folder> [videos/<folder> ...] [--dry-run] [--force]

The image is the "thumbnail" file of publish.json (a frame taken from the video is not sent: it is what the
upload already did). The video id and the channel come from published.json. The sum of the image sent is kept
in thumbnails.json next to published.json, so the same image is never sent twice. The costs are counted before
anything is sent: when today's quota cannot pay for all of them, nothing is sent unless --force.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import accounts
import quota
import youtube
from common import (PublishError, die, load_meta, log, now_iso, published_entry, read_json, resolve_cover,
                    sibling_path, video_for, write_json)

P = "thumbnail"
STATE = "thumbnails.json"


def sha(image: Path) -> str:
    return hashlib.sha256(image.read_bytes()).hexdigest()


def plan(folder: Path, force: bool = False) -> list[dict]:
    """What to send for a folder: one item per channel, with its reason when there is nothing to send."""
    video = video_for(folder)
    meta = load_meta(video)
    items = []
    for _, account in accounts.targets(meta, ["youtube"], {}):
        entry = published_entry(video, "youtube", account)
        item = {"folder": folder, "video": video, "account": account, "id": (entry or {}).get("id"), "skip": None}
        cover = resolve_cover(video, meta, "youtube") if entry else {"image": None, "from_json": False}
        state = (read_json(sibling_path(video, STATE), {}) or {}).get(account, {})
        if not entry or not entry.get("id"):
            item["skip"] = "not on YouTube yet"
        elif not cover["from_json"]:
            item["skip"] = "no thumbnail file in publish.json"
        else:
            item["image"], item["sha"] = cover["image"], sha(cover["image"])
            if state.get("sha256") == item["sha"] and not force:
                item["skip"] = "this image is already applied"
        items.append(item)
    return items


def apply(svc, item: dict) -> None:
    from googleapiclient.http import MediaFileUpload
    svc.thumbnails().set(videoId=item["id"],
                         media_body=MediaFileUpload(str(item["image"]), mimetype="image/jpeg")).execute()
    path = sibling_path(item["video"], STATE)
    data = read_json(path, {}) or {}
    data[item["account"]] = {"sha256": item["sha"], "videoId": item["id"], "at": now_iso()}
    write_json(path, data)


def run(folders: list[Path], *, dry_run: bool = False, force: bool = False) -> int:
    items = [i for f in folders for i in plan(f, force)]
    for i in items:
        if i["skip"]:
            log(P, f"{i['folder'].name}: {i['skip']}.")
    todo = [i for i in items if not i["skip"]]
    cost = len(todo) * quota.cost_of("youtube.thumbnails.set")
    if dry_run:
        for i in todo:
            log(P, f"{i['folder'].name}: would apply {i['image'].name} to https://youtu.be/{i['id']}.")
        log(P, f"{len(todo)} thumbnail(s), {cost} units.")
        return 0
    if todo and not force and not quota.enough(cost, path=quota.FILE):
        left = quota.status(path=quota.FILE)["left"]
        raise PublishError(f"{len(todo)} thumbnails cost {cost} units and about {left} are left today: "
                           "try again after the reset, or add --force.")
    done = 0
    for i in todo:
        svc = youtube.service(i["account"])
        youtube._check_channel(svc, i["account"])
        apply(svc, i)
        done += 1
        log(P, f"{i['folder'].name}: applied to https://youtu.be/{i['id']}.")
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description="Thumbnails of videos already on YouTube")
    ap.add_argument("folders", type=Path, nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="send even if already applied or if the quota cannot pay")
    a = ap.parse_args()
    try:
        run(a.folders, dry_run=a.dry_run, force=a.force)
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")


if __name__ == "__main__":
    main()
