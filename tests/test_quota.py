"""Estimate of the YouTube units used today (tools/publish/quota.py)."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "publish"))
import quota  # noqa: E402


def test_costs():
    assert quota.cost_of("youtube.videos.list") == 1
    assert quota.cost_of("youtube.videos.update") == 50
    assert quota.cost_of("youtube.captions.insert") == 400
    assert quota.cost_of("youtube.search.list") == 100
    assert quota.cost_of("youtube.videos.insert") == 0  # its own allowance
    assert quota.cost_of("youtubeAnalytics.reports.query") == 0


def test_day_starts_at_midnight_pacific():
    winter = quota.day_start(datetime(2026, 12, 15, 6, 30, tzinfo=timezone.utc))
    assert winter == datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc)  # 09:00 in Paris
    summer = quota.day_start(datetime(2026, 7, 15, 6, 30, tzinfo=timezone.utc))
    assert summer == datetime(2026, 7, 14, 7, 0, tzinfo=timezone.utc)


def test_sum_of_today_only_and_used_up(tmp_path):
    path = tmp_path / "q.jsonl"
    quota.record("youtube.videos.update", "fr", path=path)
    quota.record("youtube.videos.list", "fr", path=path)
    quota.record("youtube.videos.insert", path=path)  # not counted
    old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(timespec="seconds")
    path.write_text(f'{{"t": "{old}", "m": "youtube.videos.update", "u": 50}}\n' + path.read_text(encoding="utf-8"), encoding="utf-8")
    state = quota.status(path=path)
    assert state["used"] == 51 and state["left"] == 9949 and not state["exhausted"]
    quota.record("youtube.captions.insert", "fr", refused=True, path=path)
    state = quota.status(path=path)
    assert state["exhausted"] and state["left"] == 0 and state["counted"] == 51


def test_enough_units_left(tmp_path):
    path = tmp_path / "q.jsonl"
    for _ in range(24):
        quota.record("youtube.captions.insert", "fr", path=path)  # 9,600 units
    assert quota.enough(400, path=path)
    assert not quota.enough(401, path=path)
    quota.record("youtube.captions.insert", "fr", refused=True, path=path)
    assert not quota.enough(1, path=path)  # a refused day is used up
