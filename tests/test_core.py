import os
import sqlite3
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402

from app import dialog, ledger  # noqa: E402
from app.numbers import parse_numbers, pick_amount, pick_quantity  # noqa: E402
from app.textnorm import tokens  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


@pytest.mark.parametrize("text,amount", [
    ("dedh sau", 150), ("dhai sau", 250), ("sava do sau", 225), ("saade teen sau", 350), ("paune do sau", 175),
    ("sava sau", 125), ("paune sau", 75), ("do hazaar paanch sau", 2500), ("teen sau pachas", 350),
    ("डेढ़ सौ", 150), ("पौने दो सौ", 175), ("दो हज़ार", 2000), ("₹1,250", 1250), ("200 rupaye", 200),
    ("two hundred and fifty rupees", 250), ("irunooru rubai", 200), ("ek lakh bees hazaar", 120000),
])
def test_spoken_numbers(text, amount):
    assert pick_amount(parse_numbers(tokens(text))).value == amount


def test_imperative_do_is_not_two():
    assert pick_amount(parse_numbers(tokens("likh do"))) is None


def test_quantity_vs_amount():
    spans = parse_numbers(tokens("paune do kilo cheeni 90 rupaye"))
    assert pick_quantity(spans).value == 1.75 and pick_quantity(spans).unit == "kg"
    assert pick_amount(spans).value == 90


def test_ledger_is_append_only():
    e = ledger.add_entry("credit_given", 100, customer_id=1)
    with pytest.raises(ledger.IntegrityError):
        ledger.db().execute("UPDATE entries SET amount_paise = 1 WHERE id = ?", (e["id"],))
    with pytest.raises(ledger.IntegrityError):
        ledger.db().execute("DELETE FROM entries WHERE id = ?", (e["id"],))


def test_balance_rules_and_reversal():
    before = ledger.balance(3)
    g = ledger.add_entry("credit_given", 100, customer_id=3)
    assert ledger.balance(3) == before + 100
    ledger.add_entry("sale", 50, customer_id=3)
    assert ledger.balance(3) == before + 100
    ledger.reverse_entry(g["id"])
    assert ledger.balance(3) == before
    with pytest.raises(ValueError):
        ledger.reverse_entry(g["id"])


def talk(*lines, sid="t"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line)
    return out


def test_nothing_saved_without_confirmation():
    n = len(ledger.list_entries())
    r = talk("Anup ko 200 ka udhaar")
    assert r["state"] == "confirm" and len(ledger.list_entries()) == n
    r = talk("haan")
    assert r["changed"] and len(ledger.list_entries()) == n + 1


def test_duplicate_names_ask_which_one():
    r = talk("Anu ko 100 udhaar")
    assert r["state"] == "choose_customer" and len(r["pending"]["options"]) == 2


def test_correction_changes_only_named_field():
    talk("Anup ko 3 kilo chawal 200 ka udhaar")
    r = talk("nahi 250")
    e = r["pending"]["entry"]
    assert e["amount"] == 250 and e["quantity"] == 3 and e["type"] == "credit_given"


def test_overpayment_asks_about_advance():
    bal = ledger.balance(3)
    r = talk("Anup ne %d diye" % (bal + 100))
    assert r["state"] == "overpay"
    talk("haan")
    assert ledger.balance(3) == -100


def test_new_customer_phone_validation_and_skip():
    r = talk("Kavya ko 100 udhaar")
    assert r["state"] == "ask_phone"
    r = talk("12345 67890")
    assert r["state"] == "ask_phone"           # invalid: must start 6-9
    r = talk("chhodo")
    assert r["state"] == "ask_nickname"
    r = talk("chhodo")
    assert r["state"] == "confirm"
    talk("haan")
    c = [c for c in ledger.list_customers() if c["name"] == "Kavya"][0]
    assert c["verified"] == 0 and c["label"] == c["name"]          # "new" is shown by the screen, in the shop's language


def test_undo_writes_reversal():
    talk("Ramesh ko 50 udhaar", "haan")
    bal = ledger.balance(4)
    r = talk("pichla hata do")
    assert r["state"] == "confirm_undo"
    talk("haan")
    assert ledger.balance(4) == bal - 50
    assert ledger.list_entries()[0]["type"] == "reversal"


def test_two_failures_open_manual_form():
    talk("blah")
    r = talk("hmm")
    assert r["action"]["type"] == "open_form"


def test_replies_follow_language():
    assert talk("Ramesh paid 100", sid="en")["reply"]["lang"] == "en"
    assert talk("Lakshmi 100 kuduthaar", sid="ta")["reply"]["lang"] == "ta"


def test_chosen_language_controls_every_reply():
    # Hindi speech, but the shop chose Tamil: the reply must be Tamil
    r = dialog.handle("lang-ta", "Anup ko 200 ka udhaar", reply_lang="ta")
    assert r["reply"]["lang"] == "ta" and "கடன்" in r["reply"]["text"]
    r = dialog.handle("lang-ta", "haan", reply_lang="ta")
    assert r["reply"]["lang"] == "ta"
    # English speech, shop chose Hindi
    r = dialog.handle("lang-hi", "Ramesh paid 100", reply_lang="hi")
    assert r["reply"]["lang"] == "hi" and "मिले" in r["reply"]["text"]
    # spoken text uses the language's own word for rupees, so the TTS voice reads it naturally
    assert "ரூபாய்" in dialog.handle("lang-ta2", "Lakshmi 100 kuduthaar", reply_lang="ta")["reply"]["speak"]


def test_marathi_flow():
    r = dialog.handle("mr1", "अनुपला दीडशे रुपये उधार", reply_lang="mr")
    e = r["pending"]["entry"]
    assert r["state"] == "confirm" and e["amount"] == 150 and e["type"] == "credit_given"
    assert e["customer_label"] == "Anup" and r["reply"]["lang"] == "mr" and "उधार" in r["reply"]["text"]
    r = dialog.handle("mr1", "हो", reply_lang="mr")
    assert r["changed"] and "जतन" in r["reply"]["text"]
    r = dialog.handle("mr2", "रमेशने पाचशे रुपये दिले", reply_lang="mr")
    assert r["pending"]["entry"]["type"] == "credit_received" and r["pending"]["entry"]["amount"] == 500


def test_bengali_flow():
    r = dialog.handle("bn1", "অনুপকে দেড়শো টাকা ধার", reply_lang="bn")
    e = r["pending"]["entry"]
    assert e["amount"] == 150 and e["type"] == "credit_given" and e["customer_label"] == "Anup"
    assert "টাকা" in r["reply"]["speak"]
    r = dialog.handle("bn1", "হ্যাঁ", reply_lang="bn")
    assert r["changed"] and "সেভ" in r["reply"]["text"]
    r = dialog.handle("bn2", "লক্ষ্মীর থেকে ২০০ টাকা পেলাম", reply_lang="bn")
    assert r["pending"]["entry"]["type"] == "credit_received" and r["pending"]["entry"]["customer_label"] == "Lakshmi"
    assert dialog.handle("bn3", "আগের এন্ট্রি মুছে দাও", reply_lang="bn")["state"] == "confirm_undo"
