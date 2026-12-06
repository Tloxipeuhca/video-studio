"""Who may see or change which account (VS_WEB_ACCESS).

    VS_WEB_ACCESS=alice:*;bob:youtube=ChannelA,tiktok=ChannelA:read;carol:youtube=*

Entries are separated by ";". Each one is  user : grants [: read]
  grants  "*" (every account of every platform) or a comma list of  platform=account  ("*" allowed
          as the account);
  read    optional: the grants only let the user look, not change anything.
A user can have several entries (the strongest grant wins).

  - Nothing set: nobody is restricted (every listed user may do everything), as before.
  - Something set: a user named in it only gets what is written. A user of VS_WEB_USERS who is not
    named keeps full access (the list is a restriction, not a second sign-in list).
  - Local access without sign-in has no identity: read only, on every account.
The check is made by the server on every request, never by the page.
"""
from __future__ import annotations

from common import PublishError

PLATFORMS = ("youtube", "tiktok", "instagram")
# What Auth.check gives for a request that has no signed-in user. Not names an Authentik user could have.
DEV_USER = "<dev>"
LAN_USER = "<lan>"


class Access:
    def __init__(self, rules: str | None = None):
        self.rules: dict[str, list[tuple[str, str, bool]]] = {}  # user -> [(platform, account, write)]
        for entry in (e.strip() for e in (rules or "").split(";")):
            if entry:
                self._add(entry)

    def _add(self, entry: str) -> None:
        parts = [p.strip() for p in entry.split(":")]
        if len(parts) not in (2, 3) or not parts[0] or not parts[1] or (len(parts) == 3 and parts[2] != "read"):
            raise PublishError(f"VS_WEB_ACCESS: cannot read {entry[:60]!r} (expected user:grants[:read]).")
        user, write = parts[0].lower(), len(parts) == 2
        grants = self.rules.setdefault(user, [])
        if parts[1] == "*":
            grants.append(("*", "*", write))
            return
        for item in parts[1].split(","):
            platform, sep, account = (x.strip() for x in item.partition("="))
            if not sep or platform.lower() not in PLATFORMS or not account:
                raise PublishError(f"VS_WEB_ACCESS: cannot read {item.strip()[:40]!r} for {user} "
                                   "(expected platform=account, platform among youtube, tiktok, instagram).")
            grants.append((platform.lower(), account.lower(), write))

    @property
    def restricted(self) -> bool:
        return bool(self.rules)

    def can(self, user: str, platform: str, account: str, write: bool = False) -> bool:
        """May this user read (or, with write, change) this account of this platform?"""
        if user == DEV_USER or not self.rules:
            return True
        if user == LAN_USER:
            return not write
        grants = self.rules.get(user.lower())
        if grants is None:  # not named: unrestricted
            return True
        return any(p in ("*", platform) and a in ("*", account.lower()) and (w or not write)
                   for p, a, w in grants)

    def can_write_anything(self, user: str, platforms_accounts) -> bool:
        """For what belongs to no account (a video project): may the user change at least one?"""
        return any(self.can(user, p, a, write=True) for p, a in platforms_accounts)
