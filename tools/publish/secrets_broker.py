"""Hands the web container the few secrets it needs, over a Unix socket. Runs on the host.

    .venv/bin/python tools/publish/secrets_broker.py        # systemd user service video-studio-secrets

The vault stays on the host: the container gets no gopass, no store and no identity, only this
socket (run/secrets.sock, mode 600), which accepts the names listed below and nothing else.
Protocol: one JSON line per connection, {"op": "get"|"put", "name": ..., "data": ...}, answered by
{"ok": true, "data": ...} or {"ok": false, "error": ...}.
"""
from __future__ import annotations

import json
import os
import socketserver
import sys
import threading
from pathlib import Path

from common import ROOT, PublishError, log
from secrets_store import MAX_MESSAGE, SecretError, broker_socket, make_store, split_name

P = "secrets"
# What the web page uses: nothing that allows a new authorization, and it can only rewrite tokens
READ = frozenset({"youtube.token.json", "tiktok_app.json", "tiktok.token.json", "web.proxy.json"})
WRITE = frozenset({"youtube.token.json", "tiktok.token.json"})
PLATFORM_OF = {"youtube.token.json": "youtube", "tiktok.token.json": "tiktok",
               "instagram.token.json": "instagram"}


def allowed_name(name, allowed: frozenset) -> bool:
    """A plain secret of the list, or its token for an account declared in .env (never an invented one)."""
    if not isinstance(name, str):
        return False
    try:
        base, account = split_name(name)
    except SecretError:
        return False
    if base not in allowed:
        return False
    if account is None:
        return True
    import accounts
    try:
        return base in PLATFORM_OF and accounts.find(PLATFORM_OF[base], account) is not None
    except PublishError as e:  # .env lists an invalid account: said in the log, refused to the caller
        log(P, f"Accounts of {PLATFORM_OF.get(base)} unreadable: {e}")
        return False


def answer(store, line: bytes, lock: threading.Lock) -> dict:
    """Response to one request. Never contains anything but the requested secret or an error."""
    try:
        request = json.loads(line)
        op, name = request["op"], request["name"]
        if op == "get" and allowed_name(name, READ):
            with lock:
                return {"ok": True, "data": store.get(name)}
        if op == "put" and allowed_name(name, WRITE) and isinstance(request.get("data"), dict) and request["data"]:
            with lock:
                store.put(name, request["data"])
            log(P, f"{name} updated.")
            return {"ok": True}
        log(P, f"Refused: {str(op)[:10]} {str(name)[:60]}")
        return {"ok": False, "error": "Request refused by the secret broker."}
    except SecretError as e:  # messages of the store never contain a secret value
        log(P, str(e))
        return {"ok": False, "error": str(e)}
    except (ValueError, KeyError, TypeError):
        return {"ok": False, "error": "Invalid request."}


def make_server(path: Path, store):
    lock = threading.Lock()  # one gopass at a time

    class Handler(socketserver.StreamRequestHandler):
        timeout = 90

        def handle(self):
            line = self.rfile.readline(MAX_MESSAGE)
            self.wfile.write(json.dumps(answer(store, line, lock)).encode("utf-8") + b"\n")

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.unlink(missing_ok=True)  # left by a previous run
    previous = os.umask(0o177)    # the socket is created with mode 600
    try:
        server = socketserver.ThreadingUnixStreamServer(str(path), Handler)
    finally:
        os.umask(previous)
    server.daemon_threads = True
    return server


def main() -> int:
    store = make_store(ROOT)
    if store.kind == "broker":
        log(P, "VS_SECRETS_BACKEND must be gopass or files on the host.")
        return 1
    path = broker_socket(ROOT)
    server = make_server(path, store)
    log(P, f"Listening on {path}, secrets from {store.describe()}.")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
