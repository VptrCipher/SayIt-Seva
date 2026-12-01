"""Tell speech from background noise with the bundled Silero model.

Used only to avoid transcribing a recording in which nobody spoke. If the
detector cannot run for any reason, the recording counts as speech: a broken
check must never discard what someone said.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ...utils.logger import get_logger

logger = get_logger(__name__)

MODEL_PATH = Path(__file__).with_name("vad") / "silero_vad.onnx"
_RATE = 16000
_WINDOW = 512
# Lower than Silero's usual 0.5 so quiet or distant speakers are kept.
_THRESHOLD = 0.3


def has_speech(audio_data: np.ndarray, sample_rate: int) -> bool:
    try:
        import sherpa_onnx

        if not MODEL_PATH.is_file():
            return True
        mono = np.asarray(audio_data, dtype=np.float32)
        if mono.ndim > 1:
            mono = mono.mean(axis=1)
        if sample_rate != _RATE:
            count = int(len(mono) * _RATE / sample_rate)
            positions = np.arange(count) * sample_rate / _RATE
            mono = np.interp(positions, np.arange(len(mono)), mono).astype(np.float32)

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(MODEL_PATH)
        config.silero_vad.threshold = _THRESHOLD
        config.silero_vad.min_speech_duration = 0.1
        config.silero_vad.min_silence_duration = 0.1
        config.silero_vad.window_size = _WINDOW
        config.sample_rate = _RATE
        detector = sherpa_onnx.VoiceActivityDetector(
            config, buffer_size_in_seconds=60
        )
        # Trailing silence lets a word at the very end be recognised.
        mono = np.concatenate([mono, np.zeros(_RATE // 2, dtype=np.float32)])
        for start in range(0, len(mono) - _WINDOW + 1, _WINDOW):
            detector.accept_waveform(mono[start : start + _WINDOW])
            if detector.is_speech_detected() or not detector.empty():
                return True
        detector.flush()
        return not detector.empty()
    except Exception as e:
        logger.warning(f"Voice detection unavailable, keeping the recording: {e}")
        return True
