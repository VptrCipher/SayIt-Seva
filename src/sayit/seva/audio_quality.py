"""WAV decoding and loudness / clipping / noise / speech-length checks.

Everything happens in memory; nothing is written to disk.
"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass

import numpy as np

SAMPLE_RATE = 16000
FRAME = int(0.03 * SAMPLE_RATE)

MIN_VOICED_SECONDS = 0.4
QUIET_RMS = 0.015  # about -36 dBFS during speech
SILENT_PEAK = 0.003
CLIP_LEVEL = 0.99
CLIP_FRACTION = 0.01
NOISE_FLOOR = 0.02
NOISE_MIN_RATIO = 3.0  # speech must be ~10 dB above the floor
SCATTER_GAP_SECONDS = 0.7
SCATTER_SEGMENTS = 4

OK, QUIET, LOUD, NOISY, NO_SPEECH = (
    "ok",
    "too_quiet",
    "too_loud",
    "too_noisy",
    "no_speech",
)


@dataclass
class Quality:
    verdict: str
    voiced_seconds: float = 0.0
    speech_rms: float = 0.0
    noise_rms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.verdict == OK


def decode_wav(data: bytes) -> np.ndarray:
    """PCM16 WAV bytes -> float32 mono at 16 kHz."""
    try:
        with wave.open(io.BytesIO(data)) as handle:
            width, channels = handle.getsampwidth(), handle.getnchannels()
            rate = handle.getframerate()
            raw = handle.readframes(handle.getnframes())
    except (wave.Error, EOFError) as error:
        raise ValueError(f"Not a readable WAV clip: {error}") from error
    if width != 2:
        raise ValueError("Expected 16-bit PCM audio")
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio[: len(audio) // channels * channels]
        audio = audio.reshape(-1, channels).mean(axis=1)
    return resample(audio, rate, SAMPLE_RATE)


def resample(audio: np.ndarray, source: int, target: int) -> np.ndarray:
    if source == target or not len(audio):
        return audio.astype(np.float32)
    if source > target:  # simple anti-alias low-pass before decimating
        width = int(round(source / target))
        if width > 1:
            audio = np.convolve(audio, np.ones(width) / width, mode="same")
    count = int(len(audio) * target / source)
    positions = np.arange(count) * source / target
    return np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)


def encode_wav(audio: np.ndarray, rate: int) -> bytes:
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


def analyse(audio: np.ndarray) -> Quality:
    if len(audio) < MIN_VOICED_SECONDS * SAMPLE_RATE:
        return Quality(NO_SPEECH)
    if np.mean(np.abs(audio) >= CLIP_LEVEL) > CLIP_FRACTION:
        return Quality(LOUD)
    if float(np.max(np.abs(audio))) < SILENT_PEAK:
        return Quality(NO_SPEECH)

    count = len(audio) // FRAME
    frames = audio[: count * FRAME].reshape(count, FRAME)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    floor = float(np.percentile(rms, 10))
    loud = float(np.percentile(rms, 90))
    if loud < QUIET_RMS:
        return Quality(QUIET, speech_rms=loud, noise_rms=floor)
    if floor > NOISE_FLOOR and loud / max(floor, 1e-6) < NOISE_MIN_RATIO:
        return Quality(NOISY, speech_rms=loud, noise_rms=floor)

    threshold = max(min(floor * 3, loud * 0.3), QUIET_RMS * 0.5)
    voiced = rms > threshold
    segments: list[list[int]] = []
    for index in np.flatnonzero(voiced):
        # Bridge the short closures inside a word (up to 210 ms).
        if segments and index - segments[-1][1] <= 7:
            segments[-1][1] = int(index)
        else:
            segments.append([int(index), int(index)])
    seconds = sum(end - start + 1 for start, end in segments) * FRAME / SAMPLE_RATE
    if seconds < MIN_VOICED_SECONDS:
        return Quality(NO_SPEECH, seconds, loud, floor)
    gap_frames = SCATTER_GAP_SECONDS * SAMPLE_RATE / FRAME
    scattered = 1 + sum(
        later[0] - earlier[1] > gap_frames
        for earlier, later in zip(segments, segments[1:])
    )
    if scattered >= SCATTER_SEGMENTS:
        return Quality(NOISY, seconds, loud, floor)
    return Quality(OK, seconds, loud, floor)
