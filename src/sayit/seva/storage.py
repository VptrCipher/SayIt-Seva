"""Where Seva keeps its local files, and the editable scheme rules."""

from __future__ import annotations

import json
import os
from pathlib import Path

import platformdirs

PACKAGED_RULES = Path(__file__).parent / "rules" / "pension_rules.json"
RULE_KEYS = (
    "scheme_name",
    "income_limit_annual",
    "income_limit_source_url",
    "income_limit_effective_date",
    "official_response_days",
    "required_documents",
)


def data_dir() -> Path:
    override = os.environ.get("SAYIT_SEVA_DATA_DIR")
    base = (
        Path(override)
        if override
        else Path(platformdirs.user_data_dir("SayIt", appauthor=False)) / "seva"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base


def load_rules() -> dict:
    """The operator's saved rules, else the packaged (unconfigured) ones."""
    saved = data_dir() / "pension_rules.json"
    path = saved if saved.exists() else PACKAGED_RULES
    return json.loads(path.read_text(encoding="utf-8"))


def save_rules(changes: dict) -> dict:
    rules = load_rules()
    for key, value in changes.items():
        if key not in RULE_KEYS:
            raise ValueError(f"Unknown setting: {key}")
        if value == "":
            value = None
        if (
            key in ("income_limit_annual", "official_response_days")
            and value is not None
        ):
            value = int(value)
            if value <= 0:
                raise ValueError(f"{key} must be a positive number")
        if key == "required_documents":
            value = [str(v).strip() for v in value or [] if str(v).strip()]
        rules[key] = value
    (data_dir() / "pension_rules.json").write_text(
        json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return rules


def next_reference(year: int) -> str:
    counter = data_dir() / "reference_counter.json"
    counts = json.loads(counter.read_text()) if counter.exists() else {}
    number = counts.get(str(year), 0) + 1
    counts[str(year)] = number
    counter.write_text(json.dumps(counts))
    return f"DEMO-{year}-{number:04d}"
