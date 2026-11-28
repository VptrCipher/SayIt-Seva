"""Yes / no lexicon."""

from __future__ import annotations

from .textnorm import keys, tokenize

YES_WORDS = keys(
    "haudu howdu hoon hoonu hu sari sariyide sariyagide haan ha ji yes ok okay "
    "ಹೌದು ಹವುದು ಹೌದ್ ಹೂಂ ಹೂ ಹುಂ ಸರಿ ಸರಿಯಿದೆ ಸರಿಯಾಗಿದೆ ಯೆಸ್ ಓಕೆ "
    "हाँ हां जी हा सही यस ओके"
)
NO_WORDS = keys(
    "illa beda alla nahi nahin no tappu "
    "ಇಲ್ಲ ಬೇಡ ಅಲ್ಲ ಇಲ್ಲಾ ಬೇಡಾ ಅಲ್ಲಾ ಸರಿಯಿಲ್ಲ ಸರಿಯಲ್ಲ ತಪ್ಪು ನೋ "
    "नहीं नही ना गलत नो"
)


def classify(text: str) -> str:
    """Return "yes", "no", "both" or "none".

    "both" (for example "sari illa") is treated by the caller as a correction,
    never as a yes.
    """
    tokens = set(tokenize(text))
    yes = bool(tokens & YES_WORDS)
    no = bool(tokens & NO_WORDS)
    if yes and no:
        return "both"
    if yes:
        return "yes"
    if no:
        return "no"
    return "none"
