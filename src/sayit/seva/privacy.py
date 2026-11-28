"""Masking helpers shared by the transcript view, audit log and receipt."""

from __future__ import annotations

import re

# Any run of 12 or more digits, optionally grouped with spaces or hyphens.
# ``\d`` also matches Kannada and Devanagari digits.
_LONG_NUMBER = re.compile(r"\d(?:[\s\-]?\d){11,}")


def contains_aadhaar_like(text: str) -> bool:
    return bool(_LONG_NUMBER.search(text or ""))


def scrub(text: str) -> str:
    """Replace Aadhaar-like numbers, keeping only the last four digits."""

    def mask(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        return "XXXX XXXX " + digits[-4:]

    return _LONG_NUMBER.sub(mask, text or "")


def mask_aadhaar(last4: str) -> str:
    return f"XXXX XXXX {last4}" if last4 else ""


def mask_phone(digits: str) -> str:
    return f"+91 XXXXXX{digits[-4:]}"
