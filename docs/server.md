# Linux publishing server

Videos are edited on Windows **or** Linux (same scripts, similar timings: 16.6 s vs 17.9 s for the
reference edit). **Publishing** always happens from the Linux server (`VS_SERVER`, always on), with the
secrets in **gopass**. No secret in clear text on disk. Every installation-specific value is in
`.env`: see [configuration.md](configuration.md).

```
Windows PC                                   Linux server (VS_SERVER)
  FFmpeg editing ──► push_video.ps1 ──ssh──►  $VS_SERVER_DIR/videos/<folder>/
                                              systemd timer (5 min): run.py --scan videos --due
  (or edit directly on Linux)                  └─► YouTube / TikTok, tokens read from and written to gopass
```

## 1. gopass entries

Prefix: `VS_GOPASS_PREFIX` from `.env` (e.g. `vault-low/video-studio`). Each entry holds the compact
JSON of the original file, written with `gopass cat`.

| gopass entry | Original file (PC `secrets\`) | Rewritten automatically |
|---|---|---|
| `<prefix>/youtube/client_secret` | `client_secret_*.apps.googleusercontent.com.json` | no |
| `<prefix>/youtube/token` | `youtube.token.json` | yes (refresh) |
| `<prefix>/tiktok/app` | `tiktok_app.json` | no |
| `<prefix>/tiktok/token` | `tiktok.token.json` | yes (every 24 h) |

Manual read: `gopass cat <prefix>/tiktok/app </dev/null`. The `</dev/null` is required outside a
terminal, otherwise `gopass cat` waits for a write.

## 2. Setup (once)

From the project root on the PC:

| Step | Command | Expected |
|---|---|---|
| 0. Configuration | `Copy-Item .env.example .env`, then edit | see [configuration.md](configuration.md) |
| 1. SSH key to the server (no password) | `ssh $VS_SERVER hostname` | answers without asking for a password |
| 2. Check the vault mount name | `ssh $VS_SERVER "gopass mounts"` | the mount of `VS_GOPASS_PREFIX` is listed |
| 3. Deploy code + `.venv` + tests | `powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1` | all tests passed |
| 4. Copy the secrets (dry run) | `py tools\secrets\push_secrets.py` | 4 entries "would be copied" |
| 5. Copy the secrets | `py tools\secrets\push_secrets.py --apply` | 4 × "copied and read back identical" |
| 6. Server self-test | `ssh $VS_SERVER "cd $VS_SERVER_DIR && .venv/bin/python tools/publish/selftest.py --online"` | all OK, YouTube and TikTok accounts shown |
| 7. Self-test from systemd | `ssh $VS_SERVER "cd $VS_SERVER_DIR && systemd-run --user --wait -P .venv/bin/python tools/publish/selftest.py"` | all OK (vault readable without a terminal) |
| 8. Real test upload | `ssh $VS_SERVER "cd $VS_SERVER_DIR && .venv/bin/python tools/publish/run.py videos/<folder> --test --force"` | private YouTube video + SELF_ONLY TikTok draft |
| 9. Enable the timers | `powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1 -InstallTimer`, then `ssh -t $VS_SERVER "sudo loginctl enable-linger \$USER"` | timers listed |
| 10. Delete the clear-text secrets on the PC | by hand, once 6 to 8 are validated: `secrets\` | — |

Before step 8, send the video with `push_video.ps1 videos\<folder>`. If the video was already
published from another machine, `push_video.ps1` also sends its `published.json` the first time, so
that the server does not publish it again.

## 3. Daily use

```powershell
# Edited on the PC -> sent to the server, scheduled publishing (server local time)
powershell -ExecutionPolicy Bypass -File tools\deploy\push_video.ps1 videos\2026-11-28_xxx -Schedule "2026-11-28T18:00"
```

- `"schedule"` in `publish.json`: the timer publishes at that time (within 5 min).
  **Without `schedule`, nothing is published automatically**: only by hand with `run.py`.
- Several channels: the timer publishes on the accounts of `"accounts"` in `publish.json` (the default
  account of a platform without it), once per account; each one is retried, counted and given up on
  its own (`attempts.json` keys `youtube@ChannelA`…). The statistics timers collect every account
  declared in `.env`: the YouTube quota (10,000 units a day) is shared by all channels of the Google
  Cloud project. After adding an account: `auth_tunnel.ps1 <platform> -Account <name>`, then
  `selftest.py --online` (one line per account).
- A platform that fails on a scheduled video is retried every 5 min; the platforms already
  published are skipped. After 12 failed attempts (the first included, counted in `attempts.json`,
  next to `published.json`) it is given up: a last e-mail says so and the web page shows
  `Gave up`. To try again, change `schedule` or send a new render; `run.py <folder>` by hand is never
  limited. To stop the retries earlier, remove `schedule`.
- TikTok still processing an upload when the run gives up (about 10 min): its id is kept in
  `pending.json` (`pending.<account>.json` for another account), next to `published.json`, and the next runs only ask for its status. The video is
  sent again if TikTok reports a failure, or after 60 min. These status checks are not counted as
  attempts. To send it again at once, delete `pending.json` (this may give two drafts).
- TikTok in `inbox` mode: at the scheduled time the video lands as a **draft** in the app; it only
  becomes public once confirmed in TikTok. YouTube publishes directly.
- The TikTok draft arrives without caption or cover. Caption and hashtags (5 at most) to the PC
  clipboard: `powershell -ExecutionPolicy Bypass -File tools\deploy\tiktok_caption.ps1 videos\2026-11-28_xxx`.
- Live page (visibility, comments, replies, edits): see [web.md](web.md).
- Statistics and comments: `tools\deploy\open_stats.ps1` and `tools\deploy\reply_comment.ps1`
  (see [statistics.md](statistics.md)).
- Timer logs: `ssh $VS_SERVER "journalctl --user -u video-studio-publish -n 50"`.
- Code update: run `deploy_linux.ps1` again. It also replaces the server `.env` with the PC one
  (single source), without touching the videos, `published.json` or gopass.

### Recap e-mail

After a publication (scheduled or run by hand, draft included), `run.py` waits for the answer of
every platform, then drops one e-mail in the server outbox: TikTok description ready to paste,
status and link per platform, video details and thumbnail. `mail-ctl` sends it within 5 minutes.

- `.env`: `VS_MAIL_TO` (empty = no e-mail) and `VS_MAIL_CMD`. The server needs a command accepting
  `send --app --to --subject --html --text --inline`, as `mail-ctl` does.
- A platform that fails is reported once, not at every retry of the timer; its success, or giving it
  up, sends a new mail. The last outcome is kept in `notified.json`, next to `published.json`.
- A mail problem never blocks publishing: it is only logged (`WARNING: recap not sent`).
- `--test` runs send a `[TEST]` mail, `--dry-run` none. `youtube.py` and `tiktok.py` run directly
  send none.
- Layout: `tools/publish/templates/publish_mail.html`.
- Send it again: `.venv/bin/python tools/publish/notify.py videos/<folder>`; look at it without
  sending: add `--preview mail.html`.

## 4. Re-authorizing YouTube or TikTok

The server has no display: the SSH tunnel brings the authorization page to the PC.

```powershell
powershell -ExecutionPolicy Bypass -File tools\deploy\auth_tunnel.ps1 youtube   # or tiktok
```

Open the printed address in Chrome, with the `VS_CHROME_PROFILE` profile (the project's Google
account). The new token is written straight into gopass on the server. Needed when
`selftest.py --online` reports a rejected token, when the TikTok refresh token expires (date shown
by `selftest.py`), or after adding a scope.

## 5. Troubleshooting: `No owner key found` when writing a token

Applies to the gopass **age** backend with a passphrase-protected identity. Reading still works
(the age agent decrypts), but writing also needs the public key of the identity: gopass caches it
for **30 hours** (`<cache dir>/gopass/age-identity-recipients/identity`), then asks for the
passphrase again, which a timer cannot answer.

To restore writes, write any entry from an interactive terminal, with the same command as
`VS_GOPASS_CMD`, then delete it:

```bash
ssh -t <server> "<gopass command> generate -f <prefix>/_probe 16 && <gopass command> rm -f <prefix>/_probe"
```

This only lasts 30 hours. To keep writes working, a user timer on the server can renew the date of
that cache file every few hours (`touch -c`), **only while it is newer than the identities file**.
It works around the expiry chosen by gopass, so it is not installed by `deploy_linux.ps1`.
Without it, YouTube publishing keeps working (the refreshed access token
is simply not saved), but TikTok stops once its access token expires (24 h): its refresh token is
never used when the new one cannot be stored.

## 6. Tests

| Test | Where | Command |
|---|---|---|
| Unit tests (fake gopass, no network) | PC or server | `python -m pytest` |
| Machine self-test (tools, vault, secrets) | server | `python tools/publish/selftest.py` |
| Valid tokens (read-only) | server | `python tools/publish/selftest.py --online` |
| Publishing dry run | server | `python tools/publish/run.py <folder> --dry-run` |
| Real private upload | server | `python tools/publish/run.py <folder> --test --force` |
