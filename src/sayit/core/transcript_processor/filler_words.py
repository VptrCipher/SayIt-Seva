"""Remove hesitation sounds ("um", "uh") from English dictation.

Deterministic and deliberately narrow: only sounds that are never words. "er",
"like" and "you know" can carry meaning, so they are left alone, as are
"uh-huh", "uh-oh" and all-capital abbreviations.
"""

from __future__ import annotations

import re

_FILLER = r"(?:[Uu]mm*|[Uu]hm+|[Uu]hh*|[Ee]rm+)"
_PATTERN = re.compile(
    rf"(?P<before>,)?[ \t]*(?<![\w'-]){_FILLER}(?![\w'-])(?P<after>[,.]?)"
)


def remove_filler_words(text: str) -> str:
    """Return ``text`` without fillers, or unchanged if nothing else is left."""

    def drop(match: re.Match) -> str:
        # A full stop after the filler still ends the sentence before it.
        return "." if match["after"] == "." else ""

    cleaned = _PATTERN.sub(drop, text)
    if cleaned == text:
        return text
    cleaned = re.sub(r"([.?!])\.", r"\1", cleaned).lstrip(" \t,.")
    if not re.search(r"\w", cleaned):
        return text
    # A sentence that began with a filler now needs its capital.
    return re.sub(
        r"(^|[.?!]\s+)([a-z])", lambda m: m[1] + m[2].upper(), cleaned
    ) if text[:1].isupper() else cleaned
