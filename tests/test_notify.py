"""Recap e-mail: content of the message, and when it is sent."""
import json

import pytest

import notify
import run
from common import PublishError, load_meta

ENTRIES = {"youtube": {"id": "abc", "url": "https://youtu.be/abc", "privacy": "public",
                       "uploadedAt": "2026-12-01T17:00:00+00:00"},
           "tiktok": {"id": "v_1", "url": None, "mode": "inbox"}}


@pytest.fixture
def video(tmp_path):
    d = tmp_path / "videos" / "2026-12-01_test"
    (d / "output").mkdir(parents=True)
    (d / "output" / "clip.mp4").write_bytes(b"x")
    (d / "output" / "thumbnail.jpg").write_bytes(b"x")
    meta = {"video": "output/clip.mp4", "title": "Title <b>", "thumbnail": "output/thumbnail.jpg",
            "caption": "Lesson #4 & more", "hashtags": ["#a1", "#b", "#c", "#d", "#e"],
            "youtube": {}, "tiktok": {"extra_hashtags": ["#fyp"], "mode": "inbox"}}
    (d / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    return d / "output" / "clip.mp4"


@pytest.fixture
def outbox(monkeypatch):
    """Recipient set, mails collected instead of being sent."""
    sent = []
    monkeypatch.setenv("VS_MAIL_TO", "someone@example.com")
    monkeypatch.setattr(notify, "send", lambda mail, to: sent.append(mail) or f"id-{len(sent)}")
    return sent


def test_content(video):
    mail = notify.build(video, load_meta(video), ENTRIES)
    assert mail["subject"] == "Publié YouTube · Brouillon à valider TikTok — Title <b>"
    # the description is ready to paste: 5 hashtags at most, line breaks kept
    assert "\nLesson #4 & more\n\n#a1 #b #c #d #e\n" in mail["text"]
    assert ">Lesson #4 &amp; more\n\n#a1 #b #c #d #e</div>" in mail["html"]
    assert "#fyp" in mail["html"]  # reported as left out
    assert "https://youtu.be/abc" in mail["html"]
    assert "Title &lt;b&gt;" in mail["html"] and "<b>" not in mail["html"]
    assert mail["thumbnail"].name == "thumbnail.jpg"


def test_failure_shown(video):
    mail = notify.build(video, load_meta(video), {}, {"tiktok": "HTTP 401: <token>"},
                        ["youtube", "tiktok"], test=True)
    assert mail["subject"].startswith("[TEST] ÉCHEC TikTok")
    assert "HTTP 401: &lt;token&gt;" in mail["html"]
    assert "YouTube : Pas encore publié" in mail["text"]


def test_one_mail_per_outcome(video, outbox):
    meta, platforms = load_meta(video), ["youtube", "tiktok"]
    published = video.parent.parent / "published.json"
    published.write_text(json.dumps({"youtube": ENTRIES["youtube"]}), encoding="utf-8")
    result = {"youtube": ENTRIES["youtube"]}
    notify.after_run(video, meta, platforms, result, {"tiktok": "timeout (publish_id 1)"})
    notify.after_run(video, meta, platforms, {}, {"tiktok": "timeout (publish_id 2)"})  # retry
    assert len(outbox) == 1
    published.write_text(json.dumps(ENTRIES), encoding="utf-8")
    notify.after_run(video, meta, platforms, {"tiktok": ENTRIES["tiktok"]}, {})
    assert len(outbox) == 2 and "Brouillon à valider TikTok" in outbox[1]["subject"]


def test_no_recipient_or_nothing_new(video, outbox, monkeypatch):
    notify.after_run(video, load_meta(video), ["youtube"], {}, {})
    monkeypatch.setattr(notify, "get", lambda name: None)
    notify.after_run(video, load_meta(video), ["youtube"], ENTRIES, {})
    assert not outbox


def test_mail_error_does_not_stop_publishing(video, monkeypatch, capsys):
    def refuse(mail, to):
        raise PublishError("outbox closed")

    monkeypatch.setenv("VS_MAIL_TO", "someone@example.com")
    monkeypatch.setattr(notify, "send", refuse)
    notify.after_run(video, load_meta(video), ["youtube"], ENTRIES, {})
    assert "recap not sent: outbox closed" in capsys.readouterr().out
    assert not (video.parent.parent / "notified.json").exists()


def test_run_sends_after_all_platforms(video, outbox, monkeypatch):
    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda *a, **k: dict(ENTRIES["youtube"]))
    monkeypatch.setitem(run.PUBLISHERS, "tiktok", lambda *a, **k: dict(ENTRIES["tiktok"]))
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr("sys.argv", ["run.py", str(video)])
    assert run.main() == 0
    assert run.main() == 0  # already published: no second mail
    assert len(outbox) == 1


def test_send_command(video, monkeypatch, tmp_path):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return type("R", (), {"returncode": 0, "stdout": "20261201-1\n", "stderr": ""})()

    monkeypatch.setenv("VS_MAIL_CMD", "bash /opt/mail-ctl.sh")
    mail = notify.build(video, load_meta(video), ENTRIES)  # before the mock: build() runs ffprobe
    monkeypatch.setattr(notify.subprocess, "run", fake_run)
    assert notify.send(mail, "someone@example.com") == "20261201-1"
    assert calls[0][:3] == ["bash", "/opt/mail-ctl.sh", "send"]
    assert f"thumbnail={mail['thumbnail']}" in calls[0]
