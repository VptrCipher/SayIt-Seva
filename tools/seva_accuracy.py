"""Per-field accuracy of recorded clips through the Seva pipeline.

    uv run python tools/seva_accuracy.py CLIPS_DIR [--csv expected.csv]

CSV columns: file, field, expected, and optionally speaker, attempt, lang.

    file       16-bit PCM WAV, relative to CLIPS_DIR
    field      name | birth_year | daily | days | months | land | phone | yesno
    expected   name: Roman spelling; birth_year: year; land: total acres or
               "none"; yesno: yes | no; others: the number
    speaker    groups the two attempts of one person (default: the file name)
    attempt    1 or 2 (default 1)
    lang       kn | hi (default kn)

"Within two attempts" counts a field as correct if attempt 1 or attempt 2 was.
Audio is read into memory only; this tool writes nothing.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sayit.seva.audio_quality import analyse, decode_wav  # noqa: E402
from sayit.seva.matching import compare_names  # noqa: E402
from sayit.seva.parsers import fields as parsers  # noqa: E402
from sayit.seva.parsers.yesno import classify  # noqa: E402


def check(field: str, text: str, expected: str) -> tuple[bool, str]:
    """(correct, what was understood)."""
    if field == "yesno":
        got = classify(text)
        return got == expected.lower(), got
    parsed = parsers.PARSERS[field](text)
    if not parsed.ok:
        return False, f"not parsed ({parsed.reason})"
    value = parsed.value
    if field == "name":
        got = value["roman"]
        return compare_names(got, expected) == "match", got
    if field == "birth_year":
        return value["year"] == int(expected), str(value["year"])
    if field == "land":
        if expected.lower() == "none":
            return not value["has_land"], f"{value['total']:g}"
        return abs(value["total"] - float(expected)) < 1e-6, f"{value['total']:g}"
    return str(value) == expected.strip(), str(value)


def evaluate(folder: Path, rows: list[dict], asr) -> list[dict]:
    results = []
    for row in rows:
        lang = row.get("lang") or "kn"
        audio = decode_wav((folder / row["file"]).read_bytes())
        quality = analyse(audio).verdict
        if quality == "ok":
            text = asr.transcribe(audio, lang)
            correct, got = check(row["field"], text, row["expected"])
        else:
            text, correct, got = "", False, f"audio: {quality}"
        results.append(
            {
                **row,
                "attempt": int(row.get("attempt") or 1),
                "speaker": row.get("speaker") or row["file"],
                "transcript": text,
                "got": got,
                "correct": correct,
            }
        )
    return results


def report(results: list[dict]) -> str:
    by_field: dict[str, dict[str, dict[int, bool]]] = defaultdict(dict)
    for item in results:
        by_field[item["field"]].setdefault(item["speaker"], {})[item["attempt"]] = item[
            "correct"
        ]
    lines = [f"{'field':<12}{'n':>4}{'first attempt':>16}{'within two':>12}"]
    totals = [0, 0, 0]
    for field, speakers in sorted(by_field.items()):
        n = len(speakers)
        first = sum(a.get(1, False) for a in speakers.values())
        either = sum(a.get(1, False) or a.get(2, False) for a in speakers.values())
        totals = [t + v for t, v in zip(totals, (n, first, either))]
        lines.append(f"{field:<12}{n:>4}{first / n:>16.0%}{either / n:>12.0%}")
    n, first, either = totals
    if n:
        lines.append(f"{'ALL':<12}{n:>4}{first / n:>16.0%}{either / n:>12.0%}")
    wrong = [r for r in results if not r["correct"]]
    if wrong:
        lines.append("\nMisses:")
        lines += [
            f"  {r['file']}: expected {r['expected']!r}, got {r['got']!r} "
            f"(heard {r['transcript']!r})"
            for r in wrong
        ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--csv", type=Path, help="default: CLIPS_DIR/expected.csv")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with open(args.csv or args.folder / "expected.csv", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        print("The CSV has no rows.")
        return 1
    from sayit.seva.asr_adapter import SherpaAsr

    print(report(evaluate(args.folder, rows, SherpaAsr())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
