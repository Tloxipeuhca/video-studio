"""Subtitles: the video's language, French and English at once, the rest queued."""
import json

import pytest

import captions

CUE = "1\n00:00:00,000 --> 00:00:01,000\nx\n"


class Service:
    """captions().list / captions().insert of the YouTube API, with a quota counted in uploads."""

    def __init__(self, quota=100):
        self.there, self.quota = [], quota

    def captions(self):
        return self

    def list(self, **_):
        self.call = lambda: {"items": [{"id": c, "snippet": {"language": c, "trackKind": "standard"}}
                                       for c in self.there]}
        return self

    def insert(self, part, body, media_body):
        def call():
            if not self.quota:
                raise RuntimeError("quotaExceeded")
            self.quota -= 1
            self.there.append(body["snippet"]["language"])
        self.call = call
        return self

    def execute(self):
        return self.call()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    folder = tmp_path / "videos" / "lesson"
    (folder / "output").mkdir(parents=True)
    (folder / "publish.json").write_text(json.dumps({"video": "output/a.mp4", "language": "fr"}))
    (folder / "published.json").write_text(json.dumps({"youtube": {"id": "abc"}}))
    for name in ("a.mp4", "a.srt", "a.de.srt", "a.en.srt", "a.es.srt"):
        (folder / "output" / name).write_text(CUE, encoding="utf-8")
    monkeypatch.setattr(captions, "published_entry", lambda *a: {"id": "abc"})
    monkeypatch.setattr(captions.youtube, "_check_channel", lambda *a: None)
    return folder


def use(monkeypatch, service):
    monkeypatch.setattr(captions.youtube, "service", lambda account: service)
    return service


def test_the_other_translations_wait(folder, monkeypatch):
    service = use(monkeypatch, Service())
    captions.send(folder / "output" / "a.mp4", "default")
    assert service.there == ["fr", "en"]
    assert captions.queued(folder, "default") == ["de", "es"]

    assert captions.send_pending(folder.parent) == 0
    assert service.there == ["fr", "en", "de", "es"]
    assert not (folder / captions.QUEUE).exists()


def test_the_quota_leaves_the_rest_in_the_queue(folder, monkeypatch):
    service = use(monkeypatch, Service(quota=3))
    captions.send(folder / "output" / "a.mp4", "default")
    assert captions.send_pending(folder.parent) == 0
    assert service.there == ["fr", "en", "de"]
    assert captions.queued(folder, "default") == ["es"]
