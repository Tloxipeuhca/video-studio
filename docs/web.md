# Web page

A live page served by the publishing server: every video with **who can see it**, the counters, the
watch statistics, the YouTube comments (listed and answered from there) and the publication file of
each video, with copy buttons.

```
Internet ─► Cloudflare tunnel ─► Traefik ── Authentik sign-in ──┐
Home network ─► local DNS ─────► Traefik ── private ranges ─────┴─► tools/web/server.py ─► YouTube / TikTok
                                                                    (systemd user service)
```

## What the page does

| Action | YouTube | TikTok |
|---|---|---|
| Visibility of each video | Public, Unlisted, Private, Scheduled | Public, Draft sent, Only me… |
| Counters, 24-hour change, trend | yes | yes (public videos) |
| Watch statistics: average percentage watched, still there at the end, retention curve, sources, countries | yes (YouTube Analytics) | **no**: not in the API used (TikTok Studio) |
| List comments | yes, read live | **no**: the public API only gives their number |
| Reply, edit or delete your own replies | yes | no |
| Change title, description, visibility of a published video | yes | no |
| Edit a video not yet published (time, texts, planned visibility) | `publish.json` on the server | `publish.json` on the server |
| Copy title, description, caption, hashtags, tags | yes | yes (caption ready to paste) |
| View, copy, download or edit `publish.json`; view `published.json` | yes | yes |

Comments are read when their window is opened, then every minute while it stays open. Counters are
refreshed when they are older than 5 minutes (**Refresh** button: 15 seconds).

TikTok visibility: the API only lists **public** videos, so a video found there is public. Otherwise
the page shows what was sent (`published.json`): a draft to finish in the app, or the privacy of a
direct post. A video made visible to friends only from the app still shows as "Draft sent".

## Setup (once)

The examples use `videos.example.com` and `videos.local`; the real names go in `.env`.

### 1. `.env`

```ini
VS_WEB_HOST=videos.example.com
VS_WEB_LOCAL_HOST=videos.local   # optional: home network, no sign-in
VS_WEB_BIND=192.168.1.10         # address through which the reverse proxy reaches the server
VS_WEB_PORT=8235
VS_WEB_USERS=                    # Authentik user name or e-mail; empty = nobody through the public name
```

### 2. Install the service

```powershell
powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1 -InstallWeb
```

It creates the proxy secret (gopass entry `<prefix>/web/proxy`), installs the user service
`video-studio-web` and starts it. `loginctl enable-linger` is needed, as for the timers.

### 3. Public DNS

Point the name to the proxy the same way as the other applications. With a Cloudflare Tunnel whose
public hostname is a wildcard, a DNS record of type *Tunnel* for the name is enough.

### 4. Authentik

1. **Applications → Applications → Create with Provider**: name and slug `video-studio`, provider
   type **Proxy**, mode **Forward auth (single application)**, external host
   `https://videos.example.com`, flows and token lifetimes as on an existing application.
2. **Applications → Outposts**: edit the outpost used by Traefik, **add** the application (keep the
   others selected).
3. Optional: bind the application to your own user (Policy / Group / User Bindings).

### 5. Traefik

On the server of the application:

```bash
.venv/bin/python tools/web/server.py --traefik
```

Merge the printed routers, middlewares and service into the dynamic configuration file of the proxy
(which may run on another machine). The output contains the proxy secret: do not paste it anywhere
else. If that file is bind-mounted alone into the container, rewrite it **in place**
(`cat copy > dynamic.yml`, never `mv`), after a backup.

For the local name, the proxy also needs a certificate for it (for example `mkcert videos.local`,
listed under `tls.certificates`) and the local DNS server a record pointing to the proxy
(Pi-hole: a CNAME).

### 6. Watch statistics

1. Google Cloud console, project of the account → APIs & Services → Library →
   **YouTube Analytics API** → Enable.
2. Google Auth Platform → Data access → add `yt-analytics.readonly`.
3. On the PC: `tools\deploy\auth_tunnel.ps1 youtube`, then accept the new permission.

Until then the page says what is missing; publishing does not depend on this permission. YouTube
Analytics is usually a few days behind the live counters, and a video with few views has no
retention curve.

- **Watched on average**: average percentage of the video watched per playback.
- **Still there at the end**: viewing of the last moment compared with the number of views. Replays
  count, so it can exceed 100 % on looping videos.

### 7. Check

- Local name: the page opens directly.
- Public name: the Authentik sign-in, then the page. If it answers *Signed in as "…", which is not
  listed in VS_WEB_USERS*, put that name in `.env` and deploy again.

## Access control

Every request must carry the secret header added by Traefik: calling the port directly is refused.
Then:

| Name | Who gets in |
|---|---|
| Public (`VS_WEB_HOST`) | a user signed in with Authentik **and** listed in `VS_WEB_USERS` |
| Local (`VS_WEB_LOCAL_HOST`) | **anyone on the private network ranges allowed by Traefik**, including public replies, deletions of your replies and visibility changes |

Leave `VS_WEB_LOCAL_HOST` empty to require the sign-in everywhere. Changes additionally require a
header that another web site cannot send (cross-site protection). The publication file editor only
accepts video and thumbnail paths inside the folder of the video.

## Videos edited on the page

Saving a planned publication rewrites `publish.json` **on the server** and marks it
(`edited_on_server`). `push_video.ps1` then refuses to overwrite it: fetch the server file with the
`scp` command it prints, or use `-Force` to replace it.

## Operations

| Need | Command (on the server) |
|---|---|
| Logs (changes are logged with the user name) | `journalctl --user -u video-studio-web -n 50` |
| Restart | `systemctl --user restart video-studio-web` |
| Local test, no sign-in, `127.0.0.1` only | `python tools/web/server.py --dev` |
| Stop and disable | `systemctl --user disable --now video-studio-web` |

A code deployment (`deploy_linux.ps1`) restarts the page on its own.

## Quotas

Reading the comments of a video costs about 1 unit of the YouTube daily quota (10,000) per minute
the window is open; a reply, an edit, a deletion or a video update costs 50 units.
