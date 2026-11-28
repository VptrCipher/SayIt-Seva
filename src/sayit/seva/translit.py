"""Name transliteration between Kannada / Devanagari and Roman."""

from __future__ import annotations

import re
import unicodedata

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

_KANNADA = re.compile(r"[ಀ-೿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def _word_to_roman(word: str) -> str:
    if _KANNADA.search(word):
        scheme = sanscript.KANNADA
    elif _DEVANAGARI.search(word):
        scheme = sanscript.DEVANAGARI
    else:
        return word
    out = transliterate(word, scheme, sanscript.IAST)
    # Devanagari drops the final inherent vowel in speech (रमेश -> ramesh).
    if scheme == sanscript.DEVANAGARI and re.search(r"[क-ह]$", word):
        out = out[:-1] if out.endswith("a") and len(out) > 2 else out
    out = out.replace("c", "ch").replace("ś", "sh").replace("ṣ", "sh")
    out = out.replace("ṛ", "ri").replace("ṃ", "m").replace("ṁ", "m")
    decomposed = unicodedata.normalize("NFD", out)
    return "".join(c for c in decomposed if c.isascii() and (c.isalpha() or c == "."))


def romanise(text: str) -> str:
    return " ".join(filter(None, (_word_to_roman(w) for w in (text or "").split())))


def to_native(text: str, lang: str) -> str:
    """Best-effort Kannada / Devanagari spelling of a Roman name, for speech."""
    if not re.search(r"[A-Za-z]", text or ""):
        return text
    scheme = sanscript.KANNADA if lang == "kn" else sanscript.DEVANAGARI
    words = []
    for word in re.findall(r"[A-Za-z]+|[^A-Za-z\s.]+", text):
        if word.isascii():
            lowered = word.lower().replace("ee", "I").replace("oo", "U")
            lowered = lowered.replace("aa", "A").replace("w", "v")
            lowered = re.sub(r"(?<!c)(?<!s)h(?=$)", "H", lowered)
            words.append(transliterate(lowered, sanscript.ITRANS, scheme))
        else:
            words.append(word)
    return " ".join(words)
