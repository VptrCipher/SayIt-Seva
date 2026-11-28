"""Name / date of birth / gender comparison.

The app only compares and flags. It never edits a document value and never says
which document is wrong.

Calibration note: a difference of only an honorific ("Kamalamma" on one
document, "Kamala" on the other) is a MISMATCH, even though Jaro-Winkler scores
it very high. With an initial present ("K. Kamala") it is a possible match.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .translit import romanise

MATCH = "match"
POSSIBLE = "possible_match"
MISMATCH = "mismatch"
NOT_AVAILABLE = "not_available"

JARO_WINKLER_THRESHOLD = 0.85
HONORIFICS = ("amma", "appa", "akka", "anna", "ayya", "bai")


def jaro_winkler(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    window = max(max(len(a), len(b)) // 2 - 1, 0)
    used = [False] * len(b)
    a_hits = []
    for i, char in enumerate(a):
        for j in range(max(0, i - window), min(len(b), i + window + 1)):
            if not used[j] and b[j] == char:
                used[j] = True
                a_hits.append(char)
                break
    if not a_hits:
        return 0.0
    b_hits = [c for c, hit in zip(b, used) if hit]
    transposed = sum(x != y for x, y in zip(a_hits, b_hits)) / 2
    m = len(a_hits)
    jaro = (m / len(a) + m / len(b) + (m - transposed) / m) / 3
    prefix = 0
    for x, y in zip(a[:4], b[:4]):
        if x != y:
            break
        prefix += 1
    return jaro + prefix * 0.1 * (1 - jaro)


def normalise_name(name: str) -> list[str]:
    """Lower-case Roman tokens; a free-standing honorific joins its name."""
    roman = romanise(name or "").lower()
    tokens = re.findall(r"[a-z]+", roman)
    merged: list[str] = []
    for token in tokens:
        if token in HONORIFICS and merged and len(merged[-1]) > 1:
            previous = merged.pop()
            if previous.endswith("a") and token.startswith("a"):
                previous = previous[:-1]
            token = previous + token
        merged.append(token)
    return merged


def _skeleton(word: str) -> str:
    """Collapse common spelling variation (Lakshmi/Laxmi, Kamalamma/Kamalama)."""
    word = word.replace("ksh", "x").replace("w", "v").replace("ee", "i")
    word = word.replace("oo", "u").replace("th", "t").replace("dh", "d")
    word = word.replace("sh", "s")
    return re.sub(r"(.)\1+", r"\1", word)


def _honorific_only(a: str, b: str) -> bool:
    """True when one name is the other plus an honorific suffix."""
    a, b = _skeleton(a), _skeleton(b)
    if a == b:
        return False
    short, long = sorted((a, b), key=len)
    for honorific in HONORIFICS:
        suffix = _skeleton(honorific)
        for stem in (short, short[:-1] if short.endswith("a") else short):
            if long == stem + suffix:
                return True
    return False


def compare_names(a: str, b: str) -> str:
    left, right = normalise_name(a), normalise_name(b)
    if not left or not right:
        return NOT_AVAILABLE
    if "".join(left) == "".join(right):
        return MATCH
    if _skeleton("".join(left)) == _skeleton("".join(right)):
        return POSSIBLE
    if sorted(left) == sorted(right):
        return POSSIBLE

    left_initials = [t for t in left if len(t) == 1]
    right_initials = [t for t in right if len(t) == 1]
    if left_initials or right_initials:
        return _compare_with_initials(left, right)

    joined_left, joined_right = "".join(left), "".join(right)
    if _honorific_only(joined_left, joined_right):
        return MISMATCH
    if len(left) != len(right):
        return MISMATCH
    score = jaro_winkler(_skeleton(joined_left), _skeleton(joined_right))
    return POSSIBLE if score >= JARO_WINKLER_THRESHOLD else MISMATCH


def _compare_with_initials(left: list[str], right: list[str]) -> str:
    def split(tokens):
        return (
            [t for t in tokens if len(t) == 1],
            [t for t in tokens if len(t) > 1],
        )

    li, lw = split(left)
    ri, rw = split(right)
    if not lw or not rw:
        return MISMATCH
    remaining_l, remaining_r = list(lw), list(rw)
    paired = False
    for word in lw:
        for other in remaining_r:
            similar = (
                _skeleton(word) == _skeleton(other)
                or _honorific_only(word, other)
                or jaro_winkler(word, other) >= 0.92
            )
            if similar:
                remaining_r.remove(other)
                remaining_l.remove(word)
                paired = True
                break
    if not paired:
        return MISMATCH
    # Every initial must be consistent with a spare full word, if there is one.
    for initials, spare in ((li, remaining_r), (ri, remaining_l)):
        if spare and initials:
            if not all(any(w.startswith(i) for w in spare) for i in initials):
                return MISMATCH
    return POSSIBLE


@dataclass(frozen=True)
class Dob:
    year: int
    month: int | None = None
    day: int | None = None
    approximate: bool = False


def parse_dob(text: str) -> Dob | None:
    """Year only, DD/MM/YYYY or YYYY-MM-DD. Raises ValueError otherwise."""
    text = (text or "").strip()
    if not text:
        return None
    if m := re.fullmatch(r"(\d{4})", text):
        year, month, day = int(m[1]), None, None
    elif m := re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", text):
        day, month, year = int(m[1]), int(m[2]), int(m[3])
    elif m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
        year, month, day = int(m[1]), int(m[2]), int(m[3])
    else:
        raise ValueError("Use YYYY or DD/MM/YYYY")
    if not 1880 <= year <= 2100:
        raise ValueError("Year of birth is not plausible")
    if month is not None and not (1 <= month <= 12 and 1 <= day <= 31):
        raise ValueError("Month or day is not valid")
    return Dob(year, month, day)


def compare_dob(a: Dob | None, b: Dob | None) -> str:
    """Compare at the precision both sides have."""
    if a is None or b is None:
        return NOT_AVAILABLE
    gap = abs(a.year - b.year)
    if a.approximate or b.approximate:
        if gap == 0:
            return MATCH
        return POSSIBLE if gap == 1 else MISMATCH
    if gap:
        return MISMATCH
    if a.month is not None and b.month is not None:
        return MATCH if (a.month, a.day) == (b.month, b.day) else MISMATCH
    return MATCH


def normalise_gender(text: str) -> str | None:
    value = (text or "").strip().lower()
    if not value:
        return None
    if value in ("f", "female", "ಹೆಣ್ಣು", "ಮಹಿಳೆ", "महिला", "स्त्री"):
        return "female"
    if value in ("m", "male", "ಗಂಡು", "ಪುರುಷ", "पुरुष"):
        return "male"
    if value in ("o", "other", "transgender", "t"):
        return "other"
    raise ValueError("Gender must be female, male or other")


def compare_gender(a: str | None, b: str | None) -> str:
    left, right = normalise_gender(a or ""), normalise_gender(b or "")
    if left is None or right is None:
        return NOT_AVAILABLE
    return MATCH if left == right else MISMATCH
