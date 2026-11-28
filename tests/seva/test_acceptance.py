"""The eight acceptance tests, driven by text injection and HTTP.

Audio end-to-end versions live in test_audio_pipeline.py.
"""

import socket

import numpy as np
import pytest
from conftest import (
    TODAY,
    SilentTts,
    answer_questions,
    to_consent,
    to_readback,
)
from fastapi.testclient import TestClient

from sayit.seva.audio_quality import encode_wav
from sayit.seva.privacy import contains_aadhaar_like
from sayit.seva.server import DEMO_ANSWERS, DEMO_DOCUMENTS, create_app
from sayit.seva.session import Session


def client_for(session, demo=False):
    return TestClient(create_app(session, demo=demo), base_url="http://localhost:8765")


def spoken_now(session):
    return " ".join(item["say"] for item in session.speech["items"])


def test_1_income_with_formula(session):
    answer_questions(session, upto="daily")
    for text in ("naanooru rupayi", "aidu dina", "entu tingalu"):
        session.handle_text(text)
        session.handle_text("haudu")
    income = session.snapshot()["income"]
    assert income["total"] == 69333
    assert income["formula"][0].endswith(
        "₹400 × 5 days × 52 weeks × (8/12 months) = ₹69,333"
    )


def test_2_mismatch_flags_without_editing(session):
    answer_questions(session)
    session.set_documents(DEMO_DOCUMENTS)
    assert session.phase == "decide"
    assert "ನಿಮ್ಮ ಆಧಾರ್ ಮತ್ತು ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್‌ನಲ್ಲಿ ಹೆಸರು ಬೇರೆ ಬೇರೆ ಇದೆ" in spoken_now(session)
    card = next(
        c
        for c in session.checks()
        if (c["a_source"], c["b_source"], c["attribute"])
        == ("Aadhaar", "Passbook", "name")
    )
    assert card["result"] == "mismatch"
    assert (card["a"], card["b"]) == ("Kamalamma", "Kamala")
    assert session.documents["aadhaar"]["name"] == "Kamalamma"
    assert session.documents["passbook"]["name"] == "Kamala"
    session.decide("pause")
    assert session.phase == "paused" and session.reference is None
    session.resume()
    session.decide("proceed")
    assert session.phase == "income_confirm"
    assert any(e["event"] == "mismatch_decision" for e in session.audit.tail())


def test_3_land(session):
    answer_questions(session, upto="land")
    session.handle_text("eradu acre hattu gunta")
    session.handle_text("haudu")
    assert session.fields["land"].value["total"] == 2.25


def test_4_illa_in_read_back_reasks_only_that_field(session):
    to_readback(session)
    session.handle_text("haudu")  # name
    session.handle_text("haudu")  # birth year
    assert (session.phase, session.current) == ("readback", "daily")
    session.handle_text("haudu")
    assert session.current == "days"
    session.handle_text("illa")
    assert (session.phase, session.current) == ("ask", "days")
    others = {
        n: f.status for n, f in session.fields.items() if n not in ("days", "phone")
    }
    assert set(others.values()) == {"confirmed"}
    session.handle_text("aaru dina")
    session.handle_text("haudu")
    # Income changed, so it is confirmed again; read-back then resumes.
    assert session.phase == "income_confirm"
    session.handle_text("haudu")
    assert (session.phase, session.current) == ("readback", "months")


def test_5_receipt_needs_haudu(session):
    client = client_for(session)
    to_consent(session)
    assert client.get("/api/receipt.mp3").status_code == 403
    assert session.receipt is None
    session.handle_text("mmm")
    assert client.get("/api/receipt.mp3").status_code == 403
    session.handle_text("haudu")
    assert session.reference.startswith("DEMO-2026-")
    everything = session.receipt["text"] + session.receipt["english"]
    assert session.reference in everything and not contains_aadhaar_like(everything)
    assert "1234" not in everything  # not even the last four digits
    if session.receipt["mp3"]:  # needs ffmpeg
        assert client.get("/api/receipt.mp3").status_code == 200
    session.handle_text(DEMO_ANSWERS["phone"])
    assert spoken_now(session).startswith("ಒಂಬತ್ತು, ಎಂಟು")  # digit by digit
    session.handle_text("haudu")
    assert session.shared_to == "+91 XXXXXX2345" and session.phase == "done"
    log = session.audit.path.read_text(encoding="utf-8")
    assert "share simulated to +91 XXXXXX2345" in log
    assert "9845012345" not in log and "ಕಮಲಮ್ಮ" not in log


def test_5b_refused_consent_creates_nothing(session, seva_data):
    to_consent(session)
    session.handle_text("beda")
    assert session.phase == "done" and session.receipt is None
    assert client_for(session).get("/api/receipt.mp3").status_code == 403
    assert not (seva_data / "receipts").exists()


def test_6_two_failures_then_operator_types_and_it_is_read_back(session):
    answer_questions(session, upto="daily")
    session.handle_text("gottilla")
    assert (session.phase, session.current) == ("ask", "daily")
    session.handle_text("enu")
    assert session.phase == "operator_help" and session.help
    session.operator_type("daily", "400")
    assert session.fields["daily"].status == "typed by operator"
    answer_questions(session)
    session.set_documents(DEMO_DOCUMENTS)
    session.decide("proceed")
    session.handle_text("haudu")
    read = []
    while session.phase == "readback":
        read.append(session.current)
        session.handle_text("haudu")
    assert "daily" in read
    assert session.fields["daily"].status == "typed by operator"


def test_6b_rejections_count_as_failed_attempts(session):
    answer_questions(session, upto="days")
    for _ in range(2):
        session.handle_text("aidu dina")
        session.handle_text("illa")
    assert session.phase == "operator_help"


def test_7_single_foreign_word_does_not_switch(session):
    answer_questions(session, upto="daily")
    session.handle_text({"kn": "ನಾನೂರು rupees", "hi": "रुपीज़"})
    assert session.lang == "kn" and session.phase == "confirm"
    session.handle_text("yes")
    assert session.lang == "kn"
    # One answer only the Hindi recogniser understands is not enough either.
    session.handle_text({"kn": "ಪಾಂಚ್ ದಿನ್", "hi": "पांच दिन"})
    assert session.lang == "kn" and session.phase == "ask"


def test_7b_two_hindi_answers_offer_and_switch_only_after_yes(session):
    answer_questions(session, upto="daily")
    hindi = {"kn": "ಚಾರ್ ಸೌ", "hi": "चार सौ रुपये"}
    session.handle_text(hindi)
    session.handle_text(hindi)
    assert session.phase == "lang_offer" and session.lang == "kn"
    session.handle_text({"kn": "ಹಾ", "hi": "हाँ"})
    assert session.lang == "hi" and (session.phase, session.current) == ("ask", "daily")


def test_7c_saying_hindi_asks_first(session):
    session.start()
    session.handle_text("हिंदी")
    assert session.phase == "lang_offer" and session.lang == "kn"
    session.handle_text("illa")
    assert session.lang == "kn" and session.phase == "ask"


def test_8_full_demo_scenario_with_network_disabled(monkeypatch):
    real_connect = socket.socket.connect

    def local_only(sock, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"tried to reach {address}")
        return real_connect(sock, address)

    def no_dns(host, *args, **kwargs):
        if host not in ("localhost", "127.0.0.1", "::1", None):
            raise AssertionError(f"tried to resolve {host}")
        return real_getaddrinfo(host, *args, **kwargs)

    real_getaddrinfo = socket.getaddrinfo
    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)

    session = Session(tts=SilentTts(), today=lambda: TODAY)
    with client_for(session, demo=True) as client:
        client.post("/api/start")
        for _ in range(60):
            if session.phase == "documents":
                client.post("/api/documents", json=DEMO_DOCUMENTS)
            elif session.phase == "decide":
                client.post("/api/decide", json={"choice": "proceed"})
            elif session.phase == "done":
                break
            else:
                assert client.post("/api/demo/answer", json={}).status_code == 200
        assert session.phase == "done"
        state = client.get("/api/state").json()
        assert state["income"]["total"] == 69333
        assert state["fields"][5]["value"].startswith("2.25 acres")
        assert state["reference"] == "DEMO-2026-0001"


# -- behaviour around the acceptance list -------------------------------------


def test_server_rejects_other_hosts_and_origins(session):
    client = client_for(session)
    assert client.get("/api/state").status_code == 200
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 403
    assert (
        client.post("/api/start", headers={"origin": "http://evil.example"}).status_code
        == 403
    )
    assert session.phase == "idle"


def test_text_injection_only_in_demo_mode(session):
    session.start()
    assert client_for(session).post("/api/demo/answer", json={}).status_code == 404


def test_socket_state_for_citizen_has_no_documents(session):
    client = client_for(session)
    answer_questions(session)
    session.set_documents(DEMO_DOCUMENTS)
    with client.websocket_connect(
        "/ws/citizen", headers={"host": "localhost:8765"}
    ) as ws:
        message = ws.receive_json()
    assert message["type"] == "citizen"
    assert set(message["state"]) == {
        "lang",
        "mark",
        "icon",
        "question",
        "value",
        "turn",
    }


def test_only_last_four_aadhaar_digits_accepted(session):
    client = client_for(session)
    session.start()
    for bad in (
        {"aadhaar": {"last4": "123456789012"}},
        {"aadhaar": {"name": "1234 5678 9012"}},
    ):
        assert client.post("/api/documents", json=bad).status_code == 400
    assert session.documents is None


def test_blank_document_fields_are_not_available(session):
    answer_questions(session)
    session.set_documents({"aadhaar": {}, "passbook": {}})
    assert {c["result"] for c in session.checks()} == {"not_available"}
    assert session.phase == "income_confirm"


def test_cancel_discards_an_answer_being_processed(session):
    class CancellingAsr:
        def transcribe(self, audio, lang):
            session.cancel()  # Esc pressed while recognising
            return "ನಾನೂರು"

    session.asr = CancellingAsr()
    answer_questions(session, upto="daily")
    tone = (0.2 * np.sin(np.linspace(0, 3000, 16000))).astype(np.float32)
    tone[:3000] = 0
    assert session.handle_audio(encode_wav(tone, 16000), session._turn) == "cancelled"
    assert session.fields["daily"].status == "pending"


def test_stale_clip_and_failed_asr(session):
    class BrokenAsr:
        def transcribe(self, audio, lang):
            raise RuntimeError("model file missing")

    session.asr = BrokenAsr()
    session.start()
    tone = (0.2 * np.sin(np.linspace(0, 3000, 16000))).astype(np.float32)
    tone[:3000] = 0
    wav = encode_wav(tone, 16000)
    assert session.handle_audio(wav, session._turn - 1) == "stale"
    assert session.handle_audio(wav, session._turn) == "asr_error"
    assert "Type the value" in session.error
    session.operator_type("name", "Kamalamma")
    assert session.current == "birth_year"


def test_silence_repeats_slower_then_asks_for_help(session):
    session.start()
    session.silence()
    assert session.speech["rate"] == 0.8 and not session.help
    session.silence()
    assert "operator help" in session.help


def test_out_of_range_is_said_back(session):
    answer_questions(session, upto="days")
    session.handle_text("ಒಂಬತ್ತು ದಿನ")
    assert (
        "ಒಂಬತ್ತು" in spoken_now(session) and session.fields["days"].status == "pending"
    )


def test_correction_with_a_new_value(session):
    answer_questions(session, upto="daily")
    session.handle_text("naanooru")
    session.handle_text("illa, ainooru")
    assert session.phase == "confirm" and session.fields["daily"].heard == 500
    assert session.fields["daily"].value is None  # not filled until she says yes
    session.handle_text("haudu")
    assert session.fields["daily"].value == 500


def test_clear_wipes_session_and_receipt(session, seva_data):
    to_consent(session)
    session.handle_text("haudu")
    assert list((seva_data / "receipts").iterdir())
    session.clear()
    assert session.phase == "idle" and session.documents is None
    assert all(f.value is None for f in session.fields.values())
    assert not list((seva_data / "receipts").iterdir())


def test_rules_are_editable_and_validated(session):
    client = client_for(session)
    assert client.get("/api/rules").json()["income_limit_annual"] is None
    saved = client.post("/api/rules", json={"income_limit_annual": "60000"}).json()
    assert saved["income_limit_annual"] == 60000
    assert client.post("/api/rules", json={"evil": 1}).status_code == 400
    answer_questions(session)
    assert session.income()["screening"]["status"] == "above"


def test_websocket_library_is_installed_for_the_real_server():
    # TestClient fakes WebSockets, so only this catches a missing dependency.
    from uvicorn.protocols.websockets.auto import AutoWebSocketsProtocol

    assert AutoWebSocketsProtocol is not None


def test_paused_application_stays_paused_while_operator_edits(session):
    answer_questions(session)
    session.set_documents(DEMO_DOCUMENTS)
    session.decide("pause")
    session.set_documents(DEMO_DOCUMENTS)
    session.operator_type("daily", "500")
    assert session.phase == "paused"
    session.resume()
    assert session.phase == "decide"


def test_unclear_consent_flags_the_operator_and_never_consents(session):
    to_consent(session)
    session.handle_text("mmm")
    session.handle_text("enu")
    assert session.help and session.consent is None and session.receipt is None
    session.skip_receipt()
    assert session.phase == "done" and session.consent is False


def test_web_pages_use_no_blob_scripts():
    # The content security policy blocks them; this once broke push-to-talk.
    from sayit.seva.server import WEB

    recorder = (WEB / "recorder.js").read_text(encoding="utf-8")
    assert "createObjectURL" not in recorder and "tap-worklet.js" in recorder
    assert (WEB / "tap-worklet.js").is_file()
