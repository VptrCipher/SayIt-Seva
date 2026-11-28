import datetime as dt

import pytest

from sayit.seva.server import DEMO_ANSWERS, DEMO_DOCUMENTS
from sayit.seva.session import Session

TODAY = dt.date(2026, 11, 28)


class SilentTts:
    """Stands in for the voice model in logic tests."""

    def render(self, text, lang, key=None, speed=1.0):
        import numpy as np

        from sayit.seva.audio_quality import encode_wav

        return encode_wav(np.zeros(1600, dtype=np.float32), 16000)

    def clip(self, key, text, lang):
        return None

    def forget(self):
        pass

    def status(self):
        return {"kn": "test", "hi": "test"}


@pytest.fixture(autouse=True)
def seva_data(tmp_path, monkeypatch):
    monkeypatch.setenv("SAYIT_SEVA_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def session():
    return Session(tts=SilentTts(), today=lambda: TODAY)


def answer_questions(session, upto=None):
    """Speak the demo answers and confirm each, stopping before ``upto``."""
    if session.phase == "idle":
        session.start()
    while session.phase == "ask" and session.current != upto:
        session.handle_text(DEMO_ANSWERS[session.current])
        session.handle_text("ಹೌದು")


def to_readback(session, documents=DEMO_DOCUMENTS):
    answer_questions(session)
    session.set_documents(documents)
    if session.phase == "decide":
        session.decide("proceed")
    if session.phase == "income_confirm":
        session.handle_text("haudu")
    assert session.phase == "readback"


def to_consent(session):
    to_readback(session)
    while session.phase == "readback":
        session.handle_text("haudu")
    assert session.phase == "consent"
