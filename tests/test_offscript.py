"""Off-script sentences from the 12 Dec phone test: said the way people talk, not the way the demo script does."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402

from app import dialog, ledger  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("o", line, reply_lang=lang)
    return out


def pend(r):
    return r.get("pending") or {}


@pytest.mark.parametrize("said", [
    "50 rupaye udhar ramesh ko de do", "ramesh ke khate me 50 likh do", "ramesh ke naam 50 likh lo yaar",
    "likh lo yaar ramesh 50", "yaar ramesh ka 50 chadha do", "ramesh ke 50 chadha do", "ramesh ka 50 jod do",
    "arre ramesh ko 50 udhar", "bhai ramesh ka 50 chadha do yaar", "ramesh pe 50 baki",
    "पचास रुपये रमेश के खाते में लिख दो",
])
def test_credit_said_many_ways(said):
    r = talk(said)
    assert r["state"] == "confirm" and "Ramesh" in r["reply"]["text"] and "₹950" in r["reply"]["text"], r["reply"]["text"]


@pytest.mark.parametrize("said,lang,name", [
    ("suresh yadav ko 70 udhar", "hi", "Suresh Yadav"),
    ("Suresh Yadav 70 credit", "en", "Suresh Yadav"),
])
def test_full_name_is_kept_whole(said, lang, name):
    r = talk(said, "haan" if lang == "hi" else "yes", lang=lang)
    assert r["state"] == "offer_receipt" and name in r["reply"]["text"]
    assert any(c["name"] == name and not c.get("nickname") for c in ledger.list_customers())


def test_full_name_with_a_known_first_name_asks_same_or_new():
    r = talk("ramesh kumar sharma ko 50 udhar", "naya", "haan")
    assert any(c["name"] == "Ramesh Kumar Sharma" for c in ledger.list_customers())
    dialog.reset_sessions()
    r = talk("ramesh kumar sharma ko 20 udhar")                 # now it is found by the full name
    assert r["state"] == "confirm" and "Ramesh Kumar Sharma" in r["reply"]["text"] and "₹70" in r["reply"]["text"]


def test_nickname_still_a_nickname():
    r = talk("kavya mandir gali ko 300 udhar")
    assert "Kavya (mandir gali)" in r["reply"]["text"]


@pytest.mark.parametrize("lines,lang,want", [
    (["ramesh ko 50 udhar", "nahi ramesh nahi anup"], "hi", "Anup"),
    (["ramesh ko 50 udhar", "ramesh nahi anup ko"], "hi", "Anup"),
    (["Ramesh 50 credit", "no, it's Anup not Ramesh"], "en", "Anup"),
    (["ramesh ko 50 udhar", "nahi yaar 60 tha"], "hi", "₹60"),
    (["ramesh ko 50 udhar", "arre galat likha 500 hai"], "hi", "₹500"),
    (["Ramesh 50 credit", "no it was paid not credit"], "en", "received"),
    (["Ramesh 50 credit", "The name should be Anup"], "en", "Anup"),
    (["50 credit", "It is Anup's account"], "en", "Anup"),
])
def test_corrections_in_own_words(lines, lang, want):
    r = talk(*lines, lang=lang)
    assert r["state"] == "confirm" and want in r["reply"]["text"], r["reply"]["text"]
    assert "Yaar" not in r["reply"]["text"] and "Likha" not in r["reply"]["text"] and "Not " not in r["reply"]["text"]


def test_wrong_after_saving_offers_undo():
    r = talk("ramesh ko 50 udhar", "haan", "galat ho gaya hata do")
    assert r["state"] == "confirm_undo"
    dialog.reset_sessions()
    r = talk("Ramesh 50 credit", "that was wrong, delete it", lang="en")
    assert r["state"] == "idle" and "cancelled" in r["reply"]["text"].lower()


@pytest.mark.parametrize("said,lang", [
    ("ramesh ke naam pe bill banao", "hi"), ("ramesh ka bill banao", "hi"), ("bill banao ramesh ke naam", "hi"),
    ("ramesh ke liye bill bana do", "hi"), ("make a bill for Ramesh", "en"),
])
def test_bill_for_a_customer(said, lang):
    r = talk(said, lang=lang)
    assert r["state"] == "bill" and "Ramesh" in r["reply"]["text"]
    r = talk("2 maggi 28", "bas", lang=lang)
    assert "Ramesh" in r["reply"]["text"]                       # the udhaar goes on Ramesh by default
    r = talk("udhar" if lang == "hi" else "credit", "haan" if lang == "hi" else "yes", lang=lang)
    assert "₹928" in r["reply"]["text"]


@pytest.mark.parametrize("said,lang", [("naya bill", "hi"), ("bill shuru karo", "hi"), ("new bill", "en")])
def test_empty_bill_start(said, lang):
    r = talk(said, lang=lang)
    assert r["state"] == "bill" and "Bill का" not in r["reply"]["text"] and "for Bill" not in r["reply"]["text"]
