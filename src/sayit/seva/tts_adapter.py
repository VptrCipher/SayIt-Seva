"""Local text-to-speech. There is no cloud path.

Order for each line:
1. a WAV clip in ``audio/<lang>/<key>.wav`` (human recording, or a generated
   clip whose manifest still matches the current wording);
2. the offline Sherpa-ONNX VITS (MMS) model;
3. nothing: the caller shows the text on screen only.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from pathlib import Path

import numpy as np
import platformdirs

from . import spoken
from .audio_quality import encode_wav
from .translit import to_native

logger = logging.getLogger(__name__)

AUDIO_DIR = Path(__file__).parent / "audio"
MODEL_FOLDER = {"kn": "kan", "hi": "hin"}
# Deliberately NOT under SayIt's ASR "models" folder: SayIt would list a
# model.onnx + tokens.txt there as an installed speech-recognition model.


def models_root() -> Path:
    override = os.environ.get("SAYIT_SEVA_TTS_DIR")
    if override:
        return Path(override)
    return Path(platformdirs.user_data_dir("SayIt", appauthor=False)) / "tts"


# Part of every clip's hash: raise it when the way of speaking changes, so that
# clips generated the old way are not played again.
_SPEECH_VERSION = "2"
# The voice swallows words when it is given only one or two of them.
_MIN_WORDS = 3


def text_hash(text: str) -> str:
    return hashlib.sha256(f"{_SPEECH_VERSION}:{text}".encode("utf-8")).hexdigest()[:16]


def speakable(text: str, lang: str) -> list[str]:
    """Sentences containing only what the voice can say (no digits or Latin).

    Text is divided between sentences only, never at commas, and a very short
    sentence is spoken together with its neighbour.
    """
    text = text.replace("‌", "").replace("‍", "")
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    text = re.sub(r"\d+", lambda m: f" {spoken.number_words(int(m[0]), lang)} ", text)
    if re.search(r"[A-Za-z]", text):
        text = re.sub(r"[A-Za-z]+", lambda m: to_native(m[0], lang), text)
    out: list[str] = []
    for sentence in re.split(r"[.?!।]+", text):
        words = re.sub(r"[:,;\-—]+", " ", sentence).split()
        if not words:
            continue
        if out and (len(words) < _MIN_WORDS or len(out[-1].split()) < _MIN_WORDS):
            out[-1] += " " + " ".join(words)
        else:
            out.append(" ".join(words))
    return out


class LocalTts:
    def __init__(
        self,
        use_model: bool = True,
        use_clips: bool = True,
        deterministic: bool = False,
    ):
        # ``deterministic`` removes VITS sampling noise (test fixtures only).
        self._deterministic = deterministic
        self._use_model = use_model
        self._use_clips = use_clips
        self._voices: dict[str, object] = {}
        self._errors: dict[str, str] = {}
        self._cache: dict[tuple[str, str, float], bytes] = {}
        self._lock = threading.Lock()

    # -- recorded clips --------------------------------------------------
    def clip(self, key: str | None, text: str, lang: str) -> bytes | None:
        if not self._use_clips or not key:
            return None
        path = AUDIO_DIR / lang / f"{key}.wav"
        if not path.is_file():
            return None
        manifest = AUDIO_DIR / lang / "manifest.json"
        if manifest.is_file():
            entry = json.loads(manifest.read_text(encoding="utf-8")).get(key)
            if entry and entry.get("source") == "synthetic":
                if entry.get("text") != text_hash(text):
                    return None  # wording changed since the clip was made
        return path.read_bytes()

    # -- model -----------------------------------------------------------
    def _voice(self, lang: str):
        if not self._use_model:
            return None
        if lang not in self._voices and lang not in self._errors:
            folder = models_root() / MODEL_FOLDER[lang]
            try:
                import sherpa_onnx

                model, tokens = folder / "model.onnx", folder / "tokens.txt"
                if not (model.is_file() and tokens.is_file()):
                    raise FileNotFoundError(f"no voice model in {folder}")
                noise = (
                    {"noise_scale": 0.0, "noise_scale_w": 0.0}
                    if self._deterministic
                    else {}
                )
                config = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                            model=str(model), tokens=str(tokens), lexicon="", **noise
                        ),
                        num_threads=4,
                    )
                )
                if not config.validate():
                    raise RuntimeError("invalid voice model configuration")
                self._voices[lang] = sherpa_onnx.OfflineTts(config)
            except Exception as error:  # reported to the operator
                logger.warning("Seva TTS unavailable for %s: %s", lang, error)
                self._errors[lang] = str(error)
        return self._voices.get(lang)

    def synthesise(
        self, text: str, lang: str, speed: float = 1.0
    ) -> tuple[np.ndarray, int] | None:
        with self._lock:
            voice = self._voice(lang)
            if voice is None:
                return None
            pieces: list[np.ndarray] = []
            rate = 16000
            for sentence in speakable(text, lang):
                result = voice.generate(sentence, speed=speed)
                rate = result.sample_rate
                pieces.append(np.asarray(result.samples, dtype=np.float32))
                pieces.append(np.zeros(int(rate * 0.25), dtype=np.float32))
            if not pieces:
                return None
            return np.concatenate(pieces), rate

    def render(
        self, text: str, lang: str, key: str | None = None, speed: float = 1.0
    ) -> bytes | None:
        """WAV bytes for a line, or None when only on-screen text is possible."""
        if speed == 1.0:
            recorded = self.clip(key, text, lang)
            if recorded:
                return recorded
        cached = self._cache.get((text, lang, speed))
        if cached:
            return cached
        try:
            result = self.synthesise(text, lang, speed)
        except Exception as error:
            logger.warning("Seva TTS failed: %s", error)
            self._errors[lang] = str(error)
            result = None
        if result is None:
            return self.clip(key, text, lang)
        wav = encode_wav(*result)
        if len(self._cache) > 200:
            self._cache.clear()
        self._cache[(text, lang, speed)] = wav
        return wav

    def forget(self) -> None:
        """Drop cached speech (it can contain the citizen's name)."""
        self._cache.clear()

    def status(self) -> dict[str, str]:
        out = {}
        for lang in MODEL_FOLDER:
            if self._voice(lang) is not None:
                out[lang] = "sherpa-onnx VITS (MMS) offline model"
            elif any((AUDIO_DIR / lang).glob("*.wav")):
                out[lang] = "recorded clips only; dynamic values are on screen"
            else:
                out[lang] = "NO AUDIO: on-screen text only"
        return out
