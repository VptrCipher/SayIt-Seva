"""Hands-free recording, silent recordings and history search."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
from PySide6.QtGui import QGuiApplication

from src.sayit.app import AppState, TranscribeApp
from src.sayit.core.audio import has_sound
from src.sayit.core.settings import Settings, TranscriptionRecord
from src.sayit.ui.tabs.history_tab import HistoryTab

RATE = 16000


def fake_app(mode, state=AppState.IDLE):
    app = SimpleNamespace(
        _settings=Settings(recording_mode=mode),
        _state=state,
        _hands_free_limit=MagicMock(),
        HANDS_FREE_LIMIT_MS=1000,
        calls=[],
    )

    def start():
        app.calls.append("start")
        app._state = AppState.RECORDING

    def stop():
        app.calls.append("stop")
        app._state = AppState.IDLE

    app._start_recording, app._stop_recording = start, stop
    return app


def press(app):
    TranscribeApp._on_hotkey_down(app)


def release(app):
    TranscribeApp._on_hotkey_up(app)


def test_hold_mode_records_while_held():
    app = fake_app("hold")
    press(app)
    release(app)
    assert app.calls == ["start", "stop"]
    app._hands_free_limit.start.assert_not_called()


def test_hands_free_mode_ignores_the_release_and_stops_on_the_next_press():
    app = fake_app("toggle")
    press(app)
    release(app)
    assert app.calls == ["start"]
    app._hands_free_limit.start.assert_called_once_with(1000)
    press(app)
    release(app)
    assert app.calls == ["start", "stop"]


def test_unknown_recording_mode_falls_back_to_hold():
    assert Settings(recording_mode="sideways").recording_mode == "hold"


def tone(level, seconds=0.5):
    time = np.arange(int(RATE * seconds)) / RATE
    return (level * np.sin(2 * np.pi * 220 * time)).astype(np.float32)[:, None]


def test_has_sound_rejects_only_silence():
    assert not has_sound(np.zeros((RATE, 1), dtype=np.float32), RATE)
    assert not has_sound(np.full((RATE, 1), 0.2, dtype=np.float32), RATE)  # offset
    assert not has_sound(tone(0.001), RATE)
    # A very quiet voice, and a short word in a long silence, are both kept.
    assert has_sound(tone(0.01), RATE)
    short = np.concatenate([np.zeros((RATE * 3, 1)), tone(0.05, 0.15)])
    assert has_sound(short, RATE)


def record(raw, enhanced=None):
    return TranscriptionRecord(
        timestamp="2026-12-01T10:00:00", raw_text=raw, enhanced_text=enhanced
    )


def test_history_search_and_copy(qtbot):
    records = [record("buy milk"), record("call the bank", "Call the bank.")]
    module = "src.sayit.ui.tabs.history_tab"
    with (
        patch(f"{module}.get_settings", return_value=Settings()),
        patch(f"{module}.load_history", return_value=records),
    ):
        tab = HistoryTab()
        qtbot.addWidget(tab)
        tab.stop_refresh_timer()
        table = tab._history_table
        assert table.rowCount() == 2
        assert not tab._copy_btn.isEnabled()

        tab._search_edit.setText("BANK call")
        assert table.rowCount() == 1
        table.selectRow(0)
        tab.refresh_history()  # the timer must not drop the selection
        assert tab._copy_btn.isEnabled()
        tab._copy_btn.click()
        assert QGuiApplication.clipboard().text() == "Call the bank."

        tab._search_edit.setText("nothing like this")
        assert table.rowCount() == 0
        assert not tab._copy_btn.isEnabled()
