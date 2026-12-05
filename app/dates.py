"""Spoken due dates for promises (vaade): "15 tareekh", "agle somvar", "kal", "3 din mein", "20 Dec",
"mahine ke end tak", in Hindi / Hinglish, English, Marathi, Bengali and Tamil.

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


def rewrite_numeric(text: str) -> str:
    """'15/12' or '15-12-2026' -> '15 dec', so it is not read as two amounts (Indian order: day first)."""
    def sub(m):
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


def find_due(toks: list[str], today: date | None = None) -> tuple[date, set[int]] | None:
    """The first due date spoken in these (normalized) tokens, and the token positions it used."""
    today = today or today_ist()
    n = len(toks)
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
