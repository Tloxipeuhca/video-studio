"""Accounts: names, secret keys per account, broker, rights per user (no network)."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "web"))

import accounts
import instagram
import secrets_broker
import tiktok
from access import DEV_USER, LAN_USER, Access
from common import PublishError
from secrets_store import FileStore, SecretError, scoped, split_name

import server  # noqa: E402

TOKEN = {"access_token": "a", "refresh_token": "r"}


def env(**values):
    return lambda name: values.get(name)


# ------------------------------------------------------------------ registry
def test_default_account_is_always_there():
    assert accounts.configured("youtube", env()) == ["default"]
    assert accounts.resolve("youtube", None, env()) == "default"
    assert accounts.resolve("youtube", "  ", env()) == "default"


def test_declared_accounts_and_case():
    get = env(VS_YOUTUBE_ACCOUNTS="ChannelA, Other ,channela")
    assert accounts.configured("youtube", get) == ["default", "ChannelA", "Other"]
    assert accounts.resolve("youtube", "channela", get) == "ChannelA"
    assert accounts.configured("tiktok", get) == ["default"]  # per platform


def test_unknown_account_refused():
    with pytest.raises(accounts.AccountError, match="Unknown youtube account"):
        accounts.resolve("youtube", "Nope", env(VS_YOUTUBE_ACCOUNTS="ChannelA"))


@pytest.mark.parametrize("bad", ["../x", "a b", "a/b", "token", "app", "x" * 41, "é"])
def test_invalid_names_in_configuration(bad):
    with pytest.raises(accounts.AccountError, match="invalid account name"):
        accounts.configured("youtube", env(VS_YOUTUBE_ACCOUNTS=f"Good,{bad}"))


def test_configurable_default():
    get = env(VS_YOUTUBE_ACCOUNTS="ChannelA", VS_DEFAULT_ACCOUNT_YOUTUBE="channela")
    assert accounts.resolve("youtube", None, get) == "ChannelA"
    assert accounts.resolve("youtube", "default", get) == "default"
    with pytest.raises(accounts.AccountError):
        accounts.default_account("youtube", env(VS_DEFAULT_ACCOUNT_YOUTUBE="Ghost"))


# ------------------------------------------------------------ secret storage
def test_default_account_keeps_the_old_names(fake_gopass):
    assert scoped("youtube.token.json", "default") == "youtube.token.json"
    assert scoped("youtube.token.json", None) == "youtube.token.json"
    assert fake_gopass.key("youtube.token.json") == "coffre/test/youtube/token"
    assert fake_gopass.key(scoped("youtube.token.json", "default")) == "coffre/test/youtube/token"


def test_gopass_key_per_account(fake_gopass):
    assert fake_gopass.key("youtube.token.json@ChannelA") == "coffre/test/youtube/ChannelA/token"
    assert fake_gopass.key("instagram.token.json@ChannelA") == "coffre/test/instagram/ChannelA/token"


def test_accounts_do_not_share_tokens(fake_gopass):
    fake_gopass.put("tiktok.token.json", TOKEN)
    fake_gopass.put("tiktok.token.json@ChannelA", {"access_token": "other"})
    assert fake_gopass.get("tiktok.token.json") == TOKEN
    assert fake_gopass.get("tiktok.token.json@ChannelA") == {"access_token": "other"}
    assert fake_gopass.get("tiktok.token.json@Another") is None


def test_files_per_account(tmp_path):
    store = FileStore(tmp_path)
    store.put("youtube.token.json@ChannelA", TOKEN)
    assert (tmp_path / "accounts" / "ChannelA" / "youtube.token.json").exists()
    assert store.get("youtube.token.json") is None
    assert store.get("youtube.token.json@ChannelA") == TOKEN


@pytest.mark.parametrize("name", [
    "youtube.token.json@../../x", "youtube.token.json@a/b", "youtube.token.json@token",
    "youtube.client_secret.json@ChannelA", "tiktok_app.json@ChannelA", "web.proxy.json@ChannelA",
    "youtube.token.json@", "nope.json@ChannelA"])
def test_invalid_secret_names(name, tmp_path, fake_gopass):
    with pytest.raises(SecretError):
        split_name(name)
    with pytest.raises(SecretError):
        FileStore(tmp_path).get(name)
    with pytest.raises(SecretError):
        fake_gopass.get(name)


# -------------------------------------------------------------------- broker
def ask(store, **request):
    return secrets_broker.answer(store, json.dumps(request).encode(), threading.Lock())


def test_broker_only_serves_declared_accounts(tmp_path, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelA")
    store = FileStore(tmp_path)
    assert ask(store, op="put", name="youtube.token.json@ChannelA", data=TOKEN) == {"ok": True}
    assert ask(store, op="get", name="youtube.token.json@ChannelA") == {"ok": True, "data": TOKEN}
    assert ask(store, op="get", name="youtube.token.json@channela")["ok"]  # case as typed on the page
    for name in ("youtube.token.json@Invented", "tiktok.token.json@ChannelA", "youtube.token.json@../x",
                 "tiktok_app.json@ChannelA"):
        assert not ask(store, op="get", name=name)["ok"], name
        assert not ask(store, op="put", name=name, data=TOKEN)["ok"], name
    assert not (tmp_path / "accounts" / "Invented").exists()


# ------------------------------------------------------- the account is checked
def test_instagram_refuses_another_account_behind_a_name(monkeypatch):
    saved = {}
    monkeypatch.setattr(instagram, "_identify", lambda t: {"mode": "unified", "user_id": "2", "username": "new"})
    monkeypatch.setattr(instagram, "load_secret", lambda *a, **k: {"user_id": "1", "username": "old"})
    monkeypatch.setattr(instagram, "save_secret", lambda name, data, account=None: saved.update(data))
    with pytest.raises(PublishError, match="Nothing saved"):
        instagram.set_token("tok")
    assert not saved
    assert instagram.set_token("tok", replace=True)["user_id"] == "2" and saved["user_id"] == "2"


def test_tiktok_token_of_an_account_has_its_own_lock_and_key(monkeypatch):
    monkeypatch.setenv("VS_TIKTOK_ACCOUNTS", "ChannelA")
    seen = []
    monkeypatch.setattr(tiktok, "load_secret", lambda name, required=True, account=None: seen.append(account) or {
        "access_token": "a", "expires_at": "2999-01-01T00:00:00+00:00"})
    assert tiktok.get_token("channela") == "a"
    assert seen == ["ChannelA"]
    with pytest.raises(PublishError, match="Unknown tiktok account"):
        tiktok.get_token("Ghost")


# --------------------------------------------------------------------- rights
RULES = "alice:*; bob:youtube=ChannelA,tiktok=ChannelA:read ;carol:youtube=*;bob:instagram=Main"


def test_rules():
    a = Access(RULES)
    assert a.can("alice", "youtube", "x", write=True)
    assert a.can("bob", "youtube", "channela") and not a.can("bob", "youtube", "ChannelA", write=True)
    assert not a.can("bob", "youtube", "default") and not a.can("bob", "tiktok", "default")
    assert a.can("bob", "instagram", "Main", write=True)  # another entry of the same user
    assert a.can("carol", "youtube", "anything", write=True) and not a.can("carol", "tiktok", "anything")
    assert a.can("someone-unnamed", "youtube", "default", write=True)  # not named: unrestricted
    assert a.can(LAN_USER, "youtube", "default") and not a.can(LAN_USER, "youtube", "default", write=True)
    assert a.can(DEV_USER, "youtube", "x", write=True)
    # a signed-in user who happens to be called "dev" or "lan" is an ordinary user
    r = Access("dev:youtube=A:read;lan:youtube=A")
    assert not r.can("dev", "youtube", "B") and not r.can("dev", "youtube", "A", write=True)
    assert r.can("lan", "youtube", "A", write=True)


def test_no_rules_changes_nothing():
    a = Access("")
    assert not a.restricted
    assert all(a.can(u, "youtube", "x", write=True) for u in ("alice", LAN_USER, DEV_USER))


@pytest.mark.parametrize("bad", ["alice", "alice:", "alice:youtube", "alice:youtube=", "alice:vimeo=x",
                                 "alice:*:write", ":*"])
def test_invalid_rules_stop_the_server(bad):
    with pytest.raises(PublishError, match="VS_WEB_ACCESS"):
        Access(bad)


# -------------------------------------------------------------- server checks
def check(access, method, path, user, query=None, **headers):
    """The Request of the call, or (status, message) if it is refused."""
    try:
        return server.resolve_request(Access(access), headers, query or {}, method, path, user)
    except server.Refused as e:
        return e.status, e.message


def test_rights_are_checked_on_every_platform_route(monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelA")
    rules = "bob:youtube=ChannelA:read"
    ok = check(rules, "GET", "/api/youtube/audience", "bob", **{"X-VS-Account-youtube": "channela"})
    assert ok.scope["youtube"] == "ChannelA" and ok.readable == {"youtube"}
    # the query does the same as the header (the page of a channel, a media link)
    assert check(rules, "GET", "/api/youtube/audience", "bob", {"youtube": "ChannelA"}).scope["youtube"] == "ChannelA"
    # no right on the default account
    assert check(rules, "GET", "/api/youtube/audience", "bob") == (403, server.DENIED)
    # unknown account and account without right: same answer
    unknown = check(rules, "GET", "/api/youtube/audience", "bob", **{"X-VS-Account-youtube": "Ghost"})
    refused = check(rules, "GET", "/api/youtube/audience", "bob", **{"X-VS-Account-youtube": "default"})
    assert unknown == refused == (403, server.DENIED)
    # read only: no change, whatever the route
    for path in ("/api/youtube/videos/abc", "/api/youtube/comments/c1/reply", "/api/youtube/comments/c1/delete"):
        assert check(rules, "POST", path, "bob", **{"X-VS-Account-youtube": "ChannelA"}) == (403, server.DENIED)
    assert check(rules, "POST", "/api/studio-figures/tiktok/1", "bob") == (403, server.DENIED)
    # a youtube right gives nothing on another platform
    assert check(rules, "GET", "/api/tiktok/x", "bob") == (403, server.DENIED)


def test_other_routes_only_leave_out_what_is_not_readable(monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelA")
    req = check("bob:youtube=ChannelA,tiktok=default:read", "GET", "/api/dashboard", "bob",
                {"youtube": "ChannelA"})
    assert req.scope["youtube"] == "ChannelA" and req.readable == {"youtube", "tiktok"}
    # an account he may not see is left out, not refused (the page then shows nothing of it)
    assert check("bob:tiktok=default", "GET", "/api/dashboard", "bob", {"youtube": "ChannelA"}).readable == {"tiktok"}
    assert check("bob:tiktok=default", "GET", "/api/reports", "bob", {"youtube": "Ghost"}) == (403, server.DENIED)


def test_unrestricted_user_and_default_account_pass():
    for method, path in (("GET", "/api/youtube/audience"), ("POST", "/api/youtube/videos/abc"),
                         ("GET", "/api/dashboard"), ("POST", "/api/projects/x")):
        req = check("bob:youtube=*", method, path, "bob")
        assert isinstance(req, server.Request) and req.scope["youtube"] == "default"
    assert isinstance(check("", "POST", "/api/youtube/videos/abc", "alice"), server.Request)


def test_projects_need_a_write_right_on_an_account_of_the_scope(monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelA")
    assert check("bob:youtube=*:read", "POST", "/api/projects/x", "bob") == (403, server.DENIED)
    assert isinstance(check("bob:youtube=*:read", "GET", "/api/projects/x", "bob"), server.Request)
    assert isinstance(check("bob:youtube=*", "POST", "/api/projects/x", "bob"), server.Request)
    # a right on another account does not count: the project is looked at through the account of the page
    assert check("bob:youtube=ChannelA", "POST", "/api/projects/x", "bob", {"youtube": "default"}) == (403, server.DENIED)
    assert isinstance(check("bob:youtube=ChannelA", "POST", "/api/projects/x", "bob", {"youtube": "ChannelA"}),
                      server.Request)
    assert check("bob:youtube=*", "POST", "/api/projects/x", LAN_USER)[0] == 403
    assert isinstance(check("", "POST", "/api/projects/x", LAN_USER), server.Request)  # nothing configured: as before


def test_dashboard_without_a_platform():
    data = {"videos": [
        {"folder": "a", "youtube_id": "y1", "platforms": [{"platform": "youtube"}, {"platform": "tiktok"}]},
        {"folder": None, "youtube_id": "y2", "platforms": [{"platform": "youtube"}]},
        {"folder": "b", "youtube_id": None, "platforms": []}],
        "totals": {"youtube": {}, "tiktok": {}}, "accounts": {"youtube": {}, "tiktok": {}},
        "errors": ["YouTube: quota", "TikTok: scope"], "pending": [{"id": 1}], "comments_total": 4}
    assert server.filter_dashboard(data, {"youtube", "tiktok", "instagram"}) is data
    out = server.filter_dashboard(data, {"tiktok", "instagram"})
    assert [i["folder"] for i in out["videos"]] == ["a", "b"]
    assert out["videos"][0]["platforms"] == [{"platform": "tiktok"}] and out["videos"][0]["youtube_id"] is None
    assert list(out["totals"]) == list(out["accounts"]) == ["tiktok"]
    assert out["errors"] == ["TikTok: scope"] and out["pending"] == [] and out["comments_total"] == 0
    assert data["pending"] == [{"id": 1}]  # the original is left alone


def test_auth_gives_the_listed_name():
    auth = server.Auth("s", "bob", "h")
    headers = {"X-VS-Proxy-Secret": "s", "X-authentik-username": "Zed", "X-authentik-email": "bob"}
    assert auth.check(headers) == ("bob", "")


# ------------------------------------------------- publishing on several accounts
import run  # noqa: E402
import notify  # noqa: E402
from common import entry_key, load_meta, published_entry, record, count_failure, gave_up, clear_failures  # noqa: E402


@pytest.fixture
def video(tmp_path):
    d = tmp_path / "videos" / "2026-12-01_test"
    (d / "output").mkdir(parents=True)
    (d / "output" / "clip.mp4").write_bytes(b"x")
    meta = {"video": "output/clip.mp4", "title": "t", "schedule": "2020-01-01T00:00",
            "accounts": {"youtube": ["ChannelB", "Other"]}}
    (d / "publish.json").write_text(json.dumps(meta), encoding="utf-8")
    return d / "output" / "clip.mp4"


def test_keys_keep_the_old_format_for_the_default_account():
    assert entry_key("youtube") == entry_key("youtube", "default") == "youtube"
    assert entry_key("youtube", "ChannelB") == "youtube@ChannelB"


def test_logs_are_kept_per_account(video):
    record(video, "youtube", {"id": "a"})
    record(video, "youtube", {"id": "b"}, "ChannelB")
    assert published_entry(video, "youtube")["id"] == "a"
    assert "account" not in published_entry(video, "youtube")
    assert published_entry(video, "youtube", "ChannelB") == {
        "id": "b", "account": "ChannelB", "uploadedAt": published_entry(video, "youtube", "ChannelB")["uploadedAt"]}
    assert published_entry(video, "youtube", "Other") is None
    meta = load_meta(video)
    count_failure(video, meta, "youtube", "boom", "ChannelB")
    assert gave_up(video, meta, "youtube") is None
    for _ in range(11):
        count_failure(video, meta, "youtube", "boom", "ChannelB")
    assert gave_up(video, meta, "youtube", "ChannelB") == "boom" and gave_up(video, meta, "youtube") is None
    clear_failures(video, "youtube", "ChannelB")
    assert gave_up(video, meta, "youtube", "ChannelB") is None


def test_targets_priority(monkeypatch):
    get = env(VS_YOUTUBE_ACCOUNTS="ChannelB,Other", VS_TIKTOK_ACCOUNTS="ChannelB")
    meta = {"accounts": {"youtube": "ChannelB", "tiktok": ["default", "ChannelB"]}}
    assert accounts.targets(meta, ["youtube", "tiktok"], None, get) == [
        ("youtube", "ChannelB"), ("tiktok", "default"), ("tiktok", "ChannelB")]
    assert accounts.targets(meta, ["youtube"], {"youtube": ["other"]}, get) == [("youtube", "Other")]
    assert accounts.targets({}, ["youtube", "instagram"], None, get) == [("youtube", "default"),
                                                                      ("instagram", "default")]
    assert accounts.parse_override(["youtube=A,tiktok=B", "youtube=C"]) == {"youtube": ["A", "C"], "tiktok": ["B"]}


@pytest.mark.parametrize("bad", ["x", {"vimeo": "A"}, {"youtube": 3}, {"youtube": []}, {"youtube": [""]}])
def test_bad_accounts_field(bad):
    with pytest.raises(accounts.AccountError):
        accounts.meta_accounts({"accounts": bad})
    with pytest.raises(accounts.AccountError):
        accounts.parse_override(["vimeo=A"])


def test_run_publishes_once_per_account(video, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr(notify, "after_run", lambda *a, **k: calls.append(a))
    calls, seen = [], []

    def publish(v, meta, private=False, dry_run=False, account=None):
        seen.append(account)
        if account == "Other":
            raise PublishError("quota")
        return {"id": f"id-{account}", "url": f"https://y/{account}"}

    monkeypatch.setitem(run.PUBLISHERS, "youtube", publish)
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube"])
    assert run.main() == 1  # Other failed
    assert seen == ["ChannelB", "Other"]
    assert published_entry(video, "youtube", "ChannelB")["id"] == "id-ChannelB"
    assert published_entry(video, "youtube") is None and published_entry(video, "youtube", "Other") is None
    _, _, platforms, results, errors = calls[0][:5]
    assert platforms == ["youtube@ChannelB", "youtube@Other"]
    assert list(results) == ["youtube@ChannelB"] and errors == {"youtube@Other": "quota"}
    seen.clear()
    assert run.main() == 1 and seen == ["Other"]  # ChannelB is not published again


def test_run_account_option_and_unknown_account(video, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr(notify, "after_run", lambda *a, **k: None)
    seen = []
    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda v, m, **k: seen.append(k["account"]) or {"id": "x"})
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube", "--account", "youtube=other"])
    assert run.main() == 0 and seen == ["Other"]
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube", "--account", "youtube=Ghost",
                                     "--force"])
    assert run.main() == 1 and seen == ["Other"]  # refused before publishing anything
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube", "--account", "tiktok=A"])
    with pytest.raises(SystemExit):
        run.main()


def test_due_follows_the_accounts_of_the_video(video, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    assert run._due(video, ["youtube"])
    record(video, "youtube", {"id": "a"}, "ChannelB")
    assert run._due(video, ["youtube"])  # Other is still waiting
    record(video, "youtube", {"id": "b"}, "Other")
    assert not run._due(video, ["youtube"])


def test_mail_names_the_account(video):
    mail = notify.build(video, load_meta(video), {"youtube@ChannelB": {"id": "a", "url": "https://y/a"}},
                        {"youtube@Other": "quota"}, ["youtube@ChannelB", "youtube@Other", "tiktok"], test=True)
    assert mail["subject"].startswith("[TEST] ÉCHEC YouTube (Other) · Publié YouTube (ChannelB)")
    assert mail["text"].index("YouTube (ChannelB)") < mail["text"].index("YouTube (Other)") < mail["text"].index("TikTok")


def test_tiktok_pending_is_per_account(video):
    assert tiktok._pending_path(video, "default").name == "pending.json"
    assert tiktok._pending_path(video, "ChannelB").name == "pending.ChannelB.json"


# -------------------------------------------------- the channel is checked before an upload
class Channels:
    def __init__(self, channel_id):
        self.channel_id, self.calls = channel_id, 0

    def channels(self):
        return self

    def list(self, **kwargs):
        self.calls += 1
        return self

    def execute(self):
        return {"items": [{"id": self.channel_id}]}


def test_publishing_checks_the_channel_behind_the_token(monkeypatch):
    import youtube
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True, account=None: {"channel_id": "UC1"})
    youtube._check_channel(Channels("UC1"), "ChannelB")
    with pytest.raises(PublishError, match="no longer gives its channel"):
        youtube._check_channel(Channels("UC2"), "ChannelB")
    # a token authorized before accounts existed has nothing recorded: no call, nothing refused
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True, account=None: {"token": "t"})
    old = Channels("UC2")
    youtube._check_channel(old, "default")
    assert old.calls == 0


def test_a_new_default_account_does_not_resend_old_videos(video, monkeypatch):
    """VS_DEFAULT_ACCOUNT_YOUTUBE changed: a video published before, naming no account, counts as published."""
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    monkeypatch.setenv("VS_DEFAULT_ACCOUNT_YOUTUBE", "ChannelB")
    record(video, "youtube", {"id": "old"})                      # written under the old plain key
    assert run._published(video, {}, "youtube", "ChannelB")["id"] == "old"
    named = {"accounts": {"youtube": "ChannelB"}}                # naming the account sends it
    assert run._published(video, named, "youtube", "ChannelB") is None
    assert run._published(video, {}, "youtube", "ChannelB", {"youtube": ["ChannelB"]}) is None  # --account too
    assert run._published(video, {}, "youtube", "default")["id"] == "old"


def test_broker_with_an_invalid_account_list_refuses_and_keeps_serving(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "bad name!")
    store = FileStore(tmp_path)
    assert ask(store, op="put", name="youtube.token.json", data=TOKEN) == {"ok": True}  # plain names still work
    assert not ask(store, op="get", name="youtube.token.json@ChannelA")["ok"]


def _plain_video(tmp_path):
    d = tmp_path / "videos" / "2026-12-02_plain"
    (d / "output").mkdir(parents=True)
    (d / "output" / "clip.mp4").write_bytes(b"x")
    (d / "publish.json").write_text(json.dumps({"video": "output/clip.mp4", "title": "t"}), encoding="utf-8")
    return d / "output" / "clip.mp4"


def test_several_accounts_and_none_chosen_is_refused(tmp_path, monkeypatch):
    video = _plain_video(tmp_path)
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr(notify, "after_run", lambda *a, **k: None)
    seen = []
    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda v, m, **k: seen.append(k["account"]) or {"id": "x"})
    monkeypatch.setattr("sys.stdin", type("NoTty", (), {"isatty": lambda self: False})())
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube"])
    assert run.main() == 1 and seen == []                       # asked formally, nobody to answer
    assert run._due(video, ["youtube"]) is False                  # the timer skips it
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube", "--account", "youtube=ChannelB"])
    assert run.main() == 0 and seen == ["ChannelB"]            # named on the command line


def test_a_person_is_asked_which_account(tmp_path, monkeypatch):
    video = _plain_video(tmp_path)
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr(notify, "after_run", lambda *a, **k: None)
    seen = []
    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda v, m, **k: seen.append(k["account"]) or {"id": k["account"]})
    monkeypatch.setattr("sys.stdin", type("Tty", (), {"isatty": lambda self: True})())
    answers = iter(["9", "2,3"])                                # an invalid answer, then two accounts
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube"])
    assert run.main() == 0 and seen == ["ChannelB", "Other"]


def test_a_single_account_needs_no_question(tmp_path, monkeypatch):
    video = _plain_video(tmp_path)                              # nothing declared: only "default"
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr(notify, "after_run", lambda *a, **k: None)
    seen = []
    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda v, m, **k: seen.append(k["account"]) or {"id": "x"})
    monkeypatch.setattr("sys.stdin", type("NoTty", (), {"isatty": lambda self: False})())
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube"])
    assert run.main() == 0 and seen == ["default"]
    assert accounts.unchosen({}, ["youtube"]) == []
    assert accounts.unchosen({"accounts": {"youtube": "A"}}, ["youtube"], None, env(VS_YOUTUBE_ACCOUNTS="A,B")) == []
    assert accounts.unchosen({}, ["youtube"], None, env(VS_YOUTUBE_ACCOUNTS="A")) == ["youtube"]


def test_the_timer_uses_the_default_account_set_on_purpose(tmp_path, monkeypatch):
    """VS_DEFAULT_ACCOUNT_YOUTUBE in .env is the formal choice for unattended runs; a person is still asked."""
    video = _plain_video(tmp_path)
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    meta = json.loads((video.parent.parent / "publish.json").read_text(encoding="utf-8"))
    assert accounts.unchosen(meta, ["youtube"], unattended=True) == ["youtube"]       # nothing set: refused
    monkeypatch.setenv("VS_DEFAULT_ACCOUNT_YOUTUBE", "default")
    assert accounts.unchosen(meta, ["youtube"], unattended=True) == []                # set: it is the choice
    assert accounts.unchosen(meta, ["youtube"]) == ["youtube"]                        # a person is still asked
    monkeypatch.setattr(run, "lock_path", lambda name: video.parent / name)
    monkeypatch.setattr(notify, "after_run", lambda *a, **k: None)
    seen = []
    monkeypatch.setitem(run.PUBLISHERS, "youtube", lambda v, m, **k: seen.append(k["account"]) or {"id": "x"})
    monkeypatch.setattr("sys.stdin", type("NoTty", (), {"isatty": lambda self: False})())
    monkeypatch.setattr("sys.argv", ["run.py", str(video), "--platforms", "youtube"])
    assert run.main() == 0 and seen == ["default"]
