"""Accounts (channels) of each platform: which ones exist, which one is used by default.

An account is a short name ("ChannelA") attached to one platform. The account that existed before
multi-account support is called "default" and keeps its old secret entries. Others are declared in
.env, one list per platform (docs/configuration.md):

    VS_YOUTUBE_ACCOUNTS=ChannelA,Other        VS_DEFAULT_ACCOUNT_YOUTUBE=ChannelA   (optional)
    VS_TIKTOK_ACCOUNTS=...                    VS_INSTAGRAM_ACCOUNTS=...

The name is checked here before it reaches a secret key, a path or a file name.
"""
from __future__ import annotations

from common import PublishError
from secrets_store import DEFAULT_ACCOUNT, valid_account

PLATFORMS = ("youtube", "tiktok", "instagram")


class AccountError(PublishError):
    pass


def _get(name: str) -> str | None:
    from settings import get
    return get(name)


def configured(platform: str, get=None) -> list[str]:
    """Accounts of a platform: "default" first, then those listed in .env."""
    if platform not in PLATFORMS:
        raise AccountError(f"Unknown platform: {platform[:30]}")
    raw = (get or _get)(f"VS_{platform.upper()}_ACCOUNTS") or ""
    names = [DEFAULT_ACCOUNT]
    for name in (n.strip() for n in raw.split(",")):
        if not name:
            continue
        if not valid_account(name):
            raise AccountError(f"VS_{platform.upper()}_ACCOUNTS: invalid account name {name[:40]!r} "
                               "(letters, digits, - and _, at most 40; not default, token, app, client_secret).")
        if name.lower() not in (n.lower() for n in names):
            names.append(name)
    return names


def find(platform: str, account: str, get=None) -> str | None:
    """The account as declared (the case asked may differ), None if it does not exist."""
    for name in configured(platform, get):
        if name.lower() == account.strip().lower():
            return name
    return None


def default_account(platform: str, get=None) -> str:
    """Account used when none is asked: VS_DEFAULT_ACCOUNT_<PLATFORM>, otherwise "default"."""
    wanted = ((get or _get)(f"VS_DEFAULT_ACCOUNT_{platform.upper()}") or "").strip()
    if not wanted:
        return DEFAULT_ACCOUNT
    found = find(platform, wanted, get)
    if not found:
        raise AccountError(f"VS_DEFAULT_ACCOUNT_{platform.upper()}: {wanted[:40]!r} is not in "
                           f"VS_{platform.upper()}_ACCOUNTS.")
    return found


def parse_override(items: list[str]) -> dict[str, list[str]]:
    """["youtube=A,tiktok=B", "youtube=C"] -> {"youtube": ["A", "C"], "tiktok": ["B"]} (command line)."""
    out: dict[str, list[str]] = {}
    for item in (i.strip() for text in items for i in text.split(",")):
        if not item:
            continue
        platform, sep, account = (x.strip() for x in item.partition("="))
        if not sep or platform not in PLATFORMS or not account:
            raise AccountError(f"--account: cannot read {item[:40]!r} (expected platform=account, "
                               f"platform among {', '.join(PLATFORMS)}).")
        out.setdefault(platform, []).append(account)
    return out


def meta_accounts(meta: dict) -> dict[str, list[str]]:
    """The "accounts" field of publish.json: {"youtube": "ChannelA", "tiktok": ["A", "B"]}."""
    raw = meta.get("accounts")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise AccountError('"accounts" must be an object such as {"youtube": "ChannelA"}.')
    out = {}
    for platform, value in raw.items():
        names = [value] if isinstance(value, str) else value
        if (platform not in PLATFORMS or not isinstance(names, list) or not names
                or not all(isinstance(n, str) and n.strip() for n in names)):
            raise AccountError(f'"accounts": {platform!r} must be a platform (youtube, tiktok, instagram) '
                               "with an account name or a list of names.")
        out[platform] = names
    return out


def targets(meta: dict, platforms: list[str], override: dict[str, list[str]] | None = None,
            get=None) -> list[tuple[str, str]]:
    """(platform, account) pairs a video is published to, in the order of platforms.

    Priority for each platform: the command line, then "accounts" of publish.json, then the default
    account. Several accounts of one platform publish the same video once on each.
    """
    wanted, declared = override or {}, meta_accounts(meta)
    pairs = []
    for platform in platforms:
        names = wanted.get(platform) or declared.get(platform) or [None]
        for name in names:
            pair = (platform, resolve(platform, name, get))
            if pair not in pairs:
                pairs.append(pair)
    return pairs


def unchosen(meta: dict, platforms: list[str], override: dict[str, list[str]] | None = None,
             get=None, unattended: bool = False) -> list[str]:
    """Platforms with several accounts for which nothing says which one (neither --account nor publish.json).

    With a single account configured there is nothing to choose: it is used. The upload commands
    (run.py) make the choice formal for the others instead of falling back to a default.
    unattended (the server timer, nobody to ask): VS_DEFAULT_ACCOUNT_<PLATFORM>, set on purpose in .env,
    counts as the choice for a video that names none.
    """
    named = set(override or {}) | set(meta_accounts(meta))
    return [p for p in platforms if p not in named and len(configured(p, get)) > 1
            and not (unattended and ((get or _get)(f"VS_DEFAULT_ACCOUNT_{p.upper()}") or "").strip())]


def resolve(platform: str, account: str | None = None, get=None) -> str:
    """Canonical name of the account to use (None or empty: the default one)."""
    if not account or not account.strip():
        return default_account(platform, get)
    found = find(platform, account, get)
    if not found:
        raise AccountError(f"Unknown {platform} account: {account.strip()[:40]!r} "
                           f"(known: {', '.join(configured(platform, get))}).")
    return found
