"""Thin wrapper over SayIt's existing Sherpa-ONNX recognisers.

It never downloads a model and never calls a network service: if a model is not
already on this computer, the operator gets an error and types instead.

SayIt's backend exposes tokens but no confidence scores, so every result is
treated as needing the citizen's confirmation.
"""

from __future__ import annotations

import threading

import numpy as np

from sayit.core.asr.language_routing import resolve_model_for_language

from .audio_quality import SAMPLE_RATE

# The languages Seva itself uses. SayIt's dictation app offers many more, and
# Seva must not ask for or download their models.
SEVA_LANGUAGES = ("en", "hi", "kn")

# A short word with no lead-in is often mis-decoded; pad with silence.
_PAD = np.zeros(int(0.25 * SAMPLE_RATE), dtype=np.float32)


class AsrError(RuntimeError):
    """The local recogniser is missing or failed."""


class SherpaAsr:
    def __init__(self):
        self._engines: dict[str, object] = {}
        self._lock = threading.Lock()

    def status(self) -> dict[str, bool]:
        return {
            lang: resolve_model_for_language(lang).installed
            for lang in SEVA_LANGUAGES
        }

    def _engine(self, lang: str):
        if lang not in self._engines:
            route = resolve_model_for_language(lang)
            if not route.installed or not route.model_id:
                raise AsrError(
                    f"The '{lang}' speech model is not installed on this computer. "
                    "Restart Seva and accept the model download, or type the value."
                )
            from sayit.core.asr.transcriber import TranscriptionEngine

            engine = TranscriptionEngine(model_name=route.model_id)
            try:
                engine.load_model()
            except Exception as error:
                raise AsrError(f"Could not load the '{lang}' model: {error}") from error
            self._engines[lang] = engine
        return self._engines[lang]

    def transcribe(self, audio: np.ndarray, lang: str) -> str:
        with self._lock:
            engine = self._engine(lang)
            padded = np.concatenate([_PAD, audio.astype(np.float32), _PAD])
            result = engine.transcribe_with_metadata(padded, SAMPLE_RATE)
            padded[:] = 0
            if result is None:
                raise AsrError(f"Speech recognition failed for '{lang}'.")
            return result.text.strip()

    def warm_up(self, lang: str) -> None:
        with self._lock:
            self._engine(lang)
