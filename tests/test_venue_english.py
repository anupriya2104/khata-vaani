"""13 Dec venue test, English: the sentences that failed on the laptop and phone."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import dialog, ledger, reminders  # noqa: E402
from app import lexicon as L  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="en"):
    out = None
    for line in lines:
        out = dialog.handle("v", line, reply_lang=lang)
    return out


@pytest.mark.parametrize("lines,want", [
    (["I said Anup paid 100"], "₹100 received from Anup"),
    (["Ramesh 50 credits"], "₹50 on credit"),
    (["Ramesh 50 credit", "No, it's not, it's not Ramesh, it's actually Anokh."], "Anokh (new account)"),
    (["Ramesh 50 credit", "Um, can you change the amount to 80?"], "Ramesh (chai stall): ₹80"),
    (["Who owes the second most amount?"], "Number 2 on the dues list is Anup"),
    (["Can you make a bill for Amish"], "Bill for Amish started"),
    (["How what stock of Maggie is left"], "Maggi Noodles 70 g"),
    (["What's the Y tomorrow"], "To buy:"),
    (["Spoil to milk"], "Amul Taaza 500 ml 2 packet"),
    (["Got 12 Nagal packets from Sharma total 1680 on credit"], "Maggi Noodles 70 g +12"),
    (["go back to home page"], "Home page"),
])
def test_english_sentences(lines, want):
    r = talk(*lines)
    assert want in r["reply"]["text"], r["reply"]["text"]
    assert "Said" not in r["reply"]["text"] and "Can (" not in r["reply"]["text"]


@pytest.mark.parametrize("q,want", [
    ("how much does Ramesh owe", "Ramesh (chai stall) owes"),
    ("Could you please tell me about the total credit?", "is due from"),
    ("how much Maggi is left", "packet left"),
])
def test_questions_during_a_bill_keep_the_bill(q, want):
    talk("make a bill for Ramesh", "2 maggi")
    r = talk(q)
    assert want in r["reply"]["text"] and r["state"].startswith("bill"), r["reply"]["text"]
    assert "Fortune" not in r["reply"]["text"]
    r = talk("done", "cash", "yes")
    assert "₹28" in r["reply"]["text"]


def test_tell_is_not_oil():
    assert "tell" not in L.fix_stt("could you please tell me the total").lower()


def test_reminders_in_the_shops_language():
    c = TestClient(app)
    c.post("/api/auth/demo", json={})
    en = {d["label"]: d for d in c.get("/api/reminders", headers={"X-KV-Lang": "en"}).json()}
    ramesh = next(v for k, v in en.items() if k.startswith("Ramesh"))
    assert ramesh["lang"] == "en"
    lakshmi = next((v for k, v in en.items() if k.startswith("Lakshmi")), None)
    if lakshmi:
        assert lakshmi["lang"] == "ta"                     # her own language stays
    hi = {d["label"]: d for d in c.get("/api/reminders", headers={"X-KV-Lang": "hi"}).json()}
    assert next(v for k, v in hi.items() if k.startswith("Ramesh"))["lang"] == "hi"


def test_demo_items_have_costs():
    ps = ledger.list_products()
    assert all(p["avg_cost"] for p in ps if p["counted"]) and ledger.stock_value()["value"] > 0


def test_button_never_waits_for_the_ai(monkeypatch):
    from app import llm, understand
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(understand, "ask", lambda *a, **k: (_ for _ in ()).throw(AssertionError("AI asked")))
    talk("close the shop")
    r = dialog.handle("v", "mujhe whatsapp karo", reply_lang="en", button=True)
    assert r["reply"]["text"]


@pytest.mark.parametrize("said", ["Please add rice 1 kg from Sharma Traders", "1 kg rice from Sharma Traders",
                                  "add rice 1 kg from Sharma", "bought 10 kg rice from Sharma Traders"])
def test_goods_from_a_supplier_without_came(said):
    r = talk(said)
    assert "Goods from Sharma Traders" in r["reply"]["text"] and "new account" not in r["reply"]["text"]
    r = talk("450 on credit", "yes")
    assert "Sharma Traders" in r["reply"]["text"] and "Chawal" not in [c["name"] for c in ledger.list_customers()]


@pytest.mark.parametrize("said,want", [
    ("Give Ramesh 50 on credit", "Ramesh (chai stall): ₹50 on credit"),
    ("Ramesh paid everything", "paid the full"),
    ("Ramesh cleared his dues", "paid the full"),
    ("What did I sell today?", "sales ₹"),
    ("How much did I spend today?", "expenses"),
    ("How much did I receive today?", "payments"),
    ("Sell 2 Maggi for cash", "Maggi Noodles 70 g 2 packet = ₹28"),
    ("20 Parle G came", "Stock in: Parle-G +20"),
    ("Add 10 packets of Maggi to stock", "Stock in: Maggi Noodles 70 g +10"),
    ("Add a new supplier Gupta Agencies 9876543210", "New supplier added: Gupta Agencies"),
    ("Hello", "Hello!"),
    ("Thank you", "welcome"),
])
def test_english_sweep(said, want):
    r = talk(said)
    assert want in r["reply"]["text"], r["reply"]["text"]


def test_other_scripts_are_not_names():
    r = talk("ଏ 52 ରେ ମିଳିଛି।")
    assert "new account" not in r["reply"]["text"] and r["state"] == "idle"


def test_hinglish_ai_reply_refused_in_english():
    from app.dialog import _not_english
    assert _not_english("Lagta hai aapko samajhne mein thodi gadbad ho gayi. Aap mujhe bata sakte hain")
    assert not _not_english("I keep your shop's credit ledger. Try: 'Ramesh 50 credit'.")


@pytest.mark.parametrize("said,lang", [("Ramesh took 50, he will pay on Monday", "en"),
                                       ("Ramesh took 50 and will pay on Monday", "en"),
                                       ("रमेश ने 50 का सामान लिया, सोमवार को देगा", "hi")])
def test_credit_and_promise_in_one_sentence(said, lang):
    r = talk(said, lang=lang)
    assert r["state"].startswith("multi"), r["reply"]["text"]
    r = talk("yes" if lang == "en" else "हाँ", lang=lang)
    assert "950" in r["reply"]["text"] and ("Promise" in r["reply"]["text"] or "वाद" in r["reply"]["text"])


@pytest.mark.parametrize("fix,want", [("no, 100 for tea", "tea and snacks ₹100"), ("100", "other ₹100")])
def test_expense_fixed_by_voice(fix, want):
    talk("Expense rupees 140")
    talk(fix)
    r = talk("yes")
    assert want in r["reply"]["text"], r["reply"]["text"]
