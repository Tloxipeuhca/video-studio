"""Ready-to-paste TikTok caption (drafts sent in "inbox" mode arrive without any).

    python tools/publish/caption.py videos/<folder>      (folder, publish.json or .mp4)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from common import PublishError, caption_for, die, load_meta, video_for

MAX_HASHTAGS = 5  # TikTok composer limit
HASHTAG = re.compile(r"(?<!\S)#(?=\d*[^\W\d])\w+")  # at least one non-digit: "#2" is a number


def limit_hashtags(text: str, maximum: int = MAX_HASHTAGS) -> tuple[str, list[str]]:
    """Keeps the first hashtags of the text; returns (text, dropped hashtags)."""
    extra = list(HASHTAG.finditer(text))[maximum:]
    for m in reversed(extra):
        text = text[:m.start()].rstrip(" ") + text[m.end():]
    return text.strip(), [m.group() for m in extra]


def main() -> None:
    ap = argparse.ArgumentParser(description="TikTok caption of a video")
    ap.add_argument("video", type=Path)
    a = ap.parse_args()
    try:
        text, dropped = limit_hashtags(caption_for(load_meta(video_for(a.video)), "tiktok"))
    except PublishError as e:
        die(f"ERROR: {e}")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    if dropped:
        print(f"Left out (more than {MAX_HASHTAGS} hashtags): {' '.join(dropped)}", file=sys.stderr)


if __name__ == "__main__":
    main()
