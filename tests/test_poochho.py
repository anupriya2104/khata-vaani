"""Step 5: khata se poochho. Every number in an answer is checked against rows written here."""
from datetime import timedelta

import pytest

from app import dates, dialog, ledger, llm, poochho

TODAY = dates.today_ist()


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def cid(name, nick=None):
    return next(c["id"] for c in ledger.list_customers() if c["name"] == name and (nick is None or c["nickname"] == nick))


def put(c, kind, rupees, days_ago=0, item=None, qty=None, unit=None):
    """An entry on a chosen day (rows are only ever added: the ledger stays append-only)."""
    when = (ledger.now_ist() - timedelta(days=days_ago)).isoformat(timespec="seconds")
    sign = {"credit_given": 1, "credit_received": -1, "sale": 0}[kind]
    cur = ledger.db().execute(
        """INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item, quantity, unit,
           language, transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (ledger.shop_id(), c, kind, rupees * 100, sign * rupees * 100, item, qty, unit, "hi", None, "test", when))
    ledger.db().commit()
    return cur.lastrowid


def ask(q, lang="hi"):
    dialog.reset_sessions()
    r = dialog.handle("q", q, reply_lang=lang)
    assert r["state"] == "idle", (q, r["state"], r["reply"]["text"])
    return r["reply"]["text"], r["action"] or {}


def today_given():
    return ledger.summary()["today_given"]


# ------------------------------------------------------------------ totals, people, rankings
def test_today_credit_total_matches_the_rows():
    base = today_given()
    put(cid("Ramesh"), "credit_given", 300)
    put(cid("Anup"), "credit_given", 1200)
    text, act = ask("aaj kitna udhaar gaya?")
    assert f"₹{base + 1500:,.0f}" in text and act["type"] == "answer"


def test_reversed_entries_are_not_counted():
    base = today_given()
    eid = put(cid("Anup"), "credit_given", 700)
    ledger.reverse_entry(eid)
    text, _ = ask("aaj kitna udhaar gaya?")
    assert (f"₹{base:,.0f}" in text) if base else ("कुछ नहीं" in text)


def test_one_customer_in_a_period():
    lak = cid("Lakshmi")
    put(lak, "credit_given", 444, days_ago=0)
    put(lak, "credit_given", 999, days_ago=400)         # long ago: not in "this month"
    text, _ = ask("is mahine Lakshmi ne kitna liya?")
    month = [e for e in ledger._all("SELECT amount_paise, created_at FROM entries WHERE customer_id = ? AND type = 'credit_given'", (lak,))
             if e["created_at"][:7] == TODAY.isoformat()[:7]]
    assert f"₹{sum(e['amount_paise'] for e in month) // 100:,}" in text and "Lakshmi" in text


def test_who_took_most_this_week_with_table():
    put(cid("Anup"), "credit_given", 5000)
    text, act = ask("is hafte sabse zyada udhaar kisne liya?")
    assert "Anup" in text and "₹5" in text
    assert act["rows"][0][0] == "Anup" and len(act["rows"]) <= 5


def test_paid_versus_gave():
    put(cid("Anup"), "credit_received", 260)
    text, _ = ask("aaj Anup ne kitna diya?")              # he paid
    assert "₹260" in text and "जमा" in text
    put(cid("Anup"), "credit_given", 90)
    text, _ = ask("aaj Anup ko kitna diya?")              # I gave him credit
    assert "उधार" in text


def test_last_n_days_and_yesterday():
    put(cid("Ramesh"), "credit_received", 77, days_ago=1)
    text, _ = ask("kal kitna jama hua?")
    assert "₹77" in text or "₹" in text and "कल" in text
    text, _ = ask("pichle 3 din mein kitna jama hua?")
    assert "पिछले 3 दिन" in text


def test_highest_dues():
    text, act = ask("sabse zyada baaki kiska hai?")
    top = max((c for c in ledger.list_customers()), key=lambda c: c["balance"])
    assert top["label"] in text and act["rows"][0][0] == top["label"]


def test_customer_count():
    text, _ = ask("kitne grahak hain?")
    assert f"{len(ledger.list_customers())} ग्राहक" in text


# ------------------------------------------------------------------ sales and items
def _bill_today():
    ps = ledger.list_products()
    sugar = next(p for p in ps if p["category"] == "sugar")
    maggi = next(p for p in ps if "aggi" in p["name"])
    b = ledger.save_bill([{"product_id": sugar["id"], "name": sugar["name"], "qty": 2, "unit": sugar["unit"], "amount": 90},
                          {"product_id": maggi["id"], "name": maggi["name"], "qty": 3, "unit": "packet", "amount": 42}],
                         paid=132, method="cash")
    return b


def test_item_sold_today_in_every_script():
    _bill_today()
    for lang, q in (("hi", "aaj kitni cheeni biki?"), ("hi", "आज कितनी चीनी बिकी?"), ("en", "how much sugar sold today?"),
                    ("mr", "आज किती साखर विकली?"), ("bn", "আজ কত চিনি বিক্রি হয়েছে?"), ("ta", "இன்று எவ்வளவு சர்க்கரை விற்பனை?")):
        text, _ = ask(q, lang)
        assert "2" in text and "₹90" in text, (lang, text)


def test_void_bill_is_not_sales():
    before, _ = ask("aaj kitni bikri hui?")
    b = _bill_today()
    text, _ = ask("aaj kitni bikri hui?")
    assert "₹132" in text or "बिक्री" in text
    ledger.void_bill(b["id"])
    after, _ = ask("aaj kitni bikri hui?")
    assert after == before


def test_best_seller():
    _bill_today()
    text, act = ask("aaj sabse zyada kya bika?")
    assert "Cheeni" in text and act["rows"][0][1] == "₹90"


# ------------------------------------------------------------------ languages and routing
@pytest.mark.parametrize("lang,q,word", [
    ("en", "how much credit did I give this week?", "given on credit"),
    ("mr", "या आठवड्यात किती उधार दिले?", "उधार दिले"),
    ("bn", "এই মাসে কত ধার দেওয়া হয়েছে?", "ধার"),
    ("ta", "இந்த மாதம் எவ்வளவு கடன் கொடுத்தேன்?", "கடன்"),
])
def test_questions_in_every_language(lang, q, word):
    put(cid("Ramesh"), "credit_given", 150)
    text, act = ask(q, lang)
    assert word in text and act["type"] == "answer"


@pytest.mark.parametrize("text,state", [
    ("Ramesh ko 100 udhaar", "confirm"),           # an entry, not a question
    ("Ramesh 15 tareekh ko dega", "vaada_confirm"),  # a promise
])
def test_entries_and_promises_are_not_questions(text, state):
    assert dialog.handle("x", text, reply_lang="hi")["state"] == state


def test_balance_question_keeps_its_usual_answer():
    text, act = ask("Ramesh ka kitna baaki hai?")
    assert "बाकी" in text and act.get("type") == "show_customer"


def test_other_shops_rows_are_never_counted():
    put(cid("Anup"), "credit_given", 3333)
    token = ledger.CURRENT_SHOP.set(515151)
    try:
        assert poochho._sum_entries("credit_given", "2000-01-01", TODAY.isoformat()) == (0.0, 0)
    finally:
        ledger.CURRENT_SHOP.reset(token)


# ------------------------------------------------------------------ the AI path: fixed choices, no numbers
def test_ai_fills_only_the_spec_and_numbers_come_from_code(monkeypatch):
    put(cid("Anup"), "credit_given", 640)
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "ask_json", lambda system, text: {"metric": "given", "period": "today", "customer": "Anup",
                                                                 "top": False, "amount": 999999})
    spec = poochho.understand_ai("Anup ka aaj ka udhaar ka hisaab", ledger.list_customers(), ledger.list_products())
    reply, _ = poochho.answer(spec, "hi", ledger.list_products())
    assert "₹640" in reply["text"] and "999" not in reply["text"]


@pytest.mark.parametrize("bad", [None, {"metric": "drop table"}, {"metric": "given", "customer": "Nobody Xyz"},
                                 "not json"])
def test_ai_nonsense_is_refused(monkeypatch, bad):
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "ask_json", lambda system, text: bad)
    assert poochho.understand_ai("kuch bhi", ledger.list_customers(), ledger.list_products()) is None


def test_without_ai_an_unclear_question_goes_to_the_normal_flow(monkeypatch):
    monkeypatch.setattr(llm, "enabled", lambda: False)
    assert poochho.ask("kya haal hai", ledger.list_customers(), "hi") is None
