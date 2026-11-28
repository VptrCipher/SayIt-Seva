"""Mixed-language number parsing (Kannada, Hindi, English, digits)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import numbers_data as data
from .textnorm import keys, normalise_token, tokenize


def _build() -> tuple[dict[str, float], dict[str, int], set[str]]:
    words: dict[str, float] = {}
    multipliers: dict[str, int] = {}

    def add(forms: str, value: float) -> None:
        for form in forms.split("|"):
            words[normalise_token(form)] = value

    for table in (
        data.KN_0_100,
        data.KN_ROMAN_0_100,
        data.HI_0_100,
        data.HI_ROMAN_0_100,
    ):
        for value, forms in enumerate(table):
            add(forms, value)
    for value, forms in enumerate(data.EN_0_19):
        add(forms, value)
    for value, forms in data.EN_TENS.items():
        add(forms, value)
    for table in (data.EN_IN_KN, data.EN_IN_HI):
        for value, forms in table.items():
            add(forms, value)
    for table, join, small in (
        (data.KN_HUNDREDS, data.kn_join, data.KN_0_100),
        (data.KN_ROMAN_HUNDREDS, data.kn_join_roman, data.KN_ROMAN_0_100),
    ):
        for index, forms in enumerate(table):
            hundred = (index + 1) * 100
            add(forms, hundred)
            for form in forms.split("|"):
                # Combining form ("ನಾನೂರ ಐವತ್ತು") and fused ("ನಾನೂರೈವತ್ತು").
                combining = form[:-1] + ("a" if form.isascii() else "")
                add(combining, hundred)
                for rest in range(1, 100):
                    for tail in small[rest].split("|"):
                        add(join(form, tail), hundred + rest)
    for value, forms in data.FRACTIONS.items():
        for form in forms.split():
            words[normalise_token(form)] = value
    for value, forms in data.MULTIPLIERS.items():
        for form in forms.split():
            multipliers[normalise_token(form)] = value
            words.pop(normalise_token(form), None)
    return words, multipliers, keys(data.HALF_PREFIX)


WORDS, MULTIPLIER_WORDS, HALF_PREFIX_WORDS = _build()
_DIGIT = re.compile(r"^\d+(\.\d+)?$")


@dataclass
class Number:
    value: float
    start: int  # token index of the first word
    end: int  # token index after the last word


def _atom(token: str) -> float | None:
    if _DIGIT.match(token):
        return float(token)
    return WORDS.get(token)


def find_numbers(tokens: list[str]) -> list[Number]:
    """Every number spoken in a sentence, in order."""
    found: list[Number] = []
    total = current = 0.0
    start: int | None = None
    last_atom: float | None = None
    add_half = False

    def flush(end: int) -> None:
        nonlocal total, current, start, last_atom
        if start is not None:
            found.append(Number(total + current, start, end))
        total = current = 0.0
        start = None
        last_atom = None

    for index, token in enumerate(tokens):
        if token in HALF_PREFIX_WORDS:
            flush(index)
            add_half = True
            start = index
            continue
        if token in MULTIPLIER_WORDS:
            scale = MULTIPLIER_WORDS[token]
            if start is None:
                start = index
            if scale == 100:
                if current >= 100:  # "ನೂರು ನೂರು" is two numbers
                    flush(index)
                    start = index
                current = (current or 1) * 100
            else:
                total += (current or 1) * scale
                current = 0.0
            last_atom = None
            continue
        if token == "and" and current >= 100 and current % 100 == 0:
            continue
        value = _atom(token)
        if value is None:
            flush(index)
            add_half = False
            continue
        if add_half:
            value += 0.5
            add_half = False
        if start is None:
            start = index
        elif last_atom is not None or current:
            # Compose "sixty five" and "four hundred fifty"; otherwise the
            # words are two separate numbers ("nineteen sixty one").
            tens_unit = (
                last_atom is not None
                and 20 <= last_atom <= 90
                and last_atom % 10 == 0
                and 0 < value < 10
            )
            after_hundreds = current >= 100 and current % 100 == 0 and value < 100
            if not (tens_unit or after_hundreds):
                flush(index)
                start = index
        elif total and value >= total % 1000 and total % 1000:
            flush(index)
            start = index
        current += value
        last_atom = value
    flush(len(tokens))
    return found


def parse_numbers(text: str) -> list[float]:
    return [n.value for n in find_numbers(tokenize(text))]


# "one day I earn ..." : the number before these words is not the answer.
_PER_WORDS = keys(
    "ದಿನಕ್ಕೆ ವಾರಕ್ಕೆ ವರ್ಷಕ್ಕೆ ವಾರದಲ್ಲಿ ವರ್ಷದಲ್ಲಿ dinakke varakke vaarakke varshakke "
    "per every हर प्रति"
)
_PER_PHRASES = [
    tuple(tokenize(p))
    for p in (
        "दिन में",
        "दिन का",
        "हफ्ते में",
        "साल में",
        "din mein",
        "din ka",
        "hafte mein",
        "saal mein",
        "in a day",
        "in a week",
        "in a year",
        "a day",
        "a week",
        "a year",
    )
]


def pick_number(text: str, unit_words: set[str]) -> float | None:
    """The single number answering a question, or None if absent/ambiguous."""
    tokens = tokenize(text)
    numbers = find_numbers(tokens)
    kept = []
    for number in numbers:
        after = number.end
        if len(numbers) > 1 and after < len(tokens):
            if tokens[after] in _PER_WORDS or any(
                tuple(tokens[after : after + len(p)]) == p for p in _PER_PHRASES
            ):
                continue
        kept.append(number)
    with_unit = [n for n in kept if n.end < len(tokens) and tokens[n.end] in unit_words]
    chosen = with_unit or kept
    values = {n.value for n in chosen}
    if len(values) != 1:
        return None
    return chosen[0].value


def parse_digit_string(text: str) -> str:
    """For phone numbers: "nine eight, forty five, double two" -> "984522"."""
    out: list[str] = []
    repeat = 1
    double, triple = keys("double ಡಬಲ್ डबल"), keys("triple ಟ್ರಿಪಲ್ ट्रिपल")
    tokens = tokenize(text)
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if token in double:
            repeat = 2
            continue
        if token in triple:
            repeat = 3
            continue
        if token.isdigit():
            out.append(token * repeat)
        else:
            value = WORDS.get(token)
            if value is None or value != int(value):
                repeat = 1
                continue
            value = int(value)
            if (
                20 <= value <= 90
                and value % 10 == 0
                and index < len(tokens)
                and 0 < (WORDS.get(tokens[index]) or 0) < 10
            ):
                value += int(WORDS[tokens[index]])
                index += 1
            out.append(str(value) * repeat)
        repeat = 1
    return "".join(out)
