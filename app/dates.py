"""Spoken due dates for promises (vaade): "15 tareekh", "agle somvar", "kal", "3 din mein", "20 Dec",
"mahine ke end tak", "aaj se dedh mahine baad", "2 saal mein", "saadhe teen mahine", in Hindi / Hinglish,
English, Marathi, Bengali and Tamil.

find_due() returns the date and the token positions it used, so the rest of the parser does not
read "15" in "15 tareekh" as an amount. Dates are in India time: a server on UTC would otherwise
think it is still yesterday until 5:30 am.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta, timezone

from . import lexicon as L
from .textnorm import normalize

IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


def _n(words) -> frozenset[str]:
    return frozenset(normalize(w) for w in words if normalize(w))


TOMORROW = _n(["kal", "kall", "कल", "tomorrow", "tmrw", "naalai", "nalai", "நாளை", "udya", "udyaa", "उद्या",
               "আগামীকাল", "কাল", "kaal"])
DAY_AFTER = _n(["parso", "parson", "parsoon", "परसों", "परसो", "parva", "परवा", "পরশু", "porshu", "nalaikazhithu",
                "நாளைக்கழித்து", "நாளன்னைக்கு"])
TODAY = _n(["aaj", "aj", "आज", "today", "tonight", "inniki", "indru", "இன்று", "இன்னைக்கு", "আজ", "aaji", "आजच"])
DAY_WORDS = _n(["din", "dino", "dinon", "दिन", "दिनों", "days", "day", "divas", "दिवस", "দিন", "dinam", "நாள்", "நாளில்", "naal"])
WEEK_WORDS = _n(["hafta", "hafte", "हफ्ता", "हफ्ते", "हफ़्ते", "हफ़्ता", "week", "weeks", "aathvada", "आठवडा", "आठवड्यात",
                 "সপ্তাহ", "saptah", "सप्ताह", "vaaram", "வாரம்"])
NEXT_WORDS = _n(["agle", "agla", "agli", "अगले", "अगला", "अगली", "next", "coming", "pudhchya", "पुढच्या", "पुढील",
                 "আগামী", "পরের", "aduththa", "அடுத்த"])
MONTH_WORDS = _n(["mahina", "mahine", "महीना", "महीने", "month", "mahinya", "महिन्याच्या", "মাসের", "মাস", "maasam", "மாதம்"])
END_WORDS = _n(["end", "aakhir", "akhir", "aakhri", "ant", "आखिर", "आख़िर", "अंत", "शेवटी", "শেষে", "kadaisi", "கடைசி"])
DATE_MARKERS = _n(["tareekh", "tarikh", "tarik", "tareek", "taarikh", "तारीख", "तारीख़", "तारखेला", "तारखेपर्यंत", "तारीखेला",
                   "date", "th", "st", "nd", "rd", "তারিখ", "তারিখে", "তারিখের", "thethi", "தேதி", "தேதிக்குள்", "ஆம்"])
WEEKDAYS = {
    0: ["somvar", "somwar", "somvaar", "सोमवार", "monday", "सोमवारी", "সোমবার", "thingal", "திங்கள்", "திங்கட்கிழமை"],
    1: ["mangalvar", "mangalwar", "मंगलवार", "tuesday", "मंगळवारी", "মঙ্গলবার", "sevvai", "செவ்வாய்"],
    2: ["budhvar", "budhwar", "बुधवार", "wednesday", "बुधवारी", "বুধবার", "budhan", "புதன்"],
    3: ["guruvar", "guruwar", "brihaspativar", "गुरुवार", "बृहस्पतिवार", "thursday", "गुरुवारी", "বৃহস্পতিবার",
        "viyazhan", "வியாழன்"],
    4: ["shukravar", "shukrawar", "शुक्रवार", "friday", "शुक्रवारी", "শুক্রবার", "velli", "வெள்ளி"],
    5: ["shanivar", "shaniwar", "शनिवार", "saturday", "शनिवारी", "শনিবার", "sani", "சனி"],
    6: ["ravivar", "raviwar", "itwar", "itvar", "रविवार", "इतवार", "sunday", "रविवारी", "রবিবার", "nyayiru", "ஞாயிறு"],
}
WEEKDAY = {w: d for d, ws in WEEKDAYS.items() for w in _n(ws)}
MONTHS = {
    1: ["jan", "january", "janvari", "जनवरी", "जानेवारी", "জানুয়ারি", "ஜனவரி"],
    2: ["feb", "february", "farvari", "फरवरी", "फेब्रुवारी", "ফেব্রুয়ারি", "பிப்ரவரி"],
    3: ["mar", "march", "मार्च", "মার্চ", "மார்ச்"],
    4: ["apr", "april", "अप्रैल", "एप्रिल", "এপ্রিল", "ஏப்ரல்"],
    5: ["may", "मई", "मे", "মে", "மே"],
    6: ["jun", "june", "जून", "জুন", "ஜூன்"],
    7: ["jul", "july", "जुलाई", "जुलै", "জুলাই", "ஜூலை"],
    8: ["aug", "august", "अगस्त", "ऑगस्ट", "আগস্ট", "ஆகஸ்ட்"],
    9: ["sep", "sept", "september", "सितंबर", "सितम्बर", "सप्टेंबर", "সেপ্টেম্বর", "செப்டம்பர்"],
    10: ["oct", "october", "अक्टूबर", "ऑक्टोबर", "অক্টোবর", "அக்டோபர்"],
    11: ["nov", "november", "नवंबर", "नवम्बर", "नोव्हेंबर", "নভেম্বর", "நவம்பர்"],
    12: ["dec", "december", "दिसंबर", "दिसम्बर", "डिसेंबर", "ডিসেম্বর", "டிசம்பர்"],
}
MONTH = {w: m for m, ws in MONTHS.items() for w in _n(ws)}
# words that only glue the date to the sentence: dropped with it, never read as a name
GLUE = _n(["ko", "को", "tak", "तक", "by", "on", "the", "of", "se", "से", "mein", "में", "me", "baad", "बाद", "after", "in",
           "within", "pe", "par", "पर", "ke", "के", "ki", "की", "la", "ला", "पर्यंत", "paryant", "পর্যন্ত", "এর", "মধ্যে",
           "kulla", "க்குள்", "kku", "shaam", "शाम", "subah", "सुबह", "evening", "morning", "raat", "रात", "tk"])

_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")
_DECIMAL_BEFORE_UNIT = re.compile(r"^\s*(?:mahin|mahee|month|महीन|महिन|maas|মাস|மாத|மாச|saal|sal\b|साल|year|yr|वर्ष|বছর|"
                                  r"வருட|வருஷ|ஆண்டு|din|दिन|दिव|day|দিন|நாள|naal|haft|हफ|week|आठवड|সপ্তাহ|வார)", re.I)


def rewrite_numeric(text: str) -> str:
    """'15/12' or '15-12-2026' -> '15 dec', so it is not read as two amounts (Indian order: day first)."""
    def sub(m):
        if m.group(0).count(".") == 1 and _DECIMAL_BEFORE_UNIT.match(m.string[m.end():]):
            return m.group(0)                                  # "1.5 months": one and a half, not 1 May
        d, mth = int(m.group(1)), int(m.group(2))
        if 1 <= d <= 31 and 1 <= mth <= 12:
            return f"{d} {MONTHS[mth][0]}"
        return m.group(0)
    return _NUMERIC_DATE.sub(sub, text)


def _num(tok: str) -> int | None:
    if tok.isdigit():
        return int(tok)
    return L.NUMBER_WORDS.get(tok)


def _day_in_month(y: int, m: int, d: int) -> date:
    return date(y, m, min(d, calendar.monthrange(y, m)[1]))


def _next_month(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


# ----------------------------------------------------------------- "dedh mahine baad", "2 saal mein", "6 months"
# a fraction word is the whole number ("dedh" = 1.5); a modifier changes the number after it ("saadhe teen" = 3.5)
FRACTIONS = {w: v for v, ws in {
    1.5: ["dedh", "ded", "derh", "dhed", "डेढ़", "डेढ", "डेड़", "deed", "did", "दीड", "দেড়", "der", "দেড়",
          "ஒன்றரை", "onnarai", "onnara", "ondrarai"],
    2.5: ["dhai", "dhaai", "adhai", "adhaai", "ढाई", "अढ़ाई", "adich", "aDich", "अडीच", "arai", "আড়াই", "இரண்டரை",
          "rendarai", "irandarai"],
    0.5: ["aadha", "aadhe", "adha", "adhe", "aadhi", "आधा", "आधे", "आधी", "half", "ardha", "अर्धा", "अर्ध्या",
          "আধা", "আধ", "அரை"],
}.items() for w in _n(ws)}
MODIFIERS = {w: v for v, ws in {
    0.25: ["sawa", "sava", "savva", "सवा", "सव्वा", "সোয়া", "soya"],
    0.5: ["saadhe", "sadhe", "saade", "sade", "साढ़े", "साढे", "साडे", "সাড়ে", "sare"],
    -0.25: ["paune", "pone", "पौने", "पावणे", "pavne", "পৌনে", "poune"],
}.items() for w in _n(ws)}
UNIT_DAY = DAY_WORDS | _n(["dinon", "दिनों", "दिवसांनी", "दिवसात", "दिवसांत", "দিনে", "நாட்கள்", "நாட்களில்", "naatkal"])
UNIT_WEEK = WEEK_WORDS | _n(["hafton", "हफ्तों", "हफ़्तों", "आठवड्यांनी", "आठवडे", "আঠবড়া", "সপ্তাহে", "வாரத்தில்",
                             "வாரங்கள்", "வாரங்களில்"])
UNIT_MONTH = MONTH_WORDS | _n(["mahino", "mahinon", "महीनों", "महिने", "महिना", "महिन्यांनी", "महिन्यात", "महिन्याने",
                               "महिन्यांत", "months", "mnth", "মাসে", "মাস", "maas", "மாதங்கள்", "மாதத்தில்", "மாதங்களில்",
                               "மாசம்", "masam", "maasam"])
UNIT_YEAR = _n(["saal", "sal", "saalon", "साल", "सालों", "varsh", "varsha", "वर्ष", "वर्षों", "वर्षाने", "वर्षात", "वर्षांनी",
                "year", "years", "yr", "yrs", "বছর", "বছরে", "வருடம்", "வருடத்தில்", "வருஷம்", "varusham", "ஆண்டு"])
UNIT_ANY = UNIT_DAY | UNIT_WEEK | UNIT_MONTH | UNIT_YEAR
# "aaj se", "abhi se", "from today": the count starts today, so "aaj" is not the due date
FROM = _n(["se", "से", "from", "pasun", "पासून", "theke", "থেকে", "muthal", "முதல்", "இலிருந்து", "ilirundhu"])
NOW = TODAY | _n(["abhi", "अभी", "ab", "अब", "now", "ata", "आता", "आतापासून", "आजपासून", "aajpasun", "এখন", "ippo", "இப்போ", "இப்போது"])
LATER = _n(["baad", "बाद", "later", "after", "nantar", "नंतर", "पश्चात", "pore", "পরে", "kazhithu", "கழித்து", "piragu",
            "பிறகு", "mein", "में", "me", "within", "in", "madhye", "মধ্যে", "kulla", "க்குள்"])


AND_WORDS = _n(["aur", "and", "और", "or", "ani", "आणि", "ar", "আর", "এবং", "matrum", "மற்றும்"])
HALF_WORDS = _n(["aadha", "aadhe", "adha", "adhe", "आधा", "आधे", "half", "ardha", "अर्धा", "अर्धे", "আধা", "অর্ধেক",
                 "அரை", "arai"])


def _glued(t: str) -> float | None:
    """One written word: Marathi 'साडेतीन' / 'सव्वादोन' / 'पावणेतीन', Tamil 'மூன்றரை' / 'நாலரை' (any number + அரை)."""
    for mod, add in MODIFIERS.items():
        if t.startswith(mod) and len(t) > len(mod):
            base = _num(t[len(mod):])
            if base is not None and 1 <= base <= 60:
                return base + add
    if t.endswith("ரை") and len(t) > 3:                       # மூன்று + அரை = மூன்றரை: the stem lost its ு
        stem = t[:-2]
        for cand in (stem + "ு", stem, stem + "்"):
            base = _num(cand)
            if base is not None and 1 <= base <= 60:
                return base + 0.5
    return None


def _amount_at(toks: list[str], i: int) -> tuple[float, int] | None:
    """A spoken count starting at i: '2', '1.5', 'teen', 'dedh', 'saadhe teen', 'one and a half', 'a'.
    Returns the value and the index after it."""
    n = len(toks)
    t = toks[i]
    if t in FRACTIONS:
        return FRACTIONS[t], i + 1
    if t in MODIFIERS and i + 1 < n:
        base = _num(toks[i + 1])
        if base is not None and 1 <= base <= 60:
            return base + MODIFIERS[t], i + 2
        if toks[i + 1] in UNIT_ANY and MODIFIERS[t] != 0.5:   # "sawa mahina" = 1¼, "paune mahina" = ¾
            return 1 + MODIFIERS[t], i + 1
        return None
    v = None
    if re.fullmatch(r"\d{1,3}\.\d{1,2}", t):                # 2.5, 3.75
        v = float(t)
    elif t in {"a", "an"}:
        v = 1
    else:
        v = _num(t)
        if v is None:
            g = _glued(t)
            return (g, i + 1) if g is not None else None
    if v is None:
        return None
    j = i + 1
    if j + 2 < n and toks[j] == "and" and toks[j + 1] == "a" and toks[j + 2] == "half":   # "one and a half"
        return v + 0.5, j + 3
    if j + 1 < n and toks[j] in AND_WORDS and toks[j + 1] in HALF_WORDS:                  # "do aur aadha"
        return v + 0.5, j + 2
    return v, j


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    return _day_in_month(d.year + y, m + 1, d.day)


def _duration(toks: list[str], today: date) -> tuple[date, set[int]] | None:
    """'aaj se dedh mahine baad' -> today + 1 month + 15 days; '2 saal mein', '6 months', 'do hafte baad'."""
    n = len(toks)
    for i in range(n):
        got = _amount_at(toks, i)
        if not got:
            continue
        v, j = got
        if j >= n or toks[j] not in UNIT_ANY or v <= 0:
            continue
        unit = toks[j]
        if unit in UNIT_YEAR:
            if v > 10:
                continue
            d = _add_months(today, round(v * 12))
        elif unit in UNIT_MONTH:
            if v > 60:
                continue
            whole = int(v)
            d = _add_months(today, whole) + timedelta(days=round((v - whole) * 30))
        elif unit in UNIT_WEEK:
            if v > 52:
                continue
            d = today + timedelta(days=round(v * 7))
        else:
            if v > 365 or v != int(v):
                continue
            d = today + timedelta(days=int(v))
        used = set(range(i, j + 1))
        # "aaj se" / "abhi se" / "from today" before it, "baad" / "later" after it
        k = i - 1
        while k >= 0 and (toks[k] in FROM or toks[k] in NOW or toks[k] in GLUE):
            used.add(k)
            k -= 1
        if j + 1 < n and toks[j + 1] in LATER:
            used.add(j + 1)
        return d, _with_glue(toks, used)
    return None


# ----------------------------------------------------------------- a time of day is not an amount
# "kal shaam 5 baje dega": the date is kal; "5 baje" is a time and must never be read as ₹5
TIME_MARKERS = _n(["baje", "bje", "बजे", "o'clock", "oclock", "pm", "am", "वाजता", "vajta", "টায়", "টার", "tay",
                   "மணிக்கு", "manikku", "மணி", "mani"])


def time_tokens(toks: list[str]) -> set[int]:
    used = set()
    for i, t in enumerate(toks):
        if t not in TIME_MARKERS or i == 0:
            continue
        a = _num(toks[i - 1])
        if a is None:
            continue
        if i >= 2 and toks[i - 2].isdigit() and toks[i - 1].isdigit() and int(toks[i - 2]) <= 24 and a < 60:
            used |= {i - 2, i - 1, i}                     # "5:30 बजे" (the phone writes 5:30, the words are 5 30)
        elif 0 <= a <= 24:
            used |= {i - 1, i}
    return used


def not_money(toks: list[str]) -> set[int]:
    """Positions of spoken durations and clock times ("dedh mahine", "2 saal", "5 baje"): never an amount."""
    out = time_tokens(toks)
    for i in range(len(toks)):
        got = _amount_at(toks, i)
        if got and got[1] < len(toks) and toks[got[1]] in UNIT_ANY:
            out |= set(range(i, got[1] + 1))
    return out


def find_due(toks: list[str], today: date | None = None) -> tuple[date, set[int]] | None:
    """The first due date spoken in these (normalized) tokens, and the token positions it used."""
    today = today or today_ist()
    found = _find_due(toks, today)
    if found:
        return found[0], found[1] | time_tokens(toks)
    return None


def _find_due(toks: list[str], today: date) -> tuple[date, set[int]] | None:
    n = len(toks)
    found = _duration(toks, today)
    if found:
        return found
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < n else ""
        prev = toks[i - 1] if i > 0 else ""
        # 15 tareekh / 15 th / 15 dec / 15 december / pandrah tareekh
        v = _num(t)
        if v is not None and 1 <= v <= 31 and (nxt in DATE_MARKERS or nxt in MONTH):
            used = {i, i + 1}
            if nxt in MONTH:
                m = MONTH[nxt]
                d = _day_in_month(today.year, m, v)
                if d < today:
                    d = _day_in_month(today.year + 1, m, v)
            else:
                if i + 2 < n and toks[i + 2] in MONTH:       # "15 th dec"
                    m = MONTH[toks[i + 2]]
                    used.add(i + 2)
                    d = _day_in_month(today.year, m, v)
                    if d < today:
                        d = _day_in_month(today.year + 1, m, v)
                else:
                    d = _day_in_month(today.year, today.month, v)
                    if d < today:
                        d = _day_in_month(*_next_month(today.year, today.month), v)
            if prev in {"ஆம்"} or (i + 2 < n and toks[i + 2] in DATE_MARKERS):
                used.add(i + 2)
            return d, _with_glue(toks, used)
        # dec 15
        if t in MONTH and nxt and _num(nxt) is not None and 1 <= _num(nxt) <= 31:
            m, v = MONTH[t], _num(nxt)
            d = _day_in_month(today.year, m, v)
            if d < today:
                d = _day_in_month(today.year + 1, m, v)
            return d, _with_glue(toks, {i, i + 1})
        # N din mein / in N days
        if v is not None and 1 <= v <= 90 and nxt in DAY_WORDS:
            return today + timedelta(days=v), _with_glue(toks, {i, i + 1})
        if v is not None and 1 <= v <= 8 and nxt in WEEK_WORDS:
            return today + timedelta(days=7 * v), _with_glue(toks, {i, i + 1})
        # agle somvar / next monday / somvar
        if t in WEEKDAY:
            ahead = (WEEKDAY[t] - today.weekday()) % 7 or 7
            used = {i} | ({i - 1} if prev in NEXT_WORDS else set())
            return today + timedelta(days=ahead), _with_glue(toks, used)
        # agle hafte / next week
        if t in WEEK_WORDS and (prev in NEXT_WORDS or prev in {"ek", "एक", "a", "one"}):
            return today + timedelta(days=7), _with_glue(toks, {i - 1, i})
        # mahine ke end tak / month end / agle mahine
        if t in MONTH_WORDS:
            window = set(toks[max(0, i - 2): i + 3])
            if window & END_WORDS:
                last = _day_in_month(today.year, today.month, 31)
                if last <= today:
                    last = _day_in_month(*_next_month(today.year, today.month), 31)
                used = {j for j in range(max(0, i - 2), min(n, i + 3)) if toks[j] in END_WORDS or j == i}
                return last, _with_glue(toks, used)
            if prev in NEXT_WORDS:          # "agle mahine": the 1st of next month
                return date(*_next_month(today.year, today.month), 1), _with_glue(toks, {i - 1, i})
        if t in UNIT_YEAR and prev in NEXT_WORDS:          # "agle saal": 1 Jan next year, as "agle mahine" is the 1st
            return date(today.year + 1, 1, 1), _with_glue(toks, {i - 1, i})
        if t in DAY_AFTER:
            return today + timedelta(days=2), _with_glue(toks, {i})
        if t in TOMORROW:
            return today + timedelta(days=1), _with_glue(toks, {i})
        if t in TODAY:
            return today, _with_glue(toks, {i})
    return None


def _with_glue(toks: list[str], used: set[int]) -> set[int]:
    """Also drop the little words around the date ('15 tareekh ko', 'kal tak', 'by 20 dec')."""
    used = {i for i in used if 0 <= i < len(toks)}
    changed = True
    while changed:
        changed = False
        for i in list(used):
            for j in (i - 1, i + 1):
                if 0 <= j < len(toks) and j not in used and toks[j] in GLUE:
                    used.add(j)
                    changed = True
    return used


# ----------------------------------------------------------------- showing a date
MONTH_NAMES = {
    "hi": ["जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "mr": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"],
    "bn": ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}
DAY_NAMES = {
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "mr": ["सोमवार", "मंगळवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "bn": ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
REL = {
    "hi": ("आज", "कल", "परसों"), "en": ("today", "tomorrow", "day after tomorrow"), "mr": ("आज", "उद्या", "परवा"),
    "bn": ("আজ", "আগামীকাল", "পরশু"), "ta": ("இன்று", "நாளை", "நாளை மறுநாள்"),
}


def show(d: date | str, lang: str, today: date | None = None) -> str:
    """'15 दिसंबर, सोमवार' / 'Mon 15 Dec' / 'कल, 6 दिसंबर'."""
    if isinstance(d, str):
        d = date.fromisoformat(d)
    lang = lang if lang in MONTH_NAMES else "hi"
    today = today or today_ist()
    base = f"{d.day} {MONTH_NAMES[lang][d.month - 1]}"
    if d.year != today.year:
        base += f" {d.year}"
    gap = (d - today).days
    if 0 <= gap <= 2:
        return f"{REL[lang][gap]}, {base}"
    if lang == "en":
        return f"{DAY_NAMES['en'][d.weekday()]} {base}"
    return f"{base}, {DAY_NAMES[lang][d.weekday()]}"
