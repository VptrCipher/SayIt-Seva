import pytest

from sayit.seva import spoken
from sayit.seva.parsers import fields
from sayit.seva.parsers import numbers_data as data
from sayit.seva.parsers.numbers import parse_digit_string, parse_numbers
from sayit.seva.parsers.yesno import NO_WORDS, YES_WORDS, classify

TABLES = {
    "kn": data.KN_0_100,
    "kn_roman": data.KN_ROMAN_0_100,
    "hi": data.HI_0_100,
    "hi_roman": data.HI_ROMAN_0_100,
}


def _entries():
    for table_name, table in TABLES.items():
        assert len(table) == 101, table_name
        for value, forms in enumerate(table):
            for form in forms.split("|"):
                yield pytest.param(form, value, id=f"{table_name}-{value}-{form}")
    for value, forms in enumerate(data.EN_0_19):
        yield pytest.param(forms, value, id=f"en-{value}")
    for value, forms in data.EN_TENS.items():
        for form in forms.split("|"):
            yield pytest.param(form, value, id=f"en-{form}")
    for name, table in (("en_in_kn", data.EN_IN_KN), ("en_in_hi", data.EN_IN_HI)):
        for value, forms in table.items():
            for form in forms.split("|"):
                yield pytest.param(form, value, id=f"{name}-{value}-{form}")
    for name, table in (("kn100", data.KN_HUNDREDS), ("ro100", data.KN_ROMAN_HUNDREDS)):
        for index, forms in enumerate(table):
            for form in forms.split("|"):
                yield pytest.param(form, (index + 1) * 100, id=f"{name}-{form}")
    for value, forms in data.FRACTIONS.items():
        for form in forms.split():
            yield pytest.param(form, value, id=f"fraction-{form}")
    for value, forms in data.MULTIPLIERS.items():
        for form in forms.split():
            yield pytest.param(form, value, id=f"multiplier-{form}")


@pytest.mark.parametrize("word,value", list(_entries()))
def test_every_table_entry(word, value):
    assert parse_numbers(word) == [value]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("naanooru rupees", [400]),
        ("ನಾನೂರು rupayi", [400]),
        ("four hundred rupayi", [400]),
        ("aravattaidu", [65]),
        ("पचपन", [55]),
        ("ಅರವತ್ತೈದು ವರ್ಷ", [65]),
        ("ಫೋರ್ ಹಂಡ್ರೆಡ್ ರುಪೀಸ್", [400]),
        ("चार सौ रुपये", [400]),
        ("innooru ainooru", [200, 500]),
        ("naanooru rupayi, aidu dina, entu tingalu", [400, 5, 8]),
        ("ನಾನೂರ ಐವತ್ತು", [450]),
        ("ನಾನೂರೈವತ್ತು", [450]),
        ("ಸಾವಿರದ ಒಂಬೈನೂರ ಅರವತ್ತೊಂದು", [1961]),
        ("ಐವತ್ತು ಸಾವಿರ", [50000]),
        ("ಎರಡು ಲಕ್ಷದ ಐವತ್ತು ಸಾವಿರ", [250000]),
        ("do hazaar paanch sau", [2500]),
        ("डेढ़ सौ", [150]),
        ("साढ़े चार सौ", [450]),
        ("four hundred and fifty", [450]),
        ("sixty five", [65]),
        ("69,333", [69333]),
        ("४०० रुपये", [400]),
        ("೪೦೦", [400]),
        ("ನಾಾನೂರು ರೂಪಾಯಿ", [400]),
        ("hello", []),
    ],
)
def test_mixed_sentences(text, expected):
    assert parse_numbers(text) == expected


@pytest.mark.parametrize("lang", ["kn", "hi"])
def test_spoken_numbers_round_trip(lang):
    for value in [*range(0, 1001), 1961, 2026, 5000, 69333, 100000, 250450, 9999999]:
        assert parse_numbers(spoken.number_words(value, lang)) == [value], value


@pytest.mark.parametrize("word", sorted(YES_WORDS))
def test_every_yes_word(word):
    assert classify(word) == "yes"


@pytest.mark.parametrize("word", sorted(NO_WORDS))
def test_every_no_word(word):
    assert classify(word) == "no"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("ಹೌದು, ಸರಿ", "yes"),
        ("सरी हाँ", "yes"),
        ("हां", "yes"),
        ("sari illa", "both"),
        ("ಸರಿ ಇಲ್ಲ", "both"),
        ("ji nahin", "both"),
        ("ಸರಿಯಲ್ಲ", "no"),
        ("ಬೇಡ", "no"),
        ("aidu dina", "none"),
        ("", "none"),
    ],
)
def test_yes_no_mixed(text, expected):
    assert classify(text) == expected


@pytest.mark.parametrize(
    "text,acres,guntas,total",
    [
        ("eradu acre hattu gunta", 2, 10, 2.25),
        ("ಎರಡು ಎಕರೆ ಹತ್ತು ಗುಂಟೆ", 2, 10, 2.25),
        ("दो एकड़ दस गुंठा", 2, 10, 2.25),
        ("two acre ten gunta", 2, 10, 2.25),
        ("ಅರ್ಧ ಎಕರೆ", 0.5, 0, 0.5),
        ("ಇಪ್ಪತ್ತು ಗುಂಟೆ", 0, 20, 0.5),
    ],
)
def test_land(text, acres, guntas, total):
    parsed = fields.parse_land(text)
    assert parsed.ok
    assert (parsed.value["acres"], parsed.value["guntas"], parsed.value["total"]) == (
        acres,
        guntas,
        total,
    )


def test_land_none_and_never_guessed():
    for text in ("illa", "ಇಲ್ಲ", "नहीं"):
        assert fields.parse_land(text).value["has_land"] is False
    assert not fields.parse_land("haudu").ok
    assert not fields.parse_land("eradu").ok  # no unit
    assert fields.parse_land("ಒಂದು ಎಕರೆ ಐವತ್ತು ಗುಂಟೆ").reason == "out_of_range"


@pytest.mark.parametrize(
    "text,year,approximate",
    [
        ("1961", 1961, False),
        ("nineteen sixty one", 1961, False),
        ("ಸಾವಿರದ ಒಂಬೈನೂರ ಅರವತ್ತೊಂದು", 1961, False),
        ("aravattaidu varsha", 1961, True),
        ("sixty five", 1961, True),
        ("ಅರವತ್ತೈದು", 1961, True),
    ],
)
def test_birth_year(text, year, approximate):
    parsed = fields.parse_birth_year(text, 2026)
    assert parsed.ok
    assert (parsed.value["year"], parsed.value["approximate"]) == (year, approximate)


@pytest.mark.parametrize(
    "parser,text",
    [
        (fields.parse_daily, "ಆರು ಸಾವಿರ"),
        (fields.parse_days, "ಎಂಟು ದಿನ"),
        (fields.parse_months, "ಹದಿಮೂರು"),
        (lambda t: fields.parse_birth_year(t, 2026), "thirty"),
    ],
)
def test_out_of_range_is_rejected_not_clipped(parser, text):
    parsed = parser(text)
    assert not parsed.ok and parsed.reason == "out_of_range"


def test_field_picks_the_answer_not_the_period():
    assert fields.parse_daily("ಒಂದು ದಿನಕ್ಕೆ ನಾನೂರು ರೂಪಾಯಿ").value == 400
    assert fields.parse_days("vaarakke aidu dina").value == 5
    assert not fields.parse_daily("ನಾನೂರು ಐನೂರು").ok  # ambiguous: ask again


@pytest.mark.parametrize(
    "text,roman",
    [
        ("Nanna hesaru Kamalamma", "Kamalamma"),
        ("ನನ್ನ ಹೆಸರು ಕಮಲಮ್ಮ", "Kamalamma"),
        ("ಕಮಲಮ್ಮ", "Kamalamma"),
        ("मेरा नाम कमला है", "Kamala"),
    ],
)
def test_name(text, roman):
    assert fields.parse_name(text).value["roman"] == roman


def test_phone_digit_by_digit():
    assert parse_digit_string("nine eight, forty five, double two") == "984522"
    assert (
        fields.parse_phone("ಒಂಬತ್ತು ಎಂಟು ನಾಲ್ಕು ಐದು ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು").value
        == "9845012345"
    )
    assert fields.parse_phone("98450 12345").value == "9845012345"
    assert not fields.parse_phone("12345").ok
