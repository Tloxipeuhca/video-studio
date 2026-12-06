"""Launcher: publishes one or more videos on every platform.

    python tools/publish/run.py videos/<folder>                 (folder, publish.json or .mp4)
    python tools/publish/run.py --scan videos                   (every video not yet published)
    python tools/publish/run.py --scan videos --due             (scheduled videos whose time has come)
    Options: --platforms youtube,tiktok,instagram  --test  --dry-run  --force  --due
             --account youtube=ChannelA,tiktok=Other  (repeat to publish on several accounts)

Account of each platform: --account, otherwise "accounts" of publish.json, otherwise the default
account (docs/metadata.md). A video is published once per account: published.json and attempts.json
hold one entry each ("youtube" for the original account, "youtube@ChannelA" for another).

--due  : keeps only the videos whose publish.json has a "schedule" (ISO date) already reached and
         that are not yet published on every requested platform. Used by the systemd timer of the
         Linux server (tools/deploy/systemd/). After 12 failed attempts (attempts.json) a platform
         is given up, until the schedule or the video changes; a run without --due ignores this.
--test : YouTube private, TikTok SELF_ONLY, Instagram skipped (no private mode).
         The published.json log is not modified.
An error on one platform does not stop the others.
Once every platform has answered, a recap is sent by e-mail if VS_MAIL_TO is set (notify.py).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import accounts
import instagram
import notify
import tiktok
import youtube
from secrets_store import DEFAULT_ACCOUNT
from common import (MAX_ATTEMPTS, PublishError, PublishPending, clear_failures, count_failure,
                    entry_key, gave_up, is_due, load_meta, lock_path, log, published_entry, record,
                    single_instance, video_for)

PUBLISHERS = {"youtube": youtube.publish, "instagram": instagram.publish, "tiktok": tiktok.publish}


def find_videos(root: Path) -> list[Path]:
    """Every video with metadata under root."""
    found = []
    for m in root.rglob("publish.json"):
        try:
            found.append(video_for(m))
        except PublishError as e:
            log("run", f"skipped: {e}")
    for m in root.rglob("*.publish.json"):  # legacy layout
        v = m.with_name(m.name.replace(".publish.json", ".mp4"))
        if v.exists():
            found.append(v.resolve())
    return sorted(set(v for v in found if v.exists()))


def _published(video: Path, meta: dict, platform: str, account: str, override: dict | None = None) -> dict | None:
    """What was published for this account.

    When the default account was changed in .env, a video that names no account for the platform and
    went out before is counted as published: otherwise the timer would send every old scheduled video
    again, on the new channel. Naming the account (publish.json, --account) sends it.
    """
    entry = published_entry(video, platform, account)
    if entry or account == DEFAULT_ACCOUNT or platform in (override or {}):
        return entry
    try:
        named = platform in accounts.meta_accounts(meta)
    except PublishError:
        named = True
    return None if named else published_entry(video, platform)


def _missing_choice(video: Path, meta: dict, platforms: list[str], override: dict | None,
                    unattended: bool = False) -> list[str]:
    """Platforms with several accounts where nothing names the one to use. A platform the video was
    already published on (plain key, before accounts existed) is not asked again."""
    return [p for p in accounts.unchosen(meta, platforms, override, unattended=unattended)
            if not published_entry(video, p)]


def _ask_accounts(video: Path, platform: str) -> list[str]:
    """Asks which account(s) of a platform to publish on (several answers: comma separated numbers)."""
    names = accounts.configured(platform)
    print()
    print(f"{video.name}: several {platform} accounts, which one(s)?")
    for number, name in enumerate(names, 1):
        print(f"  {number}. {name}")
    for _ in range(3):
        try:
            answer = input("Number(s), comma separated (empty: cancel): ").strip()
        except EOFError:
            answer = ""
        if not answer:
            break
        picked = [x.strip() for x in answer.split(",") if x.strip()]
        if all(x.isdigit() and 1 <= int(x) <= len(names) for x in picked) and picked:
            return [names[int(x) - 1] for x in dict.fromkeys(picked)]
        print("Not a valid choice.")
    raise PublishError(f"No {platform} account chosen for {video.name}.")


def _due(video: Path, platforms: list[str], override: dict | None = None) -> bool:
    try:
        meta = load_meta(video)
        missing = _missing_choice(video, meta, platforms, override, unattended=True)
        if missing:
            raise PublishError(f"{', '.join(missing)}: several accounts, none chosen "
                               '(publish.json "accounts", or VS_DEFAULT_ACCOUNT_<PLATFORM> in .env)')
        return is_due(meta) and any(
            not _published(video, meta, p, acc, override) and gave_up(video, meta, p, acc) is None
            for p, acc in accounts.targets(meta, platforms, override))
    except PublishError as e:
        log("run", f"skipped: {e}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Multi-platform publishing")
    ap.add_argument("videos", nargs="*", type=Path)
    ap.add_argument("--scan", type=Path)
    ap.add_argument("--platforms", default="youtube,tiktok")
    ap.add_argument("--account", action="append", default=[], metavar="PLATFORM=ACCOUNT",
                    help="account of a platform, e.g. youtube=ChannelA (comma separated, or repeated "
                         "to publish on several); default: publish.json, then the default account")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--due", action="store_true", help="only scheduled videos whose time has come")
    a = ap.parse_args()
    with single_instance(lock_path("publish.lock")) as got:
        if not got:
            log("run", "Another publishing run is in progress: aborting.")
            return 0
        return _run(ap, a)


def _run(ap, a) -> int:
    try:
        videos = [video_for(v) for v in a.videos]
    except PublishError as e:
        ap.error(str(e))
    videos += find_videos(a.scan.resolve()) if a.scan else []
    if not videos and not a.due:
        ap.error("no video (give paths or --scan FOLDER)")
    platforms = [p.strip() for p in a.platforms.split(",") if p.strip()]
    unknown = set(platforms) - PUBLISHERS.keys()
    if unknown:
        ap.error(f"unknown platforms: {', '.join(sorted(unknown))}")
    try:
        override = accounts.parse_override(a.account)
    except PublishError as e:
        ap.error(str(e))
    if set(override) - set(platforms):
        ap.error(f"--account for {', '.join(sorted(set(override) - set(platforms)))}, "
                 "which is not in --platforms")
    if a.due:
        videos = [v for v in videos if _due(v, platforms, override)]
        if not videos:
            return 0  # nothing to do: stay silent (runs every 5 min)

    limited = a.due and not (a.test or a.dry_run or a.force)  # retries of the timer
    interactive = sys.stdin.isatty() and not a.due  # a person is there to answer
    failures = 0
    for video in videos:
        print(f"\n=== {video.name} ===")
        try:
            meta = load_meta(video)
        except PublishError as e:
            log("run", f"ERROR: {e}")
            failures += 1
            continue
        try:
            chosen = dict(override)
            for p in _missing_choice(video, meta, platforms, override, unattended=not interactive):
                if not interactive:
                    raise PublishError(
                        f"{video.name}: several {p} accounts ({', '.join(accounts.configured(p))}) and none "
                        f'chosen: add "accounts": {{"{p}": "<name>"}} to publish.json, --account {p}=<name>, '
                        f"or set VS_DEFAULT_ACCOUNT_{p.upper()} in .env for unattended runs.")
                chosen[p] = _ask_accounts(video, p)
            slots = accounts.targets(meta, platforms, chosen)
        except PublishError as e:  # unknown or missing account: nothing is published for this video
            log("run", f"ERROR: {e}")
            failures += 1
            continue
        # one slot per platform account; "key" is its name in the logs, the recap and published.json
        results, errors, abandoned = {}, {}, set()
        for p, account in slots:
            key = entry_key(p, account)
            tag = key.replace("@", ":")  # log label
            if a.test and p == "instagram":
                log(tag, "no private publishing available, skipped in --test mode.")
                continue
            prev = _published(video, meta, p, account, chosen)
            if prev and not a.force and not a.dry_run:
                log(tag, f"already published ({prev.get('url') or 'manually'}), skipped.")
                continue
            last_error = gave_up(video, meta, p, account) if limited else None
            if last_error is not None:
                log(tag, f"given up after {MAX_ATTEMPTS} failed attempts, skipped.")
                errors[key] = last_error
                abandoned.add(key)
                continue
            try:
                res = PUBLISHERS[p](video, meta, private=a.test, dry_run=a.dry_run, account=account)
                if res and a.test:
                    log(tag, f"--test mode: log not modified (test copy: {res.get('url')}).")
                elif res:
                    record(video, p, res, account)
                    clear_failures(video, p, account)
                if res:
                    results[key] = res
                continue
            except PublishPending as e:  # only asked for a status: not an attempt
                log(tag, f"ERROR: {e}")
                errors[key] = str(e)
                failures += 1
                continue
            except PublishError as e:
                log(tag, f"ERROR: {e}")
                errors[key] = str(e)
            except Exception as e:  # unexpected error: carry on with the others
                log(tag, f"Unexpected ERROR: {e!r}")
                errors[key] = repr(e)
            failures += 1
            if limited:
                count = count_failure(video, meta, p, errors[key], account)
                log(tag, f"Failed attempt {count}/{MAX_ATTEMPTS}.")
                if count >= MAX_ATTEMPTS:
                    log(tag, "Giving up: change the schedule or run this video by hand.")
                    abandoned.add(key)
        if not a.dry_run:  # every platform has answered: recap by e-mail
            notify.after_run(video, meta, [entry_key(p, acc) for p, acc in slots], results, errors,
                             test=a.test, abandoned=abandoned)
    print(f"\nDone, {failures} error(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted (Ctrl+C).")
        raise SystemExit(130)
