# Editing toolkit

Each video has its own script in `videos/<folder>/montage/`. It describes the edit as data and calls
`editkit.render()` (`tools/montage/`). All effects below are optional.

```python
import editkit as ek

tl = ek.Timeline([
    dict(name="dive", s=44.0, e=47.0, audio="underwater"),
    *ek.speed_ramp("attack", 115.2, 116.2, start=1.2, end=0.3),
    ek.replay("again", 115.8, 116.4),
    dict(name="freeze", s=119.4, freeze=True, dur=2.0, zoom=[(0.0, 1.0), (2.0, 1.2)]),
], default_crop=(460, 0, 1080))

overlays = [
    dict(img=ek.headline(["TOO LATE"]), y=1500, s=tl.start("freeze"), e=tl.total, anim="stamp"),
]
ek.render(SRC, OUT, tl, overlays, sfx=[(tl.start("freeze"), "trombone", 0.5, {})], loudness=-14)
```

Files: `editkit.py` (timeline, texts, sounds, rendering), `effects.py` (video and audio effects),
`animations.py` (animated overlays, pointers, gauge).

## Segments

| Key | Effect |
|---|---|
| `name`, `s`, `e` | Name, start and end in **source** seconds |
| `speed` | `2.0` twice as fast, `0.5` half speed |
| `crop` | `(x, y, side)` square in source pixels (default: `default_crop`). It must fit the decoded picture: a 1920x1088 stream flagged as cropped is 1080 high |
| `reverse` | Played backwards with the "rewind" look |
| `freeze`, `dur` | Still frame of `s` held `dur` seconds |
| `plain` | Freeze frame with the colours of the video (no extra contrast or vignette) |
| `shake_at` | Source time of a camera shake |
| `mute` | No source sound |
| `extra` | Any FFmpeg video filter, for example `"hue=s=0"` |
| `zoom` | Keys `(source time, factor)`, factor ≥ 1, see below |
| `zoom_center` | `(x, y)` fractions of the square picture the zoom aims at (default `(0.5, 0.5)`) |
| `smooth` | `True`: interpolates the missing frames of a slow motion |
| `motion_blur` | Number of frames mixed together, for example `5` |
| `trail` | Persistence of bright areas, `0` to `1`, for example `0.93` |
| `audio` | Sound effect on the source audio, see below |
| `transition` | Transition from the previous segment: `"fade"` (0.3 s) or `("wipeleft", 0.25)` |

### Zoom

```python
zoom=ek.punch(116.05, 1.45)          # sudden punch-in at this source time
zoom=ek.push(106.0, 111.0, 1.3)      # slow approach
zoom=[(106.0, 1.0), (107.0, 1.5, 0.7, 0.4), (108.0, 1.0)]   # any keys; a key may carry its own centre
```

Times are source seconds, so they follow the speed and the reverse. On a freeze frame they count from
the start of the freeze.

### Speed ramp and replay

- `*ek.speed_ramp(name, s, e, start=1.0, end=0.3, steps=6, ...)`: the speed changes step by step.
  `tl.start(name)`, `tl.end(name)` and `tl.at(name, t)` cover the whole ramp. Extra keys apply to every
  step. With a strong slow-down, the source sound can be choppy: add `mute=True` and use sound effects.
- `ek.replay(name, s, e, speed=0.4, factor=1.5, center=(0.5, 0.5), ...)`: a moment shown again, slower and
  zooming. `ek.replay_tag()` is the matching label.

### Smooth slow motion

`smooth=True` (with `speed` below 1) is slow to render and can distort fast moving objects: check the
result.

### Sound effects on the source audio

`audio=` takes a preset, a raw FFmpeg filter, or a list of both: `audio=["echo", "volume=0.8"]`.

| Preset | Sound |
|---|---|
| `underwater` | Dull, with a short resonance |
| `muffled` | Behind a wall |
| `echo` | Repeats |
| `phone` | Telephone or radio |
| `deep` | Lower voice, same duration |

An echo stops at the end of its segment.

### Transitions

Any [xfade](https://ffmpeg.org/ffmpeg-filters.html#xfade) name (`fade`, `fadewhite`, `wipeleft`,
`slideup`, `circleopen`...). Both segments are visible during the transition, so the video gets shorter
by its duration: always place overlays and sounds with `tl.start()` / `tl.at()`.

## Overlays

`dict(img=..., y=..., s=..., e=...)`, with `s` and `e` in **output** seconds.

| Key | Effect |
|---|---|
| `img` | `headline()`, `pill()`, `bubble()`, `rewind_tag()`, `replay_tag()`, `ring()`, `arrow()`, `gauge()`, `words()` |
| `x`, `y` | Top left corner of the picture (`x` is centred by default) |
| `dy` | Slide-in distance (50 for still pictures, 0 for animated ones) |
| `fade` | Fade duration; the fade-out is automatic before the end of the video |
| `anim` | `"pop"` (grows and overshoots), `"stamp"` (slams down, tilted), `"pulse"` (beats) |
| `path` | Keys `(output time, X, Y)` followed by the picture instead of `x`, `y` |

`headline()` and `bubble()` take a **list** of lines.

### Circle and arrow

`ek.ring(radius)` is centred on the path; `ek.arrow(length, angle)` puts its **tip** on it (`angle`:
0 points right, 90 down). `tl.point(segment, source time, x, y)` turns a pixel read on a source frame into
a path key, taking the crop and the zoom into account:

```python
dict(img=ek.ring(130), s=tl.start("fin"), e=tl.end("fin"), anim="pulse",
     path=[tl.point("fin", 106.0, 900, 450), tl.point("fin", 108.5, 1000, 520)])
```

The path is linear between keys: add keys to follow a curved movement. The shake is not taken into
account.

### Gauge and word-by-word text

```python
dict(img=ek.gauge("OXYGEN", [(0.0, 1.0), (5.0, 0.0)]), y=1520, s=s, e=e)     # (seconds after s, value 0-1)
dict(img=ek.gauge("DANGER", [(0.0, 0.1), (3.0, 1.0)], danger=True), ...)     # alert on high values
dict(img=ek.words("wait... is that a dolphin?", per_word=0.25), y=160, s=s, e=e)
dict(img=ek.words("not a dolphin", times=[0.0, 0.4, 0.9]), ...)              # to match a voice
```

The word times are given by hand: there is no automatic transcription.

## Quiz

`quiz.py` (`import quiz`):

```python
ek.set_fps(25)                                   # the rate of the source, before the Timeline
dict(img=quiz.countdown(5), y=130, s=s, e=s + 5)
dict(img=quiz.choices(["45°", "55°", "65°"], correct=1, reveal=2.0), y=1290, s=s, e=e)
dict(img=quiz.counter(4), y=300, s=s, e=e)     # a number growing by 4 each second
overlays += quiz.subtitles(SRT, tl, y=1520)      # word by word, from the .srt of the source
```

The subtitles share the time of each cue between its words according to their length: close to the
voice, not exact. Frozen, muted and reversed segments have none.

## render()

| Argument | Effect |
|---|---|
| `flashes` | `[(time, opacity, duration)]` white flashes |
| `glitches` | `[(time, duration)]` colour shift, noise and torn bands, under the overlays |
| `loudness` | Target in LUFS, `-14` for the platforms, so that all videos sound equally loud (approximate on short videos). Default: mix unchanged |
| `cover_at` | Output time of the frame repeated at the start, used as cover |
| `grade`, `game_volume`, `crf` | Colour filter, source volume, quality |

`ek.normalize_loudness(video, out, -14)` also works on an already rendered video.

## Timeline file

After a render, `render()` writes `<video>.timeline.json` next to the video: the name and the output
times of each segment (a speed ramp counts as one). `push_video.ps1` sends it with `output/`, and the
statistics use it to name the segment where viewers leave. Give segments names that mean something
(`"bike theft"`, not `"s3"`).

## Sound effects

`sfx` events are `(time, kind, gain, options)`.

| Kind | Sound | Options |
|---|---|---|
| `ding`, `pop`, `click` | Short notes | `ding`: `f`, `dur` |
| `boom`, `thump` | Impact, heartbeat | `dur`; `thump`: `f` |
| `whoosh`, `splash` | Movement, water | `dur`; `whoosh`: `f0`, `f1` |
| `drone` | Rising tension | `f`, `dur` |
| `scratch` | Record scratch | `dur` |
| `trombone` | Sad trombone, about 2 s | `f`, `note`, `last` |
| `tinnitus` | Ringing ears | `f`, `dur` |
| `bubbles` | Air bubbles | `dur`, `rate` |

## Check

`python -m pytest tests/test_montage.py` renders a short synthetic video with every effect.
`--keep-graph` after an editing script keeps the FFmpeg filter graph next to the output.

## Shorts: hook first, loop without a cut (standard of 2026-12-15)

The figure and the stake are on screen from frame 0, the last frame is the first frame (the Short loops without
anyone noticing), and the end opens a question the full lesson answers. Model and helpers:
`tools/montage/lesson_shorts/lesson_shorts.py` (`angle_v2`, `fixed`, `triangle_angle`).
Rules, checks and publication: skill `creer-short` of the creation-studio project.
