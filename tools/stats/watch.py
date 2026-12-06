"""YouTube watch statistics (YouTube Analytics API) and what is read from the retention curve.

The last reading is kept in stats/analytics.json: the diagnosis of the videos (diagnose.py) uses it
without calling the API again.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, timezone

import collect
from common import log, read_json

P = "analytics"
START = "2020-01-01"
METRICS = ("views", "engagedViews", "estimatedMinutesWatched", "averageViewDuration",
           "averageViewPercentage", "subscribersGained", "shares", "likes")
# read apart: if YouTube refuses them, the other figures are still there
EXTRA_METRICS = ("views", "comments", "videosAddedToPlaylists")
RETENTION_VIDEOS = 50  # most recent videos whose retention curve is read
HOOK_SECONDS = 3.0
DROP_WINDOW = 2.0      # seconds over which a drop of the curve is measured
DROP_MINIMUM = 0.05    # smaller falls are not worth a remark


def report_rows(response: dict) -> list[dict]:
    names = [h["name"] for h in response.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in response.get("rows") or []]


def report(svc, metrics, dimensions: str, videos: str, **extra) -> list[dict]:
    return report_rows(svc.reports().query(
        ids="channel==MINE", startDate=START, endDate=date.today().isoformat(),
        metrics=",".join(metrics), dimensions=dimensions, filters=f"video=={videos}", **extra).execute())


def retention(svc, video_id: str) -> list[dict]:
    return report(svc, ("audienceWatchRatio", "relativeRetentionPerformance"), "elapsedVideoTimeRatio", video_id)


# ------------------------------------------------------------- retention curve
def end_ratio(curve: list[dict]):
    """Share of views still watching at the very end (above 1 when the end is replayed)."""
    if not curve:
        return None
    last = max(curve, key=lambda r: r["elapsedVideoTimeRatio"])
    return last["audienceWatchRatio"] if last["elapsedVideoTimeRatio"] >= 0.99 else None


def _points(curve: list[dict], duration: float) -> list[tuple[float, float]]:
    return sorted((r["elapsedVideoTimeRatio"] * duration, r["audienceWatchRatio"]) for r in curve)


def ratio_at(curve: list[dict], duration: float | None, seconds: float = HOOK_SECONDS):
    """Value of the curve at a time of the video, between two points of it. None past the end."""
    if not curve or not duration or duration <= seconds:
        return None
    points = _points(curve, duration)
    if seconds <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t0 <= seconds <= t1:
            return round(v0 + (v1 - v0) * ((seconds - t0) / (t1 - t0) if t1 > t0 else 0), 4)
    return None


def biggest_drop(curve: list[dict], duration: float | None) -> dict | None:
    """Largest fall of the curve within DROP_WINDOW seconds, after the hook (which has its own figure)."""
    if not curve or not duration:
        return None
    points = _points(curve, duration)
    best, found = 0.0, None
    for i, (start, high) in enumerate(points):
        if start < HOOK_SECONDS:
            continue
        for end, low in points[i + 1:]:
            if end - start > DROP_WINDOW + 1e-6:
                break
            if high - low > best + 1e-9:
                best, found = high - low, (start, end)
    if not found or best < DROP_MINIMUM:
        return None
    return {"start": round(found[0], 1), "end": round(found[1], 1), "points": round(best * 100)}


def relative_performance(curve: list[dict]):
    """Mean of relativeRetentionPerformance: 0.5 is the median of YouTube videos of similar length."""
    values = [r["relativeRetentionPerformance"] for r in curve
              if r.get("relativeRetentionPerformance") is not None]
    return round(sum(values) / len(values), 3) if values else None


def curve_figures(curve: list[dict], duration: float | None) -> dict:
    return {"endRatio": end_ratio(curve), "hookRatio": ratio_at(curve, duration),
            "drop": biggest_drop(curve, duration), "relative": relative_performance(curve)}


# --------------------------------------------------------------------- reading
def summaries(svc, ids: list[str], durations: dict[str, float | None]) -> dict[str, dict]:
    """Figures of each video (ids: the most recent first)."""
    if not ids:
        return {}
    joined = ",".join(ids)
    videos = {r.pop("video"): r for r in report(svc, METRICS, "video", joined, sort="-views", maxResults=200)}
    try:
        for row in report(svc, EXTRA_METRICS, "video", joined, sort="-views", maxResults=200):
            video_id = row.pop("video")
            if video_id in videos:
                videos[video_id].update({k: v for k, v in row.items() if k != "views"})
    except Exception as e:  # noqa: BLE001
        log(P, f"comments and playlist additions not available: {e}")
    for video_id in ids[:RETENTION_VIDEOS]:
        if video_id in videos:
            videos[video_id].update(curve_figures(retention(svc, video_id), durations.get(video_id)))
    return videos


def youtube_videos(state: dict) -> tuple[list[str], dict[str, float | None]]:
    """(ids, durations) of the YouTube videos of a collection, the most recent first (200 at most)."""
    videos = sorted((v for v in state.get("videos", []) if v["platform"] == "youtube"),
                    key=lambda v: v.get("published") or "", reverse=True)[:200]
    return [v["id"] for v in videos], {v["id"]: v.get("duration") for v in videos}


def save_snapshot(videos: dict, account: str | None = None) -> None:
    """Atomic, like latest.json: the web page and the command line may use it at the same time.

    Kept with the YouTube account it was read for (stats/youtube/<account>/analytics.json).
    """
    account = collect.scope_of({"youtube": account})["youtube"]
    collect.write_slice_json("youtube", account, "analytics.json", {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "videos": videos})


def load_snapshot(account: str | None = None) -> dict:
    account = collect.scope_of({"youtube": account})["youtube"]
    return collect.read_slice_json("youtube", account, "analytics.json")
