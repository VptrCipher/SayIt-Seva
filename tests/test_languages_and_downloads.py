"""Indian language models, resumed downloads, filler words and voice detection."""

import hashlib
import tarfile
from unittest.mock import MagicMock

import numpy as np
import pytest
import requests

from src.sayit.core.asr.language_routing import (
    DEFAULT_MODEL_BY_LANGUAGE,
    resolve_model_for_language,
)
from src.sayit.core.asr.models import downloader as downloads
from src.sayit.core.asr.models.registry import ModelFile, ModelInfo, get_model_by_id
from src.sayit.core.audio import has_speech
from src.sayit.core.settings.settings import SUPPORTED_LANGUAGES
from src.sayit.core.transcript_processor.filler_words import remove_filler_words


@pytest.mark.parametrize("language", [c for c in SUPPORTED_LANGUAGES if c != "en"])
def test_every_language_has_a_verified_model(language):
    model_id = resolve_model_for_language(language).model_id
    assert model_id == DEFAULT_MODEL_BY_LANGUAGE[language]
    model = get_model_by_id(model_id)
    assert model.language == language
    assert model.type == "nemo_ctc"
    assert [f.dest for f in model.files] == ["model.int8.onnx", "tokens.txt"]
    assert f"/{language}/model.int8.onnx" in model.files[0].url
    assert all(len(f.sha256) == 64 for f in model.files)


def test_each_language_downloads_different_weights():
    hashes = [
        get_model_by_id(model_id).files[0].sha256
        for code, model_id in DEFAULT_MODEL_BY_LANGUAGE.items()
        if code != "en"
    ]
    assert len(set(hashes)) == len(hashes)


# -- resumed downloads ------------------------------------------------------

DATA = b"0123456789" * 10


def response(body, status=200, length=None):
    resp = MagicMock()
    resp.status_code = status
    resp.headers = {"content-length": str(len(body) if length is None else length)}
    resp.iter_content.return_value = [body] if body else []
    return resp


@pytest.fixture
def one_file_model(tmp_path, monkeypatch):
    model = ModelInfo(
        id="m",
        name="m",
        type="nemo_ctc",
        files=[
            ModelFile(
                url="https://example/model.int8.onnx",
                dest="model.int8.onnx",
                sha256=hashlib.sha256(DATA).hexdigest(),
            )
        ],
    )
    monkeypatch.setattr(downloads, "get_models_dir", lambda: str(tmp_path))
    monkeypatch.setattr(downloads, "get_model_by_id", lambda _: model)
    monkeypatch.setattr(downloads.requests, "head", lambda *a, **k: response(DATA))
    return tmp_path / "m"


def serve(monkeypatch, *responses):
    seen = []
    queue = list(responses)

    def get(url, **kwargs):
        seen.append(kwargs.get("headers"))
        return queue.pop(0)

    monkeypatch.setattr(downloads.requests, "get", get)
    return seen


def interrupt(monkeypatch):
    serve(monkeypatch, response(DATA[:40], length=len(DATA)))
    with pytest.raises(requests.ConnectionError):
        downloads.ModelDownloader().download("m")


def test_dropped_download_continues_where_it_stopped(one_file_model, monkeypatch):
    interrupt(monkeypatch)
    assert (one_file_model / "model.int8.onnx.part").read_bytes() == DATA[:40]
    assert not (one_file_model / "model.int8.onnx").exists()

    seen = serve(monkeypatch, response(DATA[40:], status=206))
    assert downloads.ModelDownloader().download("m")
    assert seen == [{"Range": "bytes=40-"}]
    assert (one_file_model / "model.int8.onnx").read_bytes() == DATA
    assert not (one_file_model / "model.int8.onnx.part").exists()


def test_server_without_resume_support_starts_again(one_file_model, monkeypatch):
    interrupt(monkeypatch)
    serve(monkeypatch, response(DATA, status=200))
    assert downloads.ModelDownloader().download("m")
    assert (one_file_model / "model.int8.onnx").read_bytes() == DATA


def test_damaged_partial_file_is_rejected_and_removed(one_file_model, monkeypatch):
    interrupt(monkeypatch)
    (one_file_model / "model.int8.onnx.part").write_bytes(b"x" * 40)
    serve(monkeypatch, response(DATA[40:], status=206))
    with pytest.raises(RuntimeError, match="Checksum"):
        downloads.ModelDownloader().download("m")
    assert list(one_file_model.iterdir()) == []


def test_finished_file_is_not_fetched_twice(one_file_model, monkeypatch):
    one_file_model.mkdir()
    (one_file_model / "model.int8.onnx").write_bytes(DATA)
    seen = serve(monkeypatch)
    assert downloads.ModelDownloader().download("m")
    assert seen == []


# -- filler words -------------------------------------------------------------


@pytest.mark.parametrize(
    "heard, typed",
    [
        ("Um, I think so.", "I think so."),
        ("I think, uh, we should go", "I think we should go"),
        ("send it uhm tomorrow", "send it tomorrow"),
        ("We are done, um.", "We are done."),
        ("Uh. Yes please.", "Yes please."),
        ("Yes. Um, no.", "Yes. No."),
        ("um hello", "hello"),
        # Left alone: these are words, answers or abbreviations.
        ("uh-huh, that works", "uh-huh, that works"),
        ("The umbrella is in the UM office", "The umbrella is in the UM office"),
        ("Take him to the ER", "Take him to the ER"),
        ("Um.", "Um."),
        ("e.g. this one", "e.g. this one"),
    ],
)
def test_remove_filler_words(heard, typed):
    assert remove_filler_words(heard) == typed


# -- voice detection ------------------------------------------------------------


def test_background_noise_alone_is_not_speech():
    pytest.importorskip("sherpa_onnx")
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 0.05, 16000 * 3).astype(np.float32)
    assert not has_speech(noise, 16000)
    assert not has_speech(noise, 44100)


def test_broken_detector_keeps_the_recording(monkeypatch, tmp_path):
    from src.sayit.core.audio import voice_activity

    (tmp_path / "bad.onnx").write_bytes(b"not a model")
    monkeypatch.setattr(voice_activity, "MODEL_PATH", tmp_path / "missing.onnx")
    assert has_speech(np.zeros(16000, dtype=np.float32), 16000)
    assert has_speech("not audio", 16000)


# -- archive downloads (English and Whisper models) ----------------------------


def test_archive_download_resumes_and_extracts(tmp_path, monkeypatch):
    source = tmp_path / "src" / "arch"
    source.mkdir(parents=True)
    (source / "tokens.txt").write_text("a 1\n")
    packed = tmp_path / "packed.tar.bz2"
    with tarfile.open(packed, "w:bz2") as tar:
        tar.add(source, arcname="arch")
    data = packed.read_bytes()

    models = tmp_path / "models"
    model = ModelInfo(id="arch", name="arch", type="transducer")
    monkeypatch.setattr(downloads, "get_models_dir", lambda: str(models))
    monkeypatch.setattr(downloads, "get_model_by_id", lambda _: model)

    serve(monkeypatch, response(data[:20], length=len(data)))
    with pytest.raises(requests.ConnectionError):
        downloads.ModelDownloader().download("arch")
    assert (models / "arch.tar.bz2.part").read_bytes() == data[:20]

    seen = serve(monkeypatch, response(data[20:], status=206))
    assert downloads.ModelDownloader().download("arch")
    assert seen == [{"Range": "bytes=20-"}]
    assert (models / "arch" / "tokens.txt").read_text() == "a 1\n"
    assert not (models / "arch.tar.bz2.part").exists()


def test_damaged_archive_is_removed(tmp_path, monkeypatch):
    model = ModelInfo(id="arch", name="arch", type="transducer")
    monkeypatch.setattr(downloads, "get_models_dir", lambda: str(tmp_path))
    monkeypatch.setattr(downloads, "get_model_by_id", lambda _: model)
    serve(monkeypatch, response(b"not an archive"))
    with pytest.raises(tarfile.TarError):
        downloads.ModelDownloader().download("arch")
    assert list(tmp_path.iterdir()) == []
