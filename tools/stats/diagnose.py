"""What performs: figures of each video, comparison with the other videos, advice.

Three pillars: hook (do viewers stay?), retention (how much do they watch?), spread (do they pass it
on?). The web page and the lessons for the next video (feedback.py) both use these verdicts.

Each figure is compared with the median of the other videos of the same platform, once MIN_PEERS of
them have PEER_VIEWS views; until then with the default THRESHOLDS (starting values, not rules of the
platforms). Under MIN_VIEWS views, no verdict at all.

Percentages are kept as ratios (1 = 100 %, more with replays), "rates" are per 1,000 views.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

import collect
from common import read_json
from render import series

MIN_VIEWS = 200      # below: too early to judge
PEER_VIEWS = 500     # a video needs these views to count in the median
MIN_PEERS = 5
MARGIN = 0.10        # within 10 % of the median: typical
LESSON_VIDEOS = 7    # latest videos read for the lessons of the next one

# name: (good from, weak under); a figure absent here is only compared with the median
THRESHOLDS = {"hook3": (0.80, 0.65), "hook2": (0.80, 0.65), "stayed": (0.75, 0.60), "watched": (0.90, 0.70),
              "shares": (5, 2), "saves": (5, 2), "comments": (2, 0.5)}
PERCENTAGES = {"hook3", "hook2", "stayed", "watched", "end", "full"}
PILLARS = ("hook", "retention", "spread")
# figure that decides the verdict of a pillar: the first one with a value
PRIMARY = {"hook": ("hook3", "hook2", "stayed"), "retention": ("watched",), "spread": ("shares",)}
STUDIO_FIELDS = {"youtube": (),  # nothing is typed for YouTube
                 "tiktok": ("avgWatchSeconds", "fullWatched", "stillAt2s", "favourites")}
NAMES = {"youtube": "YouTube", "tiktok": "TikTok"}

STRONG = {"hook": "strong hook", "retention": "holds attention", "spread": "spreads well"}
WEAK = {"hook": "weak hook", "retention": "viewers leave early", "spread": "few shares"}
HEADLINE = {"hook": "Start on the strongest action", "retention": "Cut the slow part",
            "spread": "Give viewers a reason to send it to a friend"}
PREPARE = {"hook": "Before editing, choose the first image: the strongest action, readable at once.",
           "retention": "Before editing, remove every second that does not move the story forward.",
           "spread": "Before editing, decide which moment a viewer would want to show someone."}
TIPS = {"hook": {"Keep": "Keep opening this way.",
                 "Adjust": "Compare the first seconds of the best video and of the weakest.",
                 "Change": "Open on the strongest action, with no set-up before it."},
        "retention": {"Keep": "Keep this pace.", "Adjust": "Cut what slows the middle down.",
                      "Change": "Shorten the video and bring the pay-off sooner."},
        "spread": {"Keep": "Keep ending on a moment worth sending.",
                   "Adjust": "Compare the ending of the best video with the weakest.",
                   "Change": "Give viewers a reason to send it to a friend."}}


def shown(name: str, value) -> str:
    """A figure as text."""
    if value is None:
        return "—"
    if name in PERCENTAGES:
        return f"{value * 100:.0f} %"
    return f"{value:.1f}" if value < 10 else f"{value:,.0f}"


def _time(iso: str | None) -> datetime | None:
    try:
        moment = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- project files
def timeline_segments(folder: Path, meta: dict) -> list[dict]:
    """Segments of the edit, written next to the final video by editkit.render()."""
    name = meta.get("video")
    if not isinstance(name, str) or not name:
        return []
    try:
        path = (folder / name).with_suffix(".timeline.json").resolve()
        if not path.is_relative_to(folder.resolve()):
            return []
        segments = (read_json(path, {}) or {}).get("segments", [])
        return [s for s in segments if {"name", "start", "end"} <= set(s)]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def segment_of(segments: list[dict], start: float, end: float) -> str | None:
    """Name of the segment that covers most of the interval."""
    covered = {s["name"]: min(end, s["end"]) - max(start, s["start"]) for s in segments}
    best = max(covered, key=lambda name: covered[name], default=None)
    return best if best is not None and covered[best] > 0 else None


def load_studio(scope: dict | None = None) -> dict:
    """Figures typed from TikTok Studio and YouTube Studio: "platform:id" -> field -> value, views, date.

    Those of the accounts of the scope (stats/<platform>/<account>/studio.json).
    """
    scope = collect.scope_of(scope)
    typed = {}
    for platform in collect.STAT_PLATFORMS:
        typed |= collect.read_slice_json(platform, scope[platform], "studio.json")
    return typed


def save_studio(platform: str, figures: dict, scope: dict | None = None) -> None:
    """Writes the figures of one platform (the other one is left alone)."""
    account = collect.scope_of(scope)[platform]
    collect.write_slice_json(platform, account, "studio.json",
                             {k: v for k, v in figures.items() if k.split(":", 1)[0] == platform}, indent=1)


# ------------------------------------------------------------------ one video
def views_at_24h(points: list, published: str | None):
    """Views about 24 hours after publication (the history has a sample every 6 hours)."""
    start = _time(published)
    if not start:
        return None
    near = [(abs((ts - start) - timedelta(hours=24)), h) for ts, h in points
            if timedelta(hours=18) <= ts - start <= timedelta(hours=30)]
    return min(near, key=lambda p: p[0])[1].get("views") if near else None


def _rate(count, views):
    return round(count * 1000 / views, 3) if count is not None and views else None


def video_report(video: dict, analytics: dict | None, typed: dict) -> dict:
    """Figures of one video, without verdict. analytics: its line of the YouTube Analytics snapshot."""
    platform = video["platform"]
    metrics: dict[str, dict] = {}
    watch: dict = {}

    def add(name: str, value, count=None) -> None:
        if value is not None:
            metrics[name] = {"value": value} | ({"count": count} if count is not None else {})

    def percent_typed(name: str, field: str) -> None:
        if field in typed:
            add(name, typed[field]["value"] / 100)

    if platform == "youtube":
        waiting = not analytics
        a = analytics or {}
        base = video.get("views") if waiting else a.get("views")
        counts = video if waiting else a  # live counters until Analytics has the video
        for name, key in (("shares", "shares"), ("saves", "videosAddedToPlaylists"),
                          ("comments", "comments"), ("likes", "likes")):
            add(name, _rate(counts.get(key), base), counts.get(key))
        add("hook3", a.get("hookRatio"))
        percentage = a.get("averageViewPercentage")
        add("watched", None if percentage is None else percentage / 100)
        add("end", a.get("endRatio"))
        minutes = a.get("estimatedMinutesWatched")
        watch = {"avgSeconds": a.get("averageViewDuration"),
                 "watchSeconds": None if minutes is None else minutes * 60,
                 "relative": a.get("relative"), "subscribers": a.get("subscribersGained"),
                 "engaged": a.get("engagedViews"),
                 "drop": a.get("drop")}
        source = "live" if waiting else "analytics"
    else:
        waiting, base, source = False, video.get("views"), "live"
        for name, key in (("shares", "shares"), ("comments", "comments"), ("likes", "likes")):
            add(name, _rate(video.get(key), base), video.get(key))
        favourites = typed.get("favourites")
        if favourites:  # compared with the views of the day it was typed
            add("saves", _rate(favourites["value"], favourites.get("views")), favourites["value"])
        percent_typed("hook2", "stillAt2s")
        percent_typed("full", "fullWatched")
        seconds = (typed.get("avgWatchSeconds") or {}).get("value")
        watch = {"avgSeconds": seconds}
        if seconds is not None and video.get("duration"):
            add("watched", round(seconds / video["duration"], 4))

    pillars = {pillar: next((n for n in PRIMARY[pillar] if n in metrics), None) for pillar in PILLARS}
    return {"platform": platform, "id": video["id"], "published": video.get("published"),
            "duration": video.get("duration"), "views": video.get("views"), "base_views": base,
            "source": source, "waiting": waiting, "enough": not waiting and (base or 0) >= MIN_VIEWS,
            "metrics": metrics, "pillars": pillars, "watch": watch, "studio": typed}


# ------------------------------------------------------------------ comparison
def grade(name: str, value, peers: list) -> dict:
    """status: good, average, weak or None; basis: "median" of the peers or default "threshold"."""
    if len(peers) >= MIN_PEERS:
        middle = median(peers)
        if middle:
            status = ("good" if value >= middle * (1 + MARGIN) - 1e-9
                      else "weak" if value <= middle * (1 - MARGIN) + 1e-9 else "average")
        else:
            status = "good" if value > 0 else "average"
        return {"status": status, "basis": "median", "ref": round(middle, 4), "peers": len(peers)}
    if name in THRESHOLDS:
        good, weak = THRESHOLDS[name]
        status = "good" if value >= good else "weak" if value < weak else "average"
        return {"status": status, "basis": "threshold", "good": good, "weak": weak}
    return {"status": None, "basis": None}


def compare(reports: list[dict]) -> None:
    """Adds the verdict of every figure, comparing the videos of each platform with each other."""
    for report in reports:
        others = [r for r in reports if r is not report and r["platform"] == report["platform"]]
        counted = [r for r in others if not r["waiting"] and (r["base_views"] or 0) >= PEER_VIEWS]
        report["peers"] = len(counted)
        for name, metric in report["metrics"].items():
            if not report["enough"]:
                metric.update(status=None, basis=None)
                continue
            metric.update(grade(name, metric["value"],
                                [r["metrics"][name]["value"] for r in counted if name in r["metrics"]]))
        if report.get("views24"):
            values = [r["views24"]["value"] for r in others if r.get("views24")]
            report["views24"]["median"] = median(values) if len(values) >= MIN_PEERS else None


def status_of(report: dict, pillar: str):
    name = report["pillars"].get(pillar)
    return report["metrics"][name].get("status") if name else None


def _versus(metric: dict, name: str) -> str:
    if metric.get("basis") == "median":
        return f" against a median of {shown(name, metric['ref'])}"
    return ""


def advice_for(report: dict, pillar: str) -> str:
    name = report["pillars"][pillar]
    metric = report["metrics"][name]
    value = shown(name, metric["value"])
    if pillar == "hook":
        moment = {"hook3": "are still watching at 3 s", "hook2": "are still watching at 2 s",
                  "stayed": "stayed to watch"}[name]
        return f"{value} {moment}{_versus(metric, name)}. {TIPS['hook']['Change']}"
    if pillar == "retention":
        text = f"Viewers watch {value} on average{_versus(metric, name)}."
        drop = report["watch"].get("drop")
        if drop:
            where = f" (segment “{drop['segment']}”)" if drop.get("segment") else ""
            return (f"{text} Re-cut {drop['start']:g}–{drop['end']:g} s{where}, "
                    f"where the curve loses {drop['points']} points.")
        return f"{text} {TIPS['retention']['Change']}"
    return (f"{value} shares per 1,000 views{_versus(metric, name)}. "
            f"Next time, {HEADLINE['spread'][0].lower()}{HEADLINE['spread'][1:]}.")


def verdict(report: dict) -> dict:
    """{title, advice, priority}: what to remember of this video and what to change next time."""
    def out(title: str, advice: str, priority: str | None = None) -> dict:
        return {"title": title, "advice": advice, "priority": priority}

    typed_missing = report["platform"] == "tiktok" and not (report["pillars"]["hook"]
                                                            and report["pillars"]["retention"])
    add_figures = " Add the TikTok Studio figures to judge the hook and the retention." if typed_missing else ""
    if report["waiting"]:
        return out("Waiting for YouTube Analytics",
                   "Watch figures usually arrive 2 to 3 days after publication.")
    if not report["enough"]:
        return out("Not enough views yet", f"A verdict needs at least {MIN_VIEWS} views.")
    statuses = {p: status_of(report, p) for p in PILLARS}
    strong = [p for p in PILLARS if statuses[p] == "good"]
    weak = [p for p in PILLARS if statuses[p] == "weak"]
    if not any(statuses.values()):
        return out("No verdict yet", add_figures.strip() or "The watch figures are not available.")
    parts = ([STRONG[strong[-1] if "hook" not in strong else "hook"]] if strong else []) + (
        [WEAK[weak[0]]] if weak else [])
    if weak:
        title = ", ".join(parts)
        return out(title[0].upper() + title[1:], advice_for(report, weak[0]) + add_figures, weak[0])
    average = [p for p in PILLARS if statuses[p] == "average"]
    title = STRONG[strong[0]] if strong else "close to your usual"
    if average:
        tip = TIPS[average[0]]["Adjust"]
        advice = f"Nothing is weak. To progress, work on the {average[0]}: {tip[0].lower()}{tip[1:]}"
    elif len(strong) == len(PILLARS):
        advice = "Keep this recipe: reuse its opening, its pace and its ending."
    else:  # some pillars are not measured: only praise what is
        advice = " ".join(TIPS[p]["Keep"] for p in strong)
    return out(title[0].upper() + title[1:], advice + add_figures, average[0] if average else None)


def build_reports(state: dict, history: list[dict], local: list[dict], snapshot: dict,
                  studio: dict, root: Path) -> dict[str, dict]:
    """"platform:id" -> report with figures and verdicts, for every video of the last collection."""
    projects = {lv["folder"]: lv for lv in local}
    watched = snapshot.get("videos", {})
    collected = _time(state.get("collected_at"))
    reports = []
    for video in state.get("videos", []):
        platform = video["platform"]
        if platform not in NAMES:
            continue
        match = collect.match_youtube if platform == "youtube" else collect.match_tiktok
        folder = match(video, local) or video.get("folder")
        project = projects.get(folder)
        report = video_report(video, watched.get(video["id"]) if platform == "youtube" else None,
                              studio.get(f"{platform}:{video['id']}", {}))
        report["folder"] = folder if project else None
        report["title"] = (project or {}).get("title") or video.get("title") or "(untitled)"
        drop = report["watch"].get("drop")
        if drop and project:
            segments = timeline_segments(root / "videos" / folder, project.get("meta") or {})
            report["watch"]["drop"] = drop | {"segment": segment_of(segments, drop["start"], drop["end"])}
        points = series(history, platform, video["id"])
        if collected and not video.get("stale") and (not points or points[-1][0] < collected):
            points.append((collected, video))
        early = views_at_24h(points, video.get("published"))
        if early is not None:
            report["views24"] = {"value": early}
        reports.append(report)
    compare(reports)
    for report in reports:
        report["verdict"] = verdict(report)
    return {f"{r['platform']}:{r['id']}": r for r in reports}


# --------------------------------------------------- lessons for the next video
def _pillar_lesson(videos: list[dict], pillar: str) -> dict | None:
    """What the latest videos say about one pillar (one figure only, so that values compare)."""
    names = [r["pillars"][pillar] for r in videos if status_of(r, pillar)]
    if not names:
        return None
    name = max(PRIMARY[pillar], key=names.count)
    rated = [r for r in videos if r["metrics"].get(name, {}).get("status")]
    values = [(r["metrics"][name]["value"], r) for r in rated]
    def pick(entry):
        return {"title": entry[1]["title"], "folder": entry[1]["folder"], "value": entry[0]}

    return {"metric": name, "rated": len(rated),
            "weak": sum(r["metrics"][name]["status"] == "weak" for r in rated),
            "good": sum(r["metrics"][name]["status"] == "good" for r in rated),
            "drops": [r["watch"]["drop"]["start"] for r in rated if r["watch"].get("drop")],
            "median": median(v for v, _ in values),
            "best": pick(max(values, key=lambda e: e[0])),
            "weakest": pick(min(values, key=lambda e: e[0])) if len(values) > 1 else None}


def _advise(pillar: str, lesson: dict, focus: bool) -> None:
    """Keep, Adjust or Change: the priority and any pillar weak on a third of the videos must change."""
    weak, drops = lesson["weak"], lesson.pop("drops")
    tag = ("Change" if focus or (weak and weak * 3 >= lesson["rated"])
           else "Keep" if lesson["good"] and not weak else "Adjust")
    tip = TIPS[pillar][tag]
    if pillar == "retention" and len(drops) >= 2:
        tip += f" The biggest drops start around {median(drops):.0f} s."
    lesson.update(tag=tag, tip=tip)


def lessons(reports: dict[str, dict], now: datetime) -> dict:
    """Per platform: what to keep, adjust or change, from the latest videos with a verdict."""
    platforms = {}
    for platform in NAMES:
        ordered = sorted((r for r in reports.values() if r["platform"] == platform),
                         key=lambda r: r["published"] or "", reverse=True)
        if not ordered:
            continue
        judged = [r for r in ordered if any(status_of(r, p) for p in PILLARS)][:LESSON_VIDEOS]
        oldest = judged[-1]["published"] or "" if judged else ""
        waiting = [r for r in ordered if r not in judged and (r["published"] or "") >= oldest]
        pillars = {p: _pillar_lesson(judged, p) for p in PILLARS}
        known = {p: lesson for p, lesson in pillars.items() if lesson}
        focus = max((p for p in known if known[p]["weak"]),
                    key=lambda p: known[p]["weak"] / known[p]["rated"], default=None)
        for pillar, lesson in known.items():
            _advise(pillar, lesson, pillar == focus)
        priority = None
        if focus:
            lesson = known[focus]
            priority = {"pillar": focus, "headline": HEADLINE[focus],
                        "detail": f"The {focus} is weak on {lesson['weak']} of your last {lesson['rated']} "
                                  f"video(s). {PREPARE[focus]}"}
        videos = [{"title": r["title"], "folder": r["folder"], "published": r["published"],
                   "platform": platform, "id": r["id"],
                   "pillars": {p: _cell(r, p) for p in PILLARS},
                   "drop": r["watch"].get("drop"), "verdict": r["verdict"]} for r in judged]
        platforms[platform] = {"priority": priority, "pillars": pillars, "videos": videos,
                               "waiting": [{"title": r["title"], "reason": r["verdict"]["title"]}
                                           for r in waiting]}
    return {"generated_at": now.isoformat(timespec="seconds"), "platforms": platforms}


def _cell(report: dict, pillar: str) -> dict | None:
    name = report["pillars"][pillar]
    if not name:
        return None
    metric = report["metrics"][name]
    return {"metric": name, "value": metric["value"], "status": metric.get("status")}


def markdown(brief: dict) -> str:
    """The lessons as a document, read before starting a new video."""
    def cell(text) -> str:
        return str(text).replace("|", "\\|").replace("\n", " ")

    mark = {"good": "▲", "average": "=", "weak": "▼", None: ""}
    unit = {"hook3": "at 3 s", "hook2": "at 2 s", "stayed": "stayed", "watched": "watched",
            "shares": "shares /1,000"}
    lines = ["# Lessons for the next video", "",
             f"Generated on {brief['generated_at']}. With few videos these are leads to test, not proven rules.",
             "▲ above your median or good · = close to it · ▼ below it or weak."]
    if not brief["platforms"]:
        lines += ["", "No video collected yet."]
    for platform, data in brief["platforms"].items():
        lines += ["", f"## {NAMES[platform]}", ""]
        if data["priority"]:
            p = data["priority"]
            lines += [f"**Priority: {p['pillar']}. {p['headline']}.** {p['detail']}", ""]
        rows = [(p, v) for p, v in data["pillars"].items() if v]
        if not rows:
            lines.append("Not enough data for a verdict yet.")
        else:
            lines += ["| Pillar | Verdict | Your median | Best | Weakest | What to do |", "|---|---|---|---|---|---|"]
            for pillar, v in rows:
                name = v["metric"]
                ends = [f"{cell(e['title'])} ({shown(name, e['value'])})" if e else "—"
                        for e in (v["best"], v["weakest"])]
                lines.append(f"| {pillar.title()} | {v['tag']} | {shown(name, v['median'])} {unit[name]} "
                             f"| {ends[0]} | {ends[1]} | {cell(v['tip'])} |")
        if data["videos"]:
            lines += ["", "### Video by video", "",
                      "| Video | Folder | Hook | Retention | Spread | Biggest drop | Advice |",
                      "|---|---|---|---|---|---|---|"]
            for video in data["videos"]:
                figures = [f"{mark[c['status']]} {shown(c['metric'], c['value'])}".strip() if c else "—"
                           for c in video["pillars"].values()]
                drop = video["drop"]
                where = "—" if not drop else f"{drop['start']:g}–{drop['end']:g} s, −{drop['points']} pts" + (
                    f", segment “{cell(drop['segment'])}”" if drop.get("segment") else "")
                lines.append(f"| {cell(video['title'])} | {cell(video['folder'] or '—')} | "
                             + " | ".join(figures) + f" | {where} | {cell(video['verdict']['advice'])} |")
        if data["waiting"]:
            lines += ["", "Not judged yet: " + "; ".join(
                f"{cell(w['title'])} ({w['reason'][0].lower()}{w['reason'][1:]})" for w in data["waiting"]) + "."]
    return "\n".join(lines) + "\n"
