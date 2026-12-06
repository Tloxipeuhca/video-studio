"""Recap e-mail of a publication, handed to the mail outbox of the server (mail-ctl).

    python tools/publish/notify.py videos/<folder>                      (send the recap again)
    python tools/publish/notify.py videos/<folder> --preview mail.html  (write the page, send nothing)

run.py calls after_run() once every platform has answered. The mail is only dropped in the outbox:
mail-ctl sends it, and retries if needed. Layout: templates/publish_mail.html.

.env: VS_MAIL_TO  = recipient(s), comma separated. Empty = no e-mail.
      VS_MAIL_CMD = command used instead of "mail-ctl" (a systemd timer has a short PATH).
"""
from __future__ import annotations

import argparse
import html
import shlex
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from string import Template

from caption import limit_hashtags
from common import (MAX_ATTEMPTS, PublishError, caption_for, die, load_meta, log, now_iso,
                    platform_meta, published_path, read_json, sibling_path, video_duration_ms,
                    video_for, write_json)
from settings import get

P = "mail"
TEMPLATE = Path(__file__).with_name("templates") / "publish_mail.html"
NAMES = {"youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram"}
PRIVACY = {"public": "publique", "unlisted": "non répertoriée", "private": "privée",
           "PUBLIC_TO_EVERYONE": "publique", "MUTUAL_FOLLOW_FRIENDS": "amis",
           "FOLLOWER_OF_CREATOR": "abonnés", "SELF_ONLY": "visible par moi seul"}
# kind -> (label, text colour, background)
BADGES = {"ok": ("Publié", "#12663a", "#dcf5e6"),
          "draft": ("Brouillon à valider", "#8a5300", "#ffefd1"),
          "scheduled": ("Programmé", "#1d4f91", "#dfeafb"),
          "failed": ("Échec", "#9b1c1c", "#fde2e2"),
          "abandoned": ("Abandon", "#ffffff", "#9b1c1c"),
          "pending": ("Pas encore publié", "#555555", "#ececec")}


def slot_name(key: str) -> str:
    """"youtube" -> "YouTube"; "youtube@ChannelA" -> "YouTube (ChannelA)"."""
    platform, _, account = key.partition("@")
    name = NAMES.get(platform, platform)
    return f"{name} ({account})" if account else name


def _date(value: str | None) -> str:
    """ISO date -> local "01/12/2026 à 18:00" (a day alone stays a day)."""
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return value
    if len(value) <= 10:
        return dt.strftime("%d/%m/%Y")
    return (dt.astimezone() if dt.tzinfo else dt).strftime("%d/%m/%Y à %H:%M")


def platform_status(platform: str, entry: dict | None, error: str | None,
                    abandoned: bool = False) -> dict:
    """What to show for one platform: badge kind, detail line, link."""
    if abandoned:
        detail = f"plus de nouvel essai après {MAX_ATTEMPTS} échecs · {error}"
        return {"platform": platform, "kind": "abandoned", "detail": detail, "url": None}
    if error:
        return {"platform": platform, "kind": "failed", "detail": error, "url": None}
    if not entry:
        return {"platform": platform, "kind": "pending", "detail": "", "url": None}
    kind, details = "ok", []
    if entry.get("mode") == "inbox":
        kind = "draft"
        details.append("à finaliser dans l'application TikTok (notifications)")
    elif entry.get("publishAt"):
        kind = "scheduled"
        details.append(f"mise en ligne prévue le {_date(entry['publishAt'])}")
    elif entry.get("manual"):
        details.append("publié à la main")
    if entry.get("privacy") and kind != "scheduled":
        details.append(f"visibilité : {PRIVACY.get(entry['privacy'], entry['privacy'])}")
    if entry.get("uploadedAt"):
        details.append(f"envoyé le {_date(entry['uploadedAt'])}")
    return {"platform": platform, "kind": kind, "detail": " · ".join(details), "url": entry.get("url")}


def _subject(title: str, statuses: list[dict], test: bool) -> str:
    def names(kind: str) -> str:
        return ", ".join(slot_name(s["platform"]) for s in statuses if s["kind"] == kind)

    parts = [f"{label} {names(kind)}" for kind, label in
             (("abandoned", "ABANDON"), ("failed", "ÉCHEC"), ("ok", "Publié"), ("scheduled", "Programmé"),
              ("draft", "Brouillon à valider")) if names(kind)]
    text = f"{' · '.join(parts) or 'Publication'} — {title}"
    return " ".join(((("[TEST] " if test else "") + text).split()))


def _video_facts(video: Path, meta: dict) -> list[tuple[str, str]]:
    facts = [("Titre", platform_meta(meta, "youtube").get("title") or meta.get("title", "")),
             ("Dossier", Path(meta["_dir"]).name), ("Fichier", video.name)]
    duration = video_duration_ms(video) if video.exists() else None
    if duration:
        facts.append(("Durée", f"{duration / 1000:.1f} s".replace(".", ",")))
    if video.exists():
        facts.append(("Taille", f"{video.stat().st_size / 1e6:.1f} Mo".replace(".", ",")))
    cover = platform_meta(meta, "tiktok").get("cover_time_ms", meta.get("cover_time_ms"))
    if cover is not None:
        facts.append(("Couverture TikTok", f"image à {cover / 1000:.1f} s".replace(".", ",")))
    if meta.get("schedule"):
        facts.append(("Programmation", _date(meta["schedule"])))
    return facts


def build(video: Path, meta: dict, entries: dict, errors: dict | None = None,
          platforms: list[str] | None = None, test: bool = False,
          abandoned: set[str] = frozenset()) -> dict:
    """The mail of one video: subject, html, text, thumbnail (None if the video has none)."""
    errors = errors or {}
    wanted = set(platforms or []) | set(entries) | set(errors)
    order = sorted(wanted, key=lambda k: (list(NAMES).index(k.partition("@")[0])
                                          if k.partition("@")[0] in NAMES else len(NAMES), k))
    statuses = [platform_status(p, entries.get(p), errors.get(p), p in abandoned) for p in order]
    title = meta.get("title") or video.stem
    subject = _subject(title, statuses, test)
    description, dropped = limit_hashtags(caption_for(meta, "tiktok"))
    facts = _video_facts(video, meta)
    esc = html.escape

    rows, lines = [], []
    for s in statuses:
        label, colour, background = BADGES[s["kind"]]
        name = slot_name(s["platform"])
        link = (f'<br><a href="{esc(s["url"])}" style="color:#1d4f91;word-break:break-all">'
                f'{esc(s["url"])}</a>') if s["url"] else ""
        rows.append(
            '<tr><td style="padding:10px 0;border-top:1px solid #e6e6e6">'
            f'<strong>{esc(name)}</strong> &nbsp;<span style="background:{background};color:{colour};'
            f'border-radius:4px;padding:2px 8px;font-size:13px;white-space:nowrap">{label}</span>'
            f'<div style="font-size:13px;color:#555555;margin-top:4px;word-break:break-word">'
            f'{esc(s["detail"])}{link}</div></td></tr>')
        lines.append(f"- {name} : {label}" + (f" — {s['detail']}" if s["detail"] else "")
                     + (f"\n  {s['url']}" if s["url"] else ""))

    fact_rows = "".join(
        f'<tr><td style="padding:3px 12px 3px 0;color:#777777;vertical-align:top;white-space:nowrap">'
        f'{esc(k)}</td><td style="padding:3px 0;word-break:break-word">{esc(v)}</td></tr>'
        for k, v in facts)

    name = meta.get("thumbnail")
    thumbnail = Path(meta["_dir"]) / name if name else None
    if thumbnail and not thumbnail.is_file():
        thumbnail = None
    image = ('<img src="cid:thumbnail" alt="Miniature" width="200" style="display:block;width:200px;'
             'max-width:100%;height:auto;border-radius:8px;margin:0 0 12px">') if thumbnail else ""
    note = f"Hashtags retirés (5 au maximum) : {' '.join(dropped)}" if dropped else ""

    page = Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        subject=esc(subject), title=esc(title), description=esc(description), note=esc(note),
        platforms="".join(rows), thumbnail=image, video=fact_rows)
    text = "\n".join([
        title, "", "DESCRIPTION TIKTOK (à copier)", "----------", description, "----------", note, "",
        "PUBLICATION", *lines, "", "VIDÉO", *(f"- {k} : {v}" for k, v in facts), ""])
    return {"subject": subject, "html": page, "text": text, "thumbnail": thumbnail}


def send(mail: dict, to: str) -> str:
    """Drops the mail in the outbox; returns its id."""
    command = shlex.split(get("VS_MAIL_CMD") or "mail-ctl")
    with tempfile.TemporaryDirectory() as tmp:
        page, text = Path(tmp) / "body.html", Path(tmp) / "body.txt"
        page.write_text(mail["html"], encoding="utf-8")
        text.write_text(mail["text"], encoding="utf-8")
        args = [*command, "send", "--app", "video-studio", "--to", to, "--subject", mail["subject"],
                "--html", str(page), "--text", str(text)]
        if mail["thumbnail"]:
            args += ["--inline", f"thumbnail={mail['thumbnail']}"]
        try:
            run = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace",
                                 stdin=subprocess.DEVNULL, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PublishError(f"Mail command not usable ({command[0]}): {exc}") from None
    if run.returncode:
        raise PublishError(f"Mail refused (code {run.returncode}): {run.stderr.strip()[:300]}")
    return run.stdout.strip()


def after_run(video: Path, meta: dict, platforms: list[str], results: dict, errors: dict,
              test: bool = False, abandoned: set[str] = frozenset()) -> None:
    """Mail sent after a publishing run. Never raises: publishing does not depend on it.

    The timer retries a failed platform every 5 minutes: a new mail only goes out when the outcome
    changes (another publication, a platform that newly fails or one that is given up).
    """
    to = get("VS_MAIL_TO")
    if not to or not (results or errors):
        return
    try:
        published = read_json(published_path(video), {}) or {}
        entries = {**published, **{p: {"uploadedAt": now_iso(), **r} for p, r in results.items()}}
        outcome = {p: str(e.get("id") or e.get("url") or "published") for p, e in published.items()}
        outcome.update({p: "abandoned" if p in abandoned else "failed" for p in errors})
        state = sibling_path(video, "notified.json")
        if not test and (read_json(state, {}) or {}).get("outcome") == outcome:
            return
        mail_id = send(build(video, meta, entries, errors, platforms, test, abandoned), to)
        log(P, f"Recap queued ({mail_id}).")
        if not test:
            write_json(state, {"outcome": outcome, "mail": mail_id, "at": now_iso()})
    except Exception as exc:
        log(P, f"WARNING: recap not sent: {exc}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Recap e-mail of a published video")
    ap.add_argument("video", type=Path)
    ap.add_argument("--to", help="recipient (default: VS_MAIL_TO)")
    ap.add_argument("--preview", type=Path, help="write the HTML page to this file, send nothing")
    a = ap.parse_args()
    try:
        video = video_for(a.video)
        meta = load_meta(video)
        platforms = [p for p in ("youtube", "tiktok") if p in meta]
        mail = build(video, meta, read_json(published_path(video), {}) or {}, platforms=platforms)
        if a.preview:
            page = mail["html"]
            if mail["thumbnail"]:
                page = page.replace("cid:thumbnail", mail["thumbnail"].resolve().as_uri())
            a.preview.write_text(page, encoding="utf-8")
            log(P, f"Preview written: {a.preview} (subject: {mail['subject']})")
            return
        to = a.to or get("VS_MAIL_TO")
        if not to:
            raise PublishError("No recipient: set VS_MAIL_TO in .env, or use --to.")
        log(P, f"Recap queued ({send(mail, to)}).")
    except PublishError as e:
        die(f"[{P}] ERROR: {e}")


if __name__ == "__main__":
    main()
