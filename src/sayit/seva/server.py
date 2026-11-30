"""FastAPI server, bound to 127.0.0.1 only.

Audio arrives as a raw request body (never a multipart upload, which could be
spooled to disk), lives in memory, and is dropped after transcription.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import storage
from .session import Session

WEB = Path(__file__).parent / "web"
HOST = "127.0.0.1"
PORT = 8765
MAX_CLIP_BYTES = 4 * 1024 * 1024  # about 40 s of 48 kHz mono
_LOCAL_NAMES = ("localhost", "127.0.0.1")

DEMO_DOCUMENTS = {
    "aadhaar": {
        "name": "Kamalamma",
        "dob": "1961",
        "gender": "female",
        "last4": "1234",
    },
    "passbook": {"name": "Kamala", "dob": "", "gender": ""},
    "age_proof": False,
}
# The presenter can play these instead of speaking (demo mode only).
DEMO_ANSWERS = {
    "name": "ನನ್ನ ಹೆಸರು ಕಮಲಮ್ಮ",
    "birth_year": "1961",
    "daily": "ನಾನೂರು ರೂಪಾಯಿ",
    "days": "ಐದು ದಿನ",
    "months": "ಎಂಟು ತಿಂಗಳು",
    "land": "ಎರಡು ಎಕರೆ ಹತ್ತು ಗುಂಟೆ",
    "phone": "9 8 4 5 0 1 2 3 4 5",
}


def _host_ok(netloc: str) -> bool:
    return netloc.rsplit(":", 1)[0] in _LOCAL_NAMES


def _origin_ok(origin: str | None) -> bool:
    if not origin:
        return True
    scheme, _, netloc = origin.partition("://")
    return scheme == "http" and _host_ok(netloc)


def create_app(session: Session, demo: bool = False) -> FastAPI:
    sockets: dict[WebSocket, str] = {}

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        for socket in list(sockets):
            with contextlib.suppress(Exception):
                await socket.close()

    app = FastAPI(
        title="SayIt Seva",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Blocks DNS rebinding and cross-site requests from other web pages.
        if not _host_ok(request.headers.get("host", "")) or not _origin_ok(
            request.headers.get("origin")
        ):
            return JSONResponse({"detail": "local use only"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "media-src 'self' blob:; connect-src 'self' ws://localhost:* ws://127.0.0.1:*"
        )
        return response

    async def send(socket: WebSocket, payload: dict) -> None:
        try:
            await socket.send_json(payload)
        except Exception:
            sockets.pop(socket, None)

    async def broadcast() -> None:
        # Off the event loop: these wait for the session lock, which is held
        # while the receipt audio is being made.
        operator = {"type": "state", "state": await run_in_threadpool(session.snapshot)}
        citizen = {
            "type": "citizen",
            "state": await run_in_threadpool(session.citizen_view),
        }
        for socket, role in list(sockets.items()):
            await send(socket, operator if role == "operator" else citizen)

    async def act(function, *args):
        """Run a session action off the event loop, then push the new state."""
        try:
            result = await run_in_threadpool(function, *args)
        except (ValueError, KeyError, TypeError) as error:
            raise HTTPException(400, str(error)) from error
        await broadcast()
        return result

    async def body(request: Request) -> dict:
        try:
            data = await request.json()
        except ValueError as error:
            raise HTTPException(400, "Expected JSON") from error
        if not isinstance(data, dict):
            raise HTTPException(400, "Expected a JSON object")
        return data

    # -- pages -------------------------------------------------------------
    @app.get("/")
    def root():
        return RedirectResponse("/operator")

    @app.get("/operator")
    def operator_page():
        return FileResponse(WEB / "operator.html")

    @app.get("/citizen")
    def citizen_page():
        return FileResponse(WEB / "citizen.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    # -- state ---------------------------------------------------------------
    @app.get("/api/state")
    async def state():
        return await run_in_threadpool(session.snapshot)

    @app.get("/api/info")
    async def info():
        def gather():
            return {
                "demo": demo,
                "demo_documents": DEMO_DOCUMENTS if demo else None,
                "asr": session.asr.status() if session.asr else {},
                "tts": session.tts.status() if session.tts else {},
            }

        return await run_in_threadpool(gather)

    @app.websocket("/ws/{role}")
    async def socket_endpoint(socket: WebSocket, role: str):
        if (
            role not in ("operator", "citizen")
            or not _host_ok(socket.headers.get("host", ""))
            or not _origin_ok(socket.headers.get("origin"))
        ):
            await socket.close(code=1008)
            return
        await socket.accept()
        sockets[socket] = role
        try:
            await broadcast()
            while True:
                message = await socket.receive_json()
                # Only the live microphone level is relayed between screens.
                if message.get("type") == "level":
                    level = {
                        "type": "level",
                        "value": float(message.get("value") or 0),
                        "recording": bool(message.get("recording")),
                    }
                    for other, other_role in list(sockets.items()):
                        if other_role == "citizen" and other is not socket:
                            await send(other, level)
        except (WebSocketDisconnect, ValueError, TypeError):
            pass
        finally:
            sockets.pop(socket, None)

    # -- speech --------------------------------------------------------------
    @app.get("/api/speech/{speech_id}/{index}.wav")
    async def speech(speech_id: int, index: int):
        current = session.speech
        if current["id"] != speech_id or not 0 <= index < len(current["items"]):
            raise HTTPException(404, "That line is no longer current")
        item = current["items"][index]

        def render():
            if not session.tts:
                return None
            wav = session.tts.render(
                item["say"], item["lang"], item["key"], current["rate"]
            )
            if wav is None and item["fallback_key"]:
                # Dynamic value stays on screen; play the fixed part.
                key = item["fallback_key"]
                wav = session.tts.clip(key, _fixed(item["lang"], key), item["lang"])
            return wav

        wav = await run_in_threadpool(render)
        if wav is None:
            raise HTTPException(404, "No local audio for this line")
        return Response(wav, media_type="audio/wav")

    def _fixed(lang: str, key: str) -> str:
        from . import prompts

        return prompts.load(lang).get(key, "")

    # -- citizen input ---------------------------------------------------------
    @app.post("/api/start")
    async def start():
        await act(session.start)
        return {"ok": True}

    @app.post("/api/audio")
    async def audio(request: Request, turn: int):
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > MAX_CLIP_BYTES:
                raise HTTPException(413, "Recording is too long")
        try:
            result = await act(session.handle_audio, bytes(data), turn)
        finally:
            data[:] = b"\0" * len(data)
        return {"result": result}

    @app.post("/api/cancel")
    async def cancel():
        session.cancel()  # deliberately not queued behind other work
        return {"ok": True}

    @app.post("/api/silence")
    async def silence(request: Request):
        await act(session.silence, (await body(request)).get("turn"))
        return {"ok": True}

    @app.post("/api/replay")
    async def replay():
        await act(session.replay)
        return {"ok": True}

    # -- operator --------------------------------------------------------------
    @app.post("/api/type")
    async def type_value(request: Request):
        data = await body(request)
        await act(
            session.operator_type, str(data.get("field")), str(data.get("value") or "")
        )
        return {"ok": True}

    @app.post("/api/documents")
    async def documents(request: Request):
        await act(session.set_documents, await body(request))
        return {"ok": True}

    @app.post("/api/earners")
    async def earners(request: Request):
        await act(session.set_earners, (await body(request)).get("earners") or [])
        return {"ok": True}

    @app.post("/api/decide")
    async def decide(request: Request):
        await act(session.decide, (await body(request)).get("choice"))
        return {"ok": True}

    @app.post("/api/language")
    async def language(request: Request):
        await act(session.set_language, (await body(request)).get("lang"))
        return {"ok": True}

    @app.post("/api/resume")
    async def resume():
        await act(session.resume)
        return {"ok": True}

    @app.post("/api/retry")
    async def retry():
        await act(session.retry)
        return {"ok": True}

    @app.post("/api/skip-receipt")
    async def skip_receipt():
        await act(session.skip_receipt)
        return {"ok": True}

    @app.post("/api/clear")
    async def clear():
        session.cancel()
        await act(session.clear)
        return {"ok": True}

    # -- receipt, audit, settings ----------------------------------------------
    @app.get("/api/receipt.mp3")
    def receipt_download():
        # Only after her spoken yes.
        if not (session.consent and session.receipt and session.receipt["mp3"]):
            raise HTTPException(403, "The citizen has not agreed to a receipt")
        path = Path(session.receipt["mp3"])
        session.audit.log("receipt_downloaded", detail=session.reference)
        kind = "audio/mpeg" if path.suffix == ".mp3" else "audio/wav"
        return FileResponse(path, media_type=kind, filename=path.name)

    @app.get("/api/audit")
    def audit():
        return {"entries": session.audit.tail(200)}

    @app.get("/api/rules")
    def rules():
        return storage.load_rules()

    @app.post("/api/rules")
    async def save_rules(request: Request):
        data = await body(request)
        saved = await act(storage.save_rules, data)
        session.audit.log("rules_changed", detail=", ".join(sorted(data)))
        return saved

    # -- demo mode -------------------------------------------------------------
    if demo:

        @app.post("/api/demo/answer")
        async def demo_answer(request: Request):
            data = await body(request)
            text = str(data.get("text") or "")
            if not text:
                if session.phase == "ask":
                    text = DEMO_ANSWERS.get(session.current, "")
                else:
                    text = "ಹೌದು"
            session.audit.log("demo_text_injection", step=session.phase)
            await act(session.handle_text, text)
            return {"ok": True}

    app.state.session = session
    return app
