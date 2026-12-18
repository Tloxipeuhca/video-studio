"""Web page tests: visibility, dashboard, comments, edits, access control (no network)."""
import json
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "web"))

import server  # noqa: E402
import studio  # noqa: E402
import collect  # noqa: E402
import watch  # noqa: E402
from common import PublishError  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------- visibility
@pytest.mark.parametrize("platform, entry, video, meta, state, label", [
    ("youtube", {}, {"privacy": "public"}, {}, "public", "Public"),
    ("youtube", {}, {"privacy": "unlisted"}, {}, "unlisted", "Unlisted"),
    ("youtube", {}, {"privacy": "private"}, {}, "private", "Private"),
    ("youtube", {}, {"privacy": "private", "publish_at": "2026-12-01T10:00:00Z"}, {}, "scheduled", "Scheduled"),
    ("youtube", {}, {"privacy": "private", "publish_at": "2026-11-01T10:00:00Z"}, {}, "private", "Private"),
    ("youtube", {"id": "gone"}, None, {}, "unknown", "Not found"),
    ("tiktok", {}, {"privacy": None}, {}, "public", "Public"),
    ("tiktok", {"mode": "inbox", "id": "v_inbox"}, None, {}, "draft", "Draft sent"),
    ("tiktok", {"mode": "direct", "privacy": "SELF_ONLY"}, None, {}, "private", "Only me"),
    ("youtube", None, None, {}, "none", "Local"),
    ("youtube", None, None, {"schedule": "2026-12-05T18:00+00:00"}, "planned", "Local · planned"),
    ("youtube", None, None, {"schedule": "2026-11-20T18:00+00:00"}, "planned", "Local · due"),
    ("youtube", None, None, {"schedule": "soon"}, "unknown", "Not published"),
])
def test_visibility(platform, entry, video, meta, state, label):
    result = studio.visibility(platform, entry, video, meta, True, NOW)
    assert (result["state"], result["label"]) == (state, label)


def test_visibility_given_up():
    result = studio.visibility("tiktok", None, None, {"schedule": "2026-11-20T18:00+00:00"}, True, NOW, True)
    assert (result["state"], result["label"]) == ("none", "Gave up")


# --------------------------------------------------------------------- fixtures
class Call:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


def comment(cid, channel, text="hi", day=26):
    date = f"2026-11-{day}T10:00:00Z"
    return {"id": cid, "snippet": {"authorDisplayName": channel, "authorChannelId": {"value": channel},
                                   "textDisplay": text, "publishedAt": date, "updatedAt": date, "likeCount": 0}}


class FakeYouTube:
    """Just enough of the Data API; records the changes."""

    def __init__(self):
        self.calls = []
        self.threads = [{"snippet": {"videoId": "yt1", "totalReplyCount": 0, "canReply": True,
                                     "topLevelComment": comment("c1", "UCbob")}}]
        self.replies = {}
        self.video = {"id": "yt1", "snippet": {"channelId": "UCme", "title": "Old", "description": "d",
                                               "categoryId": "20", "tags": ["a"], "thumbnails": {}},
                      "status": {"privacyStatus": "private", "publishAt": "2026-12-01T10:00:00Z",
                                 "embeddable": True, "uploadStatus": "processed"}}

    def channels(self):
        return Resource(list=lambda **kw: {"items": [{"id": "UCme"}]})

    def commentThreads(self):  # noqa: N802
        return Resource(list=lambda **kw: {"items": self.threads})

    def comments(self):
        def listing(**kw):
            if "parentId" in kw:
                return {"items": self.replies.get(kw["parentId"], [])}
            return {"items": [comment(kw["id"], "UCme" if kw["id"].startswith("c1.mine") else "UCbob")]}
        return Resource(list=listing, insert=self._record("insert", {"id": "c1.new"}),
                        update=self._record("update", {}), delete=self._record("delete", ""))

    def videos(self):
        return Resource(list=lambda **kw: {"items": [self.video]}, update=self._record("video", {}))

    def _record(self, name, result):
        def call(**kw):
            self.calls.append((name, kw))
            return result
        return call


class Resource:
    def __init__(self, **methods):
        for name, method in methods.items():
            setattr(self, name, lambda _m=method, **kw: Call(_m(**kw)))


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project with one video published on YouTube and sent as a draft to TikTok."""
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect, "STATS", tmp_path / "stats")
    folder = tmp_path / "videos" / "2026-11-28_shark"
    folder.mkdir(parents=True)
    meta = {"video": "output/a.mp4", "title": "Shark", "caption": "Be a hero", "hashtags": ["#a"],
            "tiktok": {"mode": "inbox"}, "youtube": {"categoryId": "20"}}
    (folder / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / "published.json").write_text(json.dumps(
        {"youtube": {"id": "yt1"}, "tiktok": {"id": "v_inbox", "mode": "inbox"}}), encoding="utf-8")
    collect.write_state({"collected_at": "2026-11-29T11:00:00+00:00", "errors": [], "videos": [
        {"platform": "youtube", "id": "yt1", "title": "Shark", "privacy": "public", "views": 10, "likes": 1,
         "comments": 1, "shares": None, "published": "2026-11-28T10:00:00+00:00", "url": "https://y/yt1"}],
        "comments": [{"id": "c1", "video_id": "yt1", "author": "bob", "text": "hi", "answered": False,
                      "published": "2026-11-28T11:00:00+00:00", "likes": 0, "replies": 0}]})
    return folder


# -------------------------------------------------------------------- dashboard
def test_dashboard(project):
    data = studio.build_dashboard(collect.load_state(), [],
                                  collect.local_videos(), NOW)
    [item] = data["videos"]
    rows = {r["platform"]: r for r in item["platforms"]}
    assert rows["youtube"]["state"] == "public" and rows["youtube"]["pending"] == 1
    assert rows["tiktok"]["state"] == "draft"
    assert item["youtube_id"] == "yt1" and not item["unpublished"]
    assert item["tiktok_caption"] == "Be a hero\n\n#a"
    assert data["pending"][0]["video_title"] == "Shark"


@pytest.mark.parametrize(("rows", "meta", "expected"), [
    ([{"duration": 25, "ratio": 0.5625}], {}, "short"),
    ([{"duration": 180, "ratio": None}], {}, "short"),
    ([{"duration": 181, "ratio": 0.5625}], {}, "long"),
    ([{"duration": 60, "ratio": 1.7778}], {"description": "#Shorts"}, "long"),  # the figures win
    ([{}], {"description": "Quiz #shorts"}, "short"),                          # not published yet
    ([{}], {"youtube": {"description": "#Shorts"}}, "short"),
    ([{}], {"description": "La le\u00e7on"}, "long"),
    ([{}], {"kind": "short"}, "short"),                                        # said in publish.json
    ([{"duration": 25, "ratio": 0.5625}], {"kind": "lesson"}, "long"),         # said, so not guessed
])
def test_video_format(rows, meta, expected):
    assert studio.video_format(rows, meta, "Title") == expected


@pytest.mark.parametrize("extra", [{"kind": "clip"}, {"related_to": ""}, {"related_to": "../x"}, {"related_to": 3}])
def test_check_meta_refuses_bad_kind_and_related_to(tmp_path, extra):
    (tmp_path / "a.mp4").write_bytes(b"x")
    meta = {"title": "T", "video": "a.mp4"}
    studio.check_meta(meta | {"kind": "short", "related_to": "2026-12-18_lesson"}, tmp_path, meta)
    with pytest.raises(PublishError):
        studio.check_meta(meta | extra, tmp_path, meta)


def test_dashboard_keeps_unmatched_videos(project):
    state = collect.load_state()
    state["videos"].append({"platform": "youtube", "id": "zz", "title": "Elsewhere", "privacy": "unlisted",
                            "views": 1, "likes": 0, "comments": 0, "shares": None, "published": "2026-01-01"})
    data = studio.build_dashboard(state, [], collect.local_videos(), NOW)
    orphan = next(i for i in data["videos"] if i["folder"] is None)
    assert orphan["platforms"][0]["state"] == "unlisted"


def test_match_youtube_published_by_hand():
    local = [{"folder": "f", "title": "My clip!", "youtube_id": None, "published": {"youtube": {"manual": True}}},
             {"folder": "g", "title": "Never published", "youtube_id": None, "published": {}}]
    assert collect.match_youtube({"id": "x", "title": "My Clip"}, local) == "f"
    assert collect.match_youtube({"id": "y", "title": "Never published"}, local) is None


def test_failed_platform_keeps_previous_values(project, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("down")
    monkeypatch.setattr(collect, "youtube_collect", broken)
    monkeypatch.setattr(collect, "youtube_account", lambda svc=None, account=None: pytest.fail("YouTube is down"))
    monkeypatch.setattr(collect, "tiktok_collect", lambda account=None: [])
    monkeypatch.setattr(collect, "tiktok_account", lambda account=None: {"followers": 1, "following": 0, "likes": 0, "videos": 0})
    state = collect.collect(history=False)
    assert state["failed"] == ["youtube"] and state["videos"][0]["stale"]
    assert state["comments"][0]["id"] == "c1"
    assert not (collect.STATS / "history.jsonl").exists()


# --------------------------------------------------------------------- comments
def test_comments_live_and_pending_updated(project):
    yt = FakeYouTube()
    yt.threads[0]["snippet"]["totalReplyCount"] = 1  # reply not included in the thread: fetched
    yt.replies["c1"] = [comment("c1.mine", "UCme", "thanks", 27)]
    result = studio.Studio(lambda: yt).comments("yt1")
    [thread] = result["threads"]
    assert thread["answered"] and thread["replies"][0]["mine"] and not thread["comment"]["mine"]
    assert collect.load_state()["comments"][0]["answered"]


def test_reply_marks_answered(project):
    yt = FakeYouTube()
    assert studio.Studio(lambda: yt).reply("c1", " Merci 🙏 ") == {"id": "c1.new"}
    assert yt.calls[0][1]["body"]["snippet"] == {"parentId": "c1", "textOriginal": "Merci 🙏"}
    assert collect.load_state()["comments"][0]["answered"]


def test_only_own_comments_can_be_changed(project):
    yt = FakeYouTube()
    app = studio.Studio(lambda: yt)
    for action in (lambda: app.edit_comment("c1", "x"), lambda: app.delete_comment("c1")):
        with pytest.raises(PublishError, match="own channel"):
            action()
    app.edit_comment("c1.mine", "fixed")
    app.delete_comment("c1.mine")
    assert [c[0] for c in yt.calls] == ["update", "delete"]


# ------------------------------------------------------------------------ edits
def test_update_video_title_leaves_status_alone(project):
    yt = FakeYouTube()
    studio.Studio(lambda: yt).update_video("yt1", {"title": "New"})
    kwargs = yt.calls[0][1]
    assert kwargs["part"] == "snippet" and "status" not in kwargs["body"]
    snippet = kwargs["body"]["snippet"]
    assert snippet["title"] == "New" and snippet["tags"] == ["a"] and snippet["categoryId"] == "20"
    assert "channelId" not in snippet


def test_update_video_visibility_cancels_schedule(project):
    yt = FakeYouTube()
    studio.Studio(lambda: yt).update_video("yt1", {"privacy": "public"})
    status = yt.calls[0][1]["body"]["status"]
    assert status == {"privacyStatus": "public", "embeddable": True}
    assert collect.load_state()["videos"][0]["privacy"] == "public"


def test_update_video_unchanged_visibility_keeps_schedule(project):
    yt = FakeYouTube()
    assert studio.Studio(lambda: yt).update_video("yt1", {"privacy": "private", "title": "Old"}) == {"changed": []}
    assert not yt.calls


def test_update_video_refuses_other_channels(project):
    yt = FakeYouTube()
    yt.video["snippet"]["channelId"] = "UCother"
    with pytest.raises(PublishError, match="not found on"):
        studio.Studio(lambda: yt).update_video("yt1", {"title": "x"})


def test_update_project(project):
    (project / "published.json").unlink()
    app = studio.Studio()
    with pytest.raises(studio.NeedsConfirmation):
        app.update_project(project.name, {"schedule": "2020-01-01T10:00"})
    assert "schedule" not in json.loads((project / "publish.json").read_text(encoding="utf-8"))
    app.update_project(project.name, {"schedule": "2099-01-01T10:00", "hashtags": "b, #c", "youtube_privacy": "unlisted"})
    meta = json.loads((project / "publish.json").read_text(encoding="utf-8"))
    assert meta["schedule"] == "2099-01-01T10:00" and meta["hashtags"] == ["#b", "#c"]
    assert meta["youtube"] == {"categoryId": "20", "privacy": "unlisted"} and meta["video"] == "output/a.mp4"
    assert meta["edited_on_server"]
    app.update_project(project.name, {"schedule": ""})
    assert "schedule" not in json.loads((project / "publish.json").read_text(encoding="utf-8"))


def test_update_project_without_change_leaves_file(project):
    before = (project / "publish.json").read_bytes()
    assert studio.Studio().update_project(project.name, {"title": "Shark"}) == {"changed": False}
    assert (project / "publish.json").read_bytes() == before


def test_unknown_folder(project):
    with pytest.raises(PublishError, match="Unknown"):
        studio.Studio().project("../..")


# --------------------------------------------------------------- access control
SIGNED = {"X-VS-Proxy-Secret": "s3cret", "X-authentik-username": "alice"}


@pytest.fixture
def web(project):
    yt = FakeYouTube()
    auth = server.Auth("s3cret", "Alice, bob@example.com", "videos.example.com")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(studio.Studio(lambda: yt), auth))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def request(path, headers=None, body=None):
        data = None if body is None else body.encode("utf-8")
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}{path}", data=data,
                                     headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                return res.status, res.read().decode("utf-8"), res.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8"), e.headers

    request.youtube = yt
    yield request
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("headers", [
    {},
    {"X-authentik-username": "alice"},                                      # not through the proxy
    {"X-VS-Proxy-Secret": "wrong", "X-authentik-username": "alice"},
    {"X-VS-Proxy-Secret": "s3cret"},                                        # proxy without sign-in
    {"X-VS-Proxy-Secret": "s3cret", "X-authentik-username": "mallory"},     # signed in, not allowed
])
def test_refused(web, headers):
    for path in ("/", "/app.js", "/api/dashboard"):
        assert web(path, headers)[0] == 403


def test_empty_user_list_refuses_everyone():
    user, reason = server.Auth("s3cret", "", "h").check(SIGNED)
    assert user is None and "alice" in reason


def test_reports_and_typed_figures_over_http(web):
    for path in ("/performance.js", "/api/reports"):
        assert web(path)[0] == 403
    assert web("/performance.js", SIGNED)[0] == 200
    assert web("/related.js", SIGNED)[0] == 200
    status, body, _ = web("/api/reports", SIGNED)
    data = json.loads(body)
    assert status == 200 and data["videos"]["youtube:yt1"]["verdict"]["title"] == "Waiting for YouTube Analytics"
    assert data["markdown"].startswith("# Lessons")
    path, change = "/api/studio-figures/youtube/yt1", '{"stayedToWatch": "76"}'
    headers = SIGNED | {"Content-Type": "application/json", "X-VS-Request": "1"}
    assert web(path, SIGNED | {"Content-Type": "application/json"}, change)[0] == 403
    assert web(path, headers, change)[0] == 400  # nothing is typed by hand for YouTube
    assert web("/api/studio-figures/instagram/yt1", headers, change)[0] == 404


def test_page_and_dashboard(web):
    status, body, headers = web("/", SIGNED)
    assert status == 200 and "app.js" in body and "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    frames = headers["Content-Security-Policy"].split("frame-src ")[1].split(";")[0].split()
    assert frames == ["https://www.youtube-nocookie.com", "https://www.tiktok.com"]
    status, body, _ = web("/api/dashboard", SIGNED)
    assert status == 200 and json.loads(body)["videos"][0]["title"] == "Shark"
    assert web("/healthz")[0] == 200
    assert web("/../server.py", SIGNED)[0] == 404


def test_changes_need_cross_site_protection(web):
    path, body = "/api/youtube/comments/c1/reply", '{"text": "hello"}'
    good = SIGNED | {"Content-Type": "application/json", "X-VS-Request": "1",
                     "Origin": "https://videos.example.com"}
    for bad in ({k: v for k, v in good.items() if k != "X-VS-Request"},
                good | {"Origin": "https://evil.example.com"},
                good | {"Content-Type": "text/plain"}):
        assert web(path, bad, body)[0] == 403
    assert not web.youtube.calls
    assert web(path, good, body)[0] == 200
    assert web.youtube.calls[0][0] == "insert"
    assert web(path, good, "[1]")[0] == 400
    assert web(path, good, '{"text": " "}')[0] == 400


def test_dev_mode_only_for_localhost():
    auth = server.Auth(None, dev=True)
    assert auth.check({"Host": "127.0.0.1:8235"})[0] == server.DEV_USER
    assert auth.check({"Host": "evil.example.com:8235"})[0] is None


LAN = {"X-VS-Proxy-Secret": "s3cret", "X-VS-Access": "lan", "Host": "videos.local"}


def test_local_access():
    auth = server.Auth("s3cret", "alice", "videos.example.com", local_host="videos.local")
    assert auth.check(LAN)[0] == server.LAN_USER
    assert auth.check(LAN | {"Host": "videos.local:443"})[0] == server.LAN_USER
    assert auth.check(LAN | {"X-VS-Proxy-Secret": "wrong"})[0] is None
    assert auth.check(LAN | {"Host": "videos.example.com"})[0] is None       # public name: sign-in
    assert auth.check(LAN | {"X-VS-Access": "sso"})[0] is None
    assert server.Auth("s3cret", "alice", "videos.example.com").check(LAN)[0] is None  # not enabled
    assert auth.same_origin({"Origin": "https://videos.local"})
    assert auth.same_origin({"Origin": "https://videos.example.com"})
    assert not auth.same_origin({"Origin": "http://videos.local"})
    assert not auth.same_origin({"Origin": "https://other.local"})
    assert not server.Auth("s", "a", "h").same_origin({"Origin": "https://"})


def test_traefik_config():
    text = server.traefik_config("videos.example.com", "192.168.1.10", 8235, "s3cret")
    assert "Host(`videos.example.com`)" in text and "- authentik@file\n" in text
    assert 'X-VS-Proxy-Secret: "s3cret"' in text and "http://192.168.1.10:8235" in text
    assert "video-studio-int" not in text and '"lan"' not in text
    text = server.traefik_config("videos.example.com", "192.168.1.10", 8235, "s3cret", "videos.local")
    public, local = text.split("video-studio-int:")
    assert "authentik@file" in public and "video-studio-lan-only" in local
    assert 'X-VS-Access: "sso"' in text and 'X-VS-Access: "lan"' in text


# ------------------------------------------------------------- watch statistics
class FakeAnalytics:
    def __init__(self):
        self.queries = []

    def reports(self):
        def query(**kw):
            self.queries.append(kw)
            tables = {
                "video": (["video", "views", "averageViewPercentage"], [["yt1", 100, 72.5]]),
                "elapsedVideoTimeRatio": (["elapsedVideoTimeRatio", "audienceWatchRatio"], [[0.01, 1.1], [1.0, 0.4]]),
                "insightTrafficSourceType": (["insightTrafficSourceType", "views"], [["SHORTS", 90]]),
                "country": (["country", "views"], [["FR", 50]]),
                "ageGroup,gender": (["ageGroup", "gender", "viewerPercentage"], [["age25-34", "male", 60.0]])}
            names, rows = tables[kw["dimensions"]]
            return {"columnHeaders": [{"name": n} for n in names], "rows": [list(r) for r in rows]}
        return Resource(query=query)


def test_analytics(project):
    fake = FakeAnalytics()
    app = studio.Studio(analytics_factory=lambda: fake)
    summary = app.analytics_videos()
    assert summary["available"] and summary["videos"]["yt1"] == {
        "views": 100, "averageViewPercentage": 72.5, "endRatio": 0.4,
        "hookRatio": None, "drop": None, "relative": None}  # no duration known for this video
    assert watch.load_snapshot()["videos"] == summary["videos"]
    detail = app.analytics("yt1")
    assert detail["endRatio"] == 0.4 and detail["sources"][0]["insightTrafficSourceType"] == "SHORTS"
    assert detail["viewers"] == [{"ageGroup": "age25-34", "gender": "male", "viewerPercentage": 60.0}]
    count = len(fake.queries)
    app.analytics("yt1")
    assert len(fake.queries) == count  # cached
    assert all(q["ids"] == "channel==MINE" and q["filters"] == "video==yt1" for q in fake.queries)
    with pytest.raises(PublishError, match="not found on"):
        app.analytics("other")


def test_analytics_unavailable_is_explained(project):
    def refuse():
        raise studio.AnalyticsUnavailable("run auth_tunnel.ps1 youtube")
    result = studio.Studio(analytics_factory=refuse).analytics_videos()
    assert result == {"available": False, "reason": "run auth_tunnel.ps1 youtube"}


def test_end_ratio_needs_the_end():
    assert studio.end_ratio([]) is None
    assert studio.end_ratio([{"elapsedVideoTimeRatio": 0.5, "audienceWatchRatio": 0.9}]) is None


# ------------------------------------------------------------------- video info
def test_platform_texts_say_what_differs_from_youtube():
    meta = {"title": "Shark", "description": "Lesson #4. Who won?\n\n#GTA6 #Shorts", "tags": ["gta"],
            "caption": "Lesson #4 🚲 Who won?", "hashtags": ["#GTA6", "#b", "#c", "#d", "#e"],
            "tiktok": {"extra_hashtags": ["#fyp"]}}
    youtube, tiktok = studio.platform_texts(meta, {})
    assert (youtube["platform"], youtube["title"], youtube["tags"]) == ("youtube", "Shark", ["gta"])
    assert youtube["body"] == "Lesson #4. Who won?" and youtube["hashtags"] == ["#GTA6", "#Shorts"]
    assert "differs" not in youtube
    assert tiktok["body"] == "Lesson #4 🚲 Who won?" and tiktok["dropped"] == ["#fyp"]
    assert tiktok["hashtags"] == ["#GTA6", "#b", "#c", "#d", "#e"]
    assert tiktok["differs"] == {"text": True, "hashtags": True}


@pytest.mark.parametrize("caption, hashtags, differs", [
    ("Be a hero", ["#B", "#a"], {"text": False, "hashtags": False}),  # order, case and line breaks aside
    ("Be a hero", ["#a"], {"text": False, "hashtags": True}),
    ("Be the hero", ["#a", "#b"], {"text": True, "hashtags": False}),
])
def test_platform_texts_compare_text_and_hashtags_apart(caption, hashtags, differs):
    meta = {"title": "Shark", "description": "Be a hero #a #b", "caption": caption, "hashtags": hashtags}
    assert studio.platform_texts(meta, {})[1]["differs"] == differs


def test_platform_texts_use_the_platform_values():
    meta = {"title": "Shark", "description": "d", "youtube": {"title": "Shark!", "description": "yt", "tags": ["x"]},
            "caption": "c", "instagram": {"caption": "ig"}}
    youtube, tiktok, instagram = studio.platform_texts(meta, {})
    assert (youtube["title"], youtube["text"], youtube["tags"]) == ("Shark!", "yt", ["x"])
    assert tiktok["text"] == "c" and instagram["text"] == "ig"


# ------------------------------------------------------------------ publish.json
def test_edit_json(project):
    app = studio.Studio()
    info = app.project(project.name)
    assert info["platforms"][1]["text"] == "Be a hero\n\n#a" and json.loads(info["json"])["title"] == "Shark"
    meta = json.loads(info["json"]) | {"title": "Shark 2"}
    assert app.update_project_json(project.name, {"json": json.dumps(meta), "version": info["version"]}) == {"changed": True}
    saved = json.loads((project / "publish.json").read_text(encoding="utf-8"))
    assert saved["title"] == "Shark 2" and saved["edited_on_server"]
    with pytest.raises(PublishError, match="changed since"):
        app.update_project_json(project.name, {"json": json.dumps(meta), "version": info["version"]})


@pytest.mark.parametrize("change, message", [
    ({"title": ""}, "title"),
    ({"hashtags": "#a"}, "hashtags"),
    ({"video": "../../../secrets/token.json"}, "video folder"),
    ({"thumbnail": "/etc/passwd"}, "video folder"),
    ({"tiktok": {"thumbnail": "../other/x.jpg"}}, "video folder"),
    ({"video": "output/missing.mp4"}, "not found"),
    ({"youtube": {"privacy": "everyone"}}, "privacy"),
    ({"schedule": "soon"}, "schedule"),
    ({"accounts": {"vimeo": "A"}}, "accounts"),
    ({"accounts": {"youtube": 3}}, "accounts"),
])
def test_edit_json_refused(project, change, message):
    app = studio.Studio()
    info = app.project(project.name)
    meta = json.loads(info["json"]) | change
    with pytest.raises(PublishError, match=message):
        app.update_project_json(project.name, {"json": json.dumps(meta), "version": info["version"]})
    assert (project / "publish.json").read_text(encoding="utf-8") == info["json"]


def test_edit_json_past_schedule_needs_confirmation(project):
    (project / "published.json").unlink()
    app = studio.Studio()
    info = app.project(project.name)
    body = {"json": json.dumps(json.loads(info["json"]) | {"schedule": "2020-01-01T10:00"}), "version": info["version"]}
    with pytest.raises(studio.NeedsConfirmation):
        app.update_project_json(project.name, body)
    assert app.update_project_json(project.name, body | {"confirm_past": True}) == {"changed": True}


# ----------------------------------------------------------------- server files
def test_byte_range():
    assert server.byte_range(None, 100) is None
    assert server.byte_range("bytes=0-", 100) == (0, 99)
    assert server.byte_range("bytes=10-19", 100) == (10, 19)
    assert server.byte_range("bytes=90-500", 100) == (90, 99)
    assert server.byte_range("bytes=-10", 100) == (90, 99)
    assert server.byte_range("bytes=0-1,5-6", 100) is None
    for bad in ("bytes=100-", "bytes=5-1", "bytes=-0"):
        with pytest.raises(ValueError):
            server.byte_range(bad, 100)


def test_media(web, project):
    (project / "output").mkdir()
    (project / "output" / "a.mp4").write_bytes(b"0123456789")
    path = f"/media/{project.name}/video"
    status, body, headers = web(path, SIGNED)
    assert status == 200 and body == "0123456789" and headers["Content-Type"] == "video/mp4"
    status, body, headers = web(path, SIGNED | {"Range": "bytes=2-4"})
    assert status == 206 and body == "234" and headers["Content-Range"] == "bytes 2-4/10"
    assert web(path, SIGNED | {"Range": "bytes=50-"})[0] == 416
    assert web(path)[0] == 403
    assert web(f"/media/{project.name}/thumbnail", SIGNED)[0] == 404
    assert web("/media/..%2F../video", SIGNED)[0] == 404
    data = json.loads(web("/api/dashboard", SIGNED)[1])
    assert data["videos"][0]["files"] == {"video": True, "thumbnail": False, "cover": True}


def test_cover_is_the_frame_kept_next_to_the_video(web, project):
    (project / "output").mkdir()
    (project / "output" / "a.mp4").write_bytes(b"not a real video")
    assert web(f"/media/{project.name}/cover", SIGNED)[0] == 404          # nothing taken yet, no ffmpeg here
    (project / "output" / "a.cover.jpg").write_bytes(b"jpeg")
    status, body, headers = web(f"/media/{project.name}/cover", SIGNED)
    assert status == 200 and body == "jpeg" and headers["Content-Type"] == "image/jpeg"
    meta = json.loads((project / "publish.json").read_text(encoding="utf-8")) | {"thumbnail": "output/t.png"}
    (project / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    (project / "output" / "t.png").write_bytes(b"png")
    status, body, headers = web(f"/media/{project.name}/cover", SIGNED)
    assert body == "png" and headers["Content-Type"] == "image/png"       # the chosen file wins


@pytest.mark.parametrize("name", ["../../secrets/token.json", "../other.mp4", "publish.json", None])
def test_media_stays_in_the_folder(project, name):
    (project.parent / "other.mp4").write_bytes(b"x")
    meta = json.loads((project / "publish.json").read_text(encoding="utf-8")) | {"video": name}
    (project / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(PublishError, match="No such file"):
        studio.Studio().media(project.name, "video")


def test_aspect_ratio():
    assert collect.aspect_ratio("405", "720") == 0.5625
    assert collect.aspect_ratio(1280, 720) == 1.7778
    assert collect.aspect_ratio(None, None) is None and collect.aspect_ratio(0, 720) is None


# ---------------------------------------------------------------------- version
def test_version(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.delenv("VS_RUNTIME", raising=False)
    info = server.version_info()
    assert info["version"] is None and info["commit"] is None and info["runtime"] == "python"
    (tmp_path / "VERSION").write_text("2.3.4\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    assert server.version_info()["version"] == "2.3.4"  # no build information yet
    (tmp_path / "tools" / "build.json").write_text(
        '{"version": "2.3.57", "commit": "abc1234", "built": "2026-11-29T19:00:00+01:00"}')
    monkeypatch.setenv("VS_RUNTIME", "docker")
    info = server.version_info()
    assert (info["version"], info["commit"], info["runtime"]) == ("2.3.57", "abc1234", "docker")


def test_version_needs_sign_in(web):
    assert web("/api/version")[0] == 403
    status, body, _ = web("/api/version", SIGNED)
    assert status == 200 and json.loads(body)["started"]


def test_shared_link_has_no_tracking():
    url = "https://www.tiktok.com/@someone/video/123?utm_campaign=tt4d_open_api&utm_source=clientkey"
    assert collect.clean_url(url) == "https://www.tiktok.com/@someone/video/123"
    assert collect.clean_url(None) is None


# ------------------------------------------------------------------ subscribers
class FakeChannel:
    def channels(self):
        return Resource(list=lambda **kw: {"items": [{"statistics": {
            "subscriberCount": "12", "videoCount": "3", "viewCount": "2100", "hiddenSubscriberCount": False}}]})


def test_youtube_subscribers_with_their_change(project, monkeypatch):
    counters = collect.youtube_account(FakeChannel())
    assert counters == {"followers": 12, "videos": 3, "views": 2100}
    history = [{"ts": "2026-11-28T10:00:00+00:00", "platform": "youtube", "id": "@account", "followers": 7}]
    state = collect.load_state() | {
        "collected_at": "2026-11-29T11:00:00+00:00", "accounts": {"youtube": counters}}
    history.append({"ts": state["collected_at"], "platform": "youtube", "id": "@account"} | counters)
    data = studio.build_dashboard(state, history, collect.local_videos(), NOW)
    assert data["accounts"]["youtube"]["followers"] == 12 and data["accounts"]["youtube"]["delta24"] == 5
    page = __import__("render").render(state | {"comments": []}, history)
    assert "YouTube subscribers" in page and ">12<" in page and "following" not in page


# --------------------------------------------------------------------- audience
class FakeAudience:
    def reports(self):
        def query(**kw):
            if kw["dimensions"] == "ageGroup,gender":
                raise RuntimeError("An internal error has occurred.")  # one report refused
            tables = {
                "day": (["day", "views", "subscribersGained", "subscribersLost"],
                        [["2026-11-26", 90, 0, 0], ["2026-11-25", 8, 1, 0]]),
                "video": (["video", "subscribersGained", "views"], [["yt1", 2, 90], ["zz", 0, 5]]),
                "country": (["country", "views", "subscribersGained"], [["FR", 50, 1]])}
            names, rows = tables[kw["dimensions"]]
            return {"columnHeaders": [{"name": n} for n in names], "rows": rows}
        return Resource(query=query)


def test_audience(project):
    yt = FakeYouTube()
    yt.subscriptions = lambda: Resource(list=lambda **kw: {"items": [{"subscriberSnippet": {"title": "Ana"}}]})
    result = studio.Studio(lambda: yt, analytics_factory=FakeAudience).audience()
    assert result["available"] and result["until"] == "2026-11-26"
    assert [d["day"] for d in result["changes"]] == ["2026-11-25"]
    assert result["videos"] == [{"title": "Shark", "gained": 2}]
    assert result["countries"][0]["country"] == "FR" and result["names"] == ["Ana"]
    assert result["viewers"] is None  # the refused report does not hide the others


def test_follower_history(project):
    state = collect.load_state() | {"accounts": {"tiktok": {"followers": 4}}}
    history = [{"ts": f"2026-11-2{d}T10:00:00+00:00", "platform": "tiktok", "id": "@account", "followers": n}
               for d, n in ((7, 1), (8, 4))]
    account = studio.build_dashboard(state, history, collect.local_videos(), NOW)["accounts"]["tiktok"]
    assert account["history"] == [1, 4] and account["since"].startswith("2026-11-27")


# ----------------------------------------------------------- figures per video
def test_tiktok_length_reaches_the_page(project, monkeypatch):
    import tiktok
    monkeypatch.setattr(tiktok, "api", lambda path, body=None, account=None: {"videos": [
        {"id": 7, "title": "Be a hero", "create_time": 1795000000, "share_url": "https://t/7?utm_source=k",
         "view_count": 5, "duration": 23, "width": 1080, "height": 1920}], "has_more": False})
    [video] = collect.tiktok_collect()
    assert video["duration"] == 23 and video["ratio"] == 0.5625 and video["url"] == "https://t/7"
    state = collect.load_state()
    state["videos"].append(video | {"folder": project.name})
    data = studio.build_dashboard(state, [], collect.local_videos(), NOW)
    row = next(r for r in data["videos"][0]["platforms"] if r["platform"] == "tiktok")
    assert row["duration"] == 23


def test_failed_call_keeps_the_subscribers(project, monkeypatch):
    class Refused(Exception):
        resp = type("Resp", (), {"status": 500})()
        reason = "Internal error encountered."

    def broken(*args, **kwargs):
        raise Refused("<HttpError 500 when requesting https://example.com/very/long/url>")
    state = collect.load_state() | {"accounts": {"youtube": {"followers": 2}}}
    collect.write_state(state)
    monkeypatch.setattr(collect, "youtube_collect", broken)
    monkeypatch.setattr(collect, "tiktok_collect", lambda account=None: [])
    monkeypatch.setattr(collect, "tiktok_account", lambda account=None: {"followers": 1, "following": 0, "likes": 0, "videos": 0})
    result = collect.collect()
    assert result["errors"] == ["YouTube: HTTP 500: Internal error encountered."]
    assert result["accounts"]["youtube"] == {"followers": 2, "stale": True}
    assert [line["platform"] for line in collect.load_history()] == ["tiktok"]


def test_quiz_of_a_project(tmp_path):
    from studio import read_quiz
    path = tmp_path / "quiz.md"
    assert read_quiz(path) is None
    path.write_text("# Quiz\n\n| Placer à | Question | Réponses |\n|---|---|---|\n"
                    "| 1:15 | Combien ? | 45° · **60°** · 90° |\n\n# Commentaire à épingler\n\nÀ toi !\n",
                    encoding="utf-8")
    quiz = read_quiz(path)
    assert quiz["comment"] == "À toi !"
    assert quiz["questions"] == [{"at": "1:15", "question": "Combien ?", "answers": [
        {"text": "45°", "right": False}, {"text": "60°", "right": True}, {"text": "90°", "right": False}]}]


def test_subtitle_tracks_of_a_project(tmp_path):
    from studio import subtitle_tracks
    (tmp_path / "output").mkdir()
    for name in ("a.srt", "a.de.srt", "a.en.srt", "a.old-version.srt", "b.fr.srt"):
        (tmp_path / "output" / name).write_text("1", encoding="utf-8")
    meta = {"video": "output/a.mp4", "language": "fr"}
    assert [code for code, _ in subtitle_tracks(tmp_path, meta)] == ["fr", "de", "en"]
    assert subtitle_tracks(tmp_path, {"video": "../a.mp4"}) == [] and subtitle_tracks(tmp_path, {}) == []


# ------------------------------------------------------------------- planning
def test_rows_say_when_they_go_out():
    at = "2026-12-01T10:00:00Z"
    assert studio.row_time("youtube", "scheduled", {}, {"publish_at": at}, {}) == at
    assert studio.row_time("youtube", "private", {}, {"published": at}, {}) is None  # waits for a date
    assert studio.row_time("youtube", "public", {}, {"published": at}, {}) == at
    assert studio.row_time("tiktok", "draft", {"uploadedAt": at}, None, {}) == at
    assert studio.row_time("youtube", "planned", None, None, {"schedule": at}).startswith("2026-12-01T10:00:00")
    assert studio.row_time("youtube", "none", None, None, {}) is None


def test_linked_videos():
    meta = {"description": "Lesson: https://youtu.be/T80H9zGCwQk\n", "caption": "https://youtu.be/T80H9zGCwQk",
            "youtube": {"description": "https://www.youtube.com/watch?v=Ocu033U-2hM"}}
    assert studio.linked_videos(meta) == ["T80H9zGCwQk", "Ocu033U-2hM"]


@pytest.fixture
def channel(project):
    """(studio, fake YouTube) on the project of one video."""
    yt = FakeYouTube()
    return studio.Studio(lambda: yt), yt


def test_release_time_is_moved_on_youtube(channel):
    app, api = channel
    app.update_video("yt1", {"publish_at": "2099-01-02T18:00:00+01:00"})
    status = api.calls[-1][1]["body"]["status"]
    assert (status["privacyStatus"], status["publishAt"]) == ("private", "2099-01-02T17:00:00Z")
    assert api.calls[-1][1]["part"] == "status"


def test_release_time_is_removed(channel):
    app, api = channel
    app.update_video("yt1", {"publish_at": ""})
    assert "publishAt" not in api.calls[-1][1]["body"]["status"]


@pytest.mark.parametrize("value, message", [("2020-01-01T10:00:00Z", "past"), ("2099-01-01T10:00", "time zone")])
def test_release_time_refused(channel, value, message):
    app, api = channel
    with pytest.raises(PublishError, match=message):
        app.update_video("yt1", {"publish_at": value})
    assert not api.calls


def test_only_a_private_video_is_scheduled(channel):
    app, api = channel
    with pytest.raises(PublishError, match="private"):
        app.update_video("yt1", {"privacy": "public", "publish_at": "2099-01-01T10:00:00Z"})
    assert not api.calls


def test_tags_are_sent_with_the_rest_of_the_snippet(channel):
    app, api = channel
    app.update_video("yt1", {"tags": "a, b c"})
    snippet = api.calls[-1][1]["body"]["snippet"]
    assert snippet["tags"] == ["a", "b c"] and snippet["title"] == "Old"


def test_a_change_made_in_studio_is_not_overwritten_silently(channel):
    app, api = channel
    changes = {"title": "Mine", "expected": {"title": "What the page showed"}}
    with pytest.raises(studio.NeedsConfirmation, match="title"):
        app.update_video("yt1", changes)
    assert not api.calls
    app.update_video("yt1", changes | {"overwrite": True})
    assert api.calls[-1][1]["body"]["snippet"]["title"] == "Mine"


def test_same_release_time_written_differently_is_not_a_change(channel):
    app, api = channel
    app.update_video("yt1", {"title": "New", "expected": {"publish_at": "2026-12-01T11:00:00+01:00"}})
    assert api.calls


def test_update_project_writes_where_the_platform_reads(channel):
    app, _ = channel
    folder = "2026-11-28_shark"
    path = collect.ROOT / "videos" / folder / "publish.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(meta | {"tiktok": {"mode": "inbox", "caption": "Own"}}), encoding="utf-8")
    app.update_project(folder, {"platform": "tiktok", "caption": "New own"})
    app.update_project(folder, {"platform": "youtube", "tags": "x, y", "title": "Common"})
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["tiktok"]["caption"] == "New own" and saved["caption"] == "Be a hero"
    assert saved["tags"] == ["x", "y"] and saved["title"] == "Common"
    assert app.project(folder)["edit"]["tiktok"]["caption"] == "New own"


def test_each_page_has_its_address_and_quota_is_served(web):
    for path in ("/videos", "/planning", "/comments", "/next", "/related"):
        status, body, _ = web(path + "?youtube=yt1", SIGNED)
        assert status == 200 and "app.js" in body, path
    assert web("/planning", None)[0] == 403  # the same sign-in as the home page
    status, body, _ = web("/api/quota", SIGNED)
    quota = json.loads(body)
    assert status == 200 and quota["limit"] == 10000 and "resets_at" in quota


# ------------------------------------------------ video removed from YouTube
def _gone(project, uploaded="2026-11-20T10:00:00+00:00"):
    """The video is no longer on the channel (its id is not in the reading)."""
    state = collect.load_state()
    state["videos"] = []
    collect.write_state(state)
    (project / "published.json").write_text(json.dumps({"youtube": {"id": "yt1", "uploadedAt": uploaded}}), encoding="utf-8")


def _log(project):
    return json.loads((project / "published.json").read_text(encoding="utf-8"))


def test_not_found_then_deleted(project):
    _gone(project)
    data = studio.build_dashboard(collect.load_state(), [], collect.local_videos(), NOW)
    assert data["videos"][0]["platforms"][0]["label"] == "Not found" and not data["videos"][0]["deleted"]
    studio.Studio().mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "delete"})
    assert _log(project)["youtube"]["deleted"] is True and _log(project)["youtube"]["id"] == "yt1"
    data = studio.build_dashboard(collect.load_state(), [], collect.local_videos(), NOW)
    assert data["videos"][0]["platforms"][0]["state"] == "deleted" and data["videos"][0]["deleted"]


def test_republish_removes_the_line(project):
    _gone(project)
    studio.Studio().mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "republish"})
    assert "youtube" not in _log(project)


def test_republish_past_date_asks_first(project):
    _gone(project)
    meta = json.loads((project / "publish.json").read_text(encoding="utf-8"))
    meta["schedule"] = "2020-01-01T10:00:00+00:00"
    (project / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(studio.NeedsConfirmation):
        studio.Studio().mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "republish"})
    assert "youtube" in _log(project)
    studio.Studio().mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "republish", "confirm_past": True})
    assert "youtube" not in _log(project)


def test_removed_refused_while_video_is_listed(project):
    with pytest.raises(PublishError, match="still on YouTube"):
        studio.Studio().mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "delete"})


def test_removed_refused_just_after_upload(project):
    _gone(project, uploaded=datetime.now(timezone.utc).isoformat())
    with pytest.raises(PublishError, match="few minutes"):
        studio.Studio().mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "delete"})


def test_removed_needs_write_right(project):
    _gone(project)
    app = studio.Studio()
    with app.using(None, None, lambda platform, account: False):
        with pytest.raises(PublishError, match="read only"):
            app.mark_publication("2026-11-28_shark", {"platform": "youtube", "action": "delete"})
