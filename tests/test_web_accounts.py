"""The web page on several accounts: each channel has its own videos, figures and rights."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from test_web import FakeYouTube, project  # noqa: F401,E402  (fixtures; also sets the import paths)

import collect  # noqa: E402
import server  # noqa: E402
import studio  # noqa: E402
from access import Access  # noqa: E402

CHANNELB = {"X-VS-Account-youtube": "ChannelB", "X-VS-Account-tiktok": "ChannelB"}  # the page of that channel
SIGNED = {"X-VS-Proxy-Secret": "s3cret", "X-authentik-username": "alice"}
JSON = SIGNED | {"Content-Type": "application/json", "X-VS-Request": "1"}


def video(video_id, title, views=7):
    return {"platform": "youtube", "id": video_id, "title": title, "privacy": "public", "views": views, "likes": 0,
            "comments": 0, "shares": None, "published": "2026-11-28T10:00:00+00:00", "url": f"https://y/{video_id}"}


@pytest.fixture
def channels(project, monkeypatch):  # noqa: F811
    """The default channel has "Shark"; ChannelB has "Lesson", a project of its own (accounts in publish.json)."""
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    monkeypatch.setenv("VS_TIKTOK_ACCOUNTS", "ChannelB")
    other = project.parent / "2026-11-29_lesson"
    other.mkdir()
    (other / "publish.json").write_text(json.dumps({"video": "output/b.mp4", "title": "Lesson",
                                                    "accounts": {"youtube": "ChannelB", "tiktok": "ChannelB"}}), encoding="utf-8")
    (other / "published.json").write_text(json.dumps(
        {"youtube@ChannelB": {"id": "yl1", "account": "ChannelB"}}), encoding="utf-8")
    (other / "output").mkdir()
    (other / "output" / "b.mp4").write_bytes(b"lesson")
    collect.write_state({"collected_at": "2026-11-29T11:00:00+00:00", "videos": [video("yl1", "Lesson", 99)],
                         "comments": [{"id": "cl", "video_id": "yl1", "author": "z", "text": "yo", "answered": False,
                                       "published": "2026-11-28T11:00:00+00:00", "likes": 0, "replies": 0}]},
                        {"youtube": "ChannelB"}, ("youtube",))
    return project


@pytest.fixture
def web(channels, request):
    rules = getattr(request, "param", "")
    yt = FakeYouTube()
    auth = server.Auth("s3cret", "alice,bob", "videos.example.com", access=Access(rules))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(studio.Studio(lambda: yt), auth))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def request(path, headers=None, body=None, user="alice"):
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}{path}",
                                     data=None if body is None else body.encode(),
                                     headers=(headers or SIGNED) | {"X-authentik-username": user})
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                return res.status, json.loads(res.read() or b"null") if "json" in res.headers.get(
                    "Content-Type", "") else res.read()
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    request.yt = yt
    yield request
    httpd.shutdown()
    httpd.server_close()


def titles(data):
    return [v["title"] for v in data["videos"]]


def test_each_channel_has_its_own_videos(web):
    _, default = web("/api/dashboard")
    _, channelb = web("/api/dashboard", SIGNED | CHANNELB)
    assert titles(default) == ["Shark"] and titles(channelb) == ["Lesson"]
    assert channelb["videos"][0]["youtube_id"] == "yl1" and [p["id"] for p in channelb["videos"][0]["platforms"]
                                                           if p["platform"] == "youtube"] == ["yl1"]
    assert [c["video_id"] for c in channelb["pending"]] == ["yl1"]  # its comments only
    assert [c["video_id"] for c in default["pending"]] == ["yt1"]
    assert {p["platform"] for p in channelb["videos"][0]["platforms"]} == {"youtube"}  # TikTok: never sent, nothing planned: not shown


def test_a_mixed_page_shows_each_video_where_it_goes(web):
    """YouTube on ChannelB, TikTok still on the default account: Shark appears for its TikTok only."""
    _, data = web("/api/dashboard", SIGNED | {"X-VS-Account-youtube": "ChannelB"})
    rows = {v["title"]: [p["platform"] for p in v["platforms"]] for v in data["videos"]}
    assert rows == {"Lesson": ["youtube"], "Shark": ["tiktok"]}


def test_the_query_works_like_the_header(web):
    status, data = web("/api/dashboard?youtube=channelb&tiktok=CHANNELB")
    assert status == 200 and titles(data) == ["Lesson"]


def test_only_one_platform_per_request(web):
    """The page asks one channel at a time (?only=) and merges: nothing of the other platforms comes back."""
    _, data = web("/api/dashboard?only=youtube", SIGNED | CHANNELB)
    assert titles(data) == ["Lesson"] and set(data["totals"]) == {"youtube"}
    assert {p["platform"] for v in data["videos"] for p in v["platforms"]} == {"youtube"}
    _, tiktok = web("/api/dashboard?only=tiktok", SIGNED | CHANNELB)
    assert set(tiktok["totals"]) <= {"tiktok"} and tiktok["pending"] == []
    assert web("/api/dashboard?only=nothing")[0] == 400


def test_a_video_of_another_account_is_refused(web):
    assert web("/api/youtube/videos/yt1", SIGNED | CHANNELB)[0] == 400  # Shark is not on ChannelB
    assert web("/api/youtube/videos/yl1")[0] == 400                    # Lesson is not on the default channel
    assert web("/api/youtube/videos/yt1/comments", SIGNED | CHANNELB)[0] == 400
    assert web("/api/youtube/videos/yt1/analytics", SIGNED | CHANNELB)[0] == 400
    status, body = web("/api/youtube/videos/yt1", JSON | CHANNELB, '{"title": "x"}')
    assert status == 400 and "not found on the youtube account" in body["error"] and not web.yt.calls


def test_unknown_account(web):
    for headers in (SIGNED | {"X-VS-Account-youtube": "Ghost"}, SIGNED | {"X-VS-Account-tiktok": "../x"}):
        assert web("/api/dashboard", headers) == (403, {"error": "Account not available."})


def test_projects_follow_the_account(web):
    assert web("/api/projects/2026-11-29_lesson")[0] == 400                      # not on the default channel
    assert web("/api/projects/2026-11-29_lesson", SIGNED | CHANNELB)[0] == 200
    assert web("/api/projects/2026-11-28_shark", SIGNED | CHANNELB)[0] == 400
    # media: a link has no header, the query carries the account
    assert web("/media/2026-11-29_lesson/video")[0] == 404
    assert web("/media/2026-11-29_lesson/video?youtube=ChannelB&tiktok=ChannelB") == (200, b"lesson")


def test_accounts_for_the_page(web):
    status, info = web("/api/accounts?youtube=ChannelB")
    assert status == 200 and info["youtube"]["current"] == "ChannelB" and info["youtube"]["default"] == "default"
    assert [a["name"] for a in info["youtube"]["accounts"]] == ["default", "ChannelB", "Other"]
    assert [a["name"] for a in info["tiktok"]["accounts"]] == ["default", "ChannelB"]
    assert all(a["write"] for a in info["youtube"]["accounts"])


@pytest.mark.parametrize("web", ["bob:youtube=ChannelB:read;bob:tiktok=default"], indirect=True)
def test_rights_through_http(web):
    bob = {"user": "bob"}
    _, info = web("/api/accounts", **bob)
    assert [a["name"] for a in info["youtube"]["accounts"]] == ["ChannelB"] and not info["youtube"]["accounts"][0]["write"]
    assert [a["name"] for a in info["tiktok"]["accounts"]] == ["default"] and info["tiktok"]["accounts"][0]["write"]
    # his channel: readable, not writable
    assert web("/api/dashboard?youtube=ChannelB&tiktok=default", **bob)[0] == 200
    assert web("/api/youtube/videos/yl1?youtube=ChannelB", **bob)[0] == 200
    assert web("/api/youtube/videos/yl1", JSON | CHANNELB, '{"title": "x"}', **bob)[0] == 403
    # the default channel is hidden from him, in every answer
    assert web("/api/youtube/videos/yt1", **bob) == (403, {"error": "Account not available."})
    _, data = web("/api/dashboard", **bob)
    assert titles(data) == [] or all(p["platform"] == "tiktok" for v in data["videos"] for p in v["platforms"])
    assert data["pending"] == [] and "youtube" not in data["totals"] and "youtube" not in data["accounts"]
    _, reports = web("/api/reports", **bob)
    assert not [k for k in reports["videos"] if k.startswith("youtube:")]
    # alice (not named in the rules) keeps everything
    assert web("/api/dashboard")[0] == 200 and web("/api/youtube/videos/yt1")[0] == 200


@pytest.mark.parametrize("web", ["bob:youtube=ChannelB;bob:tiktok=ChannelB:read"], indirect=True)
def test_a_project_needs_a_write_right_on_every_account_it_goes_to(web):
    """Lesson goes to youtube/ChannelB (bob may write) and tiktok/ChannelB (bob may only look)."""
    page = JSON | CHANNELB
    status, body = web("/api/projects/2026-11-29_lesson", page, '{"title": "Renamed"}', user="bob")
    assert status == 400 and "You may not change this video" in body["error"] and "tiktok" in body["error"]
    assert web("/api/projects/2026-11-29_lesson", page, '{"title": "Renamed"}')[0] == 200  # alice: no rule on her
    _, project = web("/api/projects/2026-11-29_lesson", SIGNED | CHANNELB)
    assert project["title"] == "Renamed"


def test_the_page_itself_opens_with_an_unknown_account(web):
    status, page = web("/?youtube=Ghost&tiktok=../x")
    assert status == 200 and b"<html" in page
    assert web("/app.js?youtube=Ghost")[0] == 200


def test_check_meta_refuses_an_unknown_account(tmp_path, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    (tmp_path / "a.mp4").write_bytes(b"x")
    base = {"title": "t", "video": "a.mp4"}
    studio.check_meta(base | {"accounts": {"youtube": "ChannelB"}}, tmp_path, {})
    for accounts_field in ({"youtube": "Ghost"}, {"tiktok": ["default", "ChannelB"]}, {"vimeo": "A"}, "x"):
        with pytest.raises(studio.PublishError) as error:
            studio.check_meta(base | {"accounts": accounts_field}, tmp_path, {})
        assert "accounts" in str(error.value).lower() or "account" in str(error.value).lower()
