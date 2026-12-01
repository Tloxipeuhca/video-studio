"""Web page of video-studio: videos, visibility, comments and edits, served on the publishing server.

    python tools/web/server.py                        # in the container (compose.yaml), behind the proxy
    .venv/bin/python tools/web/server.py --init       # once: creates the proxy secret
    .venv/bin/python tools/web/server.py --traefik    # prints the Traefik configuration to add
    python tools/web/server.py --dev                  # no authentication, 127.0.0.1 only

Authentication is done by the reverse proxy (Traefik). A request is accepted only if it carries the
secret header added by the proxy (nothing else on the network can call the page directly), and
  - public name (VS_WEB_HOST): a user name set by Authentik that is listed in VS_WEB_USERS;
  - local name (VS_WEB_LOCAL_HOST, optional): no sign-in, the proxy restricts it to the home network
    and marks the request "lan".
Settings (.env, see docs/web.md): VS_WEB_HOST, VS_WEB_LOCAL_HOST, VS_WEB_BIND, VS_WEB_PORT,
VS_WEB_USERS.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import secrets
import sys
import traceback
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from studio import NeedsConfirmation, Studio  # noqa: E402  (also sets the tools/ import paths)

from common import ROOT, PublishError, load_secret, log, read_json, save_secret  # noqa: E402
from settings import get  # noqa: E402

P = "web"
STATIC = Path(__file__).resolve().parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/performance.js": ("performance.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
SECRET_NAME = "web.proxy.json"
SECRET_HEADER = "X-VS-Proxy-Secret"
ACCESS_HEADER = "X-VS-Access"  # set by the proxy route: "sso" or "lan"
REQUEST_HEADER = "X-VS-Request"  # set by app.js: another site cannot add it without a CORS preflight
MAX_BODY = 64 * 1024
DEFAULT_PORT = 8235
CSP = ("default-src 'self'; img-src 'self' https://i.ytimg.com https://yt3.ggpht.com "
       "https://*.googleusercontent.com; frame-src https://www.youtube-nocookie.com "
       "https://www.tiktok.com; object-src 'none'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
MEDIA_ROUTE = r"/media/([^/]{1,200})/(video|thumbnail)"
CHUNK = 256 * 1024
STARTED = datetime.now(timezone.utc).isoformat(timespec="seconds")

ID = r"([A-Za-z0-9_.-]{1,128})"


def version_info() -> dict:
    """What is running: version and build written by deploy_linux.ps1 (without them, the major.minor of
    the VERSION file), and Docker or plain Python."""
    release = ROOT / "VERSION"
    try:
        build = read_json(ROOT / "tools" / "build.json", {}) or {}
    except ValueError:
        build = {}
    base = release.read_text(encoding="utf-8").strip() if release.exists() else None
    return {"version": build.get("version") or base,
            "commit": build.get("commit"), "built": build.get("built"),
            "runtime": os.environ.get("VS_RUNTIME") or "python", "started": STARTED}


ROUTES = [
    ("GET", r"/api/version", lambda s, q: version_info()),
    ("GET", r"/api/dashboard", lambda s, q: s.dashboard(q.get("refresh", "cached"))),
    ("GET", r"/api/youtube/analytics", lambda s, q: s.analytics_videos()),
    ("GET", r"/api/youtube/audience", lambda s, q: s.audience()),
    ("GET", r"/api/reports", lambda s, q: s.reports()),
    ("POST", r"/api/studio-figures/(youtube|tiktok)/([A-Za-z0-9_.-]{1,128})",
     lambda s, b, p, i: s.save_figures(p, i, b)),
    ("GET", rf"/api/youtube/videos/{ID}/analytics", lambda s, q, i: s.analytics(i)),
    ("GET", rf"/api/youtube/videos/{ID}/comments", lambda s, q, i: s.comments(i)),
    ("GET", rf"/api/youtube/videos/{ID}", lambda s, q, i: s.video(i)),
    ("GET", r"/api/projects/([^/]{1,200})", lambda s, q, f: s.project(f)),
    ("POST", rf"/api/youtube/videos/{ID}", lambda s, b, i: s.update_video(i, b)),
    ("POST", rf"/api/youtube/comments/{ID}/reply", lambda s, b, i: s.reply(i, b.get("text"))),
    ("POST", rf"/api/youtube/comments/{ID}/edit", lambda s, b, i: s.edit_comment(i, b.get("text"))),
    ("POST", rf"/api/youtube/comments/{ID}/delete", lambda s, b, i: s.delete_comment(i)),
    ("POST", r"/api/projects/([^/]{1,200})", lambda s, b, f: s.update_project(f, b)),
    ("POST", r"/api/projects/([^/]{1,200})/json", lambda s, b, f: s.update_project_json(f, b)),
]


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, last) byte asked by a Range header, None for the whole file.

    Raises ValueError if the range cannot be satisfied. Several ranges are answered in full.
    """
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:  # the last N bytes
        if int(last) == 0 or size == 0:
            raise ValueError("empty range")
        return max(size - int(last), 0), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        raise ValueError("range outside the file")
    return start, end


class Auth:
    def __init__(self, secret: str | None, users: str | None = None, host: str | None = None,
                 dev: bool = False, local_host: str | None = None):
        self.secret, self.dev, self.host = secret, dev, (host or "").lower()
        self.local_host = (local_host or "").lower()
        self.users = {u.strip().lower() for u in (users or "").split(",") if u.strip()}

    def check(self, headers) -> tuple[str | None, str]:
        """(user, "") if the request is accepted, otherwise (None, reason)."""
        if self.dev:
            name = (headers.get("Host") or "").rsplit(":", 1)[0]
            if name not in ("127.0.0.1", "localhost"):  # DNS rebinding
                return None, "Development mode: use http://127.0.0.1."
            return "dev", ""
        given = headers.get(SECRET_HEADER) or ""
        if not self.secret or not hmac.compare_digest(given.encode(), self.secret.encode()):
            return None, "This page is only reachable through its reverse proxy."
        if headers.get(ACCESS_HEADER) == "lan":
            name = (headers.get("Host") or "").rsplit(":", 1)[0].lower()
            if not self.local_host or name != self.local_host:
                return None, "Local access is not enabled for this name (VS_WEB_LOCAL_HOST)."
            return "lan", ""
        names = [headers.get("X-authentik-username"), headers.get("X-authentik-email")]
        names = [n for n in names if n]
        if not names:
            return None, "Not signed in: the Authentik middleware is missing on the proxy route."
        if not any(n.lower() in self.users for n in names):
            return None, f"Signed in as \"{names[0]}\", which is not listed in VS_WEB_USERS."
        return names[0], ""

    def same_origin(self, headers) -> bool:
        origin = headers.get("Origin")
        if not origin:
            return True
        url = urlparse(origin)
        if self.dev:
            return url.hostname in ("127.0.0.1", "localhost")
        return url.scheme == "https" and url.netloc.lower() in {self.host, self.local_host} - {""}


def make_handler(studio: Studio, auth: Auth):
    class Handler(BaseHTTPRequestHandler):
        server_version = "video-studio"
        sys_version = ""
        timeout = 60

        def log_message(self, *args):  # reads are not logged; changes are, with the user
            pass

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

        def do_GET(self):  # noqa: N802
            self._handle("GET")

        def do_POST(self):  # noqa: N802
            self._handle("POST")

        def _handle(self, method: str) -> None:
            url = urlparse(self.path)
            # read before any answer: closing a connection with unread data resets it
            raw = self._read_body() if method == "POST" else b""
            if method == "GET" and url.path == "/healthz":
                return self._send(200, b"ok\n", "text/plain")
            if method == "GET" and url.path == "/favicon.ico":
                return self._send(HTTPStatus.NO_CONTENT, b"", "image/x-icon")
            user, reason = auth.check(self.headers)
            if not user:
                if method == "GET" and url.path == "/":  # tells which name to add to VS_WEB_USERS
                    log(P, f"Refused: {reason}")
                return self._send(403, (reason + "\n").encode("utf-8"), "text/plain")
            media = re.fullmatch(MEDIA_ROUTE, url.path)
            if method == "GET" and media:
                return self._media(unquote(media.group(1)), media.group(2))
            if method == "GET" and url.path in FILES:
                name, content_type = FILES[url.path]
                return self._send(200, (STATIC / name).read_bytes(), content_type)
            for verb, pattern, action in ROUTES:
                match = re.fullmatch(pattern, url.path)
                if verb == method and match:
                    return self._run(method, url, raw, user, action, [unquote(g) for g in match.groups()])
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

        def _media(self, folder: str, kind: str) -> None:
            """A video or thumbnail of the project, in the byte range the player asks for."""
            try:
                path, content_type = studio.media(folder, kind)
                size = path.stat().st_size
                stream = path.open("rb")
            except (PublishError, OSError):
                return self._json(HTTPStatus.NOT_FOUND, {"error": "No such file on the server."})
            with stream:
                try:
                    asked = byte_range(self.headers.get("Range"), size)
                except ValueError:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                start, end = asked or (0, size - 1)
                try:
                    self.send_response(HTTPStatus.PARTIAL_CONTENT if asked else HTTPStatus.OK)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(end - start + 1))
                    self.send_header("Accept-Ranges", "bytes")
                    if asked:
                        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Cache-Control", "private, no-cache")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    stream.seek(start)
                    left = end - start + 1
                    while left > 0:
                        block = stream.read(min(CHUNK, left))
                        if not block:
                            break
                        self.wfile.write(block)
                        left -= len(block)
                except (ConnectionError, TimeoutError):
                    pass  # the player stopped or jumped elsewhere

        def _read_body(self) -> bytes | None:
            """None if the declared length is invalid or too large."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            return self.rfile.read(length) if 0 <= length <= MAX_BODY else None

        def _body(self, raw: bytes | None) -> dict | None:
            """JSON body of a change, or None once the refusal has been sent."""
            if (self.headers.get(REQUEST_HEADER) != "1" or not auth.same_origin(self.headers)
                    or (self.headers.get("Content-Type") or "").split(";")[0] != "application/json"):
                self._json(HTTPStatus.FORBIDDEN, {"error": "Request refused (cross-site protection)."})
                return None
            try:
                if raw is None:
                    raise ValueError
                data = json.loads(raw or b"{}")
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid request."})
                return None
            return data

        def _run(self, method: str, url, raw, user: str, action, args: list[str]) -> None:
            if method == "POST":
                payload = self._body(raw)
                if payload is None:
                    return
            else:
                payload = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                result = action(studio, payload, *args)
            except NeedsConfirmation as e:
                return self._json(HTTPStatus.CONFLICT, {"error": str(e), "confirm": True})
            except PublishError as e:
                log(P, f"{method} {url.path}: {e}")
                return self._json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                status = getattr(getattr(e, "resp", None), "status", None)
                if status:  # googleapiclient HttpError: its reason is meant to be shown
                    message = f"YouTube refused (HTTP {status}): {getattr(e, 'reason', '') or 'no detail'}"
                else:
                    message = "Internal error: see the server log."
                    traceback.print_exc()
                log(P, f"{method} {url.path}: {e}")
                return self._json(HTTPStatus.BAD_GATEWAY, {"error": message})
            if method == "POST":
                log(P, f"{user}: {url.path} done.")
            self._json(200, result)

    return Handler


# ------------------------------------------------------------------------ setup
def proxy_secret() -> str | None:
    data = load_secret(SECRET_NAME, required=False)
    return (data or {}).get("secret")


def init_secret() -> None:
    if proxy_secret():
        log(P, "Proxy secret already present.")
        return
    save_secret(SECRET_NAME, {"secret": secrets.token_urlsafe(32)})
    log(P, "Proxy secret created.")


def traefik_config(host: str, bind: str, port: int, secret: str, local_host: str = "") -> str:
    def headers(access: str) -> str:
        return f"""    video-studio-{access}:
      headers:
        customRequestHeaders:
          {SECRET_HEADER}: "{secret}"
          {ACCESS_HEADER}: "{access}"
"""

    routers = f"""    video-studio-ext:
      rule: "Host(`{host}`)"
      entryPoints:
        - websecure
      middlewares:
        - authentik@file
        - video-studio-sso
      service: video-studio-service
      tls:
        certResolver: cloudflare
"""
    middlewares = headers("sso")
    if local_host:
        routers += f"""
    # local name: no sign-in, home network only (needs a local certificate and a local DNS entry)
    video-studio-int:
      rule: "Host(`{local_host}`)"
      entryPoints:
        - websecure
      middlewares:
        - video-studio-lan-only
        - video-studio-lan
      service: video-studio-service
      tls: {{}}
"""
        middlewares += """
    video-studio-lan-only:
      ipAllowList:
        sourceRange:
          - "192.168.0.0/16"
          - "10.0.0.0/8"
          - "127.0.0.1/32"

""" + headers("lan")
    return f"""# Merge into the Traefik dynamic file (one "routers", "middlewares" and "services" key each)
http:
  routers:
{routers}
  middlewares:
{middlewares}
  services:
    video-studio-service:
      loadBalancer:
        servers:
          - url: "http://{bind}:{port}"
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="video-studio web page")
    ap.add_argument("--init", action="store_true", help="create the proxy secret if missing")
    ap.add_argument("--traefik", action="store_true", help="print the Traefik configuration (contains the secret)")
    ap.add_argument("--dev", action="store_true", help="no authentication, listens on 127.0.0.1 only")
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    bind = "127.0.0.1" if a.dev else get("VS_WEB_BIND", "127.0.0.1")
    port = a.port or int(get("VS_WEB_PORT", str(DEFAULT_PORT)))
    host = get("VS_WEB_HOST", "")
    local_host = get("VS_WEB_LOCAL_HOST", "")
    try:
        if a.init:
            init_secret()
            return 0
        secret = None if a.dev else proxy_secret()
        if not a.dev and not secret:
            raise PublishError("No proxy secret yet: run tools/web/server.py --init.")
        if not a.dev and not host:
            raise PublishError("VS_WEB_HOST is not set in .env (public name of the page, see docs/web.md).")
        if a.traefik:
            print(traefik_config(host, bind, port, secret, local_host))
            return 0
        auth = Auth(secret, get("VS_WEB_USERS"), host, dev=a.dev, local_host=local_host)
        if not a.dev and not auth.users:
            log(P, "VS_WEB_USERS is empty: every signed-in request is refused, the refusal shows the name.")
        server = ThreadingHTTPServer((bind, port), make_handler(Studio(), auth))
    except PublishError as e:
        log(P, f"ERROR: {e}")
        return 1
    except OSError as e:
        log(P, f"ERROR: cannot listen on {bind}:{port} ({e}).")
        return 1
    names = f" for https://{host}" + (f" and https://{local_host} (no sign-in)" if local_host else "")
    log(P, f"Listening on http://{bind}:{port}" + (" (development mode)" if a.dev else names))
    server.serve_forever()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.")
        raise SystemExit(130)
