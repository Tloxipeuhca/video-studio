"""YouTube publishing with the YouTube Data API v3.

    python tools/publish/youtube.py --auth-only
    python tools/publish/youtube.py VIDEO.mp4 [--privacy private] [--publish-at ISO] [--dry-run] [--force]
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import accounts
from common import (video_for, PublishError, die, headless, load_meta, load_secret, log, platform_meta,
                    published_entry, record, resolve_cover, save_secret, LOOPBACK, free_port,
                    setup_auth_browser)

P = "youtube"
CLIENT_NAME = "youtube.client_secret.json"  # gopass: youtube/client_secret ; files: secrets/client_secret*.json
TOKEN_NAME = "youtube.token.json"          # gopass: youtube/token


def client_config() -> dict:
    """OAuth client of type "Desktop app", downloaded from Google Cloud."""
    return load_secret(CLIENT_NAME)


# upload: publish | readonly: statistics | force-ssl: read and answer comments
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
# Optional (watch statistics of the web page): requested when authorizing, never required to publish
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
# Local ports for the authorization redirect: fixed, and accepted by Chrome
# (a random port may hit a blocked one, e.g. 6666 -> ERR_UNSAFE_PORT)
AUTH_PORTS = (47811, 47812, 47813, 47814, 47815)
RETRIABLE_STATUS = {500, 502, 503, 504}
MAX_RETRIES = 8
CHUNK_SIZE = 8 * 1024 * 1024


# --------------------------------------------------------------------------- auth
def _token_data(creds, previous: dict | None) -> dict:
    """Token to store: the credentials, plus the channel recorded at authorization."""
    data = json.loads(creds.to_json())
    for key in ("channel_id", "channel_title"):
        if (previous or {}).get(key):
            data[key] = previous[key]
    return data


def _channel_of(creds) -> tuple[str, str]:
    """(id, title) of the channel the credentials give access to."""
    from googleapiclient.discovery import build
    svc = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = svc.channels().list(part="id,snippet", mine=True).execute().get("items") or []
    if not items:
        raise PublishError("This Google account has no YouTube channel.")
    return items[0]["id"], items[0]["snippet"]["title"]


def get_credentials(authorize: bool = False, account: str | None = None, replace: bool = False,
                    ports: list[int] | None = None):
    """Valid credentials of the account (the default one if None), refreshed if needed.

    replace: authorizing may swap the channel recorded for this account (otherwise refused).

    ports: redirect ports to choose from (those the SSH tunnel forwards); default: AUTH_PORTS.

    authorize=True (--auth-only) allows waiting for a new authorization on a server without a
    display; otherwise such a run would hang forever, holding the publishing lock.
    """
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    account = accounts.resolve(P, account)
    creds = None
    info = load_secret(TOKEN_NAME, required=False, account=account)
    if info:
        # the granted scopes are kept: passing only SCOPES would drop the optional one at refresh
        creds = Credentials.from_authorized_user_info(info, info.get("scopes") or SCOPES)
        if not set(SCOPES).issubset(set(creds.scopes or [])):
            log(P, "New permissions required: authorizing again.")
            creds = None
        elif authorize and ANALYTICS_SCOPE not in creds.scopes:
            log(P, "Adding the watch statistics permission: authorizing again.")
            creds = None
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as exc:
            log(P, f"Token refresh failed ({exc}).")
        else:
            # Google keeps the same refresh token: not saving the new access token loses nothing
            try:
                save_secret(TOKEN_NAME, _token_data(creds, info), account)
            except PublishError as exc:
                log(P, f"WARNING: refreshed token not saved, continuing with it. {exc}")
            return creds
    if headless() and not authorize:
        raise PublishError(f"New YouTube authorization needed for account \"{account}\": run "
                           f"tools\\deploy\\auth_tunnel.ps1 youtube -Account {account} on the PC.")
    flow = InstalledAppFlow.from_client_config(client_config(), SCOPES + [ANALYTICS_SCOPE])
    setup_auth_browser()
    port = free_port(ports or AUTH_PORTS, P)
    if headless():
        log(P, f"Server without a display: open the address below on the PC, through the SSH tunnel "
               f"of port {port} (tools\\deploy\\auth_tunnel.ps1).")
    try:
        creds = flow.run_local_server(host=LOOPBACK, port=port, open_browser=not headless(),
                                      prompt="select_account consent", access_type="offline")
    except Exception as exc:
        if "access_denied" in str(exc):
            raise PublishError(
                "Authorization denied by Google (access_denied). Common causes: clicking "
                "\"Back to safety\" or \"Cancel\", wrong account selected, account missing from the "
                "test users (Google Auth Platform > Audience).") from exc
        raise
    channel_id, title = _channel_of(creds)
    known = (info or {}).get("channel_id")
    if known and known != channel_id and not replace:
        raise PublishError(f"Account \"{account}\" is the channel \"{info.get('channel_title')}\", but you "
                           f"authorized \"{title}\". Nothing saved. Pick the right channel, or add "
                           "--replace-channel to change the channel of this account.")
    data = json.loads(creds.to_json()) | {"channel_id": channel_id, "channel_title": title}
    save_secret(TOKEN_NAME, data, account)
    log(P, f"Token saved for account \"{account}\": channel \"{title}\" ({channel_id}).")
    return creds


def service(account: str | None = None):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=get_credentials(account=account), cache_discovery=False)


def _check_channel(svc, account: str) -> None:
    """Refuses to publish if the token no longer gives the channel recorded for the account."""
    known = (load_secret(TOKEN_NAME, required=False, account=account) or {}).get("channel_id")
    if not known:  # token authorized before accounts existed: nothing to compare
        return
    items = svc.channels().list(part="id", mine=True).execute().get("items") or []
    if not items or items[0]["id"] != known:
        raise PublishError(f"The token of account \"{account}\" no longer gives its channel: not publishing.")


# ------------------------------------------------------------------------- upload
def _resumable(request) -> dict:
    from googleapiclient.errors import HttpError

    response, retry = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                log(P, f"Upload: {int(status.progress() * 100)} %")
            continue
        except HttpError as err:
            if err.resp.status not in RETRIABLE_STATUS:
                raise PublishError(f"HTTP {err.resp.status}: {err}") from err
            error = f"HTTP {err.resp.status}"
        except (ConnectionError, TimeoutError, OSError) as err:
            error = repr(err)
        retry += 1
        if retry > MAX_RETRIES:
            raise PublishError(f"Giving up after {MAX_RETRIES} attempts ({error}).")
        wait = min(2 ** retry, 64) + random.random()
        log(P, f"Temporary error ({error}), retrying in {wait:.0f} s…")
        time.sleep(wait)
    return response


def _thumbnail(svc, video_id: str, thumb: Path) -> None:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    try:
        svc.thumbnails().set(videoId=video_id,
                             media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
        log(P, "Thumbnail applied.")
    except HttpError as err:
        log(P, f"Thumbnail not applied (HTTP {err.resp.status}), continuing without it.")


def publish(video: Path, meta: dict, *, private: bool = False, publish_at: str | None = None,
            dry_run: bool = False, account: str | None = None) -> dict:
    pm = platform_meta(meta, P)
    title = pm.get("title") or meta.get("title")
    if not title or len(title) > 100:
        raise PublishError("Title missing or longer than 100 characters.")
    lang = pm.get("language", meta.get("language", "en"))
    status = {"privacyStatus": "private" if private else pm.get("privacy", "public"),
              "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False}
    if publish_at:
        status.update(privacyStatus="private", publishAt=publish_at)
    body = {
        "snippet": {"title": title,
                    "description": pm.get("description") or meta.get("description", ""),
                    "tags": pm.get("tags") or meta.get("tags", []),
                    "categoryId": str(pm.get("categoryId", "22")),
                    "defaultLanguage": lang, "defaultAudioLanguage": lang},
        "status": status,
    }
    cover = resolve_cover(video, meta, P)
    if dry_run:
        log(P, "Dry run:\n" + json.dumps(body, ensure_ascii=False, indent=2))
        src = "JSON" if cover["from_json"] else f"frame extracted at {cover['time_ms']} ms"
        log(P, f"Thumbnail: {cover['image'] or 'none'} ({src})")
        return {}

    from googleapiclient.http import MediaFileUpload
    account = accounts.resolve(P, account)
    svc = service(account)
    _check_channel(svc, account)
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=CHUNK_SIZE, resumable=True)
    log(P, f"Uploading {video.name} ({video.stat().st_size / 1e6:.1f} MB)…")
    resp = _resumable(svc.videos().insert(part="snippet,status", body=body, media_body=media))
    vid = resp["id"]
    log(P, f"Published: https://www.youtube.com/watch?v={vid}")
    if cover["image"]:
        _thumbnail(svc, vid, cover["image"])
    return {"id": vid, "url": f"https://www.youtube.com/watch?v={vid}",
            "privacy": status["privacyStatus"], "publishAt": publish_at}


# --------------------------------------------------------------------------- CLI
def main() -> None:
    ap = argparse.ArgumentParser(description="YouTube publishing")
    ap.add_argument("video", nargs="?", type=Path)
    ap.add_argument("--meta", type=Path)
    ap.add_argument("--privacy", choices=["public", "unlisted", "private"])
    ap.add_argument("--publish-at")
    ap.add_argument("--auth-only", action="store_true")
    ap.add_argument("--account", help="account (channel) to use; default: VS_DEFAULT_ACCOUNT_YOUTUBE or default")
    ap.add_argument("--replace-channel", action="store_true",
                    help="with --auth-only: let the account point to another channel")
    ap.add_argument("--ports", type=int, nargs="+", choices=AUTH_PORTS,
                    help="with --auth-only: redirect ports to choose from")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    try:
        if a.auth_only:
            get_credentials(authorize=True, account=a.account, replace=a.replace_channel,
                            ports=a.ports)
            log(P, "Authorization OK.")
            return
        if not a.video:
            ap.error("video path required (or --auth-only)")
        video = video_for(a.video)
        account = accounts.resolve(P, a.account)
        prev = published_entry(video, P, account)
        if prev and not a.force and not a.dry_run:
            log(P, f"Already published ({prev.get('url') or 'manually'}). Use --force to upload again.")
            return
        meta = load_meta(video, a.meta)
        if a.privacy:
            meta.setdefault(P, {})["privacy"] = a.privacy
        res = publish(video, meta, publish_at=a.publish_at, dry_run=a.dry_run, account=a.account)
        if res:
            record(video, P, res, account)
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted (Ctrl+C).")
        raise SystemExit(130)
