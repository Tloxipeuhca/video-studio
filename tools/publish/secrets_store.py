"""Storage for publishing secrets: gopass (recommended) or plain files in secrets/ (legacy).

The backend is chosen with VS_* settings (environment, otherwise the .env file — see settings.py
and docs/configuration.md):
  VS_SECRETS_BACKEND  gopass | files (default: files, folder secrets/) | broker (web container)
  VS_GOPASS_PREFIX    entry prefix, e.g. "vault-low/video-studio"
  VS_GOPASS_CMD       command used instead of "gopass" (e.g. a wrapper selecting the vault profile)

With gopass, each secret is a compact JSON document stored with "gopass cat":
  - read : gopass cat <key>  with stdin = /dev/null (otherwise gopass assumes a write)
  - write: gopass cat <key>  with the JSON on stdin (never on the command line)
Nothing is written to disk in clear text.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path

# Logical name (historically the file name in secrets/) -> gopass key under the prefix
KEYS = {
    "youtube.client_secret.json": "youtube/client_secret",
    "youtube.token.json": "youtube/token",
    "tiktok_app.json": "tiktok/app",
    "tiktok.token.json": "tiktok/token",
    "instagram.token.json": "instagram/token",
}
# Tokens exist once per account: "<name>@<account>" (see split_name). The application credentials
# (client_secret, tiktok_app) are shared by every account of a platform.
ACCOUNT_SECRETS = frozenset({"youtube.token.json", "tiktok.token.json", "instagram.token.json"})
DEFAULT_ACCOUNT = "default"  # the account that predates multi-account support: keeps the old keys
ACCOUNT_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")  # ends up in gopass keys and paths: nothing else
RESERVED_ACCOUNTS = frozenset({"default", "token", "app", "client_secret"})  # would clash with entries
# Secrets generated on the server itself: not copied from the PC, not needed to publish
SERVER_KEYS = {
    "web.proxy.json": "web/proxy",
}
DEFAULT_PREFIX = "video-studio"
MAX_MESSAGE = 256 * 1024  # one broker request or response
NOT_FOUND_HINTS = ("not in the password store", "not found", "does not exist", "no such",
                   "entry is not", "failed to retrieve")


class SecretError(Exception):
    """Secret storage error (the message never contains a secret value)."""


def valid_account(account: str) -> bool:
    return bool(ACCOUNT_RE.fullmatch(account)) and account not in RESERVED_ACCOUNTS


def scoped(name: str, account: str | None = None) -> str:
    """Logical name of a secret for an account: the default account keeps the plain name."""
    return name if account in (None, "", DEFAULT_ACCOUNT) else f"{name}@{account}"


def split_name(name: str) -> tuple[str, str | None]:
    """("youtube.token.json@ChannelA") -> ("youtube.token.json", "ChannelA"); no account -> None."""
    base, sep, account = name.partition("@")
    if not sep or account == DEFAULT_ACCOUNT:
        return base, None
    if base not in ACCOUNT_SECRETS or not valid_account(account):
        raise SecretError(f"Unknown secret: {name[:80]}")
    return base, account


class FileStore:
    """Legacy mode: one JSON file per secret in secrets/."""
    kind = "files"

    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, name: str) -> Path:
        name, account = split_name(name)
        if account:
            return self.root / "accounts" / account / name
        if name == "youtube.client_secret.json":  # file name as downloaded from Google Cloud
            files = sorted(self.root.glob("client_secret*.json"),
                           key=lambda f: f.stat().st_mtime, reverse=True)
            if files:
                return files[0]
        return self.root / name

    def get(self, name: str):
        path = self._path(name)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def put(self, name: str, data) -> None:
        base, account = split_name(name)
        path = self._path(name) if account else self.root / base
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    def describe(self) -> str:
        return f"files ({self.root})"


class GopassStore:
    """Secrets in gopass, under a prefix (vault mount + project folder)."""
    kind = "gopass"

    def __init__(self, prefix: str = DEFAULT_PREFIX, exe=None, timeout: int = 60):
        self.prefix = prefix.strip("/")
        if exe is None:
            found = shutil.which("gopass")
            if not found:
                raise SecretError("gopass not found in PATH.")
            exe = [found]
        self.exe = [exe] if isinstance(exe, (str, Path)) else list(exe)
        self.timeout = timeout

    def key(self, name: str) -> str:
        base, account = split_name(name)
        entry = KEYS.get(base) or SERVER_KEYS.get(base)
        if not entry:
            raise SecretError(f"Unknown secret: {name[:80]}")
        if account:  # youtube/token -> youtube/<account>/token
            folder, leaf = entry.rsplit("/", 1)
            entry = f"{folder}/{account}/{leaf}"
        return f"{self.prefix}/{entry}"

    def _run(self, args: list[str], payload: bytes | None = None):
        try:
            return subprocess.run(self.exe + args, capture_output=True, timeout=self.timeout,
                                  input=payload,
                                  stdin=subprocess.DEVNULL if payload is None else None)
        except subprocess.TimeoutExpired:
            raise SecretError(f"gopass {args[0]}: timed out after {self.timeout} s. "
                              "Vault locked, or waiting for a passphrase?") from None

    def get_raw(self, key: str):
        r = self._run(["cat", key])
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace").strip()
            if any(h in err.lower() for h in NOT_FOUND_HINTS):
                return None
            raise SecretError(f"gopass cat {key}: {err or f'exit code {r.returncode}'}")
        return r.stdout.decode("utf-8")

    def put_raw(self, key: str, text: str) -> None:
        r = self._run(["cat", key], payload=text.encode("utf-8"))
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace").strip()
            if "no owner key" in err.lower():
                err += ("\nWith an age passphrase-protected identity, gopass needs the passphrase again "
                        "30 h after it last cached the public key (see docs/server.md, troubleshooting).")
            raise SecretError(f"Cannot write gopass entry {key}: {err or f'exit code {r.returncode}'}")

    def remove_raw(self, key: str) -> None:
        self._run(["rm", "-f", key])

    def get(self, name: str):
        key = self.key(name)
        text = self.get_raw(key)
        if text is None or not text.strip():
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise SecretError(f"{key}: content is not JSON ({e.msg}, line {e.lineno}).") from None

    def put(self, name: str, data) -> None:
        self.put_raw(self.key(name), json.dumps(data, ensure_ascii=False, separators=(",", ":")))

    def describe(self) -> str:
        return f"gopass ({self.prefix})"


def broker_socket(root: Path, get=None) -> Path:
    if get is None:
        from settings import get
    return Path(get("VS_SECRETS_SOCKET") or Path(root) / "run" / "secrets.sock")


class BrokerStore:
    """Secrets asked to secrets_broker.py over a Unix socket (web container: no vault inside)."""
    kind = "broker"

    def __init__(self, path: Path, timeout: int = 90):
        self.path, self.timeout = Path(path), timeout

    def _ask(self, request: dict) -> dict:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(self.timeout)
                sock.connect(str(self.path))
                sock.sendall(json.dumps(request).encode("utf-8") + b"\n")
                with sock.makefile("rb") as stream:
                    response = json.loads(stream.readline(MAX_MESSAGE))
        except (OSError, AttributeError, ValueError) as e:  # AttributeError: no Unix sockets
            raise SecretError(f"Secret broker unreachable ({self.path}): {e}. "
                              "Is video-studio-secrets running on the host?") from None
        if not response.get("ok"):
            raise SecretError(response.get("error") or "Secret broker error.")
        return response

    def get(self, name: str):
        return self._ask({"op": "get", "name": name}).get("data")

    def put(self, name: str, data) -> None:
        self._ask({"op": "put", "name": name, "data": data})

    def describe(self) -> str:
        return f"secret broker ({self.path})"


def make_store(root: Path, get=None):
    """Builds the store from the configuration. get(name) -> value; settings.get by default."""
    if get is None:
        from settings import get
    backend = (get("VS_SECRETS_BACKEND") or "files").lower()
    if backend == "gopass":
        command = (get("VS_GOPASS_CMD") or "").split() or None
        return GopassStore(get("VS_GOPASS_PREFIX") or DEFAULT_PREFIX, exe=command)
    if backend == "files":
        return FileStore(Path(root) / "secrets")
    if backend == "broker":
        return BrokerStore(broker_socket(root, get))
    raise SecretError(f"Unknown VS_SECRETS_BACKEND: {backend!r} (expected gopass, files or broker)")
