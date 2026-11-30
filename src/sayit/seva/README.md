# SayIt Seva

Voice-first assistant for government service centres. An operator helps a
citizen apply for an old-age pension; she speaks Kannada or Hindi and confirms
every value aloud. **Demo only: nothing is sent to any government portal.**

## Install on a new computer

A clone holds the code only. The speech models are about 1.1 GB and are
downloaded once. You need Python 3.12+, [uv](https://docs.astral.sh/uv/) and git.
With ffmpeg on `PATH` the audio receipt is MP3; without it, WAV.

```powershell
git clone https://github.com/VptrCipher/SayIt-Seva
cd SayIt-Seva
uv sync
uv run python tools/seva_setup.py
uv run python -m sayit.seva --demo
```

Run `sayit.seva`, not `sayit`: the latter is the desktop dictation app. Seva
writes down what is said in Kannada or Hindi; it does not translate it into
English. `uv run python tools/seva_setup.py --check` reports what is missing.

The running app never downloads a model. The details of what setup installs:

**Speech recognition** reuses SayIt's models: `indicconformer-kn-int8`,
`indicconformer-hi-int8` and the Parakeet int8 model.

**Speech output** uses these files:

```
%LOCALAPPDATA%\SayIt\tts\kan\model.onnx  and  tokens.txt
%LOCALAPPDATA%\SayIt\tts\hin\model.onnx  and  tokens.txt
```

from `https://huggingface.co/willwade/mms-tts-multilingual-models-onnx`
(folders `kan` and `hin`, about 114 MB each). They are conversions of Meta
MMS-TTS, licensed **CC-BY-NC 4.0: non-commercial use only**. Keep them out of
SayIt's `models` folder, or SayIt lists them as recognition models.

**Fallback clips** for every fixed prompt:

```powershell
uv run python tools/seva_make_clips.py
```

They are written to `audio/kn/` and `audio/hi/` and are not committed (same
licence). A human recording saved under the same file name takes over.

**ffmpeg** (optional) makes the receipt an MP3 instead of a WAV.

## Run

```powershell
uv run python -m sayit.seva
```

```powershell
uv run python -m sayit.seva --demo
```

The server binds to `127.0.0.1:8765` only. Open `/operator` (English; plays
audio and records) and `/citizen` (large Kannada, display only; put it on the
second monitor).

Hold **Space** or the mic button to record; release to process; **Esc** cancels.
The first click on **Start session** also lets the browser play audio.

Demo mode pre-fills the documents (press **Save documents** when asked), and
adds **Demo: answer for her** plus a box to type what she says. Text injection
does not exist outside demo mode. Offline indicator and **Replay last audio**
are always shown.

## Windows .exe

```powershell
uv run --with pyinstaller pyinstaller --noconfirm tools/seva.spec
```

The result is `dist/SayItSeva/`. Zip the whole folder to share it. The tester
unzips it, double-clicks `Start demo.cmd` and answers `y` to download the
models on first run. No Python or ffmpeg is needed. The program is not
code-signed, so Windows SmartScreen warns once.

## Android

The phone app is in [`android/`](../../../android/README.md).

## Test

```powershell
uv run pytest tests/seva
```

Tests marked `slow` use the real local models and skip if they are missing.

## Accuracy on recorded clips

```powershell
uv run python tools/seva_accuracy.py path\to\clips
```

The folder needs WAV files and `expected.csv`
(`file,field,expected,speaker,attempt,lang`); see the tool's docstring.

## Text-to-speech option that worked

Option 1: **Sherpa-ONNX offline VITS (MMS) Kannada and Hindi**. Both load and
synthesise on CPU, faster than real time on the build machine. Option 3 (recorded
clips) is implemented as an override and fallback.

## Where data goes

`%LOCALAPPDATA%\SayIt\seva\`: `audit.jsonl` (events and statuses only),
`receipts\` (MP3 and text, only after her spoken yes), `pension_rules.json`
(operator settings) and `reference_counter.json`. **Clear session** deletes the
current session's receipt files; the audit log is kept. Her audio is held in
memory and never written to disk.

## Choices made where the brief was open or in tension

- **Honorific difference is a mismatch.** `Kamalamma` / `Kamala` scores about
  0.93 Jaro-Winkler, which the 0.85 starting threshold would call a possible
  match, but the demo requires a red card. `K. Kamala` / `Kamalamma` stays a
  possible match.
- The **operator screen plays all audio**, so the citizen screen never needs a
  click to unlock browser audio.
- The **TTS folder** is separate from SayIt's model folder.
- A rejected **income total** re-asks daily earnings, days and months.
- Land answers with unrecognised trailing words are re-asked, so a misheard
  "gunta" part is not silently dropped.
- Income screening compares the family total when extra earners are added.

## Known limitations

- **No native speaker has reviewed** the Kannada or Hindi prompts
  (`prompts/*.json`) or number tables (`parsers/numbers_data.py`).
- **No real human speech has been tested.** On synthetic speech, short answers
  (yes/no, names, "five days") were often mis-decoded. Read-back stops a wrong
  value being filled, but expect re-asks and operator typing. Collect real clips
  and run the accuracy tool before a demo.
- A very short "ಹೌದು" or "हाँ" can fall under the 0.4 s minimum speech length
  and be asked again (`MIN_VOICED_SECONDS` in `audio_quality.py`).
- SayIt's backend exposes no confidence scores, so every value is confirmed, and
  Hindi detection relies on which recogniser yields a valid value.
- "Several voices" is inferred from noise floor and scattered speech only.
- Spoken Latin-script names are transliterated approximately.
- Not part of SayIt's installers (Briefcase `requires` is unchanged).
- Required documents are editable only in the rules JSON, not in the UI.
