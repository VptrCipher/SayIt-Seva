"""Entry point of the packaged SayIt Seva .exe (see tools/seva.spec)."""

import sys
import traceback

from sayit.seva.__main__ import main

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        # A double-clicked window would otherwise vanish with the error.
        if sys.stdin and sys.stdin.isatty():
            input("\nSayIt Seva stopped. Press Enter to close this window.")
        sys.exit(1)
