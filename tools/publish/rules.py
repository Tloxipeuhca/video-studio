"""The publication rules, read from config/publication_rules.json (docs/publication-rules.md).

Nothing is repeated in the code: a missing file or key is an error, so a rule can never be silently forgotten.
"""
from __future__ import annotations

import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "config" / "publication_rules.json"


def load(path: Path | None = None) -> dict:
    return json.loads((path or FILE).read_text(encoding="utf-8"))


def section(name: str, path: Path | None = None) -> dict:
    data = load(path)
    if name not in data:
        raise KeyError(f"{name!r} is missing from {path or FILE}")
    return data[name]
