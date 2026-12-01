# video-studio

## Before editing a new video

1. Fetch the lessons of the previous videos:
   `powershell -ExecutionPolicy Bypass -File tools\deploy\pull_feedback.ps1`
   (if the server cannot be reached, say so and use the existing `videos/RETOURS.md`, with its date).
2. Read `videos/RETOURS.md` before spotting the source: the priority, the *Change* and *Adjust*
   pillars, and the biggest drops.
3. For the best and the weakest video of the priority pillar, compare their `SUIVI.md` and editing
   scripts.
4. Tell what this video will do differently, and note it in its `SUIVI.md`.

The advice comes from rules on a few videos: leads to test, not proven rules.

## Series episodes

For an episode of a series, read `videos/SERIES.md` before writing its texts and its `publish.json`:
follow its naming. Check the new `publish.json` against the previous one.

## Editing scripts

Give timeline segments names that mean something: the statistics quote them where viewers leave.
