import datetime as dt

import pytest

from sayit.seva import calc, matching, receipt
from sayit.seva.privacy import contains_aadhaar_like, scrub


def test_income_example():
    assert calc.annual_income(400, 5, 8) == 69333
    assert calc.income_formula(400, 5, 8) == (
        "₹400 × 5 days × 52 weeks × (8/12 months) = ₹69,333"
    )


def test_income_rounds_half_up_to_a_rupee():
    assert calc.annual_income(1, 1, 3) == 13
    assert calc.annual_income(5, 3, 1) == 65
    assert calc.annual_income(1, 1, 1) == 4  # 4.33
    assert calc.annual_income(5000, 7, 12) == 1_820_000


def test_family_earner():
    assert calc.Earner("son", 300, 6, 12).annual == 93600


@pytest.mark.parametrize(
    "args",
    [(0, 5, 8), (5001, 5, 8), (400, 0, 8), (400, 8, 8), (400, 5, 0), (400, 5, 13)],
)
def test_income_ranges(args):
    with pytest.raises(calc.OutOfRange):
        calc.annual_income(*args)


def test_land():
    assert calc.land_acres(2, 10) == 2.25
    assert calc.land_acres(0, 39) == 0.975
    for bad in ((-1, 0), (1, 40), (1, -1)):
        with pytest.raises(calc.OutOfRange):
            calc.land_acres(*bad)


def test_birth_year_from_age():
    assert calc.birth_year_from_age(65, 2026) == 1961
    assert calc.birth_year_from_age(40, 2026) == 1986
    for age in (39, 111):
        with pytest.raises(calc.OutOfRange):
            calc.birth_year_from_age(age, 2026)


def test_screening_never_invents_a_limit():
    result = calc.screen_income(69333, {"income_limit_annual": None})
    assert result["message"] == (
        "Income limit not configured; add from official notification"
    )
    rules = {"income_limit_annual": 70000}
    below = calc.screen_income(69333, rules)
    assert below["status"] == "below" and below["source"] == "not configured"
    assert below["label"] == "Preliminary screening, not final eligibility."
    assert calc.screen_income(70001, rules)["status"] == "above"


@pytest.mark.parametrize(
    "a,b,expected",
    [
        ("Kamalamma", "Kamalamma", "match"),
        ("kamalamma ", "KAMALAMMA.", "match"),
        ("Kamala Amma", "Kamalamma", "match"),
        ("ಕಮಲಮ್ಮ", "Kamalamma", "match"),
        ("कमला", "Kamala", "match"),
        ("Kamalamma", "Kamalama", "possible_match"),
        ("K. Kamala", "Kamalamma", "possible_match"),
        ("K. Kamala", "Kamala", "possible_match"),
        ("K Kamala", "Kamala Krishnappa", "possible_match"),
        ("Lakshmi", "Laxmi", "possible_match"),
        ("Kamalamma", "Kamala", "mismatch"),  # the planted demo mismatch
        ("ಕಮಲಮ್ಮ", "Kamala", "mismatch"),
        ("Kamala", "Vimala", "mismatch"),
        ("S. Kamala", "Kamala Krishnappa", "mismatch"),
        ("Kamalamma", "Shanthamma", "mismatch"),
        ("", "Kamala", "not_available"),
        ("Kamala", "", "not_available"),
    ],
)
def test_names(a, b, expected):
    assert matching.compare_names(a, b) == expected
    assert matching.compare_names(b, a) == expected


def test_dob():
    parse = matching.parse_dob
    assert matching.compare_dob(parse("1961"), parse("12/05/1961")) == "match"
    assert matching.compare_dob(parse("1961-05-12"), parse("12/05/1961")) == "match"
    assert matching.compare_dob(parse("13/05/1961"), parse("12/05/1961")) == "mismatch"
    assert matching.compare_dob(parse("1962"), parse("1961")) == "mismatch"
    approx = matching.Dob(1961, approximate=True)
    assert matching.compare_dob(approx, parse("1961")) == "match"
    assert matching.compare_dob(approx, parse("1962")) == "possible_match"
    assert matching.compare_dob(approx, parse("1964")) == "mismatch"
    assert matching.compare_dob(parse(""), parse("1961")) == "not_available"
    with pytest.raises(ValueError):
        parse("May 1961")


def test_gender():
    assert matching.compare_gender("F", "female") == "match"
    assert matching.compare_gender("female", "male") == "mismatch"
    assert matching.compare_gender("", "male") == "not_available"


def test_aadhaar_numbers_are_masked():
    for text in ("1234 5678 9012", "123456789012", "೧೨೩೪೫೬೭೮೯೦೧೨"):
        assert not contains_aadhaar_like(scrub(f"my number {text}"))
    assert scrub("1234-5678-9012") == "XXXX XXXX 9012"


@pytest.mark.parametrize("lang", ["kn", "hi"])
@pytest.mark.parametrize("days", [None, 30])
def test_receipt_never_contains_aadhaar(lang, days):
    data = receipt.ReceiptData(
        name="Kamalamma 1234 5678 9012",  # even a hostile name
        reference="DEMO-2026-0001",
        submitted_on=dt.date(2026, 11, 28),
        pending_documents=["Age proof"],
        official_response_days=days,
    )
    for text in (
        receipt.written_text(data, lang),
        receipt.spoken_text(data, lang),
        receipt.english_summary(data),
    ):
        assert not contains_aadhaar_like(text)
    assert "DEMO-2026-0001" in receipt.written_text(data, lang)
    english = receipt.english_summary(data)
    if days:
        assert "2026-12-28" in english
    else:
        assert "informed by the office" in english
