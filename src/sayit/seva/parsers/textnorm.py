"""Normalisation and tokenising shared by all parsers."""

from __future__ import annotations

import re
import unicodedata

_DIGITS = {ord(c): str(i) for i, c in enumerate("೦೧೨೩೪೫೬೭೮೯")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")})
# Zero-width joiners and the Devanagari nukta carry no meaning for matching;
# chandrabindu and anusvara are interchangeable in ASR output (हाँ / हां).
_STRIP = {0x200B: None, 0x200C: None, 0x200D: None, 0x093C: None, 0x0901: "ं"}
# The same dependent vowel sign twice in a row is an ASR artefact (ನಾಾನೂರು).
_DOUBLE_MATRA = re.compile(r"([ಾ-ೌा-ौ])\1+")
_SPLIT = re.compile(r"[\s,;:!?।॥\"'“”‘’()\[\]{}\-–—/₹=]+|(?<!\d)\.|\.(?!\d)")


def normalise_token(token: str) -> str:
    """Canonical key for a word: used for both lexicon entries and input."""
    token = unicodedata.normalize("NFD", token).translate(_STRIP)
    token = unicodedata.normalize("NFC", token).translate(_DIGITS).lower()
    token = _DOUBLE_MATRA.sub(r"\1", token)
    if token.isascii():
        # Long-vowel spellings only: "aa/ee/oo" are written inconsistently.
        token = token.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    return token


def tokenize(text: str) -> list[str]:
    text = (text or "").translate(_DIGITS)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    # "1961ರಲ್ಲಿ" / "400rs" -> split digits from letters.
    text = re.sub(r"(?<=\d)(?=[^\d.\s,])|(?<=[^\d.\s,])(?=\d)", " ", text)
    return [normalise_token(t) for t in _SPLIT.split(text) if t]


def keys(words: str) -> set[str]:
    """Build a lexicon set from a space-separated string of words."""
    return {normalise_token(w) for w in words.split()}
