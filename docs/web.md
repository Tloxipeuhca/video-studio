# Web page

A live page served by the publishing server: every video with **who can see it**, the counters, the
watch statistics, the YouTube comments (listed and answered from there) and the publication file of
each video, with copy buttons.

```
Internet ─► Cloudflare tunnel ─► Traefik ── Authentik sign-in ──┐
Home network ─► local DNS ─────► Traefik ── private ranges ─────┴─► container video-studio-web ─► YouTube / TikTok
                                                                          │ run/secrets.sock
                                                          host: secret broker ─► gopass vault
```

## What the page does

| Action | YouTube | TikTok |
|---|---|---|
| Visibility of each video | Public, Unlisted, Private, Scheduled | Public, Draft sent, Only me… |
| Subscribers or followers, with the 24-hour change | yes | yes |
| Counters, 24-hour change, trend | yes | yes (public videos) |
| Performance: hook, retention, spread, verdict and advice ([statistics.md](statistics.md)) | yes | spread from the API; hook and retention typed from TikTok Studio |
| Watch statistics: average percentage watched, still there at the end, retention curve, sources, countries | yes (YouTube Analytics) | **no**: not in the API used (TikTok Studio) |
| Lessons for the next video (**Next video** tab) | yes | yes |
| List comments | yes, read live | **no**: the public API only gives their number |
| Reply, edit or delete your own replies | yes | no |
| Change title, description, visibility of a published video | yes | no |
| Edit a video not yet published (time, texts, planned visibility) | `publish.json` on the server | `publish.json` on the server |
| Copy title, description, caption, hashtags, tags ("Video info", one tab per platform) | yes | yes (caption ready to paste) |
| Copy the link of a video, to share it (click on the platform name) | yes | yes, without TikTok's tracking parameters |
| Play a video (click on its picture or title) | YouTube player (public or unlisted), shown first | TikTok player (public) |
| Subtitle files of the video ("Video info" → Subtitles: read, copy, download); number of quiz questions and one flag per subtitle language on the card | yes | — |
| Quiz to type in YouTube Studio (`quiz.md` of the video, "Video info" → Quiz), each text and the time of each question with a copy button | yes | — |
| **Related videos** tab: the Shorts whose text links to a lesson, each with a link to the Short in YouTube Studio and the lesson title to copy, to set "Related video" by hand (the API cannot); "Done" is kept in the browser | yes | — |
| View, copy, download or edit `publish.json`; view `published.json` | yes | yes |
| Plan the publications (**Planning** tab): move, schedule, edit, one or several at once | yes | only videos not sent yet |

## Pages, table and YouTube quota

- Each page has its own address: `/videos`, `/comments`, `/next`, `/planning`, `/related` (then `?youtube=Channel`
  for the channel). `server.py` serves the same page for all of them (`PAGES`); the back button moves between them.
- **Table** (default) or **Cards** (button above the list). In the table a lesson has its Shorts folded under it
  (its own figures, the total of its Shorts in grey). Every column has a menu: sort and filter. Text: contains, does not
  contain, equal, starts/ends with, regular expression (case option), empty; numbers: greater/less than (or equal),
  equal, between, empty; date: after, before, on, between; lists (channel, state): values to keep. Two conditions can be
  joined with AND / OR. The active filters are chips above the table. A click on a line shows the video on the right
  (preview with full screen, stats, comments, edit); `?video=<folder>` keeps the choice in the address.
- **YouTube quota**: the header shows the units left today and when the counter starts again (midnight Pacific time,
  09:00 in Paris in winter). It is an estimate: `tools/publish/quota.py` adds up the cost of every call of this
  project in `stats/youtube_quota.jsonl`; a refusal for quota sets the day to "used up".

## Planning tab

Every publication of the channels ticked, on a timeline (rows by channel or by video), on a board by
state, or on a board by day. `…/#planning` opens it directly. The timeline is a tree: a channel, then
(unfolded) one line per video carrying it and the Shorts whose text links to it. A video online (✓, faded) is drawn
differently from one scheduled on YouTube (◷, solid). The **FR / EN** switch at the top changes the
language of the whole page (kept in the browser; the browser's language the first time).

| Action | How |
|---|---|
| Change a time | drag the block; on spans longer than 2 days the time of day is kept |
| Remove a time | drag back to **Not scheduled** |
| Edit the texts, visibility, time | click: the sheet on the right |
| Several at once | Ctrl+click: replace a text, add a line or a hashtag, change the visibility, shift by days. A drag moves the selection |
| Schedule a batch | **Spread over days…**: one every N days on each channel |
| Free slots | **Rhythm…**: the days and time of each channel, kept in the browser |
| Put it in a calendar | **Calendar file**: downloads an `.ics` of what is coming (not a live subscription) |

**Nothing is written before Apply.** What Apply changes depends on where the video is:

| Video | Source of truth | Apply writes to |
|---|---|---|
| Not sent yet | `publish.json` on the server | that file (`schedule` = when the server uploads it) |
| On YouTube, scheduled or online | YouTube | YouTube: title, description, tags, visibility, release time. `publish.json` is not updated |
| Sent to TikTok (draft or published) | TikTok | nothing: only the TikTok app can |

- A published video keeps its time. Choosing Public or Unlisted on a scheduled one shows it right away.
- If YouTube no longer has the value the page was showing (changed in YouTube Studio), the page asks
  before replacing it.
- A video just sent and not read back yet cannot be edited: press **Refresh**.
- **To handle** lists: publications in error, a video that goes out before the one its text links to,
  two videos of a channel less than 4 hours apart, TikTok drafts to finish on the phone.
- A touch screen does not drag: tap, then type the time in the sheet.

## Several accounts

The page shows the channels ticked in the **Channels** list at the top (all the channels the user may
see, grouped by platform, with the name recorded at authorization). The address follows the ticks
without reloading the page, and opening an address ticks them. The list has a fixed width: the
channels ticked are shown in full, by platform, in the tooltip that opens when the mouse is over it
(or when it has the keyboard focus):

```
https://videos.example.com/?youtube=ChannelA,ChannelB&tiktok=ChannelA&instagram=
```

An empty value means no channel of that platform. Without any parameter, the page opens on the last
choice made on that browser, then on the default accounts. A name that does not exist, or that the user
may not see, is ignored with a message.

- **Only the ticked channels are counted**: the page asks the server for one channel at a time
  (`?only=<platform>` and the account in a header) and merges the answers. Counters have one tile per
  channel, videos and comments carry their channel, and a platform with nothing ticked disappears. A
  link with a single channel shows that channel only. The lessons of the “Next video” tab come from
  the first channel ticked.
- A video appears on a page only for the platforms and accounts it goes to (`"accounts"` in
  `publish.json`, [metadata.md](metadata.md)) or is published on.
- A video, comment or analytics of another account is refused (“not found on the youtube account …”),
  even if the channel behind the token could reach it.
- Rights per user: [configuration.md](configuration.md#rights-on-the-web-page-vs_web_access). A
  platform or account the user may not see is left out of every answer; an account that is read only
  is marked “read only”, and the server refuses any change.
- Videos and pictures played from the server carry the accounts in their address (a player cannot add
  a header). A project belongs to the page of the accounts it goes to.
- Scripts (`curl`): the header `X-VS-Account-youtube: ChannelA`, or `?youtube=ChannelA`, does the same.
- `GET /api/accounts` lists the accounts the user may see, with the channel name recorded at
  authorization.

A page of statistics that is not tied to a channel is planned, not built yet.

## Details of the counters

Some counters show more when the mouse is over them (tap them on a phone):

| Counter | Details |
|---|---|
| YouTube views | age and gender of the viewers, countries |
| YouTube subscribers | gained and lost per day, videos that brought subscribers, names of those with public subscriptions |
| TikTok followers | account figures and followers over time (the API gives numbers only) |

The YouTube details come from YouTube Analytics, a few days behind, and are read once an hour at most.

## Performance of a video

Move the mouse over **YouTube** or **TikTok** (a click still copies the link), or use the **i** button
next to the counters (the way on a phone): a summary shows the verdict and the three pillars. **Full
stats**, or the **Stats** button of the line, opens the window of the video:

| Part | Content |
|---|---|
| Verdict | what works, what does not, what to change next time |
| Pillars | hook, retention and spread (spread first on TikTok), each with its figure, its mark against your median and its secondary figures |
| Studio figures (TikTok) | form for the figures TikTok's API does not give; empty a field to remove it. Nothing is typed for YouTube |
| Audience retention (YouTube) | curve in seconds, 3-second mark, biggest drop and the segment of the edit; touch or hover to read it |
| Reach | views at 24 h, views per hour over the last 24 h (videos under 3 days old), views over time; YouTube: sources |
| Audience (YouTube) | countries, ages and genders |

The rules behind the verdicts are in [statistics.md](statistics.md#what-performs-the-three-pillars).

## Playing, filtering, sorting

Clicking the picture or the title of a video opens a player, with one button per available source:

1. **YouTube** (shown first): public and unlisted videos;
2. **TikTok**: public videos;
3. **Server file**: the file kept on the server (`"video"` of `publish.json`), the only source for
   private, scheduled, draft and not yet published videos.

The window takes the proportions of the video, as large as the screen allows. The platform players load
from youtube-nocookie.com and tiktok.com, only once their source is shown. The TikTok player starts
muted; it often refuses the first video of a browser session, so the page reloads it (twice at most).
Formats a browser cannot decode (some `.mov` or `.mkv`) do not play.

| Control | Choices |
|---|---|
| Search | words of the title, folder or hashtags |
| Status | All, Upcoming (planned, scheduled, local), Local (on disk, not on YouTube yet), TikTok draft to post, Public, Private or unlisted |
| Platform | All, YouTube, TikTok: only those lines are shown, and the sort uses their figures |
| Format | All, Shorts (vertical or square, 3 minutes at most), Long videos; before publication, a video is a Short when its texts say `#Shorts` |
| Channel | one of the channels ticked (only shown when there are several) |
| To answer only | videos with comments waiting for a reply |
| Sort | Newest, 24 h progression, Views, Engagement rate ((likes + comments + shares) / views; YouTube once Analytics gives its shares), Watched on average (YouTube), Comments to answer |

On a phone (up to 640 px wide), the counters take two lines, the filters are behind the **Filters**
button, the video cards are shorter and every window fills the screen. A page left open reloads on its
own after a new deployment (or proposes it if a window or a field is in use).

A video matches if one of the shown platforms matches. Videos without a value for the sort go last.
The filters, the sort and the search are written in the address (`?format=short&status=public&q=maths`):
a reload keeps them, and the link shows the same list to someone else (who only sees the channels
they may see). Opened without any of this, the page takes the filters and sort last used in the
browser (not the search).

## Refresh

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

### 2. Install the container

Set `VS_WEB_USER` to the `uid:gid` of the owner of the project folder (`id` on the server), then:

```powershell
powershell -ExecutionPolicy Bypass -File tools\deploy\deploy_linux.ps1 -InstallWeb
```

It creates the proxy secret (gopass entry `<prefix>/web/proxy`), builds the image, starts the
container `video-studio-web` (`compose.yaml`) and installs the user service `video-studio-secrets`.
Needs Docker with Compose, and `loginctl enable-linger` as for the timers.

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

## Container and secrets

| In the container | Access |
|---|---|
| Code | copied into the image, read-only file system |
| `videos/`, `stats/`, `run/` | read and write |
| `.env` (no secret in it) | read-only |
| Vault, gopass, SSH keys, Docker socket | **none** |

The container runs without capabilities, as the owner of the project folder. It gets its secrets from
`tools/publish/secrets_broker.py`, a small service on the host listening on `run/secrets.sock`
(mode 600). It only gives the YouTube token, the TikTok application and token and the proxy secret,
and only accepts rewriting the two tokens (they are renewed while the page runs).

After a server reboot, unlock the vault: the broker answers again and the container, restarting on
its own, comes up.

## Version

The bottom of the page shows what is running, for example
*video-studio 1.0.12 · build 1a2b3c4 of 29 Nov 2026, 19:50 · running in Docker · started …*.

- **Version**: `major.minor` from the `VERSION` file, then the number of commits, so **every commit
  increments it** without editing anything (visible after the next deployment). Change `VERSION` for a
  new major or minor release; the last number keeps counting. Rewriting the history can change it.
- **Build**: the commit and the time of the last `deploy_linux.ps1`; `+modified` means that
  uncommitted changes were deployed.
- **Running in Docker** or *in plain Python (no container)*.

On the server, `docker compose ps` shows the container `video-studio-web` as *healthy*.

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

| Need | Command (on the server, in `VS_SERVER_DIR`) |
|---|---|
| State | `docker compose ps` and `systemctl --user status video-studio-secrets` |
| Logs (changes are logged with the user name) | `docker compose logs --tail 50 web` |
| Secret requests | `journalctl --user -u video-studio-secrets -n 50` |
| Restart | `docker compose restart web` |
| Stop | `docker compose down` and `systemctl --user disable --now video-studio-secrets` |
| Local test on the PC, no sign-in, `127.0.0.1` only | `python tools/web/server.py --dev` |

A code deployment (`deploy_linux.ps1`) rebuilds and restarts the container on its own.

## Quotas

Reading the comments of a video costs about 1 unit of the YouTube daily quota (10,000) per minute
the window is open; a reply, an edit, a deletion or a video update costs 50 units.
