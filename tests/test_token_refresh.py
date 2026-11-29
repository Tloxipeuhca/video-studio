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


def _unwritable(name, data):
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
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True: {"token": "t"})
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

    monkeypatch.setattr(tiktok, "load_secret", lambda name, required=True: token)
    monkeypatch.setattr(tiktok, "save_secret", _unwritable)
    monkeypatch.setattr(tiktok, "_requests", no_network)
    with pytest.raises(PublishError, match="Cannot write"):
        tiktok.get_token()


class ValidCreds(Creds):
    valid, expired = True, False


def _valid_token(monkeypatch, scopes):
    monkeypatch.setattr(sys.modules["google.oauth2.credentials"], "Credentials", ValidCreds)
    monkeypatch.setattr(youtube, "load_secret", lambda name, required=True: {"scopes": scopes})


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
