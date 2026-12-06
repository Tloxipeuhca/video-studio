"""TikTok retries: an upload still in processing is followed up instead of being sent again."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import tiktok
from common import PublishError, load_meta


@pytest.fixture
def video(tmp_path):
    d = tmp_path / "videos" / "2026-12-01_test"
    (d / "output").mkdir(parents=True)
    (d / "output" / "clip.mp4").write_bytes(b"x")
    meta = {"video": "output/clip.mp4", "title": "t", "cover_time_ms": 0, "tiktok": {"mode": "inbox"}}
    (d / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    return d / "output" / "clip.mp4"


@pytest.fixture
def server(monkeypatch):
    """Fake TikTok: "status" is what every status request answers, "uploads" counts the uploads."""
    state = {"status": "PROCESSING_UPLOAD", "uploads": 0}

    def api(path, body=None, account=None):
        if path.endswith("init/"):
            state["uploads"] += 1
            return {"publish_id": f"v_{state['uploads']}", "upload_url": "https://upload.invalid"}
        return {"status": state["status"]}

    monkeypatch.setattr(tiktok, "api", api)
    monkeypatch.setattr(tiktok, "_upload", lambda *a: None)
    monkeypatch.setattr(tiktok, "resolve_cover", lambda *a: {"time_ms": 0, "from_json": False})
    monkeypatch.setattr(tiktok.time, "sleep", lambda s: None)
    return state


def publish(video, **options):
    return tiktok.publish(video, load_meta(video), **options)


def pending(video):
    return video.parent.parent / "pending.json"


def age(video, delay):
    data = json.loads(pending(video).read_text(encoding="utf-8"))
    data["uploaded_at"] = (datetime.now(timezone.utc) - delay).isoformat()
    pending(video).write_text(json.dumps(data), encoding="utf-8")


def timed_out(video):
    with pytest.raises(PublishError, match="took too long"):
        publish(video)


def test_success_leaves_nothing_pending(video, server):
    server["status"] = "SEND_TO_USER_INBOX"
    assert publish(video)["id"] == "v_1"
    assert not pending(video).exists()


def test_no_new_upload_while_processing(video, server):
    timed_out(video)
    with pytest.raises(PublishError, match="still processing"):
        publish(video)
    assert server["uploads"] == 1


def test_late_success_is_picked_up(video, server):
    timed_out(video)
    server["status"] = "SEND_TO_USER_INBOX"
    assert publish(video) == {"id": "v_1", "url": None, "mode": "inbox"}
    assert server["uploads"] == 1 and not pending(video).exists()


@pytest.mark.parametrize("status, delay", [("FAILED", timedelta(minutes=5)),
                                           ("PROCESSING_UPLOAD", timedelta(minutes=61))])
def test_uploads_again_after_failure_or_long_wait(video, server, status, delay):
    timed_out(video)
    age(video, delay)
    server["status"] = status
    with pytest.raises(PublishError):
        publish(video)
    assert server["uploads"] == 2


def test_new_render_is_uploaded(video, server):
    timed_out(video)
    video.write_bytes(b"new render")
    timed_out(video)
    assert server["uploads"] == 2


def test_test_upload_ignores_pending(video, server):
    timed_out(video)
    server["status"] = "SEND_TO_USER_INBOX"
    assert publish(video, private=True)["id"] == "v_2"
    assert json.loads(pending(video).read_text(encoding="utf-8"))["publish_id"] == "v_1"
