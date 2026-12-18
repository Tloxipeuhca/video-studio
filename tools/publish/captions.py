"""Adds the subtitle files of a video already on YouTube.

    python tools/publish/captions.py videos/<folder> [--dry-run] [--all] [--replace]
    python tools/publish/captions.py --pending      (nightly timer: the queued translations)

Read in output/: <video>.srt (language of publish.json) and <video>.<lang>.srt (translations: en, de,
es, zh, hi...). A translation whose times differ from the main file belongs to another cut of the film:
it is refused. A track already on YouTube is left as it is, unless --replace.
Each upload costs 400 units of the daily YouTube quota (10 000 by default), so only the language of
publish.json, French and English are sent at once. The other translations wait in
videos/<folder>/captions_queue.json: a timer sends them shortly before the quota starts again, with
what the day has left. --all sends everything at once, and so does --replace.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import accounts
import quota
import rules
import youtube
from common import ROOT, PublishError, die, load_meta, log, published_entry, read_json, video_for, write_json

P = "captions"
YOUTUBE_CODES = {"zh": "zh-Hans"}
QUEUE = "captions_queue.json"  # {account: [languages still to send]}, beside publish.json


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


def queued(folder: Path, account: str) -> list[str]:
    return (read_json(folder / QUEUE, {}) or {}).get(account, [])


def set_queue(folder: Path, account: str, languages: list[str]) -> None:
    path = folder / QUEUE
    data = read_json(path, {}) or {}
    data[account] = languages
    data = {name: left for name, left in data.items() if left}
    if data:
        write_json(path, data)
    else:
        path.unlink(missing_ok=True)


def send(video: Path, account: str, *, dry_run: bool = False, replace: bool = False,
         everything: bool = False, force: bool = False, guard: bool = True) -> int:
    """Sends the tracks due now, queues the others. Returns the number of translations refused."""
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
    at_once = {meta.get("language", "fr"), *rules.section("captions")["sent_at_once"]}
    # noted before sending: what a failure (quota reached) leaves behind goes out with the queue
    missing = [language for language, _ in found if language not in there]
    if not dry_run:
        set_queue(video.parent.parent, account, missing)

    if guard and not force and not dry_run and (replace or everything):
        # --replace / --all skip the queue: say what it costs and refuse when today's quota cannot pay it
        cost = sum(quota.cost_of("youtube.captions.update" if language in there else "youtube.captions.insert")
                   for language, _ in found if replace or language not in there)
        if not quota.enough(cost, path=quota.FILE):
            left = quota.status(path=quota.FILE)["left"]
            raise PublishError(f"Sending every track now costs {cost} units and about {left} are left today: "
                               "let the queue send the translations (nightly timer), or add --force.")

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    for language, path in found:
        if language in there and not replace:
            log(P, f"{language}: already there, kept.")
            continue
        verb = "replace" if language in there else "add"
        if not (everything or replace or language in at_once):
            log(P, f"{language}: queued, sent later with the quota left.")
            continue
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
        if language in missing:
            missing.remove(language)
            set_queue(video.parent.parent, account, missing)
    log(P, f"https://www.youtube.com/watch?v={entry['id']}")
    return len(refused)


def send_pending(videos_dir: Path = ROOT / "videos") -> int:
    """Sends the queued translations until the daily quota is used up. Returns the number of failures."""
    failures = 0
    for path in sorted(videos_dir.glob(f"*/{QUEUE}")):
        for account in list(read_json(path, {}) or {}):
            try:
                video = video_for(path.parent)
                if queued(path.parent, account):
                    send(video, account, everything=True, guard=False)
            except Exception as exc:  # noqa: BLE001 - one video must not hold back the others
                if "quotaExceeded" in str(exc):
                    log(P, "Daily quota reached: the rest goes tomorrow.")
                    return failures
                log(P, f"{path.parent.name} ({account}): ERROR {exc}")
                failures += 1
    return failures


def main() -> None:
    ap = argparse.ArgumentParser(description="Subtitles of a video already on YouTube")
    ap.add_argument("video", type=Path, nargs="?")
    ap.add_argument("--pending", action="store_true", help="send the queued translations of every video")
    ap.add_argument("--all", action="store_true", help="send every language now")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace", action="store_true", help="send again the tracks already there")
    ap.add_argument("--force", action="store_true", help="send even when the quota left cannot pay for it")
    a = ap.parse_args()
    if a.pending:
        raise SystemExit(1 if send_pending() else 0)
    if not a.video:
        ap.error("video folder required (or --pending)")
    try:
        video = video_for(a.video)
        refused = sum(send(video, account, dry_run=a.dry_run, replace=a.replace, everything=a.all, force=a.force)
                      for _, account in accounts.targets(load_meta(video), ["youtube"], {}))
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")
    if refused:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
