"""Unusual-amount guard (U1): "dedh hazaar" heard as "10,000" must be questioned before it is saved."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import dialog, guard, ledger  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def cid(name):
    return next(c["id"] for c in ledger.list_customers() if c["name"] == name)


def talk(*lines, sid="g", lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line, reply_lang=lang)
    return out


# ------------------------------------------------------------------ the usual range
def test_ramesh_has_a_usual_range_from_his_own_entries():
    u = guard.usual("credit_given", cid("Ramesh"))
    assert u["scope"] == "customer" and u["lo"] == 120 and u["hi"] == 700


@pytest.mark.parametrize("amount,flag", [(200, None), (700, None), (1500, None), (2100, None), (2101, "high"), (10000, "high")])
def test_thresholds_for_a_known_customer(amount, flag):
    g = guard.check("credit_given", amount, cid("Ramesh"))
    assert (g and g["direction"]) == flag


def test_reversed_entries_do_not_count():
    r = cid("Ramesh")
    e = ledger.add_entry("credit_given", 10000, customer_id=r)
    ledger.reverse_entry(e["id"])
    assert guard.usual("credit_given", r)["hi"] == 700
    assert guard.check("credit_given", 10000, r)


def test_low_amount_for_a_customer_who_always_takes_a_lot():
    c = ledger.create_customer("Gupta", "hotel")
    for amt in (800, 1000, 1200):
        ledger.add_entry("credit_given", amt, customer_id=c["id"])
    assert guard.check("credit_given", 120, c["id"])["direction"] == "low"
    assert guard.check("credit_given", 300, c["id"]) is None


def test_payments_received_are_not_guarded():
    # a big payment is normal (clearing the khata); paying more than the balance has its own question
    assert guard.check("credit_received", 50000, cid("Ramesh")) is None


def test_new_customer_uses_the_shop_range_with_a_wider_margin():
    g = guard.check("credit_given", 20000, None)
    assert g["scope"] == "shop" and g["direction"] == "high"
    assert guard.check("credit_given", 1500, None) is None


def test_empty_shop_only_questions_very_large_udhaar():
    token = ledger.CURRENT_SHOP.set(987654)     # a shop with no entries at all
    try:
        assert guard.check("credit_given", 4000, None) is None
        assert guard.check("credit_given", 6000, None)["scope"] == "default"
        assert guard.check("sale", 6000, None) is None
    finally:
        ledger.CURRENT_SHOP.reset(token)


# ------------------------------------------------------------------ voice flow
def test_misheard_amount_is_questioned_then_corrected():
    before = ledger.balance(cid("Ramesh"))
    r = talk("Ramesh ko 10000 udhaar")
    assert r["state"] == "confirm"
    assert "ध्यान दें" in r["reply"]["text"] and "₹120 से ₹700" in r["reply"]["text"]
    assert "10000 रुपये" in r["reply"]["speak"]
    assert r["pending"]["entry"]["guard"]["direction"] == "high"
    r = talk("nahi, dedh hazaar")
    assert r["state"] == "confirm" and r["pending"]["entry"]["amount"] == 1500
    assert "ध्यान दें" not in r["reply"]["text"] and r["pending"]["entry"]["guard"] is None
    talk("haan")
    assert ledger.balance(cid("Ramesh")) == before + 1500


def test_haan_still_saves_a_real_large_amount():
    before = ledger.balance(cid("Ramesh"))
    talk("Ramesh ko 10000 udhaar", "haan")
    assert ledger.balance(cid("Ramesh")) == before + 10000


def test_warning_is_said_once_per_amount():
    talk("Ramesh ko 10000 udhaar")
    r = talk("10000")                 # the shopkeeper repeats the same amount: no second lecture
    assert "ध्यान दें" not in r["reply"]["text"] and r["pending"]["entry"]["guard"]
    r = talk("20000")                 # a different, still odd amount is questioned again
    assert "ध्यान दें" in r["reply"]["text"]


def test_normal_amount_reads_back_as_before():
    r = talk("Ramesh ko 200 udhaar")
    assert "ध्यान दें" not in r["reply"]["text"] and r["pending"]["entry"]["guard"] is None


@pytest.mark.parametrize("lang,word", [("en", "Check"), ("ta", "கவனிக்கவும்"), ("mr", "लक्ष द्या"), ("bn", "খেয়াল করুন")])
def test_warning_in_every_shop_language(lang, word):
    r = talk("Ramesh ko 10000 udhaar", lang=lang)
    assert r["reply"]["text"].startswith(word)


def test_fix_to_an_odd_amount_is_questioned():
    talk("Ramesh ko 200 udhaar", "haan")
    r = talk("pichla galat tha, 20000")
    assert r["state"] == "confirm_fix" and "ध्यान दें" in r["reply"]["text"]


# ------------------------------------------------------------------ typed form
def test_form_asks_once_then_saves_and_never_duplicates_a_new_customer():
    c = TestClient(app)
    assert c.post("/api/auth/demo").status_code == 200
    body = {"type": "credit_given", "amount": 10000, "customer_id": cid("Ramesh")}
    r = c.post("/api/entries", json=body)
    assert r.status_code == 409 and r.json()["error"] == "unusual_amount" and r.json()["guard"]["hi"] == 700
    r = c.post("/api/entries", json={**body, "confirm_unusual": True})
    assert r.status_code == 200 and r.json()["entry"]["amount"] == 10000

    n = len(ledger.list_customers())
    new = {"type": "credit_given", "amount": 50000, "new_name": "Kavya"}
    assert c.post("/api/entries", json=new).status_code == 409
    assert len(ledger.list_customers()) == n           # refused before the customer was created
    assert c.post("/api/entries", json={**new, "confirm_unusual": True}).status_code == 200
    assert len(ledger.list_customers()) == n + 1


# ------------------------------------------------------------------ bills: price per unit
def test_bill_price_far_from_usual_is_questioned():
    maggi = next(p["id"] for p in ledger.list_products() if p["label"].startswith("Maggi"))
    ledger.add_stock(maggi, 20)
    for _ in range(2):
        ledger.save_bill([{"product_id": maggi, "name": "Maggi", "qty": 2, "unit": "packet", "amount": 28}], 28, "cash")
    assert guard.usual_price(maggi)["median"] == 14
    r = talk("maggi 1 packet 140", sid="bill")
    assert "ध्यान दें" in r["reply"]["text"] and "₹14" in r["reply"]["text"]
    line = r["pending"]["lines"][0]
    assert line["guard"]["usual_each"] == 14
    r = talk("bas", "nakad", sid="bill")
    assert r["state"] == "bill_confirm" and r["reply"]["text"].startswith("ध्यान दें")
    r = talk("maggi 14", sid="bill")              # price corrected: the warning goes away
    assert r["pending"]["lines"][0]["guard"] is None


def test_bill_price_without_history_is_not_questioned():
    r = talk("lux 1 sabun 140", sid="bill2")        # the demo week sold no Lux, so there is no usual price
    assert "ध्यान दें" not in r["reply"]["text"]
