"""Voice receipt: about 30 seconds of Kannada (or Hindi) audio plus text.

The receipt never contains an Aadhaar number. It is only built after the
citizen has said yes.
"""

from __future__ import annotations

import datetime as dt
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import prompts, spoken
from .privacy import contains_aadhaar_like, scrub
from .storage import data_dir
from .translit import to_native


@dataclass
class ReceiptData:
    name: str
    reference: str
    submitted_on: dt.date
    pending_documents: list[str]
    official_response_days: int | None = None
    name_roman: str = ""


_DEMO_WORD = {"kn": "ಡೆಮೊ", "hi": "डेमो"}


def _date_words(day: dt.date, lang: str) -> str:
    month = prompts.load(lang)["months_of_year"][day.month - 1]
    return f"{day.day} {month} {day.year}"


def _lines(data: ReceiptData, lang: str, reference_text: str) -> list[str]:
    text = prompts.load(lang)
    receipt, documents = text["receipt"], text["documents"]
    lines = [
        receipt["greeting"].format(name=to_native(data.name, lang)),
        receipt["applied"],
        receipt["reference"].format(digits=reference_text),
        receipt["next_steps"],
    ]
    if data.pending_documents:
        names = ", ".join(documents.get(d, d) for d in data.pending_documents)
        lines.append(receipt["pending"].format(documents=names))
    else:
        lines.append(receipt["nothing_pending"])
    if data.official_response_days:
        due = data.submitted_on + dt.timedelta(days=data.official_response_days)
        lines.append(receipt["response_days"].format(date=_date_words(due, lang)))
    else:
        lines.append(receipt["response_unknown"])
    lines.append(receipt["closing"])
    return lines


def spoken_text(data: ReceiptData, lang: str) -> str:
    digits = f"{_DEMO_WORD[lang]}, {spoken.digit_words(data.reference, lang)}"
    return scrub(" ".join(_lines(data, lang, digits)))


def written_text(data: ReceiptData, lang: str) -> str:
    return scrub("\n".join(_lines(data, lang, data.reference)))


def english_summary(data: ReceiptData) -> str:
    if data.pending_documents:
        pending = ", ".join(data.pending_documents)
    else:
        pending = "none"
    if data.official_response_days:
        due = data.submitted_on + dt.timedelta(days=data.official_response_days)
        response = f"Official response expected by {due.isoformat()}."
    else:
        response = "You will be informed by the office."
    return scrub(
        f"Old age pension application (simulated: not sent to any government "
        f"portal)\nName: {data.name_roman or data.name}\nReference: {data.reference}\n"
        f"Date: {data.submitted_on.isoformat()}\n"
        f"Documents pending: {pending}\n{response}\n"
        "Next step: keep this receipt and bring your original documents."
    )


def write_audio(wav: bytes, reference: str) -> Path:
    """Save the receipt audio (the only audio written to disk).

    MP3 when ffmpeg is on this computer, else the WAV itself.
    """
    folder = data_dir() / "receipts"
    folder.mkdir(exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        path = folder / f"{reference}.wav"
        path.write_bytes(wav)
        return path
    path = folder / f"{reference}.mp3"
    result = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", "pipe:0", "-b:a", "48k", str(path)],
        input=wav,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr.decode(errors='replace')}")
    return path


def build(data: ReceiptData, lang: str, tts) -> dict:
    text = written_text(data, lang)
    english = english_summary(data)
    speech = spoken_text(data, lang)
    for part in (text, english, speech):
        assert not contains_aadhaar_like(part), "receipt must not carry an Aadhaar"
    out = {"text": text, "english": english, "mp3": None, "error": None}
    folder = data_dir() / "receipts"
    folder.mkdir(exist_ok=True)
    (folder / f"{data.reference}.txt").write_text(
        f"{text}\n\n{english}\n", encoding="utf-8"
    )
    wav = tts.render(speech, lang)
    if wav is None:
        out["error"] = "No local voice available: text receipt only."
        return out
    try:
        out["mp3"] = write_audio(wav, data.reference)
    except (RuntimeError, OSError) as error:
        out["error"] = str(error)
    return out


def delete(reference: str) -> None:
    for suffix in (".mp3", ".wav", ".txt"):
        (data_dir() / "receipts" / f"{reference}{suffix}").unlink(missing_ok=True)
