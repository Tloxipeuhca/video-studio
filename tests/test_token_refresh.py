"""Token refresh when the secret storage cannot be written (no network, fake Google modules)."""
import sys
from datetime import datetime, timedelta, timezone
from types import ModuleType, SimpleNamespace

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "tools" / "publish"))

import tiktok  # noqa: E402
import youtube  # noqa: E402
from common import PublishError  # noqa: E402


class Creds:
    valid, expired, refresh_token, scopes = False, True, "r", youtube.SCOPES
    refresh_error = None

    @classmethod
    def from_authorized_user_info(cls, info, scopes):
        creds = cls()
        creds.scopes = scopes
        return creds

    def refresh(self, request):
        if self.refresh_error:
            raise self.refresh_error

    def to_json(self):
        return "{}"


def _unwritable(name, data, account=None):
    raise PublishError("Cannot write gopass entry")


@pytest.fixture
def google(monkeypatch):
    """Replaces the Google libraries imported inside get_credentials."""
    def fail_flow(*args):
        raise AssertionError("authorization must not start")

    for name, attrs in {
        "google.auth.transport.requests": {"Request": object},
        "google.oauth2.credentials": {"Credentials": Creds},
        "google_auth_oauthlib.flow": {"InstalledAppFlow": SimpleNamespace(from_client_config=fail_flow)},
    }.items():
        module = ModuleType(name)
        module.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True, account=None: {"token": "t"})
    monkeypatch.setattr(youtube, "headless", lambda: True)
    monkeypatch.setattr(Creds, "refresh_error", None)


def test_youtube_continues_when_token_cannot_be_saved(google, monkeypatch):
    monkeypatch.setattr(youtube, "save_secret", _unwritable)
    assert isinstance(youtube.get_credentials(), Creds)


def test_youtube_headless_does_not_wait_for_authorization(google, monkeypatch):
    monkeypatch.setattr(Creds, "refresh_error", RuntimeError("invalid_grant"))
    with pytest.raises(PublishError, match="auth_tunnel"):
        youtube.get_credentials()


def test_tiktok_does_not_refresh_when_token_cannot_be_saved(monkeypatch):
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    token = {"access_token": "a", "refresh_token": "r", "expires_at": past, "refresh_expires_at": future}

    def no_network():
        raise AssertionError("refresh token must not be used")

    monkeypatch.setattr(tiktok, "load_secret", lambda name, required=True, account=None: token)
    monkeypatch.setattr(tiktok, "save_secret", _unwritable)
    monkeypatch.setattr(tiktok, "_requests", no_network)
    with pytest.raises(PublishError, match="Cannot write"):
        tiktok.get_token()


class ValidCreds(Creds):
    valid, expired = True, False


def _valid_token(monkeypatch, scopes):
    monkeypatch.setattr(sys.modules["google.oauth2.credentials"], "Credentials", ValidCreds)
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True, account=None: {"scopes": scopes})


def test_publishing_does_not_need_the_analytics_scope(google, monkeypatch):
    _valid_token(monkeypatch, youtube.SCOPES)
    assert youtube.get_credentials().scopes == youtube.SCOPES


def test_granted_analytics_scope_is_kept(google, monkeypatch):
    granted = youtube.SCOPES + [youtube.ANALYTICS_SCOPE]
    _valid_token(monkeypatch, granted)
    assert youtube.get_credentials().scopes == granted
    assert youtube.get_credentials(authorize=True).scopes == granted  # no new authorization


def test_authorizing_adds_the_analytics_scope(google, monkeypatch):
    _valid_token(monkeypatch, youtube.SCOPES)
    monkeypatch.setattr(youtube, "client_config", lambda: {})
    with pytest.raises(AssertionError, match="authorization must not start"):  # the flow is started
        youtube.get_credentials(authorize=True)


# ------------------------------------------------------------------ several accounts
def test_youtube_refresh_is_saved_in_the_account_and_keeps_its_channel(google, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    asked, saved = [], []
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True, account=None: asked.append(account) or {
        "token": "t", "channel_id": "UC1", "channel_title": "ChannelB Academy"})
    monkeypatch.setattr(youtube, "save_secret", lambda name, data, account=None: saved.append((data, account)))
    youtube.get_credentials(account="channelb")
    assert asked == ["ChannelB"] and saved[0][1] == "ChannelB"
    assert saved[0][0] == {"channel_id": "UC1", "channel_title": "ChannelB Academy"}  # recorded once, never lost


@pytest.fixture
def authorizing(google, monkeypatch):
    """A token that needs a new authorization, answered by a fake browser flow."""
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    stored = {"scopes": ["old"], "channel_id": "UC1", "channel_title": "ChannelB Academy"}
    saved = []
    flow = SimpleNamespace(run_local_server=lambda **kw: Creds())
    sys.modules["google_auth_oauthlib.flow"].InstalledAppFlow = SimpleNamespace(from_client_config=lambda *a: flow)
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True, account=None: stored)
    monkeypatch.setattr(youtube, "save_secret", lambda name, data, account=None: saved.append((data, account)))
    monkeypatch.setattr(youtube, "client_config", lambda: {})
    monkeypatch.setattr(youtube, "setup_auth_browser", lambda: None)
    monkeypatch.setattr(youtube, "free_port", lambda *a: 1)
    return saved


def test_authorizing_another_channel_under_a_name_is_refused(authorizing, monkeypatch):
    monkeypatch.setattr(youtube, "_channel_of", lambda creds: ("UC2", "Another channel"))
    with pytest.raises(PublishError, match="Nothing saved"):
        youtube.get_credentials(authorize=True, account="ChannelB")
    assert authorizing == []
    youtube.get_credentials(authorize=True, account="ChannelB", replace=True)  # on purpose
    assert authorizing[0][0]["channel_id"] == "UC2" and authorizing[0][1] == "ChannelB"


def test_authorizing_the_same_channel_again_is_accepted(authorizing, monkeypatch):
    monkeypatch.setattr(youtube, "_channel_of", lambda creds: ("UC1", "ChannelB Academy"))
    youtube.get_credentials(authorize=True, account="ChannelB")
    assert authorizing[0][0]["channel_id"] == "UC1"


def test_a_new_account_records_its_channel(authorizing, monkeypatch):
    monkeypatch.setattr(youtube, "load_secret", lambda *a, **k: None)
    monkeypatch.setattr(youtube, "_channel_of", lambda creds: ("UC9", "Brand new"))
    youtube.get_credentials(authorize=True, account="ChannelB")
    assert authorizing[0][0] == {"channel_id": "UC9", "channel_title": "Brand new"}
