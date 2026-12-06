"""Lessons for the next video, written to stats/RETOURS.md from the collected statistics.

    .venv/bin/python tools/stats/feedback.py               # reads YouTube Analytics, then writes
    .venv/bin/python tools/stats/feedback.py --cached      # last reading, no network call

Runs on the publishing server. From the editing PC: tools\\deploy\\pull_feedback.ps1.
The counters are those of the last collection (collect.py, every 6 hours).
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "publish"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import collect  # noqa: E402
import diagnose  # noqa: E402
import watch  # noqa: E402
import accounts as registry  # noqa: E402
from common import PublishError, log  # noqa: E402

P = "feedback"


def analytics_service(account: str | None = None):
    from googleapiclient.discovery import build

    import youtube
    creds = youtube.get_credentials(account=account)
    if youtube.ANALYTICS_SCOPE not in (creds.scopes or []):
        raise RuntimeError("the YouTube Analytics permission is missing (docs/web.md)")
    return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def refresh_analytics(state: dict, svc=None, account: str | None = None) -> None:
    """A failure keeps the previous reading: the lessons are still written."""
    ids, durations = watch.youtube_videos(state)
    if not ids:
        return
    try:
        watch.save_snapshot(watch.summaries(svc or analytics_service(account), ids, durations), account)
    except Exception as e:  # noqa: BLE001
        log(P, f"YouTube Analytics not read, last reading used: {collect.error_text(e)}")


def output_name(scope: dict) -> str:
    """RETOURS.md for the default accounts, RETOURS.<platform>-<account>.md for the others."""
    default = collect.scope_of()
    others = [f"{p}-{scope[p]}" for p in collect.STAT_PLATFORMS if scope[p] != default[p]]
    return "RETOURS.md" if not others else f"RETOURS.{'.'.join(others)}.md"


def write(now: datetime | None = None, scope: dict | None = None) -> Path:
    """Lessons of the accounts of the scope: their own videos, their own medians."""
    scope = collect.scope_of(scope)
    state = collect.load_state(scope)
    reports = diagnose.build_reports(state, collect.load_history(scope), collect.local_videos(scope),
                                     watch.load_snapshot(scope["youtube"]), diagnose.load_studio(scope),
                                     collect.ROOT)
    out = collect.STATS / output_name(scope)
    out.parent.mkdir(exist_ok=True)
    out.write_text(diagnose.markdown(diagnose.lessons(reports, now or datetime.now(timezone.utc))),
                   encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Lessons for the next video")
    ap.add_argument("--cached", action="store_true", help="use the last YouTube Analytics reading")
    ap.add_argument("--account", action="append", default=[], metavar="PLATFORM=ACCOUNT",
                    help="accounts to write the lessons for (default: the default accounts)")
    ap.add_argument("--name", action="store_true", help="only print the name of the file, write nothing")
    a = ap.parse_args()
    try:
        asked = registry.parse_override(a.account)
        if any(len(names) > 1 for names in asked.values()):
            raise PublishError("--account: one account per platform (the lessons are those of one channel).")
        scope = collect.scope_of({p: names[0] for p, names in asked.items()})
    except PublishError as e:
        log(P, f"ERROR: {e}")
        return 1
    if a.name:
        print(output_name(scope))
        return 0
    collect.migrate_legacy()
    state = collect.load_state(scope)
    if not state:
        log(P, "No collection recorded yet: run tools/stats/collect.py first.")
        return 1
    if not a.cached:
        refresh_analytics(state, account=scope["youtube"])
    log(P, f"Lessons: {write(scope=scope)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
