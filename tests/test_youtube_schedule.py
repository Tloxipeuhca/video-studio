from datetime import datetime, timezone

import pytest

import schedule
from common import PublishError

NOW = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)


class Service:
    """videos().list / videos().update of the YouTube API, on one video."""

    def __init__(self, status):
        self.status, self.sent = dict(status), None

    def videos(self):
        return self

    def list(self, **_):
        self.answer = {"items": [{"status": dict(self.status)}]}
        return self

    def update(self, part, body):
        self.sent = body["status"]
        self.status = dict(body["status"])
        self.answer = {}
        return self

    def execute(self):
        return self.answer


def test_time_needs_a_zone_and_to_be_ahead():
    assert schedule.publish_time("2026-12-13T10:00+01:00", NOW) == datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
    for wrong in ("2026-12-13T10:00", "2026-12-13T06:00+01:00", "tomorrow"):
        with pytest.raises(PublishError):
            schedule.publish_time(wrong, NOW)


def test_the_other_settings_are_kept():
    svc = Service({"privacyStatus": "private", "embeddable": True, "publicStatsViewable": True,
                   "selfDeclaredMadeForKids": False, "uploadStatus": "processed"})
    schedule.schedule(svc, "abc", datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc), wait=0)
    assert svc.sent == {"privacyStatus": "private", "publishAt": "2026-12-13T09:00:00Z", "embeddable": True,
                        "publicStatsViewable": True, "selfDeclaredMadeForKids": False}


def test_dry_run_and_public_video_change_nothing():
    at = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
    private, public = Service({"privacyStatus": "private"}), Service({"privacyStatus": "public"})
    schedule.schedule(private, "abc", at, dry_run=True)
    with pytest.raises(PublishError):
        schedule.schedule(public, "abc", at)
    assert private.sent is None and public.sent is None
