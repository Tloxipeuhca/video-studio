"""Diagnosis tests: retention curve, comparison, verdicts, typed figures, lessons (no network)."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "web"))

import studio  # noqa: E402  (also sets the tools/ import paths)
import collect  # noqa: E402
import diagnose  # noqa: E402
import feedback  # noqa: E402
import watch  # noqa: E402
from common import PublishError  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def curve(values, duration):
    """A retention curve from {second: ratio}, as the Analytics API gives it (elapsed 0 to 1)."""
    return [{"elapsedVideoTimeRatio": s / duration, "audienceWatchRatio": v, "relativeRetentionPerformance": 0.6}
            for s, v in sorted(values.items())]


CURVE = curve({1: 1.1, 2: 1.0, 4: 0.8, 5: 0.78, 8: 0.76, 9: 0.75, 10: 0.66, 11: 0.59, 14: 0.6, 20: 0.55}, 20)


def test_curve_figures():
    figures = watch.curve_figures(CURVE, 20)
    assert figures["hookRatio"] == pytest.approx(0.9)  # at 3 s, between 2 s and 4 s
    assert figures["drop"] == {"start": 9.0, "end": 11.0, "points": 16}  # the fall of the hook is left out
    assert figures["endRatio"] == 0.55 and figures["relative"] == 0.6
    assert watch.ratio_at(CURVE, 3) is None and watch.ratio_at(CURVE, None) is None  # too short, unknown
    flat = curve({s: 0.8 for s in range(1, 11)}, 10)
    assert watch.biggest_drop(flat, 10) is None


@pytest.mark.parametrize("text, seconds", [("PT18S", 18), ("PT1M5S", 65), ("PT1H", 3600), ("P1DT1S", 86401),
                                           ("P0D", None), (None, None), ("18", None)])
def test_youtube_duration(text, seconds):
    assert collect.iso_seconds(text) == seconds


def test_youtube_collect_reads_the_duration():
    class Service:
        def __init__(self):
            self.asked = []

        def __getattr__(self, resource):
            answers = {"channels": {"items": [{"id": "UC", "contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]},
                       "playlistItems": {"items": [{"contentDetails": {"videoId": "y1"}}]},
                       "videos": {"items": [{"id": "y1", "snippet": {"title": "t", "publishedAt": "2026-11-25T18:00:00Z"},
                                             "contentDetails": {"duration": "PT23S"}}]}}

            def listing(**kw):
                self.asked.append(kw.get("part"))
                return type("Call", (), {"execute": lambda _: answers[resource]})()
            return lambda: type("Resource", (), {"list": staticmethod(listing)})()

    service = Service()
    videos, _, _ = collect.youtube_collect(with_comments=False, svc=service)
    assert videos[0]["duration"] == 23 and "contentDetails" in service.asked[-1]


def test_median_needs_enough_videos():
    assert diagnose.grade("shares", 1.4, [3, 3.1, 3.2])["basis"] == "threshold"
    graded = diagnose.grade("shares", 1.4, [3, 3.1, 3.1, 3.2, 9])
    assert (graded["status"], graded["basis"], graded["ref"]) == ("weak", "median", 3.1)
    assert diagnose.grade("shares", 3.3, [3.0] * 5)["status"] == "good"      # 10 % above
    assert diagnose.grade("shares", 3.2, [3.0] * 5)["status"] == "average"
    assert diagnose.grade("shares", 2.7, [3.0] * 5)["status"] == "weak"
    assert diagnose.grade("likes", 40, [])["status"] is None                 # no default threshold
    assert diagnose.grade("shares", 5, [])["status"] == "good" and diagnose.grade("shares", 1.9, [])["status"] == "weak"


def youtube_video(n, views=1000, **extra):
    return {"platform": "youtube", "id": f"y{n}", "title": f"Video {n}", "views": views, "likes": 40, "comments": 2,
            "shares": None, "published": f"2026-11-{10 + n:02d}T18:00:00+00:00", "duration": 20} | extra


def line(views=1000, shares=3, hook=0.8, percentage=80.0, drop=None):
    return {"views": views, "shares": shares, "likes": 40, "comments": 1, "videosAddedToPlaylists": 2,
            "averageViewPercentage": percentage, "averageViewDuration": 16, "hookRatio": hook,
            "estimatedMinutesWatched": 200, "subscribersGained": 1, "endRatio": 0.6, "drop": drop, "relative": 0.5}


def reports_of(videos, watched, typed=None, history=(), local=(), root=Path(".")):
    state = {"collected_at": NOW.isoformat(), "videos": videos}
    return diagnose.build_reports(state, list(history), list(local), {"videos": watched}, typed or {}, root)


def test_verdict_against_the_median_with_the_segment(tmp_path):
    videos = [youtube_video(n) for n in range(6)]
    watched = {f"y{n}": line() for n in range(5)}
    watched["y5"] = line(shares=1, hook=0.95, drop={"start": 9.0, "end": 11.0, "points": 16})
    folder = tmp_path / "videos" / "f5"
    (folder / "output").mkdir(parents=True)
    (folder / "output" / "a.timeline.json").write_text(json.dumps({"segments": [
        {"name": "intro", "start": 0, "end": 9.5}, {"name": "bike theft", "start": 9.5, "end": 20}]}))
    local = [{"folder": "f5", "title": "Cyclist", "youtube_id": "y5", "tiktok_id": None, "caption": "",
              "published": {}, "meta": {"video": "output/a.mp4"}}]
    report = reports_of(videos, watched, local=local, root=tmp_path)["youtube:y5"]
    assert report["peers"] == 5 and report["title"] == "Cyclist" and report["folder"] == "f5"
    assert report["metrics"]["hook3"]["status"] == "good" and report["metrics"]["shares"]["status"] == "weak"
    assert report["metrics"]["watched"]["status"] == "average" and report["watch"]["drop"]["segment"] == "bike theft"
    assert report["verdict"]["title"] == "Strong hook, few shares" and report["verdict"]["priority"] == "spread"
    assert "1.0 shares per 1,000 views against a median of 3.0" in report["verdict"]["advice"]


def test_no_verdict_too_early_or_waiting():
    videos = [youtube_video(0, views=150), youtube_video(1)]
    reports = reports_of(videos, {"y0": line(views=150)})
    early, waiting = reports["youtube:y0"], reports["youtube:y1"]
    assert early["verdict"]["title"] == "Not enough views yet" and early["metrics"]["shares"]["status"] is None
    assert waiting["waiting"] and waiting["verdict"]["title"] == "Waiting for YouTube Analytics"
    # live counters meanwhile; the number of shares is not in them
    assert waiting["metrics"]["likes"]["value"] == 40 and "shares" not in waiting["metrics"]


def test_tiktok_figures_typed_from_the_studio():
    video = {"platform": "tiktok", "id": "t1", "title": "Moto", "views": 8600, "likes": 585, "comments": 31,
             "shares": 52, "published": "2026-11-25T18:00:00+00:00", "duration": 18}
    bare = reports_of([video], {})["tiktok:t1"]
    assert bare["verdict"]["title"] == "Spreads well" and "TikTok Studio" in bare["verdict"]["advice"]
    assert "opening" not in bare["verdict"]["advice"]  # nothing is said of what is not measured
    typed = {"tiktok:t1": {"avgWatchSeconds": {"value": 11.2}, "stillAt2s": {"value": 74},
                           "favourites": {"value": 38, "views": 4000}}}
    full = reports_of([video], {}, typed)["tiktok:t1"]
    assert full["metrics"]["watched"]["value"] == pytest.approx(11.2 / 18, abs=1e-3)
    assert full["metrics"]["saves"]["value"] == pytest.approx(9.5)  # views of the day it was typed
    assert full["pillars"]["hook"] == "hook2" and full["metrics"]["hook2"]["status"] == "average"
    assert full["verdict"]["title"] == "Spreads well, viewers leave early"
    assert "TikTok Studio" not in full["verdict"]["advice"]


def test_views_at_24_hours():
    history = [{"ts": f"2026-11-{d}T{h}:00:00+00:00", "platform": "youtube", "id": "y0", "views": v}
               for d, h, v in ((11, "00", 10), (11, "16", 500), (11, "22", 900), (13, "00", 2000))]
    assert reports_of([youtube_video(0)], {}, history=history)["youtube:y0"]["views24"]["value"] == 500
    assert "views24" not in reports_of([youtube_video(5)], {}, history=history)["youtube:y5"]


def test_lessons_and_document():
    videos = [youtube_video(n) for n in range(6)] + [youtube_video(8)]  # the last one has no Analytics yet
    watched = {f"y{n}": line(shares=1 if n > 2 else 6, drop={"start": 9.0, "end": 11.0, "points": 12})
               for n in range(6)}
    reports = reports_of(videos, watched)
    brief = diagnose.lessons(reports, NOW)
    youtube = brief["platforms"]["youtube"]
    assert youtube["priority"]["pillar"] == "spread" and youtube["pillars"]["spread"]["metric"] == "shares"
    assert youtube["pillars"]["retention"]["tip"].endswith("The biggest drops start around 9 s.")
    assert [w["title"] for w in youtube["waiting"]] == ["Video 8"] and len(youtube["videos"]) == 6
    text = diagnose.markdown(brief)
    assert "## YouTube" in text and "**Priority: spread." in text and "9–11 s, −12 pts" in text
    assert "Not judged yet: Video 8 (waiting for YouTube Analytics)." in text
    assert youtube["pillars"]["spread"]["tag"] == "Change"  # the priority always has to change
    assert youtube["pillars"]["hook"]["tag"] == "Adjust"
    assert "No video collected yet." in diagnose.markdown(diagnose.lessons({}, NOW))


# ------------------------------------------------------------- web page actions
@pytest.fixture
def stats(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect, "STATS", tmp_path / "stats")
    collect.write_state({"collected_at": NOW.isoformat(), "videos": [
        {"platform": "tiktok", "id": "t1", "title": "Moto", "views": 4000, "likes": 5, "comments": 1, "shares": 2,
         "published": "2026-11-25T18:00:00+00:00", "duration": 18}, youtube_video(1)]})
    return tmp_path / "stats"


def test_typed_figures_are_kept_with_their_views(stats):
    app = studio.Studio()
    assert app.save_figures("tiktok", "t1", {"favourites": "38", "avgWatchSeconds": "11,2"}) == {
        "changed": ["avgWatchSeconds", "favourites"]}
    state = collect.read_json(stats / "latest.json")
    state["videos"][0]["views"] = 9000
    collect.write_state(state)
    # the form sends every field again: an unchanged figure keeps its views and date
    assert app.save_figures("tiktok", "t1", {"favourites": "38", "avgWatchSeconds": "12"}) == {
        "changed": ["avgWatchSeconds"]}
    saved = diagnose.load_studio()["tiktok:t1"]
    assert saved["favourites"]["views"] == 4000 and saved["avgWatchSeconds"] == saved["avgWatchSeconds"] | {
        "value": 12.0, "views": 9000}
    assert app.reports()["videos"]["tiktok:t1"]["metrics"]["saves"]["value"] == pytest.approx(9.5)
    app.save_figures("tiktok", "t1", {"favourites": "", "avgWatchSeconds": " "})
    assert diagnose.load_studio() == {}


@pytest.mark.parametrize("platform, video, changes, message", [
    ("tiktok", "t1", {"favourites": "3.5"}, "whole number"),
    ("tiktok", "t1", {"fullWatched": "140"}, "between"),
    ("tiktok", "t1", {"stillAt2s": "nan"}, "between"),
    ("tiktok", "t1", {"stillAt2s": "-1"}, "between"),
    ("tiktok", "t1", {"stayedToWatch": "50"}, "Unknown figure"),
    ("tiktok", "t1", {}, "Unknown figure"),
    ("tiktok", "zz", {"favourites": "1"}, "not found"),
    ("youtube", "y1", {"favourites": "1"}, "Unknown figure"),
])
def test_typed_figures_refused(stats, platform, video, changes, message):
    with pytest.raises(PublishError, match=message):
        studio.Studio().save_figures(platform, video, changes)
    assert not (stats / "studio.json").exists()


class Analytics:
    """Reports of one video; the playlist additions are refused."""

    def reports(self):
        outer = self

        class Reports:
            def query(self, **kw):
                return outer.answer(kw)
        return Reports()

    def answer(self, kw):
        if "videosAddedToPlaylists" in kw["metrics"]:
            raise RuntimeError("The query is not supported.")
        if kw["dimensions"] == "video":
            names, rows = ["video", "views", "shares"], [["y1", 1000, 4]]
        else:
            names = ["elapsedVideoTimeRatio", "audienceWatchRatio"]
            rows = [[0.05, 1.0], [0.15, 0.9], [1.0, 0.5]]
        return type("Call", (), {"execute": lambda _: {"columnHeaders": [{"name": n} for n in names],
                                                       "rows": rows}})()


def test_refused_extra_figures_keep_the_others_and_feed_the_lessons(stats):
    state = collect.read_json(stats / "latest.json")
    feedback.refresh_analytics(state, Analytics())
    saved = watch.load_snapshot()["videos"]["y1"]
    assert saved["shares"] == 4 and saved["hookRatio"] == pytest.approx(0.9) and "comments" not in saved
    text = feedback.write(NOW).read_text(encoding="utf-8")
    assert "## YouTube" in text and "## TikTok" in text


def test_failed_reading_keeps_the_last_one(stats):
    watch.save_snapshot({"y1": line()})

    class Down:
        def reports(self):
            raise RuntimeError("down")
    feedback.refresh_analytics(collect.read_json(stats / "latest.json"), Down())
    assert watch.load_snapshot()["videos"]["y1"]["shares"] == 3
