"""Retries of the timer: 12 failed attempts at most, then one mail and nothing more."""
import json

import pytest

import notify
import run
from common import MAX_ATTEMPTS, PublishError, PublishPending

SCHEDULE = "2026-11-28T18:00+00:00"


@pytest.fixture
def video(tmp_path):
    d = tmp_path / "videos" / "2026-11-28_test"
    (d / "output").mkdir(parents=True)
    (d / "output" / "clip.mp4").write_bytes(b"x")
    meta = {"video": "output/clip.mp4", "title": "t", "schedule": SCHEDULE}
    (d / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    return d / "output" / "clip.mp4"


@pytest.fixture
def platforms(video, monkeypatch):
    """YouTube succeeds, TikTok raises state["error"]; calls and mails are recorded."""
    state = {"error": PublishError("refused"), "tiktok": 0, "mails": []}

    def tiktok(*args, **kwargs):
        state["tiktok"] += 1
        if state["error"]:
            raise state["error"]
        return {"id": "v_1", "url": None, "mode": "inbox"}

    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda *a, **k: {"id": "y", "url": "u"})
    monkeypatch.setitem(run.PUBLISHERS, "tiktok", tiktok)
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setenv("VS_MAIL_TO", "someone@example.com")
    monkeypatch.setattr(notify, "send", lambda mail, to: state["mails"].append(mail) or "id")
    return state


def start(monkeypatch, *args) -> int:
    monkeypatch.setattr("sys.argv", ["run.py", *args])
    return run.main()


def timer(monkeypatch, video, times=1) -> None:
    for _ in range(times):
        start(monkeypatch, "--scan", str(video.parents[2]), "--due")


def attempts(video):
    path = video.parent.parent / "attempts.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def test_gives_up_after_the_limit(video, platforms, monkeypatch):
    timer(monkeypatch, video, MAX_ATTEMPTS + 3)
    assert MAX_ATTEMPTS == 12 and platforms["tiktok"] == 12
    assert attempts(video)["tiktok"]["count"] == 12
    # one mail for the first failure, one when giving up
    subjects = [m["subject"] for m in platforms["mails"]]
    assert len(subjects) == 2 and subjects[1].startswith("ABANDON TikTok")
    assert "après 12 échecs · refused" in platforms["mails"][1]["text"]


def test_new_schedule_or_video_starts_again(video, platforms, monkeypatch):
    timer(monkeypatch, video, MAX_ATTEMPTS + 1)
    meta_path = video.parent.parent / "publish.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta_path.write_text(json.dumps(meta | {"schedule": "2026-11-29T18:00+00:00"}), encoding="utf-8")
    timer(monkeypatch, video)
    assert platforms["tiktok"] == 13 and attempts(video)["tiktok"]["count"] == 1
    video.write_bytes(b"new render")
    timer(monkeypatch, video)
    assert attempts(video)["tiktok"]["count"] == 1


def test_status_checks_are_not_attempts(video, platforms, monkeypatch):
    platforms["error"] = PublishPending("still processing")
    timer(monkeypatch, video, MAX_ATTEMPTS + 3)
    assert platforms["tiktok"] == 15 and not attempts(video)


def test_by_hand_after_giving_up(video, platforms, monkeypatch):
    timer(monkeypatch, video, MAX_ATTEMPTS)
    start(monkeypatch, str(video))  # not limited, and not counted
    assert platforms["tiktok"] == 13 and attempts(video)["tiktok"]["count"] == 12
    platforms["error"] = None
    assert start(monkeypatch, str(video)) == 0
    assert not (video.parent.parent / "attempts.json").exists()


def test_success_clears_the_count(video, platforms, monkeypatch):
    timer(monkeypatch, video, 3)
    platforms["error"] = None
    timer(monkeypatch, video)
    assert not attempts(video)
