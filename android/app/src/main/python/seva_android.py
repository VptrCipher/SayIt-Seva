"""Run Seva inside the Android app.

The session, server, screens and rules are the same code as on the desktop.
Only speech (done by the sherpa-onnx Android library, see Speech.kt), the model
download and the access key are specific to the phone.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import sayit.seva
from sayit.seva.voices import TTS_BASE, TTS_SHA256

SAMPLE_RATE = 16000
# English is left out on the phone: its model is much larger and is only used as
# a second opinion on the desktop.
ASR_IDS = {"kn": "indicconformer-kn-int8", "hi": "indicconformer-hi-int8"}

_root: Path | None = None
_server = None
_thread = None
_demo = False
_key = ""
_session = None
_port = 0


def configure(files_dir: str) -> None:
    global _root
    _root = Path(files_dir)
    os.environ["SAYIT_SEVA_DATA_DIR"] = str(_root / "seva")
    os.environ["SAYIT_SEVA_TTS_DIR"] = str(_root / "tts")


# -- models ------------------------------------------------------------------
def _files() -> list[tuple[Path, str, str]]:
    """(where it goes, where it comes from, sha256) for every model file."""
    catalogue = Path(sayit.seva.__file__).parent / "models.json"
    by_id = {m["id"]: m for m in json.loads(catalogue.read_text(encoding="utf-8"))}
    out = []
    for model_id in ASR_IDS.values():
        for item in by_id[model_id]["files"]:
            target = _root / "models" / model_id / item["dest"]
            out.append((target, item["url"], item["sha256"]))
    for folder, hashes in TTS_SHA256.items():
        for name, sha in hashes.items():
            url = f"{TTS_BASE}/{folder}/{name}"
            out.append((_root / "tts" / folder / name, url, sha))
    return out


def models_ready() -> bool:
    # A file only gets its final name after its hash has been checked.
    return all(target.is_file() for target, _, _ in _files())


def download(progress) -> None:
    """Fetch what is missing. ``progress.update(file number, count, percent)``."""
    missing = [f for f in _files() if not f[0].is_file()]
    for number, (target, url, sha) in enumerate(missing, 1):
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")
        digest, done, shown = hashlib.sha256(), 0, -1
        with urllib.request.urlopen(url, timeout=60) as response:
            total = int(response.headers.get("content-length") or 0)
            with open(part, "wb") as out:
                while chunk := response.read(1 << 18):
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    percent = done * 100 // total if total else 0
                    if percent != shown:
                        shown = percent
                        progress.update(number, len(missing), percent)
        if digest.hexdigest() != sha:
            part.unlink()
            raise RuntimeError(f"Download of {target.name} was damaged. Try again.")
        os.replace(part, target)


# -- speech ------------------------------------------------------------------
def _speech():
    from java import jclass

    return jclass("org.sayit.seva.Speech")


class AndroidAsr:
    def _folder(self, lang: str) -> Path | None:
        model_id = ASR_IDS.get(lang)
        if not model_id:
            return None
        folder = _root / "models" / model_id
        ready = (folder / "model.int8.onnx").is_file()
        return folder if ready and (folder / "tokens.txt").is_file() else None

    def status(self) -> dict[str, bool]:
        return {lang: self._folder(lang) is not None for lang in ASR_IDS}

    def transcribe(self, audio: np.ndarray, lang: str) -> str:
        folder = self._folder(lang)
        if folder is None:
            raise RuntimeError(f"The '{lang}' speech model is not on this phone.")
        pad = np.zeros(SAMPLE_RATE // 4, dtype=np.float32)
        padded = np.concatenate([pad, audio.astype(np.float32), pad])
        try:
            return str(_speech().recognise(str(folder), padded.tobytes())).strip()
        finally:
            padded[:] = 0

    def warm_up(self, lang: str) -> None:
        folder = self._folder(lang)
        if folder:
            _speech().recognise(str(folder), bytes(4 * SAMPLE_RATE))


class _Voice:
    def __init__(self, folder: Path):
        self.folder = str(folder)

    def generate(self, sentence: str, speed: float = 1.0):
        audio = _speech().synthesise(self.folder, sentence, float(speed))
        return SimpleNamespace(
            samples=np.frombuffer(bytes(audio.getPcm()), dtype=np.float32),
            sample_rate=audio.getRate(),
        )


def _make_tts():
    from sayit.seva.tts_adapter import MODEL_FOLDER, LocalTts

    class AndroidTts(LocalTts):
        def _voice(self, lang: str):
            folder = _root / "tts" / MODEL_FOLDER[lang]
            files = (folder / "model.onnx", folder / "tokens.txt")
            return _Voice(folder) if all(f.is_file() for f in files) else None

    return AndroidTts(use_clips=False)


# -- server ------------------------------------------------------------------
def _guard(app):
    """Other apps on the phone can reach 127.0.0.1; only ours has the key."""

    async def guarded(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            header = dict(scope["headers"]).get(b"cookie", b"").decode("latin-1")
            if f"seva_key={_key}" not in [part.strip() for part in header.split(";")]:
                if scope["type"] == "websocket":
                    await receive()
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await send(
                        {"type": "http.response.start", "status": 403, "headers": []}
                    )
                    await send({"type": "http.response.body", "body": b""})
                return
        await app(scope, receive, send)

    return guarded


def start(key: str, demo: bool) -> int:
    """Start the local server, or reuse it, and return its port."""
    global _server, _thread, _session, _port, _demo, _key
    _key = key
    if _server is not None:
        if demo == _demo:
            return _port
        # Demo and real entries differ in what the server allows: start afresh.
        _server.should_exit = True
        _thread.join(10)
        _server = None

    import uvicorn

    from sayit.seva.server import HOST, PORT, create_app
    from sayit.seva.session import Session

    for port in range(PORT, PORT + 20):
        with socket.socket() as probe:
            try:
                probe.bind((HOST, port))
                break
            except OSError:
                continue
    asr = AndroidAsr()
    _session = Session(asr=asr, tts=_make_tts())
    app = _guard(create_app(_session, demo=demo))
    config = uvicorn.Config(
        app, host=HOST, port=port, log_level="warning", access_log=False
    )
    server = uvicorn.Server(config)
    _thread = threading.Thread(target=server.run, daemon=True)
    _thread.start()
    for _ in range(300):
        if server.started:
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("The Seva server did not start.")
    _server, _port, _demo = server, port, demo
    threading.Thread(target=asr.warm_up, args=("kn",), daemon=True).start()
    return port


def receipt_path() -> str:
    """The audio receipt, only after her spoken yes."""
    if _session and _session.consent and _session.receipt:
        return str(_session.receipt["mp3"] or "")
    return ""
