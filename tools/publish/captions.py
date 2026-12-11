"""Adds the subtitle files of a video already on YouTube.

    python tools/publish/captions.py videos/<folder> [--dry-run] [--replace]

Read in output/: <video>.srt (language of publish.json) and <video>.<lang>.srt (translations: en, de,
es, zh, hi...). A translation whose times differ from the main file belongs to another cut of the film:
it is refused. A track already on YouTube is left as it is, unless --replace.
Each upload costs 400 units of the daily YouTube quota (10 000 by default).
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import accounts
import youtube
from common import PublishError, die, load_meta, log, published_entry, video_for

P = "captions"
YOUTUBE_CODES = {"zh": "zh-Hans"}


def times(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if "-->" in line]


def subtitle_files(video: Path, language: str) -> tuple[list[tuple[str, Path]], list[Path]]:
    """([(language, file)] to send, [translations refused: not timed like the main file])."""
    main = video.with_suffix(".srt")
    if not main.is_file():
        raise PublishError(f"No subtitles: {main} is missing.")
    found, refused = [(language, main)], []
    for path in sorted(video.parent.glob(f"{video.stem}.*.srt")):
        code = path.name[len(video.stem) + 1:-len(".srt")]
        if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z]{2,4})?", code):
            continue
        if times(path) != times(main):
            refused.append(path)
        else:
            found.append((YOUTUBE_CODES.get(code, code), path))
    return found, refused


def send(video: Path, account: str, *, dry_run: bool, replace: bool) -> int:
    """Number of translations refused."""
    meta = load_meta(video)
    entry = published_entry(video, "youtube", account)
    if not entry or not entry.get("id"):
        raise PublishError(f"Not on YouTube yet (account \"{account}\"): publish the video first.")
    found, refused = subtitle_files(video, meta.get("language", "fr"))
    for path in refused:
        log(P, f"REFUSED {path.name}: its times differ from {video.stem}.srt (translate the new file).")
    svc = youtube.service(account)
    youtube._check_channel(svc, account)
    listed = svc.captions().list(part="snippet", videoId=entry["id"]).execute().get("items") or []
    there = {c["snippet"]["language"]: c["id"] for c in listed if c["snippet"]["trackKind"] == "standard"}

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    for language, path in found:
        if language in there and not replace:
            log(P, f"{language}: already there, kept.")
            continue
        verb = "replace" if language in there else "add"
        if dry_run:
            log(P, f"{language}: would {verb} {path.name}.")
            continue
        media = MediaFileUpload(str(path), mimetype="application/octet-stream")
        try:
            if language in there:
                svc.captions().update(part="id", body={"id": there[language]}, media_body=media).execute()
            else:
                snippet = {"videoId": entry["id"], "language": language, "name": "", "isDraft": False}
                svc.captions().insert(part="snippet", body={"snippet": snippet}, media_body=media).execute()
        except HttpError as err:
            raise PublishError(f"{language}: HTTP {err.resp.status}: {err}") from err
        log(P, f"{language}: {verb} done.")
    log(P, f"https://www.youtube.com/watch?v={entry['id']}")
    return len(refused)


def main() -> None:
    ap = argparse.ArgumentParser(description="Subtitles of a video already on YouTube")
    ap.add_argument("video", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace", action="store_true", help="send again the tracks already there")
    a = ap.parse_args()
    try:
        video = video_for(a.video)
        refused = sum(send(video, account, dry_run=a.dry_run, replace=a.replace)
                      for _, account in accounts.targets(load_meta(video), ["youtube"], {}))
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")
    if refused:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
