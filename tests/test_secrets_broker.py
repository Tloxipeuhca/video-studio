"""Secret broker of the web container: allowed names, protocol (Unix sockets: Linux only)."""
import json
import socket
import threading

import pytest

import secrets_broker
from secrets_store import BrokerStore, FileStore, SecretError, make_store

TOKEN = {"access_token": "a", "refresh_token": "r"}


def ask(store, **request):
    return secrets_broker.answer(store, json.dumps(request).encode(), threading.Lock())


def test_allowed_names(tmp_path):
    store = FileStore(tmp_path)
    assert ask(store, op="put", name="tiktok.token.json", data=TOKEN) == {"ok": True}
    assert ask(store, op="get", name="tiktok.token.json") == {"ok": True, "data": TOKEN}


@pytest.mark.parametrize("request_", [
    {"op": "get", "name": "youtube.client_secret.json"},
    {"op": "get", "name": "../../other"},
    {"op": "put", "name": "tiktok_app.json", "data": {"client_key": "x"}},
    {"op": "put", "name": "web.proxy.json", "data": {"secret": "x"}},
    {"op": "put", "name": "tiktok.token.json", "data": {}},
    {"op": "delete", "name": "tiktok.token.json"},
])
def test_refused(tmp_path, request_):
    (tmp_path / "youtube.client_secret.json").write_text('{"installed": 1}')
    response = ask(FileStore(tmp_path), **request_)
    assert not response["ok"] and "data" not in response
    assert sorted(p.name for p in tmp_path.iterdir()) == ["youtube.client_secret.json"]


def test_invalid_request(tmp_path):
    assert not secrets_broker.answer(FileStore(tmp_path), b"nonsense", threading.Lock())["ok"]


def test_backend_selection(tmp_path):
    store = make_store(tmp_path, {"VS_SECRETS_BACKEND": "broker"}.get)
    assert store.kind == "broker" and store.path == tmp_path / "run" / "secrets.sock"


def test_unreachable_broker(tmp_path):
    with pytest.raises(SecretError, match="unreachable"):
        BrokerStore(tmp_path / "absent.sock", timeout=2).get("tiktok.token.json")


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX") or __import__("sys").platform == "win32",
                    reason="Unix sockets")
def test_socket_roundtrip(tmp_path):
    import stat

    path = tmp_path / "run" / "s.sock"
    server = secrets_broker.make_server(path, FileStore(tmp_path))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        client = BrokerStore(path, timeout=5)
        assert client.get("tiktok.token.json") is None
        client.put("tiktok.token.json", TOKEN)
        assert client.get("tiktok.token.json") == TOKEN
        with pytest.raises(SecretError, match="refused"):
            client.get("youtube.client_secret.json")
    finally:
        server.shutdown()
        server.server_close()
