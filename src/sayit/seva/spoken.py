"""Numbers to Kannada / Hindi words, for speech. Native speaker review needed."""

from __future__ import annotations

from .parsers import numbers_data as data

_KN_DIGIT_WORDS = [forms.split("|")[0] for forms in data.KN_0_100[:10]]


def _first(table: list[str], value: int) -> str:
    return table[value].split("|")[0]


def _kn(value: int) -> str:
    if value <= 100:
        return _first(data.KN_0_100, value)
    for scale, word, combining, one in (
        (100000, "ಲಕ್ಷ", "ಲಕ್ಷದ", "ಒಂದು "),
        (1000, "ಸಾವಿರ", "ಸಾವಿರದ", "ಒಂದು "),
    ):
        if value >= scale:
            head, rest = divmod(value, scale)
            lead = one if head == 1 else _kn(head) + " "
            if not rest:
                return lead + word
            return f"{lead}{combining} {_kn(rest)}"
    head, rest = divmod(value, 100)
    hundred = data.KN_HUNDREDS[head - 1].split("|")[0]
    if not rest:
        return hundred
    return f"{hundred[:-1]} {_kn(rest)}"


def _hi(value: int) -> str:
    if value < 100:
        return _first(data.HI_0_100, value)
    for scale, word in ((100000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        if value >= scale:
            head, rest = divmod(value, scale)
            text = f"{_hi(head)} {word}"
            return f"{text} {_hi(rest)}" if rest else text
    return _first(data.HI_0_100, value)


def number_words(value: int, lang: str) -> str:
    return _kn(int(value)) if lang == "kn" else _hi(int(value))


def digit_words(digits: str, lang: str) -> str:
    """Digit by digit, for phone numbers, years and reference numbers."""
    table = data.KN_0_100 if lang == "kn" else data.HI_0_100
    return ", ".join(_first(table, int(c)) for c in digits if c.isdigit())
