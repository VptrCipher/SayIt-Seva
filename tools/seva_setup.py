"""One-time setup for SayIt Seva on a new computer.

    uv run python tools/seva_setup.py           # download what is missing
    uv run python tools/seva_setup.py --check   # only report, download nothing

A clone of the repository holds code only. This fetches the speech recognition
models and the two voices (about 1.1 GB in all) and makes the fallback clips.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS.parent / "src"))

from sayit.seva import setup_models  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="download nothing")
    args = parser.parse_args()
    if not args.check:
        setup_models.fetch_all()
        subprocess.run([sys.executable, str(TOOLS / "seva_make_clips.py")], check=False)
    ready = setup_models.report()
    print("\nReady." if ready else "\nNot ready yet: see the MISSING lines above.")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
