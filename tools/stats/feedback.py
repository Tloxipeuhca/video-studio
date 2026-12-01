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
from common import log, read_json  # noqa: E402

P = "feedback"


def analytics_service():
    from googleapiclient.discovery import build

    import youtube
    creds = youtube.get_credentials()
    if youtube.ANALYTICS_SCOPE not in (creds.scopes or []):
        raise RuntimeError("the YouTube Analytics permission is missing (docs/web.md)")
    return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def refresh_analytics(state: dict, svc=None) -> None:
    """A failure keeps the previous reading: the lessons are still written."""
    ids, durations = watch.youtube_videos(state)
    if not ids:
        return
    try:
        watch.save_snapshot(watch.summaries(svc or analytics_service(), ids, durations))
    except Exception as e:  # noqa: BLE001
        log(P, f"YouTube Analytics not read, last reading used: {collect.error_text(e)}")


def write(now: datetime | None = None) -> Path:
    state = read_json(collect.STATS / "latest.json", {}) or {}
    reports = diagnose.build_reports(state, collect.load_history(), collect.local_videos(),
                                     watch.load_snapshot(), diagnose.load_studio(), collect.ROOT)
    out = collect.STATS / "RETOURS.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(diagnose.markdown(diagnose.lessons(reports, now or datetime.now(timezone.utc))),
                   encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Lessons for the next video")
    ap.add_argument("--cached", action="store_true", help="use the last YouTube Analytics reading")
    a = ap.parse_args()
    state = read_json(collect.STATS / "latest.json", {}) or {}
    if not state:
        log(P, "No collection recorded yet: run tools/stats/collect.py first.")
        return 1
    if not a.cached:
        refresh_analytics(state)
    log(P, f"Lessons: {write()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
