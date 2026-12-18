# video-studio

## Before editing a new video

1. Fetch the lessons of the previous videos:
   `powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1`
   (it also copies `videos/SERIES.md`; if the server cannot be reached, say so and use the existing
   `videos/RETOURS.md`, with its date).
2. Read `videos/RETOURS.md` before spotting the source: the priority, the *Change* and *Adjust*
   pillars, and the biggest drops.
3. For the best and the weakest video of the priority pillar, compare their `SUIVI.md` and editing
   scripts: the videos are kept on the server, so copy each one first with
   `powershell -ExecutionPolicy Bypass -File tools\deploy\pull_video.ps1 <folder>` (add `-Full` for the files).
4. Tell what this video will do differently, and note it in its `SUIVI.md`.

If the video goes to another channel (`"accounts"` in its `publish.json`), fetch and read the lessons of
that channel: `pull_feedback.ps1 -Account youtube=<name>` writes `videos\RETOURS.youtube-<name>.md` (two platforms on other accounts:
`RETOURS.youtube-<name>.tiktok-<name>.md`). Each
channel has its own figures and medians; do not mix them.

The advice comes from rules on a few videos: leads to test, not proven rules.

## Series episodes

For an episode of a series, read `videos/SERIES.md` before writing its texts and its `publish.json`:
follow its naming. Check the new `publish.json` against the previous one.

## Editing scripts

Give timeline segments names that mean something: the statistics quote them where viewers leave.

## Where the videos live

The server (`videos/` in the production folder) is the reference for every video: publish.json (with `kind` and
`related_to`), output/, published.json, SUIVI.md, montage/, source/. The PC `videos\` only holds the video being
edited and the copies made by `pull_feedback.ps1` and `pull_video.ps1`: it can be emptied at any time. A new video is sent with
`tools\deploy\push_video.ps1 videos\<folder>` as soon as its publish.json is ready (without `-Schedule`, nothing
is published); do not leave it only on the PC. The web page reads the server's folders: a folder that was not
sent is not in its table. Code goes with `tools\deploy\deploy_linux.ps1` (back up `stats/` first).
