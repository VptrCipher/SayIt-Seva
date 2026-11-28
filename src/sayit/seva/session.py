"""State machine for the voice flow.

The next step is always derived from the state (see ``_advance``), so "no" on
one field re-asks only that field and the read-back resumes where it stopped.
"""

from __future__ import annotations

import datetime as dt
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from . import calc, matching, prompts, receipt, spoken, storage
from .audio_quality import analyse, decode_wav
from .audit import AuditLog
from .parsers import fields as parsers
from .parsers.numbers import find_numbers
from .parsers.textnorm import keys, tokenize
from .parsers.yesno import NO_WORDS, YES_WORDS, classify
from .privacy import contains_aadhaar_like, mask_aadhaar, mask_phone, scrub
from .translit import to_native

QUESTION_ORDER = ("name", "birth_year", "daily", "days", "months", "land")
INCOME_FIELDS = ("daily", "days", "months")
VOICE_PHASES = ("ask", "confirm", "readback", "income_confirm", "consent", "lang_offer")
MAX_ATTEMPTS = 2

PENDING, HEARD, CONFIRMED = "pending", "heard", "confirmed"
TYPED, NOT_AVAILABLE = "typed by operator", "not available"

ICONS = {
    "name": "👤",
    "birth_year": "🎂",
    "daily": "💰",
    "days": "📅",
    "months": "🗓️",
    "land": "🌾",
    "phone": "📱",
    "income": "🧮",
    "documents": "📄",
    "mismatch": "⚠️",
    "consent": "📩",
    "done": "✅",
    "welcome": "🙏",
}
LABELS_EN = {
    "name": "Name",
    "birth_year": "Birth year",
    "daily": "Daily earnings",
    "days": "Work days per week",
    "months": "Work months per year",
    "land": "Land",
    "phone": "Phone",
}
_HINDI_REQUEST = keys("hindi ಹಿಂದಿ हिंदी हिन्दी")


@dataclass
class Field:
    status: str = PENDING
    value: Any = None  # only set once confirmed or typed
    heard: Any = None  # awaiting the citizen's yes
    attempts: int = 0
    unclear: int = 0
    read_back: bool = False
    from_readback: bool = False


class Heard:
    """One answer, transcribed lazily by whichever recogniser is asked for."""

    def __init__(self, transcribe: Callable[[str], str]):
        self._transcribe = transcribe
        self._cache: dict[str, str] = {}

    def text(self, lang: str) -> str:
        if lang not in self._cache:
            self._cache[lang] = self._transcribe(lang) or ""
        return self._cache[lang]

    @classmethod
    def from_text(cls, texts: str | dict[str, str], lang: str) -> "Heard":
        table = {lang: texts} if isinstance(texts, str) else texts
        return cls(lambda code: table.get(code, ""))


class Session:
    def __init__(
        self,
        asr=None,
        tts=None,
        audit: AuditLog | None = None,
        today: Callable[[], dt.date] = dt.date.today,
    ):
        self.asr = asr
        self.tts = tts
        self.audit = audit or AuditLog()
        self.today = today
        self.lock = threading.RLock()
        self._turn = 0
        self._speech_id = 0
        self._epoch = 0
        self._reset()

    def _reset(self) -> None:
        self.lang = "kn"
        self.phase = "idle"
        self.current: str | None = None
        self.fields = {name: Field() for name in (*QUESTION_ORDER, "phone")}
        self.documents: dict | None = None
        self.earners: list[calc.Earner] = []
        self.decided: tuple | None = None
        self.income_ok: int | None = None
        self.reference: str | None = None
        self.submitted_on: dt.date | None = None
        self.consent: bool | None = None
        self.receipt: dict | None = None
        self.shared_to: str | None = None
        self.speech: dict = {"id": self._speech_id, "items": [], "rate": 1.0}
        self.citizen: dict = {"icon": ICONS["welcome"], "question": "", "value": ""}
        self.mark: str | None = None
        self.error: str | None = None
        self.help: str | None = None
        self.last_transcript = ""
        self.silences = 0
        self.quality_fails = 0
        self.unclear_answers = 0
        self.hindi_evidence = 0
        self.hindi_declined = False
        self.welcomed = False
        self._pending_say: list[dict] = []

    # ------------------------------------------------------------ speech
    def _item(self, key: str, display: str | None = None, **values) -> dict:
        text = prompts.line(self.lang, key, **values)
        fixed = not values
        return {
            "text": display or text,
            "say": text,
            "key": key if fixed else None,
            "fallback_key": (
                "confirm_tail" if "{value}" in prompts.load(self.lang)[key] else None
            ),
            "lang": self.lang,
        }

    def _queue(self, key: str, display: str | None = None, **values) -> None:
        self._pending_say.append(self._item(key, display, **values))

    def _publish(self, icon: str, value: str = "", rate: float = 1.0) -> None:
        self._speech_id += 1
        self._turn += 1
        items, self._pending_say = self._pending_say, []
        self.speech = {"id": self._speech_id, "items": items, "rate": rate}
        self.citizen = {
            "icon": ICONS.get(icon, icon),
            "question": items[-1]["text"] if items else "",
            "value": value,
        }

    # ------------------------------------------------------------ values
    def _words(self, name: str, value: Any) -> tuple[str, str]:
        """(what to show, what to say) for a field value in this language."""
        lang = self.lang
        units = prompts.load(lang)["units"]
        if name == "name":
            native = value["native"]
            block = "[ಀ-೿]" if lang == "kn" else "[ऀ-ॿ]"
            shown = (
                native
                if re.search(block, native)
                else to_native(value["roman"].lower(), lang)
            )
            return shown, shown
        if name == "birth_year":
            year = str(value["year"])
            return year, spoken.digit_words(year, lang)
        if name == "daily":
            return f"₹{value}", f"{spoken.number_words(value, lang)} {units['rupees']}"
        if name in ("days", "months"):
            return (
                f"{value} {units[name]}",
                f"{spoken.number_words(value, lang)} {units[name]}",
            )
        if name == "land":
            if not value["has_land"]:
                return units["no_land"], units["no_land"]
            acres, guntas = divmod(round(value["total"] * 40), 40)
            shown, said = [], []
            for amount, unit in ((acres, units["acre"]), (guntas, units["gunta"])):
                if amount:
                    shown.append(f"{amount} {unit}")
                    said.append(f"{spoken.number_words(amount, lang)} {unit}")
            return " ".join(shown), " ".join(said)
        if name == "phone":
            return " ".join(value), spoken.digit_words(value, lang)
        raise KeyError(name)

    def _value_item(self, key: str, name: str, value: Any) -> str:
        shown, said = self._words(name, value)
        label = prompts.load(self.lang)["labels"][name]
        item = self._item(key, value=said, label=label)
        item["text"] = item["say"].replace(said, shown)
        self._pending_say.append(item)
        return shown

    # -------------------------------------------------------- derivation
    def income(self) -> dict | None:
        values = {n: self.fields[n].value for n in INCOME_FIELDS}
        if any(v is None for v in values.values()):
            return None
        own = calc.annual_income(values["daily"], values["days"], values["months"])
        lines = [
            "Applicant: "
            + calc.income_formula(values["daily"], values["days"], values["months"])
        ]
        for earner in self.earners:
            lines.append(
                f"{earner.label}: "
                + calc.income_formula(earner.daily, earner.days, earner.months)
            )
        total = own + sum(e.annual for e in self.earners)
        if self.earners:
            lines.append(f"Family total: ₹{total:,}")
        return {
            "applicant": own,
            "total": total,
            "formula": lines,
            "screening": calc.screen_income(total, storage.load_rules()),
        }

    def checks(self) -> list[dict]:
        if self.documents is None:
            return []
        aadhaar, passbook = self.documents["aadhaar"], self.documents["passbook"]
        spoken_name = self.fields["name"].value
        year = self.fields["birth_year"].value
        spoken_dob = (
            matching.Dob(year["year"], approximate=year["approximate"])
            if year
            else None
        )
        out: list[dict] = []

        def add(attr, a_source, a_text, b_source, b_text, result):
            out.append(
                {
                    "attribute": attr,
                    "a_source": a_source,
                    "a": a_text or "",
                    "b_source": b_source,
                    "b": b_text or "",
                    "result": result,
                }
            )

        name_text = spoken_name["roman"] if spoken_name else ""
        shown_name = ""
        if spoken_name:
            shown_name = spoken_name["native"]
            if not shown_name.isascii():
                shown_name = f"{shown_name} ({name_text})"
        for a_source, a_text, a_value, b_source, b_value in (
            ("Spoken", shown_name, name_text, "Aadhaar", aadhaar["name"]),
            ("Spoken", shown_name, name_text, "Passbook", passbook["name"]),
            ("Aadhaar", aadhaar["name"], aadhaar["name"], "Passbook", passbook["name"]),
        ):
            add(
                "name",
                a_source,
                a_text,
                b_source,
                b_value,
                matching.compare_names(a_value, b_value),
            )

        a_dob = matching.parse_dob(aadhaar["dob"])
        p_dob = matching.parse_dob(passbook["dob"])
        said_year = (
            str(year["year"]) + (" (from age)" if year and year["approximate"] else "")
            if year
            else ""
        )
        add(
            "dob",
            "Spoken",
            said_year,
            "Aadhaar",
            aadhaar["dob"],
            matching.compare_dob(spoken_dob, a_dob),
        )
        add(
            "dob",
            "Spoken",
            said_year,
            "Passbook",
            passbook["dob"],
            matching.compare_dob(spoken_dob, p_dob),
        )
        add(
            "dob",
            "Aadhaar",
            aadhaar["dob"],
            "Passbook",
            passbook["dob"],
            matching.compare_dob(a_dob, p_dob),
        )
        add(
            "gender",
            "Aadhaar",
            aadhaar["gender"],
            "Passbook",
            passbook["gender"],
            matching.compare_gender(aadhaar["gender"], passbook["gender"]),
        )
        return out

    def _flags(self) -> list[dict]:
        return [
            c
            for c in self.checks()
            if c["result"] in (matching.MISMATCH, matching.POSSIBLE)
        ]

    def _signature(self) -> tuple:
        return tuple(tuple(c.values()) for c in self._flags())

    def _advance(self) -> None:
        """Move to whatever the state says comes next."""
        self.current = None
        self.help = None
        self.silences = self.quality_fails = self.unclear_answers = 0
        if not self.welcomed:
            self.welcomed = True
            self._queue("welcome")
        if self.reference is None:
            for name in QUESTION_ORDER:
                if self.fields[name].status == PENDING:
                    return self._ask(name)
            if self.documents is None:
                self.phase = "documents"
                self._queue("please_wait")
                return self._publish("documents")
            flags = self._flags()
            if flags and self._signature() != self.decided:
                self.phase = "decide"
                for attribute in ("name", "dob", "gender"):
                    if any(
                        c["attribute"] == attribute
                        and c["a_source"] == "Aadhaar"
                        and c["result"] == matching.MISMATCH
                        for c in flags
                    ):
                        self._queue(f"mismatch_{attribute}")
                if not self._pending_say:
                    self._queue("please_wait")
                return self._publish("mismatch")
            income = self.income()
            if income and self.income_ok != income["total"]:
                return self._ask_income(income["total"])
            for name in QUESTION_ORDER:
                if not self.fields[name].read_back:
                    return self._read_back(name)
            return self._submit()
        if self.consent is None:
            return self._ask_consent()
        if self.consent and self.shared_to is None:
            if self.fields["phone"].status == PENDING:
                return self._ask("phone")
            return self._confirm("phone")
        self.phase = "done"
        self._queue("goodbye")
        self._publish("done")

    def _ask(self, name: str) -> None:
        self.phase, self.current = "ask", name
        self.fields[name].unclear = 0
        self._queue(f"q_{name}")
        self._publish(name)

    def _confirm(self, name: str) -> None:
        self.phase, self.current = "confirm", name
        data = self.fields[name]
        value = data.heard if data.heard is not None else data.value
        shown = self._value_item("confirm", name, value)
        self._publish(name, shown)

    def _read_back(self, name: str) -> None:
        self.phase, self.current = "readback", name
        shown = self._value_item("readback", name, self.fields[name].value)
        self._publish(name, shown)

    def _ask_income(self, total: int) -> None:
        self.phase, self.current = "income_confirm", None
        item = self._item(
            "income_confirm", amount=spoken.number_words(total, self.lang)
        )
        item["text"] = prompts.line(self.lang, "income_confirm", amount=f"{total:,}")
        self._pending_say.append(item)
        self._publish("income", f"₹{total:,}")

    def _submit(self) -> None:
        self.submitted_on = self.today()
        self.reference = storage.next_reference(self.submitted_on.year)
        self.audit.log("submitted_simulated", detail=self.reference)
        self._queue("submitted")
        self._ask_consent()

    def _ask_consent(self) -> None:
        self.phase, self.current = "consent", None
        self._queue("q_consent")
        number = self.reference.removeprefix("DEMO-")
        self._publish(
            "consent", f"ಡೆಮೊ {number}" if self.lang == "kn" else f"डेमो {number}"
        )

    def _to_operator(self, reason: str) -> None:
        self.phase = "operator_help"
        self.help = reason
        self._queue("operator_help")
        self._publish(self.current or "documents")
        self.audit.log("operator_help", field=self.current, detail=reason)

    def _repeat_step(
        self, lead: str | None = None, rate: float = 1.0, **values
    ) -> None:
        """Say the current question again, optionally after a short message."""
        if lead:
            self._queue(lead, **values)
        if self.phase == "ask":
            self._queue(f"q_{self.current}")
            self._publish(self.current, rate=rate)
        elif self.phase == "confirm":
            data = self.fields[self.current]
            value = data.heard if data.heard is not None else data.value
            self._publish(
                self.current, self._value_item("confirm", self.current, value), rate
            )
        elif self.phase == "readback":
            shown = self._value_item(
                "readback", self.current, self.fields[self.current].value
            )
            self._publish(self.current, shown, rate)
        elif self.phase == "income_confirm":
            total = self.income()["total"]
            item = self._item(
                "income_confirm", amount=spoken.number_words(total, self.lang)
            )
            item["text"] = prompts.line(
                self.lang, "income_confirm", amount=f"{total:,}"
            )
            self._pending_say.append(item)
            self._publish("income", f"₹{total:,}", rate)
        elif self.phase == "consent":
            self._queue("q_consent")
            self._publish("consent", rate=rate)
        elif self.phase == "lang_offer":
            self._offer_hindi()

    # ----------------------------------------------------------- actions
    def start(self) -> None:
        with self.lock:
            if self.phase != "idle":
                return
            self.audit.log("session_started")
            self._advance()

    def cancel(self) -> None:
        """Esc: drop whatever is being recorded or processed."""
        # No lock: this must win against an answer still being recognised.
        self._epoch += 1
        self.audit.log("cancelled", step=self.phase, field=self.current)

    def handle_audio(self, wav: bytes, turn: int | None = None) -> str:
        """Process one push-to-talk clip. Returns a status word."""
        with self.lock:
            if turn is not None and turn != self._turn:
                return "stale"
            if self.phase not in VOICE_PHASES:
                return "not_listening"
            epoch, turn_now, lang = self._epoch, self._turn, self.lang
        audio = decode_wav(wav)
        try:
            quality = analyse(audio)
            if not quality.ok:
                with self.lock:
                    if (epoch, turn_now) != (self._epoch, self._turn):
                        return "cancelled"
                    self._poor_audio(quality.verdict)
                return quality.verdict
            heard = Heard(lambda code: self.asr.transcribe(audio, code))
            try:
                heard.text(lang)  # slow part: done outside the lock
            except Exception as error:
                with self.lock:
                    self.error = (
                        f"Speech recognition failed: {error}. Type the value instead."
                    )
                    self.help = "speech recognition failed"
                    self.audit.log("asr_error", step=self.phase, field=self.current)
                return "asr_error"
            with self.lock:
                if (epoch, turn_now) != (self._epoch, self._turn):
                    return "cancelled"
                self._handle(heard)
            return "ok"
        finally:
            audio[:] = 0  # the clip is not kept anywhere

    def handle_text(self, texts: str | dict[str, str]) -> str:
        """Same path as audio after recognition (tests and demo mode)."""
        with self.lock:
            if self.phase not in VOICE_PHASES:
                return "not_listening"
            self._handle(Heard.from_text(texts, self.lang))
            return "ok"

    def _poor_audio(self, verdict: str) -> None:
        self.quality_fails += 1
        self.silences = 0
        self.mark = None
        self.audit.log(
            "poor_audio", step=self.phase, field=self.current, detail=verdict
        )
        self._repeat_step(verdict)
        if self.quality_fails >= 3 or verdict == "too_noisy":
            self.help = (
                "noisy room: hold the microphone closer to her"
                if verdict == "too_noisy"
                else "operator help needed with the microphone"
            )

    def _optional(self, heard: Heard, lang: str) -> str:
        """A second recogniser: its absence is never an error."""
        try:
            return heard.text(lang)
        except Exception:
            return ""

    def _offer_hindi(self) -> None:
        self.phase = "lang_offer"
        item = self._item("offer_language")
        item["lang"] = "hi"
        self._pending_say.append(item)
        self._publish("🗣️")

    def _handle(self, heard: Heard) -> None:
        text = heard.text(self.lang)
        self.last_transcript = scrub(text)
        self.silences = self.quality_fails = 0
        self.error = self.mark = self.help = None
        tokens = tokenize(text)

        if self.phase == "lang_offer":
            return self._answer_offer(heard)
        if (
            self.lang == "kn"
            and tokens
            and set(tokens) & _HINDI_REQUEST
            and len(tokens) <= 2
        ):
            return self._offer_hindi()  # she asked; still needs her yes

        handler = {
            "ask": self._answer,
            "confirm": self._answer_confirm,
            "readback": self._answer_readback,
            "income_confirm": self._answer_income,
            "consent": self._answer_consent,
        }[self.phase]
        handler(heard, text)

    # -- language switching ------------------------------------------------
    def _note_hindi(self, valid_in_hindi: bool) -> bool:
        """Two answers in a row that only make sense as Hindi: offer it."""
        self.hindi_evidence = self.hindi_evidence + 1 if valid_in_hindi else 0
        if self.hindi_evidence >= 2 and not self.hindi_declined:
            self.hindi_evidence = 0
            self._offer_hindi()
            return True
        return False

    def _answer_offer(self, heard: Heard) -> None:
        answers = {
            classify(heard.text(self.lang)),
            classify(self._optional(heard, "hi")),
        }
        if "yes" in answers and not answers & {"no", "both"}:
            self.lang = "hi"
            self.audit.log("language_changed", detail="hi (citizen agreed)")
            for data in self.fields.values():
                data.attempts = 0
        else:
            self.hindi_declined = True
        self._advance()

    # -- a fresh answer --------------------------------------------------
    def _parse(self, name: str, text: str) -> parsers.Parsed:
        if name == "birth_year":
            return parsers.parse_birth_year(text, self.today().year)
        return parsers.PARSERS[name](text)

    def _answer(self, heard: Heard, text: str) -> None:
        name = self.current
        parsed = self._parse(name, text)
        if not parsed.ok and name != "name":
            if self.lang == "kn":
                other = self._optional(heard, "hi")
                if self._note_hindi(bool(other) and self._parse(name, other).ok):
                    return
            english = self._optional(heard, "en")
            second = self._parse(name, english) if english else None
            if second and second.ok and find_numbers(tokenize(english)):
                parsed = second
                self.last_transcript = scrub(english) + " (English recogniser)"
        if parsed.ok:
            self.hindi_evidence = 0
            return self._accept_heard(name, parsed.value)
        self._failed(name, parsed)

    def _accept_heard(self, name: str, value: Any) -> None:
        data = self.fields[name]
        data.heard, data.status, data.unclear = value, HEARD, 0
        self.audit.log("heard", field=name, status=HEARD)
        self._confirm(name)

    def _failed(self, name: str, parsed: parsers.Parsed | None = None) -> None:
        data = self.fields[name]
        data.attempts += 1
        data.heard, data.value, data.status = None, None, PENDING
        self.audit.log("failed_attempt", field=name, detail=str(data.attempts))
        self.current = name
        if data.attempts >= MAX_ATTEMPTS:
            return self._to_operator("two failed attempts: type the value")
        self.phase = "ask"
        if parsed and parsed.reason == "out_of_range" and parsed.heard is not None:
            if name == "phone":
                return self._repeat_step("not_understood")
            shown = f"{parsed.heard:g}"
            said = spoken.number_words(int(parsed.heard), self.lang)
            item = self._item("out_of_range", value=said)
            item["text"] = prompts.line(self.lang, "out_of_range", value=shown)
            item["fallback_key"] = "not_understood"
            self._pending_say.append(item)
            return self._repeat_step()
        self._repeat_step("not_understood")

    # -- yes / no ----------------------------------------------------------
    def _correction(self, name: str, text: str, verdict: str) -> parsers.Parsed | None:
        """A new value offered instead of (or along with) yes / no."""
        words = [w for w in tokenize(text) if w not in YES_WORDS | NO_WORDS]
        if not words:
            return None
        if name == "name":
            if verdict not in ("no", "both"):
                return None  # never guess a new name from an unclear answer
            kept = [
                w
                for w in text.replace(",", " ").split()
                if not set(tokenize(w)) & (YES_WORDS | NO_WORDS)
            ]
            parsed = parsers.parse_name(" ".join(kept))
            return parsed if parsed.ok else None
        if not find_numbers(words):
            return None
        parsed = self._parse(name, " ".join(words))
        return parsed if parsed.ok else None

    def _answer_confirm(self, heard: Heard, text: str) -> None:
        name = self.current
        data = self.fields[name]
        verdict = classify(text)
        if verdict == "yes" and not (
            find_numbers(tokenize(text))
            and (fix := self._correction(name, text, verdict))
            and fix.value != data.heard
        ):
            return self._confirmed(name)
        fix = self._correction(name, text, verdict)
        if fix and fix.value != data.heard:
            data.attempts += 1
            self.mark = "no"
            return self._accept_heard(name, fix.value)
        if verdict in ("no", "both"):
            self.mark = "no"
            self.audit.log("rejected", field=name)
            return self._failed(name)
        self._unclear(data, heard)

    def _unclear(self, data: Field, heard: Heard) -> None:
        if self.lang == "kn" and self._note_hindi(
            classify(self._optional(heard, "hi")) in ("yes", "no")
        ):
            return
        data.unclear += 1
        if data.unclear >= MAX_ATTEMPTS:
            return self._to_operator("no clear yes or no")
        self._repeat_step("say_yes_no")

    def _confirmed(self, name: str) -> None:
        data = self.fields[name]
        if data.heard is not None:
            data.value, data.status = data.heard, CONFIRMED
            data.heard = None
        data.read_back = data.read_back or data.from_readback
        data.from_readback = False
        self.hindi_evidence = 0
        self.mark = "yes"
        self.audit.log("confirmed", field=name, status=data.status)
        if name == "phone":
            return self._share()
        self._advance()

    def _answer_readback(self, heard: Heard, text: str) -> None:
        name = self.current
        data = self.fields[name]
        verdict = classify(text)
        fix = self._correction(name, text, verdict)
        if fix and fix.value != data.value:
            data.from_readback, data.attempts, data.value = True, 0, None
            self.mark = "no"
            return self._accept_heard(name, fix.value)
        if verdict == "yes":
            data.read_back, self.mark = True, "yes"
            self.audit.log("read_back_accepted", field=name)
            return self._advance()
        if verdict in ("no", "both"):
            self.mark = "no"
            self.audit.log("read_back_rejected", field=name, status=PENDING)
            self.fields[name] = Field(from_readback=True)
            return self._advance()
        self._unclear(data, heard)

    def _answer_income(self, heard: Heard, text: str) -> None:
        verdict = classify(text)
        if verdict == "yes":
            self.income_ok, self.mark = self.income()["total"], "yes"
            self.audit.log("confirmed", field="income", status=CONFIRMED)
            return self._advance()
        if verdict in ("no", "both"):
            self.mark = "no"
            self.audit.log("rejected", field="income")
            for name in INCOME_FIELDS:
                self.fields[name] = Field()
            return self._advance()
        self._ask_yes_or_no()

    def _ask_yes_or_no(self) -> None:
        self.unclear_answers += 1
        self._repeat_step("say_yes_no")
        if self.unclear_answers >= MAX_ATTEMPTS:
            self.help = "no clear yes or no from her"

    def _answer_consent(self, heard: Heard, text: str) -> None:
        verdict = classify(text)
        if verdict == "yes":
            self.consent, self.mark = True, "yes"
            self.audit.log("consent_given", detail="send receipt: yes")
            self._make_receipt()
            self._queue("receipt_saved")
            return self._advance()
        if verdict in ("no", "both"):
            self.consent, self.mark = False, "no"
            self.audit.log("consent_refused", detail="send receipt: no")
            return self._advance()
        self._ask_yes_or_no()

    # -- receipt and share -------------------------------------------------
    def pending_documents(self) -> list[str]:
        required = storage.load_rules().get("required_documents") or []
        have = set()
        if self.documents:
            if self.documents["aadhaar"]["name"]:
                have.add("Aadhaar")
            if self.documents["passbook"]["name"]:
                have.add("Bank passbook")
            if self.documents["age_proof"]:
                have.add("Age proof")
        return [d for d in required if d not in have]

    def _make_receipt(self) -> None:
        data = receipt.ReceiptData(
            name=self.fields["name"].value["native"],
            reference=self.reference,
            submitted_on=self.submitted_on,
            pending_documents=self.pending_documents(),
            official_response_days=storage.load_rules().get("official_response_days"),
            name_roman=self.fields["name"].value["roman"],
        )
        try:
            self.receipt = receipt.build(data, self.lang, self.tts)
        except Exception as error:
            self.receipt = {"text": "", "english": "", "mp3": None, "error": str(error)}
        if self.receipt["error"]:
            self.error = self.receipt["error"]

    def _share(self) -> None:
        phone = self.fields["phone"].value
        self.shared_to = mask_phone(phone)
        self.audit.log("share_simulated", detail=f"share simulated to {self.shared_to}")
        self._advance()

    # -- silence and replay --------------------------------------------------
    def silence(self, turn: int | None = None) -> None:
        with self.lock:
            if self.phase not in VOICE_PHASES or (
                turn is not None and turn != self._turn
            ):
                return
            self.silences += 1
            count = self.silences
            self.audit.log("silence", step=self.phase, field=self.current)
            if count == 1:
                self._repeat_step(rate=0.8)
                self.silences = count
            else:
                self.help = "operator help needed: no answer"

    def replay(self) -> None:
        with self.lock:
            self._speech_id += 1
            self.speech = {**self.speech, "id": self._speech_id}

    # -- operator ------------------------------------------------------------
    def operator_type(self, name: str, raw: str) -> None:
        with self.lock:
            if name not in self.fields:
                raise ValueError("Unknown field")
            if self.phase == "idle":
                raise ValueError("Start the session first")
            if name != "phone" and self.reference:
                raise ValueError("The application is already submitted")
            if name == "phone" and (not self.consent or self.shared_to):
                raise ValueError("A phone number is only taken after her consent")
            raw = (raw or "").strip()
            if contains_aadhaar_like(raw):
                raise ValueError("Never type an Aadhaar number here")
            if name == "name":
                if not raw or any(c.isdigit() for c in raw):
                    raise ValueError("Type the name without digits")
                parsed = parsers.parse_name(raw)
            else:
                parsed = self._parse(name, raw)
            if not parsed.ok:
                hint = (
                    "out of range"
                    if parsed.reason == "out_of_range"
                    else "not understood"
                )
                raise ValueError(f"{LABELS_EN[name]}: value {hint}")
            self._epoch += 1
            self.fields[name] = Field(status=TYPED, value=parsed.value)
            self.audit.log("operator_override", field=name, status=TYPED)
            self.mark = None
            if self.phase != "paused":
                self._advance()

    def set_documents(self, form: dict) -> None:
        with self.lock:
            if self.reference:
                raise ValueError("The application is already submitted")
            cleaned: dict = {"age_proof": bool(form.get("age_proof"))}
            for source in ("aadhaar", "passbook"):
                data = form.get(source) or {}
                entry = {
                    k: str(data.get(k) or "").strip() for k in ("name", "dob", "gender")
                }
                if any(contains_aadhaar_like(v) for v in entry.values()):
                    raise ValueError("Enter only the last 4 digits of Aadhaar")
                matching.parse_dob(entry["dob"])
                matching.normalise_gender(entry["gender"])
                cleaned[source] = entry
            last4 = str((form.get("aadhaar") or {}).get("last4") or "").strip()
            if last4 and not (len(last4) == 4 and last4.isdigit()):
                raise ValueError("Enter exactly the last 4 digits of Aadhaar")
            cleaned["aadhaar"]["last4"] = last4
            self.documents = cleaned
            self.audit.log("documents_entered", step="documents")
            if self.phase not in ("idle", "ask", "confirm", "operator_help", "paused"):
                self._advance()

    def set_earners(self, earners: list[dict]) -> None:
        with self.lock:
            if self.reference:
                raise ValueError("The application is already submitted")
            built = []
            for entry in earners:
                label = scrub(str(entry.get("label") or "Family member"))[:40]
                earner = calc.Earner(
                    label, int(entry["daily"]), int(entry["days"]), int(entry["months"])
                )
                earner.annual  # validates the ranges
                built.append(earner)
            self.earners = built
            self.audit.log("earners_updated", detail=str(len(built)))
            if self.phase in ("income_confirm", "readback", "decide"):
                self._advance()

    def decide(self, choice: str) -> None:
        with self.lock:
            if self.phase != "decide":
                raise ValueError("There is no mismatch waiting for a decision")
            summary = ", ".join(
                sorted({f"{c['attribute']}:{c['result']}" for c in self._flags()})
            )
            self.audit.log("mismatch_decision", detail=f"{choice} ({summary})")
            if choice == "proceed":
                self.decided = self._signature()
                self._advance()
            elif choice == "pause":
                self.phase = "paused"
                self._queue("paused")
                self._publish("mismatch")
            else:
                raise ValueError("Choose proceed or pause")

    def resume(self) -> None:
        with self.lock:
            if self.phase == "paused":
                self.audit.log("resumed")
                self._advance()

    def retry(self) -> None:
        """Operator: ask the current thing by voice once more."""
        with self.lock:
            if self.phase != "operator_help":
                return
            if self.current:
                self.fields[self.current].attempts = 0
                self.fields[self.current].unclear = 0
            self._advance()

    def skip_receipt(self) -> None:
        """The operator may end without a receipt, never give consent for her."""
        with self.lock:
            if self.reference and self.shared_to is None:
                if self.consent is None:
                    self.consent = False
                    self.audit.log("consent_not_obtained")
                self.phase = "done"
                self._queue("goodbye")
                self._publish("done")

    def set_language(self, lang: str) -> None:
        with self.lock:
            if lang not in prompts.LANGUAGES:
                raise ValueError("Language must be kn or hi")
            if lang == self.lang:
                return
            self.lang = lang
            self.hindi_evidence = 0
            self.audit.log("language_changed", detail=f"{lang} (operator)")
            if self.phase in VOICE_PHASES:
                self._repeat_step()

    def clear(self) -> None:
        """Wipe all session data, including this session's receipt files."""
        with self.lock:
            self._epoch += 1
            self._turn += 1
            self._speech_id += 1
            if self.reference:
                receipt.delete(self.reference)
            if self.tts and hasattr(self.tts, "forget"):
                self.tts.forget()
            self._reset()
            self.audit.log("session_cleared")

    # ---------------------------------------------------------------- views
    def _field_view(self, name: str) -> dict:
        data = self.fields[name]
        value = data.value if data.value is not None else data.heard
        display = ""
        note = ""
        if value is not None:
            if name == "name":
                display = value["native"]
                if value["roman"].lower() != value["native"].lower():
                    display += f" ({value['roman']})"
            elif name == "birth_year":
                display = str(value["year"])
                if value["approximate"]:
                    note = (
                        f"approximate (from age {value['age']}): verify from documents"
                    )
            elif name == "daily":
                display = f"₹{value}"
            elif name == "land":
                display = (
                    f"{value['total']:g} acres ({value['acres']:g} acre {value['guntas']:g} gunta)"
                    if value["has_land"]
                    else "none"
                )
            elif name == "phone":
                display = mask_phone(value) if self.shared_to else value
            else:
                display = str(value)
        return {
            "id": name,
            "label": LABELS_EN[name],
            "status": data.status,
            "value": display,
            "note": note,
            "attempts": data.attempts,
            "read_back": data.read_back,
        }

    def citizen_view(self) -> dict:
        with self.lock:
            return {
                "lang": self.lang,
                "mark": self.mark,
                **self.citizen,
                "turn": self._turn,
            }

    def snapshot(self) -> dict:
        with self.lock:
            documents = None
            if self.documents:
                aadhaar = dict(self.documents["aadhaar"])
                aadhaar["masked"] = mask_aadhaar(aadhaar["last4"])
                documents = {**self.documents, "aadhaar": aadhaar}
            field_views = [self._field_view(n) for n in QUESTION_ORDER]
            if self.consent:
                field_views.append(self._field_view("phone"))
            return {
                "lang": self.lang,
                "phase": self.phase,
                "current": self.current,
                "turn": self._turn,
                "speech": self.speech,
                "citizen": self.citizen_view(),
                "listening": self.phase in VOICE_PHASES,
                "fields": field_views,
                "documents": documents,
                "document_status": self._document_status(),
                "checks": self.checks(),
                "income": self.income(),
                "earners": [vars(e) for e in self.earners],
                "reference": self.reference,
                "consent": self.consent,
                "receipt": (
                    {
                        "text": self.receipt["text"],
                        "english": self.receipt["english"],
                        "mp3": bool(self.receipt["mp3"]),
                    }
                    if self.consent and self.receipt
                    else None
                ),
                "shared_to": self.shared_to,
                "error": self.error,
                "help": self.help,
                "transcript": self.last_transcript,
            }

    def _document_status(self) -> list[dict]:
        out = []
        for source, keys_ in (
            ("aadhaar", ("name", "dob", "gender", "last4")),
            ("passbook", ("name", "dob", "gender")),
        ):
            for key in keys_:
                value = self.documents[source][key] if self.documents else ""
                if self.documents is None:
                    status = PENDING
                else:
                    status = TYPED if value else NOT_AVAILABLE
                out.append({"field": f"{source} {key}", "status": status})
        return out
