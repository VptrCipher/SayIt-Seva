"""Number-word tables. A NATIVE SPEAKER MUST REVIEW these before the demo.

Index in each 0-100 list is the value. "|" separates accepted spellings; the
first spelling is the one used when the app speaks.
"""

from __future__ import annotations

_VOWEL_MATRA = {
    "ಅ": "",
    "ಆ": "ಾ",
    "ಇ": "ಿ",
    "ಈ": "ೀ",
    "ಉ": "ು",
    "ಎ": "ೆ",
    "ಏ": "ೇ",
    "ಐ": "ೈ",
    "ಒ": "ೊ",
    "ಓ": "ೋ",
}


def kn_join(head: str, tail: str) -> str:
    """Kannada sandhi for compounds: ಇಪ್ಪತ್ತು + ಐದು -> ಇಪ್ಪತ್ತೈದು."""
    base = head[:-1] if head.endswith("ು") else head
    if tail[0] in _VOWEL_MATRA:
        return base + _VOWEL_MATRA[tail[0]] + tail[1:]
    return base + tail


def kn_join_roman(head: str, tail: str) -> str:
    base = head[:-1] if head.endswith("u") else head
    if tail[0] in "aeiou":
        return base + tail
    return base + "a" + tail


_KN_0_19 = [
    "ಸೊನ್ನೆ|ಶೂನ್ಯ",
    "ಒಂದು",
    "ಎರಡು",
    "ಮೂರು",
    "ನಾಲ್ಕು|ನಾಕು",
    "ಐದು",
    "ಆರು",
    "ಏಳು",
    "ಎಂಟು",
    "ಒಂಬತ್ತು|ಒಂಭತ್ತು",
    "ಹತ್ತು",
    "ಹನ್ನೊಂದು",
    "ಹನ್ನೆರಡು",
    "ಹದಿಮೂರು",
    "ಹದಿನಾಲ್ಕು",
    "ಹದಿನೈದು",
    "ಹದಿನಾರು",
    "ಹದಿನೇಳು",
    "ಹದಿನೆಂಟು",
    "ಹತ್ತೊಂಬತ್ತು",
]
_KN_TENS = {
    20: "ಇಪ್ಪತ್ತು",
    30: "ಮೂವತ್ತು",
    40: "ನಲವತ್ತು|ನಲ್ವತ್ತು",
    50: "ಐವತ್ತು",
    60: "ಅರವತ್ತು",
    70: "ಎಪ್ಪತ್ತು",
    80: "ಎಂಬತ್ತು",
    90: "ತೊಂಬತ್ತು",
}
_KN_ROMAN_0_19 = [
    "sonne|shunya",
    "ondu",
    "eradu",
    "muru|mooru",
    "nalku|naalku|naku",
    "aidu",
    "aaru",
    "elu|yelu",
    "entu",
    "ombattu|ombhattu",
    "hattu",
    "hannondu",
    "hanneradu",
    "hadimuru|hadimooru",
    "hadinalku|hadinaalku",
    "hadinaidu",
    "hadinaru|hadinaaru",
    "hadinelu",
    "hadinentu",
    "hattombattu",
]
_KN_ROMAN_TENS = {
    20: "ippattu|ippatthu",
    30: "muvattu|moovattu",
    40: "nalavattu|nalvattu|nalavatthu",
    50: "aivattu|aivatthu",
    60: "aravattu|aravatthu",
    70: "eppattu|eppatthu",
    80: "embattu|embatthu",
    90: "tombattu|thombattu",
}


def _compound(small: list[str], tens: dict[int, str], join) -> list[str]:
    table = list(small)
    for value in range(20, 100):
        ten, unit = value // 10 * 10, value % 10
        if not unit:
            table.append(tens[ten])
            continue
        forms = [
            join(t, u) for t in tens[ten].split("|") for u in small[unit].split("|")
        ]
        table.append("|".join(forms))
    return table


KN_0_100 = _compound(_KN_0_19, _KN_TENS, kn_join) + ["ನೂರು"]
KN_ROMAN_0_100 = _compound(_KN_ROMAN_0_19, _KN_ROMAN_TENS, kn_join_roman) + [
    "nuru|nooru"
]

# 100..900 (index 0 = 100).
KN_HUNDREDS = [
    "ನೂರು",
    "ಇನ್ನೂರು",
    "ಮುನ್ನೂರು",
    "ನಾನೂರು|ನಾಲ್ನೂರು",
    "ಐನೂರು",
    "ಆರುನೂರು|ಆರ್ನೂರು",
    "ಏಳುನೂರು|ಏಳ್ನೂರು",
    "ಎಂಟುನೂರು|ಎಂಟ್ನೂರು",
    "ಒಂಬೈನೂರು|ಒಂಬೈನೂರು|ಒಂಭೈನೂರು|ಒಂಬತ್ತುನೂರು",
]
KN_ROMAN_HUNDREDS = [
    "nuru|nooru",
    "innuru|innooru",
    "munnuru|munnooru",
    "nanuru|naanooru|nalnuru",
    "ainuru|ainooru",
    "arunuru|aarnooru",
    "elunuru|elnooru",
    "entunuru|entnooru",
    "ombainuru|ombainooru",
]

HI_0_100 = (
    "शून्य|ज़ीरो एक दो तीन चार पांच|पाँच छह|छः|छे सात आठ नौ "
    "दस ग्यारह बारह तेरह चौदह पंद्रह|पन्द्रह सोलह सत्रह अठारह उन्नीस "
    "बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस|अठाईस उनतीस "
    "तीस इकतीस|इकत्तीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस "
    "चालीस इकतालीस बयालीस तैंतालीस चौवालीस|चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास "
    "पचास इक्यावन बावन तिरपन|तिरेपन चौवन|चौअन पचपन छप्पन सत्तावन अट्ठावन उनसठ "
    "साठ इकसठ बासठ तिरसठ|तिरेसठ चौंसठ पैंसठ छियासठ सड़सठ|सरसठ अड़सठ उनहत्तर "
    "सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी|उनासी "
    "अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी|अठासी नवासी "
    "नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे "
    "सौ"
).split()

HI_ROMAN_0_100 = (
    "shunya|shoonya ek do tin|teen char|chaar panch|paanch chhah|chhe|cheh sat|saat "
    "ath|aath nau|nou das|dus gyarah|gyara barah|baarah terah|tera chaudah|chauda "
    "pandrah|pandra solah|sola satrah|satra atharah|athara unnis "
    "bis|bees ikkis bais|baees teis chaubis pachchis|pachis chhabbis sattais atthais|athais "
    "untis tis|tees iktis|ikattis battis taintis chauntis paintis|paitis chhattis saintis "
    "adtis|artis untalis chalis|chaalees iktalis bayalis taintalis chauvalis|chavalis "
    "paintalis chhiyalis saintalis adtalis unchas pachas|pachaas ikyavan bavan|baavan "
    "tirpan|tirepan chauvan|chauwan pachpan chhappan sattavan atthavan unsath "
    "sath|saath iksath basath tirsath chaunsath painsath chhiyasath sadsath adsath "
    "unhattar sattar ikhattar bahattar tihattar chauhattar pachhattar|pachattar chhihattar "
    "satahattar athahattar unyasi|unasi assi|asee ikyasi bayasi tirasi chaurasi pachasi "
    "chhiyasi sattasi atthasi|athasi navasi nabbe ikyanve banve tiranve chauranve "
    "pachanve chhiyanve sattanve atthanve ninyanve sau"
).split()

EN_0_19 = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
EN_TENS = {
    20: "twenty",
    30: "thirty",
    40: "forty|fourty",
    50: "fifty",
    60: "sixty",
    70: "seventy",
    80: "eighty",
    90: "ninety",
}

# English number words as the Indic recognisers write them in native script.
EN_IN_KN = {
    0: "ಜೀರೋ|ಝೀರೋ",
    1: "ವನ್",
    2: "ಟೂ|ಟು",
    3: "ತ್ರೀ|ಥ್ರೀ",
    4: "ಫೋರ್",
    5: "ಫೈವ್",
    6: "ಸಿಕ್ಸ್",
    7: "ಸೆವೆನ್|ಸೆವನ್",
    8: "ಏಯ್ಟ್|ಏಟ್|ಎಯ್ಟ್",
    9: "ನೈನ್",
    10: "ಟೆನ್",
    11: "ಇಲೆವೆನ್|ಲೆವೆನ್",
    12: "ಟ್ವೆಲ್ವ್",
    13: "ಥರ್ಟೀನ್",
    14: "ಫೋರ್ಟೀನ್",
    15: "ಫಿಫ್ಟೀನ್",
    16: "ಸಿಕ್ಸ್ಟೀನ್",
    17: "ಸೆವೆಂಟೀನ್",
    18: "ಏಯ್ಟೀನ್",
    19: "ನೈನ್ಟೀನ್|ನೈಂಟೀನ್",
    20: "ಟ್ವೆಂಟಿ",
    30: "ಥರ್ಟಿ",
    40: "ಫಾರ್ಟಿ|ಫೋರ್ಟಿ",
    50: "ಫಿಫ್ಟಿ",
    60: "ಸಿಕ್ಸ್ಟಿ",
    70: "ಸೆವೆಂಟಿ",
    80: "ಏಯ್ಟಿ|ಎಯ್ಟಿ",
    90: "ನೈಂಟಿ|ನೈನ್ಟಿ",
}
EN_IN_HI = {
    0: "ज़ीरो",
    1: "वन",
    2: "टू",
    3: "थ्री",
    4: "फोर|फ़ोर",
    5: "फाइव|फ़ाइव",
    6: "सिक्स",
    7: "सेवन",
    8: "एट|एइट",
    9: "नाइन",
    10: "टेन",
    11: "इलेवन",
    12: "ट्वेल्व",
    13: "थर्टीन",
    14: "फोर्टीन",
    15: "फिफ्टीन",
    16: "सिक्सटीन",
    17: "सेवनटीन",
    18: "एटीन",
    19: "नाइनटीन",
    20: "ट्वेंटी",
    30: "थर्टी",
    40: "फोर्टी",
    50: "फिफ्टी",
    60: "सिक्सटी",
    70: "सेवेंटी",
    80: "एटी",
    90: "नाइंटी",
}

# Multiplier words (including Kannada genitive "ಸಾವಿರದ").
MULTIPLIERS = {
    100: "ನೂರು ನೂರ ಹಂಡ್ರೆಡ್ सौ हंड्रेड nuru nooru nura hundred sau",
    1000: (
        "ಸಾವಿರ ಸಾವಿರದ ಥೌಸಂಡ್ ಥೌಸೆಂಡ್ हज़ार हजार थाउज़ेंड थाउजेंड "
        "savira saavira saviradha savirada thousand hazar hazaar hajar"
    ),
    100000: ("ಲಕ್ಷ ಲಕ್ಷದ ಲ್ಯಾಕ್ ಲಾಖ್ लाख लैक " "laksha lakshada lakh lac lakhs"),
}

# Fractions that stand on their own ("ಅರ್ಧ ಎಕರೆ", "डेढ़ सौ").
FRACTIONS = {
    0.5: "ಅರ್ಧ आधा ardha adha half",
    1.5: "ಒಂದೂವರೆ डेढ़ डेढ ondUvare ondoovare onduvare dedh",
    2.5: "ಎರಡೂವರೆ ढाई eradoovare eraduvare dhai",
    3.5: "ಮೂರೂವರೆ mooruvare muruvare",
}
# "साढ़े चार" = 4.5
HALF_PREFIX = "साढ़े साढे sadhe saadhe"
