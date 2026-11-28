"""``python -m sayit.seva [--demo]``"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser

import uvicorn

from .asr_adapter import SherpaAsr
from .server import HOST, PORT, create_app
from .session import Session
from .tts_adapter import LocalTts


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m sayit.seva")
    parser.add_argument("--demo", action="store_true", help="load the demo scenario")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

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
    url = f"http://localhost:{args.port}/operator"
    print(f"Operator: {url}\nCitizen:  http://localhost:{args.port}/citizen")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # 127.0.0.1 only: never reachable from the network.
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
