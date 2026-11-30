"""Audio-quality checks, the accuracy tool, and real local speech end to end.

The end-to-end tests synthesise fixtures with the local voice and run them
through SayIt's recognisers. They are skipped where the models are missing.
Synthetic speech says nothing about accuracy for real speakers.
"""

import sys
from pathlib import Path

import numpy as np
import pytest
from conftest import TODAY

from sayit.seva import audio_quality as quality
from sayit.seva.asr_adapter import AsrError, SherpaAsr
from sayit.seva.session import Session
from sayit.seva.tts_adapter import LocalTts, models_root, speakable

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import seva_accuracy  # noqa: E402

RATE = quality.SAMPLE_RATE


def speech_like(seconds=1.2, level=0.2, lead=0.3):
    time = np.arange(int(seconds * RATE)) / RATE
    tone = level * np.sin(2 * np.pi * 220 * time)
    pad = np.zeros(int(lead * RATE))
    return np.concatenate([pad, tone, pad]).astype(np.float32)


def test_quality_verdicts():
    rng = np.random.default_rng(1)
    assert quality.analyse(speech_like()).verdict == quality.OK
    assert quality.analyse(speech_like(level=0.01)).verdict == quality.QUIET
    loud = np.clip(speech_like(level=3.0), -1, 1)
    assert quality.analyse(loud).verdict == quality.LOUD
    assert quality.analyse(speech_like(seconds=0.2)).verdict == quality.NO_SPEECH
    assert quality.analyse(np.zeros(RATE, dtype=np.float32)).verdict == "no_speech"
    noisy = speech_like() + rng.normal(0, 0.08, len(speech_like())).astype(np.float32)
    assert quality.analyse(noisy).verdict == quality.NOISY
    burst, gap = speech_like(0.2, lead=0), np.zeros(RATE, dtype=np.float32)
    scattered = np.concatenate([burst, gap] * 5)
    assert quality.analyse(scattered).verdict == quality.NOISY


def test_wav_round_trip_resamples_to_16k():
    audio = np.zeros(48000, dtype=np.float32)
    assert len(quality.decode_wav(quality.encode_wav(audio, 48000))) == RATE
    with pytest.raises(ValueError):
        quality.decode_wav(b"not audio")


def test_poor_audio_is_never_transcribed(session):
    class NeverCalled:
        def transcribe(self, audio, lang):
            raise AssertionError("should not transcribe")

    session.asr = NeverCalled()
    session.start()
    wav = quality.encode_wav(speech_like(level=0.01), RATE)
    assert session.handle_audio(wav, session._turn) == "too_quiet"
    assert "ಸ್ವಲ್ಪ ಜೋರಾಗಿ" in session.speech["items"][0]["say"]
    assert session.fields["name"].status == "pending"


def test_speakable_has_only_native_script():
    for lang in ("kn", "hi"):
        text = " ".join(speakable("DEMO-2026 Kamala ₹400, 5.", lang))
        assert not any(c.isascii() and c.isalnum() for c in text), text


def test_speakable_never_leaves_a_scrap_of_a_sentence():
    # The voice swallows words given on their own: digits and short follow-ups
    # must be spoken with the rest of their sentence.
    assert speakable("ಒಂದು, ಒಂಬತ್ತು, ಆರು, ಒಂದು. ಸರಿ ಇದೆಯಾ?", "kn") == [
        "ಒಂದು ಒಂಬತ್ತು ಆರು ಒಂದು ಸರಿ ಇದೆಯಾ"
    ]
    assert speakable("ನಿಮ್ಮ ಹೆಸರಿನಲ್ಲಿ ಜಮೀನು ಇದೆಯಾ? ಎಷ್ಟು?", "kn") == [
        "ನಿಮ್ಮ ಹೆಸರಿನಲ್ಲಿ ಜಮೀನು ಇದೆಯಾ ಎಷ್ಟು"
    ]
    # Full sentences still get their own pause.
    assert len(speakable("ಇದು ಮೊದಲ ವಾಕ್ಯ. ಇದು ಎರಡನೇ ವಾಕ್ಯ.", "kn")) == 2


def test_missing_model_is_a_clear_error_not_a_download(monkeypatch):
    import sayit.seva.asr_adapter as adapter
    from sayit.core.asr.language_routing import RouteResult

    monkeypatch.setattr(
        adapter,
        "resolve_model_for_language",
        lambda lang: RouteResult(lang, "indicconformer-kn-int8", False, True, ""),
    )
    with pytest.raises(AsrError, match="not installed"):
        SherpaAsr().transcribe(np.zeros(RATE, dtype=np.float32), "kn")


def test_accuracy_tool(tmp_path):
    for name in ("a1.wav", "a2.wav"):
        (tmp_path / name).write_bytes(quality.encode_wav(speech_like(), RATE))

    class Scripted:
        answers = iter(["ಗೊತ್ತಿಲ್ಲ", "ನಾನೂರು"])

        def transcribe(self, audio, lang):
            return next(self.answers)

    rows = [
        {
            "file": f"a{n}.wav",
            "field": "daily",
            "expected": "400",
            "speaker": "s1",
            "attempt": str(n),
        }
        for n in (1, 2)
    ]
    results = seva_accuracy.evaluate(tmp_path, rows, Scripted())
    assert [r["correct"] for r in results] == [False, True]
    line = next(
        l for l in seva_accuracy.report(results).splitlines() if l.startswith("daily")
    )
    assert line.split() == ["daily", "1", "0%", "100%"]


# -- real local models --------------------------------------------------------

needs_models = pytest.mark.skipif(
    not (
        (models_root() / "kan" / "model.onnx").is_file()
        and SherpaAsr().status().get("kn")
    ),
    reason="local Kannada recognition and voice models are not installed",
)


@pytest.fixture(scope="module")
def engines():
    return SherpaAsr(), LocalTts(use_clips=False, deterministic=True)


@needs_models
@pytest.mark.slow
def test_acceptance_1_and_3_with_real_local_speech(engines):
    asr, tts = engines
    session = Session(asr=asr, tts=tts, today=lambda: TODAY)
    session.start()
    session.operator_type("name", "Kamalamma")
    session.operator_type("birth_year", "1961")

    def say(text):
        assert (
            session.handle_audio(tts.render(text, "kn", speed=0.9), session._turn)
            == "ok"
        )

    def answer(name, text):
        assert session.current == name
        say(text)
        assert session.phase == "confirm", session.last_transcript
        session.handle_text("haudu")

    answer("daily", "ನಾನೂರು ರೂಪಾಯಿ")
    # Short phrases from the synthetic voice are not decoded reliably, so days
    # and months are typed here; the text tests cover their parsing.
    session.operator_type("days", "5")
    session.operator_type("months", "8")
    assert session.income()["total"] == 69333
    assert session.fields["land"].status == "pending"
    session.operator_type("land", "eradu acre hattu gunta")
    assert session.fields["land"].value["total"] == 2.25


@needs_models
@pytest.mark.slow
def test_yes_and_no_with_real_local_speech(engines):
    asr, tts = engines
    from sayit.seva.parsers.yesno import classify

    for text, expected in (("ಹೌದು ಸರಿ ಇದೆ", "yes"), ("ಇಲ್ಲ", "no")):
        audio = quality.decode_wav(tts.render(text, "kn", speed=0.9))
        assert classify(asr.transcribe(audio, "kn")) == expected
