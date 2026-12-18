# Statistics and comments

Every 6 hours the publishing server collects the YouTube and TikTok counters, keeps a dated history
and builds a summary page, `stats/index.html`: totals, a table of the videos with their 24-hour
change and views trend, and the YouTube comments, those waiting for an answer first. YouTube
comments can be answered from the PC.

The same information, live and with the replies, is on the [web page](web.md). The static page below
remains available without it.

## Viewing

From the PC:

```powershell
powershell -ExecutionPolicy Bypass -File tools\deploy\open_stats.ps1            # last page
powershell -ExecutionPolicy Bypass -File tools\deploy\open_stats.ps1 -Refresh   # collect first
```

The page is copied to `%TEMP%` and opened in the browser. It is self-contained (no script, no
external resource) and nothing is exposed on the network.

## What performs: the three pillars

Each video is judged on three pillars (`tools/stats/diagnose.py`); the web page shows them in the
**Stats** window of a video.

| Pillar | Deciding figure, YouTube | Deciding figure, TikTok |
|---|---|---|
| Hook | share still watching at 3 s (retention curve); none until YouTube Analytics has the video (nothing is typed for YouTube) | still there at 2 s, typed from TikTok Studio |
| Retention | average percentage watched | average watch time (typed) divided by the length |
| Spread | shares per 1,000 views | shares per 1,000 views |

Also shown: saves (YouTube: additions to playlists, *Watch later* included; TikTok: favourites,
typed), comments and likes per 1,000 views, subscribers gained, end of the curve, biggest drop within
2 seconds (after the first 3), views about 24 hours after publication, sources and audience.

**Verdict of a figure.** It is compared with the median of the *other* videos of the same platform,
once 5 of them have 500 views: ▲ 10 % or more above, = within 10 %, ▼ 10 % or more below. Until then,
with these starting values (they are not rules of the platforms; change them in `diagnose.py`):

| Figure | Good from | Weak under |
|---|---|---|
| Stayed to watch | 75 % | 60 % |
| Still watching at 3 s (YouTube) or 2 s (TikTok) | 80 % | 65 % |
| Watched on average | 90 % | 70 % |
| Shares per 1,000 views | 5 | 2 |
| Saves or favourites per 1,000 views | 5 | 2 |
| Comments per 1,000 views | 2 | 0.5 |

Under 200 views there is no verdict.

**Limits of the figures.**

- No *viewed vs swiped away* through the API, so no *Stayed to watch*. The *engaged views* of the API are
  shown as such, once Analytics has the video, and are not that figure.
- YouTube Studio shows figures in real time (sources, watch time, subscribers, swipe-away share) that no
  API gives for 2 to 3 days. Nothing is read from Studio itself: that would need a Google session on the
  server, and YouTube does not allow it. The live counter of the API can also trail Studio on a new video.
- Views per hour: for 72 hours after publication, a YouTube video is sampled every 15 minutes
  (`collect.py --recent`, 2 quota units, timer `video-studio-stats-recent`); the Reach part of its
  window shows the views gained in each of the last 24 hours. Older videos keep the 6-hour rhythm.
- YouTube Analytics is 2 to 3 days behind: a new video shows *Waiting*, with its live comments and
  likes. Ratios use the views of Analytics, not the live counter.
- The retention curve is read for the 50 most recent videos.
- TikTok's API gives views, likes, comments and shares only. Typed figures are kept in
  `stats/studio.json` with the date and the views of that day (favourites are divided by those views).
- Views at 24 h need the history of that day (a sample every 6 hours).

## Lessons for the next video

The verdicts of the 7 latest videos of each platform are summed up: one **priority**, then for each
pillar *Keep*, *Adjust* or *Change*, the best and the weakest video, and the advice video by video.
The web page shows it in the **Next video** tab; **Copy for creation** copies it as text.

Before editing a new video:

```powershell
powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1            # -Cached: no new reading
```

This writes `videos\RETOURS.md` (from `stats/RETOURS.md` on the server, command
`.venv/bin/python tools/stats/feedback.py`), and `videos\SERIES.md` next to it. The folder name of each video leads to its notes and its
editing script. When the video was rendered with editkit, the biggest drop is named after the segment
of the edit ([editing.md](editing.md#timeline-file)). The videos live on the server: to read the `SUIVI.md` and the
editing script of one, copy it with `powershell -ExecutionPolicy Bypass -File tools\deploy\pull_video.ps1 <folder>`
(`-Full`: the final videos and the sources too).

With few videos, these are leads to test, not proven rules.

## Replying to YouTube comments

```powershell
powershell -ExecutionPolicy Bypass -File tools\deploy\reply_comment.ps1                       # walk through pending comments
powershell -ExecutionPolicy Bypass -File tools\deploy\reply_comment.ps1 -List                 # list them with their id
powershell -ExecutionPolicy Bypass -File tools\deploy\reply_comment.ps1 -Id <id> -Text "Thanks!"
```

- **Interactive walk**: each pending comment is shown; type the reply (Enter skips, `q` quits) and
  confirm before it is posted publicly.
- **One comment**: the id is shown on the statistics page, with the ready-to-copy command. The text
  is sent as UTF-8, so accents and emoji are kept.
- The reply is posted with the YouTube Data API (`comments.insert`, scope `youtube.force-ssl`,
  already granted); the comment is then marked as answered and the page is rebuilt.
- On the server directly: `.venv/bin/python tools/stats/reply.py --list | --interactive | <id> "text"`.

TikTok comments cannot be read or answered: the public API gives no access to them.

## What is collected

| Platform | Counters | Comments | Prerequisite |
|---|---|---|---|
| YouTube | channel subscribers; views, likes, comment count (no shares through the API) | text, author, date, likes, and **answered or not**; replies from the PC | none: current token (`youtube.readonly`, `youtube.force-ssl`) |
| TikTok | per video: views, likes, comments, shares; account: followers, following, total likes, public videos | count only (contents not available through the public API) | `video.list` and `user.info.stats` scopes (see below) |

A YouTube comment is "answered" when the account replied to it or wrote it. The "Open on YouTube"
link opens the video on that comment. TikTok counters can lag by several hours.

Matching with the `videos/` folders: YouTube by the id saved in `published.json`; TikTok by id when
known, otherwise by the start of the caption (in draft mode, TikTok does not return the id of the
final video).

## Enabling TikTok statistics (once)

1. developers.tiktok.com → the app (Sandbox if that is the one in use) → **Scopes** →
   **Add scopes** → `video.list` and `user.info.stats`. No extra product is needed.
2. **Apply changes**.
3. In `.env`: `VS_TIKTOK_SCOPES=user.info.basic,video.publish,video.upload,video.list,user.info.stats`
   (the same list as the app's Scopes).
4. Deploy, then authorize again:
   `tools\deploy\deploy_linux.ps1`, then `tools\deploy\auth_tunnel.ps1 tiktok`.

Until then, the page shows "scope missing" messages. `video.list` returns public videos only.

## Files (on the server, `stats/`, excluded from Git)

Every account has its own folder, `stats/<platform>/<account>/` (for example
`stats/youtube/ChannelA/`; the original account is `default`). Nothing is added up across accounts:
the page of a channel only shows that channel, and its medians and verdicts are computed from its own
videos.

| File | Content |
|---|---|
| `<platform>/<account>/history.jsonl` | one line per video and per collection (timestamp, counters): the basis of the changes |
| `<platform>/<account>/latest.json` | last full state: videos, counters, comments, errors |
| `youtube/<account>/analytics.json` | last reading of YouTube Analytics, used by the verdicts |
| `<platform>/<account>/studio.json` | figures typed on the web page from TikTok Studio (TikTok's API gives no watch figure) |
| `index.html` | the summary page of the default accounts |
| `RETOURS.md` | lessons for the next video (default accounts); `RETOURS.youtube-ChannelA.md` for another account (several platforms: `RETOURS.youtube-ChannelA.tiktok-ChannelA.md`; one account per platform in a file) |

Files written before accounts existed (`stats/latest.json`, `history.jsonl`, `analytics.json`,
`studio.json`) are moved to the `default` folders the first time `collect.py`, `feedback.py` or the web
page runs, and kept in `stats/before-accounts/`. `collect.py --migrate` does only that.

Server commands: `.venv/bin/python tools/stats/collect.py` (collect every account + page of the default
accounts), `--account youtube=ChannelA` (only this account, repeatable), `--render` (page only,
no network call), `--no-comments`, `--recent` (counters of the videos under 72 h only). Timer logs: `journalctl --user -u video-studio-stats -n 20`.

Lessons of another account: `pull_feedback.ps1 -Account youtube=ChannelA` (or
`feedback.py --account youtube=ChannelA`); replies: `reply.py --account ChannelA --list`.

## Quotas

A YouTube collection costs a few units of the daily quota (10,000): 1 per page of 50 videos and
1 per page of 100 comments. A reply costs 50 units. Every 6 hours, this is negligible.
