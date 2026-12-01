"""Seva asks only for its own models, however many SayIt supports."""

from sayit.seva import setup_models
from sayit.seva.asr_adapter import SherpaAsr


def test_setup_checks_and_downloads_only_seva_languages(monkeypatch):
    asked = []

    class Missing:
        installed = False

        def __init__(self, lang):
            self.model_id = lang

    class Downloader:
        def download(self, model_id, on_progress=None):
            asked.append(model_id)

    monkeypatch.setattr(setup_models, "resolve_model_for_language", Missing)
    monkeypatch.setattr(setup_models, "ModelDownloader", Downloader)
    setup_models.fetch_recognisers()
    assert asked == ["en", "hi", "kn"]
    recognisers = [n for n in setup_models.checks() if n.startswith("Speech")]
    assert len(recognisers) == 3
    assert set(SherpaAsr().status()) == {"en", "hi", "kn"}
