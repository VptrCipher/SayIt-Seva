"""Generate the fallback WAV clips for every fixed Seva prompt.

    uv run python tools/seva_make_clips.py

Clips go to src/sayit/seva/audio/<lang>/ and are used even when the voice model
is missing. A human recording saved under the same file name replaces one: set
its manifest entry to {"source": "human"} (or remove the entry) so it is never
overwritten.

The synthetic voice is Meta MMS-TTS, licensed CC-BY-NC 4.0 (non-commercial).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sayit.seva import prompts  # noqa: E402
from sayit.seva.tts_adapter import AUDIO_DIR, LocalTts, text_hash  # noqa: E402


def main() -> int:
    tts = LocalTts(use_clips=False)
    failed = 0
    for lang in prompts.LANGUAGES:
        folder = AUDIO_DIR / lang
        folder.mkdir(parents=True, exist_ok=True)
        manifest_path = folder / "manifest.json"
        manifest = (
            json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest_path.exists()
            else {}
        )
        made = 0
        for key, text in prompts.fixed_lines(lang).items():
            path = folder / f"{key}.wav"
            entry = manifest.get(key)
            if path.exists() and (not entry or entry.get("source") == "human"):
                continue  # never overwrite a human recording
            # The language offer is written in Hindi in both files.
            wav = tts.render(text, "hi" if key == "offer_language" else lang)
            if wav is None:
                failed += 1
                continue
            path.write_bytes(wav)
            manifest[key] = {"source": "synthetic", "text": text_hash(text)}
            made += 1
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"{lang}: wrote {made} clips to {folder}")
    if failed:
        print(f"{failed} clips could not be made (is the voice model installed?)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
