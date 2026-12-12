"""'aaj se dedh mahine baad' and friends: durations in months / years / weeks / days, with fractions, in every
language, counted from today in India time. A duration or a clock time is never an amount."""
from datetime import date

import pytest

from app import dates, dialog, ledger
from app.textnorm import normalize

T = date(2026, 12, 11)          # a Friday


def due(text):
    toks = normalize(dates.rewrite_numeric(text)).split()
    f = dates.find_due(toks, T)
    return (f[0], [t for i, t in enumerate(toks) if i not in f[1]]) if f else (None, toks)


@pytest.mark.parametrize("text,want", [
    ("aaj se ded mahine baad", date(2027, 1, 26)), ("आज से डेढ़ महीने बाद", date(2027, 1, 26)),
    ("1.5 months later", date(2027, 1, 26)), ("after one and a half months", date(2027, 1, 26)),
    ("दीड महिन्यांनी", date(2027, 1, 26)), ("आजपासून दीड महिन्यांनी", date(2027, 1, 26)),
    ("আজ থেকে দেড় মাস পরে", date(2027, 1, 26)), ("ஒன்றரை மாதம் கழித்து", date(2027, 1, 26)),
    ("dhai mahine", date(2027, 2, 26)), ("sawa mahina", date(2027, 1, 19)), ("paune do mahine", date(2027, 2, 2)),
    ("saadhe teen mahine", date(2027, 3, 26)), ("2 mahine baad", date(2027, 2, 11)), ("teen mahino me", date(2027, 3, 11)),
    ("6 months", date(2027, 6, 11)), ("in a month", date(2027, 1, 11)), ("ek mahine baad", date(2027, 1, 11)),
    ("ek saal baad", date(2027, 12, 11)), ("dedh saal", date(2028, 6, 11)), ("in 2 years", date(2028, 12, 11)),
    ("agle saal", date(2027, 1, 1)), ("do hafte baad", date(2026, 12, 25)), ("dedh hafte me", date(2026, 12, 21)),
    # any number of months, any way of saying the fraction
    ("2.5 mahine", date(2027, 2, 26)), ("3.5 mahine baad", date(2027, 3, 26)), ("4.5 months", date(2027, 4, 26)),
    ("10.5 mahine", date(2027, 10, 26)), ("2.25 mahine", date(2027, 2, 19)), ("3.75 months", date(2027, 4, 2)),
    ("२.५ महीने", date(2027, 2, 26)), ("saadhe das mahine", date(2027, 10, 26)), ("साढ़े चार महीने", date(2027, 4, 26)),
    ("sava teen mahine", date(2027, 3, 19)), ("paune chaar mahine", date(2027, 4, 2)),
    ("do aur aadha mahina", date(2027, 2, 26)), ("teen aur aadhe mahine", date(2027, 3, 26)),
    ("three and a half months", date(2027, 3, 26)), ("2 and a half months", date(2027, 2, 26)),
    ("साडेतीन महिन्यांनी", date(2027, 3, 26)), ("सव्वादोन महिने", date(2027, 2, 19)), ("पावणेतीन महिने", date(2027, 3, 5)),
    ("সাড়ে তিন মাস পরে", date(2027, 3, 26)), ("সোয়া দুই মাস", date(2027, 2, 19)), ("পৌনে তিন মাস", date(2027, 3, 5)),
    ("மூன்றரை மாதம் கழித்து", date(2027, 3, 26)), ("நாலரை மாதம்", date(2027, 4, 26)),
    ("2.5 saal", date(2029, 6, 11)), ("sava do saal", date(2029, 3, 11)), ("2.5 weeks", date(2026, 12, 29)),
    ("18 mahine", date(2028, 6, 11)),
    # unchanged
    ("15 tareekh", date(2026, 12, 15)), ("agle mahine", date(2027, 1, 1)), ("3 din mein", date(2026, 12, 14)),
    ("aaj", T), ("kal", date(2026, 12, 12)), ("agle somvar", date(2026, 12, 14)), ("15/12", date(2026, 12, 15)),
])
def test_due(text, want):
    d, left = due(text)
    assert d == want and not left, (d, left)


def test_month_end_clamps():
    assert dates.find_due(["ek", "mahine", "baad"], date(2027, 1, 31))[0] == date(2027, 2, 28)


def test_clock_time_is_not_left_over():
    d, left = due("kal shaam 5 baje")
    assert d == date(2026, 12, 12) and not left


@pytest.fixture
def fresh(monkeypatch):
    from app import closing, galla, vaada
    for mod in (dates, vaada, closing, galla):               # the replies show real dates: pin "today"
        monkeypatch.setattr(mod, "today_ist", lambda: T)
    ledger.reset_demo()
    dialog.reset_sessions()


@pytest.mark.parametrize("lang,text,shown", [
    ("hi", "Ramesh saadhe teen mahine baad 500 dega", "26 मार्च 2027"),
    ("mr", "रमेश साडेतीन महिन्यांनी 500 देईल", "26 मार्च 2027"),
    ("hi", "Ramesh 2.5 mahine me 500 dega", "26 फरवरी 2027"),
    ("hi", "Ramesh aaj se ded mahine baad 500 dega", "26 जनवरी 2027"),
    ("en", "Ramesh will pay 500 in one and a half months", "26 Jan 2027"),
    ("mr", "रमेश दीड महिन्यांनी 500 देईल", "26 जानेवारी 2027"),
    ("bn", "রমেশ দেড় মাস পরে 500 দেবে", "26 জানুয়ারি 2027"),
    ("ta", "Ramesh ஒன்றரை மாதம் கழித்து 500 தருவார்", "26 ஜனவரி 2027"),
])
def test_promise_sentence(fresh, lang, text, shown):
    r = dialog.handle("s", text, reply_lang=lang)
    assert r["state"] == "vaada_confirm" and shown in r["reply"]["text"] and "₹500" in r["reply"]["text"]


def test_promise_date_as_answer(fresh):
    assert dialog.handle("s", "Ramesh 500 dega", reply_lang="hi")["state"] == "vaada_ask_date"
    r = dialog.handle("s", "dedh mahine baad", reply_lang="hi")
    assert r["state"] == "vaada_confirm" and "26 जनवरी 2027" in r["reply"]["text"]


@pytest.mark.parametrize("text,amt", [("Sharma ko 500 dena hai dedh mahine me", "₹500"),
                                      ("Ramesh kal shaam 5 baje 200 dega", "₹200")])
def test_duration_or_time_never_the_amount(fresh, text, amt):
    r = dialog.handle("s", text, reply_lang="hi")
    assert amt in r["reply"]["text"] and "₹1.50" not in r["reply"]["text"] and "₹5 " not in r["reply"]["text"]


def test_supplier_due_in_months(fresh):
    r = dialog.handle("s", "Sharma Traders ka 1680 baaki hai, dedh mahine me dena hai", reply_lang="hi")
    assert r["state"] == "sup_confirm" and "26 जनवरी 2027" in r["reply"]["text"]


def test_last_7_days_question_still_works(fresh):
    r = dialog.handle("s", "pichle 7 din mein kitni maggi biki?", reply_lang="hi")
    assert "7 दिन" in r["reply"]["text"]


# ---- what the phone writes: "साढ़े तीन" comes as the clock time "3:30"
@pytest.mark.parametrize("said,want", [("3:30 महीना बाद", date(2027, 3, 26)), ("2:30 mahine me", date(2027, 2, 26)),
                                       ("3:15 महीने बाद", date(2027, 3, 19)), ("3:45 months", date(2027, 4, 2)),
                                       ("1:30 साल", date(2028, 6, 11))])
def test_clock_style_count(said, want):
    from app.lexicon import fix_stt
    d, left = due(fix_stt(said))
    assert d == want and not left


def test_clock_time_untouched():
    from app.lexicon import fix_stt
    assert fix_stt("कल शाम 5:30 बजे") == "कल शाम 5:30 बजे"


@pytest.mark.parametrize("answer,amt", [("3:30 महीना बाद", "₹500"), ("कल शाम 5:30 बजे", "₹500"), ("कल 700 देगा", "₹700"),
                                        ("2 हफ्ते बाद 3 रुपये", "₹3")])
def test_date_answer_keeps_amount(fresh, answer, amt):
    assert dialog.handle("s", "रमेश 500 देगा", reply_lang="hi")["state"] == "vaada_ask_date"
    r = dialog.handle("s", answer, reply_lang="hi")
    assert r["state"] == "vaada_confirm" and f"{amt} देंगे" in r["reply"]["text"], r["reply"]["text"]


def test_whole_promise_with_clock_style(fresh):
    r = dialog.handle("s", "रमेश 3:30 महीने बाद 500 देगा", reply_lang="hi")
    assert r["state"] == "vaada_confirm" and "26 मार्च 2027" in r["reply"]["text"] and "₹500" in r["reply"]["text"]
