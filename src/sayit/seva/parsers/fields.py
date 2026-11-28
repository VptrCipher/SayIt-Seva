"""Field parsers: one answer sentence -> one validated value."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any

from .. import calc
from ..translit import romanise
from .numbers import find_numbers, parse_digit_string, pick_number
from .textnorm import keys, normalise_token, tokenize
from .yesno import NO_WORDS


@dataclass
class Parsed:
    ok: bool
    value: Any = None
    reason: str = ""  # "unclear" | "out_of_range"
    heard: float | None = None  # the rejected number, to repeat back


def _fail(reason: str = "unclear", heard: float | None = None) -> Parsed:
    return Parsed(False, None, reason, heard)


_RUPEE = keys(
    "ರೂಪಾಯಿ ರೂಪಾಯ್ ರೂಪೀಸ್ ರುಪೀಸ್ ರೂ रुपये रुपया रुपए रुपीज़ rupayi rupees rupee rupaye rs"
)
_DAY = keys("ದಿನ ದಿವಸ ಡೇಸ್ दिन डेज़ dina divasa din days day")
_MONTH = keys(
    "ತಿಂಗಳು ತಿಂಗಳ ಮಂತ್ಸ್ ಮಂತ್ महीने महीना मंथ tingalu tingala months month mahine mahina"
)
_AGE = keys("ವರ್ಷ ವರುಷ ಇಯರ್ಸ್ साल वर्ष varsha varusha years year saal sal")
_ACRE = keys("ಎಕರೆ ಎಕ್ರೆ ಎಕರ್ ಏಕರ್ एकड़ एकर acre acres ekare ekar ekad")
_GUNTA = keys("ಗುಂಟೆ ಗುಂಟ ಗುಂಟಾ गुंठा गुंठे गुंटा gunta gunte guntas guntha")
_LAND_FILLER = keys(
    "ಇದೆ ಜಮೀನು ಜಮೀನ್ ಅಷ್ಟೇ ಮಾತ್ರ ಹೊಲ ide jameenu ashte matra hola "
    "है ज़मीन जमीन खेत बस hai zameen bas land only"
)


def _integer_field(kind: str, text: str, units: set[str]) -> Parsed:
    value = pick_number(text, units)
    if value is None:
        return _fail()
    if value != int(value):
        return _fail("out_of_range", value)
    try:
        calc.validate(kind, value)
    except calc.OutOfRange:
        return _fail("out_of_range", value)
    return Parsed(True, int(value))


def parse_daily(text: str) -> Parsed:
    return _integer_field("daily", text, _RUPEE)


def parse_days(text: str) -> Parsed:
    return _integer_field("days", text, _DAY)


def parse_months(text: str) -> Parsed:
    return _integer_field("months", text, _MONTH)


def parse_birth_year(text: str, current_year: int | None = None) -> Parsed:
    """Accepts a birth year or an age (flagged approximate)."""
    current_year = current_year or dt.date.today().year
    numbers = [n.value for n in find_numbers(tokenize(text))]
    # "nineteen sixty one" arrives as [19, 61].
    if len(numbers) >= 2 and numbers[0] in (19, 20) and numbers[1] < 100:
        numbers = [numbers[0] * 100 + numbers[1]] + numbers[2:]
    value = pick_number(text, _AGE) if len(numbers) != 1 else numbers[0]
    if value is None:
        value = numbers[0] if len(set(numbers)) == 1 else None
    if value is None or value != int(value):
        return _fail()
    value = int(value)
    try:
        if value >= 1000:
            calc.validate_birth_year(value, current_year)
            return Parsed(True, {"year": value, "approximate": False, "age": None})
        year = calc.birth_year_from_age(value, current_year)
        return Parsed(True, {"year": year, "approximate": True, "age": value})
    except calc.OutOfRange:
        return _fail("out_of_range", value)


def parse_land(text: str) -> Parsed:
    tokens = tokenize(text)
    numbers = find_numbers(tokens)
    if not numbers:
        has_unit = any(t in _ACRE or t in _GUNTA for t in tokens)
        if set(tokens) & NO_WORDS and not has_unit:
            return Parsed(
                True, {"has_land": False, "acres": 0, "guntas": 0, "total": 0.0}
            )
        return _fail()
    # Unrecognised words after the last amount may be a garbled second amount
    # ("2 acre <ten gunta, misheard>"): ask again rather than drop it.
    last = numbers[-1].end
    if any(t not in _ACRE | _GUNTA | _LAND_FILLER for t in tokens[last:]):
        return _fail()
    acres = guntas = None
    for number in numbers:
        unit = tokens[number.end] if number.end < len(tokens) else ""
        if unit in _ACRE and acres is None:
            acres = number.value
        elif unit in _GUNTA and guntas is None:
            guntas = number.value
        else:
            return _fail()  # a number with no unit is never guessed
    acres = acres or 0
    guntas = guntas or 0
    try:
        total = calc.land_acres(acres, guntas)
    except calc.OutOfRange:
        return _fail("out_of_range", guntas or acres)
    if total == 0:
        return _fail()
    return Parsed(
        True, {"has_land": True, "acres": acres, "guntas": guntas, "total": total}
    )


_NAME_LEAD = [
    tokenize(p)
    for p in (
        "ನನ್ನ ಹೆಸರು",
        "ಹೆಸರು",
        "nanna hesaru",
        "nanna hesru",
        "hesaru",
        "my name is",
        "मेरा नाम",
        "mera naam",
        "नाम",
        "ಮೈ ನೇಮ್ ಈಸ್",
    )
]
_NAME_TAIL = keys("ಅಂತ ಎಂದು ಆಗಿದೆ है हूँ anta antha hai")


def parse_name(text: str) -> Parsed:
    raw = [w for w in re.split(r"[\s,.;:!?।\"']+", (text or "").strip()) if w]
    norm = [normalise_token(w) for w in raw]
    for lead in sorted(_NAME_LEAD, key=len, reverse=True):
        if norm[: len(lead)] == lead:
            raw, norm = raw[len(lead) :], norm[len(lead) :]
            break
    while norm and norm[-1] in _NAME_TAIL:
        raw, norm = raw[:-1], norm[:-1]
    name = " ".join(raw)
    if not name or len(raw) > 5 or any(c.isdigit() for c in name):
        return _fail()
    return Parsed(True, {"native": name, "roman": romanise(name).title()})


def parse_phone(text: str) -> Parsed:
    digits = parse_digit_string(text)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 10 and digits[0] in "6789":
        return Parsed(True, digits)
    return _fail("unclear" if not digits else "out_of_range")


PARSERS = {
    "name": parse_name,
    "birth_year": parse_birth_year,
    "daily": parse_daily,
    "days": parse_days,
    "months": parse_months,
    "land": parse_land,
    "phone": parse_phone,
}
