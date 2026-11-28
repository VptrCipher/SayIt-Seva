"""Fixed, tested arithmetic. No model of any kind decides these values."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

RANGES: dict[str, tuple[float, float]] = {
    "daily": (1, 5000),
    "days": (1, 7),
    "months": (1, 12),
    "age": (40, 110),
}
GUNTAS_PER_ACRE = 40
MAX_ACRES = 1000


class OutOfRange(ValueError):
    """A value outside its allowed range. It is re-asked, never clipped."""


def validate(kind: str, value: float) -> float:
    low, high = RANGES[kind]
    if not low <= value <= high:
        raise OutOfRange(f"{kind} must be between {low} and {high}, got {value}")
    return value


def annual_income(daily: int, days_per_week: int, months_worked: int) -> int:
    """daily x days/week x 52 x (months/12), rounded half-up to a rupee."""
    validate("daily", daily)
    validate("days", days_per_week)
    validate("months", months_worked)
    exact = Fraction(daily) * days_per_week * 52 * months_worked / 12
    return int(exact + Fraction(1, 2))


def income_formula(daily: int, days_per_week: int, months_worked: int) -> str:
    total = annual_income(daily, days_per_week, months_worked)
    return (
        f"₹{daily:,} × {days_per_week} days × 52 weeks × "
        f"({months_worked}/12 months) = ₹{total:,}"
    )


@dataclass(frozen=True)
class Earner:
    label: str
    daily: int
    days: int
    months: int

    @property
    def annual(self) -> int:
        return annual_income(self.daily, self.days, self.months)


def land_acres(acres: float, guntas: float = 0) -> float:
    if acres < 0 or acres > MAX_ACRES:
        raise OutOfRange(f"acres out of range: {acres}")
    if not 0 <= guntas < GUNTAS_PER_ACRE:
        raise OutOfRange(f"guntas must be between 0 and 39, got {guntas}")
    return round(acres + guntas / GUNTAS_PER_ACRE, 4)


def birth_year_from_age(age: int, current_year: int) -> int:
    """Approximate: the caller must flag the result for document verification."""
    validate("age", age)
    return current_year - age


def validate_birth_year(year: int, current_year: int) -> int:
    validate("age", current_year - year)
    return year


def screen_income(total: int, rules: dict) -> dict:
    """Preliminary screening only. Never invents a limit."""
    limit = rules.get("income_limit_annual")
    if limit is None:
        return {
            "status": "not_configured",
            "message": "Income limit not configured; add from official notification",
        }
    status = "below" if total <= limit else "above"
    return {
        "status": status,
        "message": f"₹{total:,} is {status} limit of ₹{int(limit):,}",
        "source": rules.get("income_limit_source_url") or "not configured",
        "effective_date": rules.get("income_limit_effective_date") or "not configured",
        "label": "Preliminary screening, not final eligibility.",
    }
