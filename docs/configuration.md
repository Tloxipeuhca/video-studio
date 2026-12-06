# Machine configuration (.env)

Everything specific to an installation (server, paths, secret vault, Chrome profile) lives in a
**`.env`** file at the project root. It is **excluded from Git**: the repository only holds generic
code and the **`.env.example`** template.

```powershell
Copy-Item .env.example .env     # then edit .env
```

The same `.env` serves the editing PC and the server: `tools\deploy\deploy_linux.ps1` copies it to
the server (mode `600`). Any setting can also be defined in the environment, which takes precedence
over `.env` (handy for a one-off test).

## Settings

| Setting | Used by | Purpose | Example |
|---|---|---|---|
| `VS_SERVER` | PC: `tools\deploy\` scripts, `push_secrets.py`, benchmark | SSH login of the publishing server | `user@192.168.1.10` |
| `VS_SERVER_DIR` | PC: deployment; server: systemd timers | Project folder on the server | `/srv/video-studio` |
| `VS_SECRETS_BACKEND` | where publishing happens (server) | `gopass` (recommended) or `files` (`secrets/` folder, clear text) | `gopass` |
| `VS_GOPASS_PREFIX` | server, `push_secrets.py` | Entry prefix: `<vault mount>/<folder>` | `vault-low/video-studio` |
| `VS_GOPASS_CMD` | server, `push_secrets.py` | Command used instead of `gopass`, e.g. a wrapper selecting the vault profile. Empty: `gopass` from PATH | `bash /opt/vault/vault-ctl.sh gopass` |
| `VS_TIKTOK_SCOPES` | server (TikTok authorization) | Permissions requested from TikTok; add `video.list,user.info.stats` for statistics ([statistics.md](statistics.md)) | `user.info.basic,video.publish,video.upload` |
| `VS_MAIL_TO` | server (publishing) | Recipient(s) of the recap e-mail, comma separated; empty: no e-mail ([server.md](server.md)) | `me@example.com` |
| `VS_MAIL_CMD` | server (publishing) | Command used instead of `mail-ctl` (a systemd timer has a short PATH) | `bash /opt/scripts/mail-ctl.sh` |
| `VS_CHROME_PATH` | PC (OAuth authorizations) | Chrome used for the authorization pages | `C:\Program Files\Google\Chrome\Application\chrome.exe` |
| `VS_CHROME_PROFILE` | PC (OAuth authorizations) | Chrome profile signed in to the project's Google account (`chrome://version`) | `Profile 2` |
| `VS_WEB_HOST` | server (web page) | Public name of the page ([web.md](web.md)) | `videos.example.com` |
| `VS_WEB_LOCAL_HOST` | server (web page) | Optional local name, no sign-in, private network only | `videos.local` |
| `VS_WEB_BIND` | server (web page) | Listening address, the one through which the proxy reaches the server | `192.168.1.10` |
| `VS_WEB_PORT` | server (web page) | Listening port | `8235` |
| `VS_WEB_USER` | server (web container) | `uid:gid` of the owner of `VS_SERVER_DIR` | `1000:1000` |
| `VS_SECRETS_SOCKET` | server (secret broker) | Socket between the host and the web container; default `run/secrets.sock` | |
| `VS_WEB_USERS` | server (web page) | Authentik user names or e-mails allowed, comma separated; empty: nobody | `alice` |
| `VS_WEB_ACCESS` | server (web page) | Who may see or change which account, see [Several accounts](#several-accounts-per-platform). Empty: no restriction | `alice:*;bob:youtube=ChannelA:read` |
| `VS_YOUTUBE_ACCOUNTS`, `VS_TIKTOK_ACCOUNTS`, `VS_INSTAGRAM_ACCOUNTS` | server, PC (authorization) | Accounts (channels) of the platform besides `default`, comma separated | `ChannelA,Other` |
| `VS_DEFAULT_ACCOUNT_YOUTUBE`, `…_TIKTOK`, `…_INSTAGRAM` | server | Account used when none is asked; empty: `default` | `ChannelA` |

Format: `KEY=value`, one per line; `#` for comments; optional quotes; no variable expansion
(backslashes in Windows paths are kept as they are).

## Expected gopass entries

Under `VS_GOPASS_PREFIX`, each entry holds the compact JSON of one secret, read and written with
`gopass cat` (stdin = `/dev/null` to read, otherwise gopass assumes a write).

| Entry | Content | Rewritten by the code |
|---|---|---|
| `<prefix>/youtube/client_secret` | "Desktop app" OAuth client (Google Cloud) | no |
| `<prefix>/youtube/token` | YouTube token (with refresh token) | yes, on every refresh |
| `<prefix>/tiktok/app` | `{"client_key": "...", "client_secret": "..."}` | no |
| `<prefix>/tiktok/token` | TikTok tokens and expiry dates | yes, every 24 h |
| `<prefix>/<platform>/<account>/token` | Token of an additional account (same content as the entry above) | yes |
| `<prefix>/instagram/token` | Instagram token | yes |
| `<prefix>/web/proxy` | Secret shared with the reverse proxy, created on the server by `server.py --init` | no |

## Several accounts per platform

Each platform can have several accounts (channels). The one that existed before is called
**`default`**: it keeps its entries and nothing changes while no other account is declared. Others
are declared in `.env` and get their own token; the application credentials (`youtube/client_secret`,
`tiktok/app`) are shared by all accounts of a platform.

```
VS_YOUTUBE_ACCOUNTS=ChannelA
VS_TIKTOK_ACCOUNTS=ChannelA
```

- A name is letters, digits, `-` and `_` (40 at most). `default`, `token`, `app` and `client_secret`
  are reserved. Case does not matter when asking for an account.
- Token of an account: `<prefix>/youtube/ChannelA/token` (gopass), `secrets/accounts/ChannelA/…` (files).
- Authorize: `tools\deploy\auth_tunnel.ps1 youtube -Account ChannelA`. The server records which channel
  (YouTube), TikTok account or Instagram account was authorized, and **refuses to attach the name to
  another one** later (add `-ReplaceAccount` to do it on purpose). Before each YouTube upload, the
  channel behind the token is compared with the recorded one.
- **Uploading** (`run.py`, `push_video.ps1`): when a platform has several accounts, the account must be
  named, never guessed. `push_video.ps1` asks which one(s) (or `-Account youtube=ChannelA,tiktok=Other`)
  and writes the answer into `publish.json`; `run.py` run by hand asks in the terminal, or takes
  `--account`; the server timer refuses a video that names none (it is logged and skipped, nothing is
  published) unless `VS_DEFAULT_ACCOUNT_<PLATFORM>` is set in `.env`: that is then the choice made on
  purpose for unattended runs (a person running the commands is still asked). With a single account for the platform, nothing is asked: it is used. A platform the
  video was already published on is not asked again.
- Other scripts (statistics, replies, lessons) without `--account` use `VS_DEFAULT_ACCOUNT_<PLATFORM>`, otherwise `default`.
- Changing `VS_DEFAULT_ACCOUNT_<PLATFORM>` moves what “no account” means, not the files: the old
  channel keeps its logs and statistics under `default` and stays reachable by its name. A video already
  published (plain key) that names no account is counted as published and is not sent again to the new
  default channel; naming the account in `publish.json` or `--account` sends it. `RETOURS.md` and the
  page without parameters then describe the new default channel.
- `selftest.py` lists the accounts and checks each token.

Which account a video goes to: [metadata.md](metadata.md). Statistics per account:
[statistics.md](statistics.md#files-on-the-server-stats-excluded-from-git). Choosing the account on
the web page: [web.md](web.md#several-accounts).

### Rights on the web page (`VS_WEB_ACCESS`)

```
VS_WEB_ACCESS=alice:*;bob:youtube=ChannelA,tiktok=ChannelA:read;carol:youtube=*
```

Entries are separated by `;`: `user : grants [: read]`. Grants are `*` or `platform=account` pairs
(`*` allowed as account); `:read` lets the user look without changing anything. A user may have
several entries.

- Nothing set: as before, every user of `VS_WEB_USERS` may do everything.
- Set: a user who is named only gets what is written. A user of `VS_WEB_USERS` who is not named keeps
  full access.
- Access without sign-in (`VS_WEB_LOCAL_HOST`) is **read only** on every account as soon as
  `VS_WEB_ACCESS` is set.
- The server checks every request. A refused or unknown account both answer 403 "Account not
  available", so the list of accounts is not shown.
- Video projects (`publish.json`) belong to no account: changing one needs write access to at least
  one account.
- A syntax error stops the server at start, with the faulty entry in the message.

Initial copy from a `secrets/` folder: `py tools\secrets\push_secrets.py --apply`.
Check on the server: `.venv/bin/python tools/publish/selftest.py --online`.

## Never versioned

`.env`, `secrets/`, `private/` (brand assets, legal pages), `.venv/`, the video projects
(`videos/`), collected statistics (`stats/`), benchmark results and the
`run/` folder (locks, secret socket; see `.gitignore`).
