"""TikTok caption helper."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "publish"))

from caption import limit_hashtags  # noqa: E402


def test_keeps_the_first_five_hashtags():
    text, dropped = limit_hashtags("Hello #1 👇\n\n#a #b #c #d #e #f")
    assert text == "Hello #1 👇\n\n#a #b #c #d #e"
    assert dropped == ["#f"]


def test_short_caption_unchanged():
    assert limit_hashtags("Hello\n\n#a #b") == ("Hello\n\n#a #b", [])
