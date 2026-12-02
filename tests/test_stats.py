"""Statistics tests: TikTok matching, answered comments, 24-hour change, HTML page."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "stats"))

import collect  # noqa: E402
import render  # noqa: E402

LOCAL = [
    {"folder": "2026-11-25_harbour-sunset", "title": "Sunset over the harbour 🌅",
     "caption": "Sunset over the harbour 🌅 Ten seconds of calm", "youtube_id": "yt1",
     "tiktok_id": "v_inbox_123", "tiktok_at": "2026-11-25T18:00:00+00:00"},
    {"folder": "2026-12-01_city-walk", "title": "City walk", "caption": "A walk through the old town",
     "youtube_id": None, "tiktok_id": None, "tiktok_at": None},
]


def test_match_tiktok_by_id():
    assert collect.match_tiktok({"id": "v_inbox_123", "title": "x"}, LOCAL) == "2026-11-25_harbour-sunset"


def test_match_tiktok_by_caption():
    v = {"id": "7400000000", "title": "Sunset over the harbour 🌅 Ten seconds of calm #sunset #fyp",
         "published": "2026-11-25T19:00:00+00:00"}
    assert collect.match_tiktok(v, LOCAL) == "2026-11-25_harbour-sunset"
    assert collect.match_tiktok({"id": "1", "title": "Something else entirely"}, LOCAL) is None


def test_match_tiktok_series():
    local = [{"folder": f"ep{n}", "caption": f"How to Fail at Life in GTA 6 #0{n} - Title", "tiktok_id": None,
              "tiktok_at": f"2026-11-2{n}T18:00:00+00:00"} for n in (1, 2)]
    # confirmed late, closer to the date of the other episode
    v = {"id": "1", "title": "How to Fail at Life in GTA 6 #01 - Title #fyp", "published": "2026-11-22T19:00:00+00:00"}
    assert collect.match_tiktok(v, local) == "ep1"


def test_match_tiktok_by_title():
    # caption finished by hand in the TikTok app, starting with the YouTube title
    local = [{"folder": f"ep{n}", "title": f"How to Fail at Life in GTA 6 #0{n} - Title {n}",
              "caption": f"Lesson #{n} of How to Fail at Life in GTA 6", "tiktok_id": None, "tiktok_at": None}
             for n in (3, 4)]
    v = {"id": "1", "title": "How to Fail at Life in GTA 6 #04 - Title 4 #GTA6 #fyp"}
    assert collect.match_tiktok(v, local) == "ep4"
    assert collect.match_tiktok({"id": "2", "title": "Something else entirely"}, local) is None


def _thread(author_channel, reply_channels=()):
    return {"snippet": {"videoId": "yt1", "totalReplyCount": len(reply_channels), "topLevelComment": {
        "id": "c1", "snippet": {"authorDisplayName": "Bob", "authorChannelId": {"value": author_channel},
                                "textDisplay": "lol <b>", "publishedAt": "2026-11-26T10:00:00Z", "likeCount": 2}}},
        "replies": {"comments": [{"snippet": {"authorChannelId": {"value": r}}} for r in reply_channels]}}


def test_youtube_comment_answered():
    assert not collect.youtube_thread(_thread("UCbob"), "UCme")["answered"]
    assert not collect.youtube_thread(_thread("UCbob", ["UCalice"]), "UCme")["answered"]
    assert collect.youtube_thread(_thread("UCbob", ["UCme"]), "UCme")["answered"]
    assert collect.youtube_thread(_thread("UCme"), "UCme")["answered"]   # my own comment
    c = collect.youtube_thread(_thread("UCbob"), "UCme")
    assert c["url"] == "https://www.youtube.com/watch?v=yt1&lc=c1"


HISTORY = [
    {"ts": "2026-11-25T00:00:00+00:00", "platform": "youtube", "id": "yt1", "views": 100, "likes": 1, "comments": 0, "shares": None},
    {"ts": "2026-11-25T12:00:00+00:00", "platform": "youtube", "id": "yt1", "views": 150, "likes": 2, "comments": 0, "shares": None},
    {"ts": "2026-11-26T12:00:00+00:00", "platform": "youtube", "id": "yt1", "views": 400, "likes": 9, "comments": 1, "shares": None},
]


def test_delta_24h():
    pts = render.series(HISTORY, "youtube", "yt1")
    assert render.delta_24h(pts, "views") == 250        # 400 - sample from 24 h earlier (150)
    assert render.delta_24h(pts[:1], "views") is None   # a single sample
    assert render.delta_24h(pts, "shares") is None      # not provided by YouTube


def test_render_page():
    state = {"collected_at": "2026-11-26T12:00:00+00:00", "errors": ["TikTok: video.list scope missing"],
             "videos": [{"platform": "youtube", "id": "yt1", "title": "Sunset <harbour>", "published": "2026-11-25T10:00:00+00:00",
                         "privacy": "public", "url": "https://www.youtube.com/watch?v=yt1", "views": 400, "likes": 9,
                         "comments": 1, "shares": None, "folder": "2026-11-25_harbour-sunset"}],
             "comments": [collect.youtube_thread(_thread("UCbob"), "UCme")]}
    html = render.render(state, HISTORY)
    assert html.startswith("<!DOCTYPE html>")
    assert "Sunset &lt;harbour&gt;" in html and "lol &lt;b&gt;" in html          # HTML escaping
    assert "to answer" in html and "+250" in html and "<polyline" in html
    assert "video.list scope missing" in html
    assert "http" not in html.split("<style>")[1].split("</style>")[0]     # no external resource


def test_account_followers(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "STATS", tmp_path)
    counters = {"followers": 40, "following": 3, "likes": 90, "videos": 2}
    collect.append_history([], "2026-11-25T12:00:00+00:00", {"tiktok": counters})
    collect.append_history([], "2026-11-26T12:00:00+00:00", {"tiktok": counters | {"followers": 52}})
    state = {"collected_at": "2026-11-26T12:00:00+00:00", "videos": [], "comments": [], "errors": [],
             "accounts": {"tiktok": counters | {"followers": 52}}}
    html = render.render(state, collect.load_history())
    assert "TikTok followers" in html and ">52<" in html and "+12" in html


def test_render_empty():
    html = render.render({"collected_at": "", "videos": [], "comments": [], "errors": []}, [])
    assert "No video collected" in html

def test_hourly_views_counts_back_from_the_latest_sample():
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    quarters = [(start + timedelta(minutes=15 * i), {"views": 10 * i}) for i in range(13)]  # 40 views an hour
    assert render.hourly_views(quarters, hours=3) == [40, 40, 40]
    assert render.hourly_views(quarters[:1]) == []
    # a 6-hour gap cannot be split into hours: those hours are unknown, the recent ones still count
    gap = [(start, {"views": 0}), (start + timedelta(hours=6), {"views": 600})] + [
        (start + timedelta(hours=6, minutes=15 * i), {"views": 600 + 10 * i}) for i in range(1, 5)]
    assert render.hourly_views(gap, hours=3) == [None, None, 40]


def test_recent_collection_replaces_only_the_young_videos(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(collect, "STATS", tmp_path)
    monkeypatch.setattr(collect, "local_videos", lambda: [])
    now = collect.now_utc()
    old = {"platform": "youtube", "id": "old", "views": 5, "published": (now - timedelta(days=9)).isoformat()}
    tiktok = {"platform": "tiktok", "id": "t", "views": 7, "published": now.isoformat()}
    young = {"platform": "youtube", "id": "new", "views": 3, "published": (now - timedelta(hours=1)).isoformat()}
    collect.write_state({"collected_at": "2026-12-01T00:00:00+00:00", "videos": [old, young, tiktok], "comments": ["c"]})

    class Call:
        def __init__(self, result):
            self.result = result

        def execute(self):
            return self.result

    class Service:
        def channels(self):
            return self

        def playlistItems(self):
            return self

        def videos(self):
            return self

        def list(self, **kwargs):
            if "playlistId" in kwargs:
                return Call({"items": [{"contentDetails": {"videoId": "new"}}, {"contentDetails": {"videoId": "old"}}]})
            if kwargs.get("mine"):
                return Call({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "u"}}}]})
            return Call({"items": [
                {"id": "new", "snippet": {"title": "n", "publishedAt": young["published"]}, "statistics": {"viewCount": "90"}},
                {"id": "old", "snippet": {"title": "o", "publishedAt": old["published"]}, "statistics": {"viewCount": "6"}}]})

    assert collect.collect_recent(Service()) == 0
    state = collect.read_json(tmp_path / "latest.json")
    views = {v["id"]: v["views"] for v in state["videos"]}
    assert views == {"old": 5, "new": 90, "t": 7} and state["comments"] == ["c"]
    history = collect.load_history()
    assert [(h["id"], h["views"]) for h in history] == [("new", 90)]

