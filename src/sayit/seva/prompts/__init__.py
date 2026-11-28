"""Every spoken / citizen-facing line lives in kn.json and hi.json."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LANGUAGES = ("kn", "hi")


@lru_cache(maxsize=None)
def load(lang: str) -> dict:
    path = Path(__file__).with_name(f"{lang}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def line(lang: str, key: str, **values) -> str:
    # The language offer is always asked in the language being offered.
    return load(lang)[key].format(**values)


def fixed_lines(lang: str) -> dict[str, str]:
    """Lines with no placeholders: these can be pre-recorded."""
    return {
        key: text
        for key, text in load(lang).items()
        if isinstance(text, str) and not key.startswith("_") and "{" not in text
    }
