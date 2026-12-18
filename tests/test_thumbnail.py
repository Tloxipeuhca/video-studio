"""Thumbnails of videos already on YouTube: one image, one send; the quota is checked first."""
import json

import pytest

import quota
import thumbnail
from common import PublishError


class Service:
    """thumbnails().set of the YouTube API."""

    def __init__(self):
        self.sent = []

    def thumbnails(self):
        return self

    def set(self, videoId, media_body):
        self.sent.append(videoId)
        return self

    def execute(self):
        return {}


@pytest.fixture
def make(tmp_path, monkeypatch):
    svc = Service()
    monkeypatch.setattr(thumbnail.youtube, "service", lambda account: svc)
    monkeypatch.setattr(thumbnail.youtube, "_check_channel", lambda *a: None)
    monkeypatch.setattr(quota, "FILE", tmp_path / "quota.jsonl")
    monkeypatch.setattr(thumbnail, "log", lambda *a: None)

    def folder(name="a", published=True, with_thumbnail=True, image=b"one"):
        d = tmp_path / "videos" / name
        (d / "output").mkdir(parents=True)
        meta = {"video": "output/a.mp4", "language": "fr"}
        if with_thumbnail:
            meta["thumbnail"] = "output/thumbnail.jpg"
            (d / "output" / "thumbnail.jpg").write_bytes(image)
        (d / "output" / "a.mp4").write_bytes(b"x")
        (d / "publish.json").write_text(json.dumps(meta))
        if published:
            (d / "published.json").write_text(json.dumps({"youtube": {"id": f"id-{name}"}}))
        return d
    return svc, folder


def test_the_thumbnail_is_applied_once(make):
    svc, folder = make
    d = folder()
    assert thumbnail.run([d]) == 1
    assert svc.sent == ["id-a"]
    assert thumbnail.run([d]) == 0            # same image: nothing sent again
    assert svc.sent == ["id-a"]
    (d / "output" / "thumbnail.jpg").write_bytes(b"two")
    assert thumbnail.run([d]) == 1            # another image: sent
    assert thumbnail.run([d], force=True) == 1


def test_nothing_is_sent_without_a_thumbnail_file_or_a_published_video(make):
    svc, folder = make
    assert thumbnail.run([folder("a", with_thumbnail=False), folder("b", published=False)]) == 0
    assert svc.sent == []


def test_a_dry_run_sends_and_records_nothing(make):
    svc, folder = make
    d = folder()
    assert thumbnail.run([d], dry_run=True) == 0
    assert svc.sent == [] and not (d / thumbnail.STATE).exists()


def test_the_quota_is_checked_before_sending_anything(make, monkeypatch):
    svc, folder = make
    monkeypatch.setattr(quota, "enough", lambda units, **k: units < 100)
    monkeypatch.setattr(quota, "status", lambda **k: {"left": 60})
    with pytest.raises(PublishError, match="150 units"):
        thumbnail.run([folder("a"), folder("b"), folder("c")])
    assert svc.sent == []
    assert thumbnail.run([folder("d"), folder("e"), folder("f")], force=True) == 3
