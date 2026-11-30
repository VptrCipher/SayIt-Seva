"""``python -m sayit.seva [--demo]``"""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import webbrowser

import uvicorn

from . import setup_models
from .asr_adapter import SherpaAsr
from .server import HOST, PORT, create_app
from .session import Session
from .tts_adapter import LocalTts


def free_port(wanted: int) -> int:
    """``wanted``, or the next port nothing else is listening on."""
    for port in range(wanted, wanted + 20):
        with socket.socket() as probe:
            try:
                probe.bind((HOST, port))
            except OSError:
                continue
        return port
    raise SystemExit(f"No free port from {wanted}. Close the other copy of Seva.")


def offer_setup() -> None:
    """Ask before downloading anything; without a console, only warn."""
    if all(setup_models.checks().values()):
        return
    setup_models.report()
    print("\nSpoken answers need these models (about 1.1 GB, downloaded once).")
    if sys.stdin and sys.stdin.isatty():
        if input("Download them now? [y/N] ").strip().lower() in ("y", "yes"):
            try:
                setup_models.fetch_all()
            except Exception as error:
                print(f"Download failed: {error}", file=sys.stderr)
            setup_models.report()
            return
    print("Without them you can still type every value.\n", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m sayit.seva")
    parser.add_argument("--demo", action="store_true", help="load the demo scenario")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    offer_setup()
    asr, tts = SherpaAsr(), LocalTts()
    print("Speech recognition models installed:", asr.status())
    for lang, status in tts.status().items():
        print(f"Speech output [{lang}]: {status}")
    if asr.status().get("kn"):
        try:
            asr.warm_up("kn")
        except Exception as error:  # the operator can still type
            print("WARNING:", error, file=sys.stderr)

    app = create_app(Session(asr=asr, tts=tts), demo=args.demo)
    port = free_port(args.port)
    url = f"http://localhost:{port}/operator"
    print(f"Operator: {url}\nCitizen:  http://localhost:{port}/citizen")
    print("Keep this window open. Close it to stop Seva.")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # 127.0.0.1 only: never reachable from the network.
    uvicorn.run(app, host=HOST, port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
