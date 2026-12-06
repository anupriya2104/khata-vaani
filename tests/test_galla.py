"""Galla match: opening cash, expenses by voice, the evening count, and what the drawer should hold."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""
os.environ["OTP_MODE"] = "demo"
os.environ["DEMO_MODE"] = "true"

import pytest  # noqa: E402

from app import dialog, galla, ledger  # noqa: E402
from tests.test_accounts import _wipe_real_shops, client, sign_up  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    dialog.reset_sessions()
    yield
    _wipe_real_shops()


def talk(*lines, sid="g", lang="hi"):
    r = None
    for line in lines:
        r = dialog.handle(sid, line, reply_lang=lang)
    return r


@pytest.mark.parametrize("text,kind,amount,cat,method", [
    ("galle mein 2000 se shuru", "open", 2000, None, None),
    ("सुबह गल्ले में 2000", "open", 2000, None, None),
    ("galle mein 4350 hai", "count", 4350, None, None),
    ("chai ka kharcha 150", "expense", 150, "chai-nashta", "cash"),
    ("bijli ka bill 1200 upi se bhara", "expense", 1200, "bijli", "upi"),
    ("kiraya 5000 diya", "expense", 5000, "kiraya", "cash"),
    ("டீ செலவு 150", "expense", 150, "chai-nashta", "cash"),
    ("চা খরচ 150", "expense", 150, "chai-nashta", "cash"),
])
def test_galla_phrases(text, kind, amount, cat, method):
    g = galla.parse(text)
    assert g["kind"] == kind and g["amount"] == amount
    if cat:
        assert g["category"] == cat and g["method"] == method


@pytest.mark.parametrize("text", ["maggi 2 packet 28", "bill banao", "Anup ko 200 udhaar", "chai patti 2 packet"])
def test_not_galla(text):
    assert galla.parse(text) is None


def test_drawer_short_then_forgotten_expense_makes_it_match():
    talk("galle mein 2000 se shuru")
    talk("maggi 2 packet 28", "bas", "nakad", "haan")                 # +28 cash sale
    talk("Anup ne 100 diye", "haan", "nahi")                          # +100 cash
    talk("Lakshmi ne 50 upi se diye", "haan", "nahi")                 # UPI: not in the drawer
    talk("bijli ka bill 1200 upi se bhara", "haan")                   # UPI expense: not from the drawer
    r = talk("galle mein 1978 hai")
    g = r["action"]["galla"]
    assert g["expected"] == 2128 and g["diff"] == -150 and g["upi_received"] == 50
    assert "₹150 कम" in r["reply"]["text"]
    r = talk("chai ka kharcha 150")
    assert r["state"] == "confirm_expense"
    assert galla.today()["expenses_total"] == 1200                    # nothing saved before "haan"
    r = talk("haan")
    assert "मिल गया" in r["reply"]["text"] and galla.today()["diff"] == 0


def test_undo_expense_and_append_only():
    talk("galle mein 1000 se shuru", "kiraya 5000 diya", "haan")
    r = talk("pichla hata do")
    assert r["state"] == "confirm_undo_expense"
    talk("haan")
    assert galla.today()["expenses_total"] == 0
    for sql in ("UPDATE expenses SET amount_paise = 1", "DELETE FROM expenses", "DELETE FROM galla_counts"):
        with pytest.raises(ledger.IntegrityError):              # SQLite and PostgreSQL both refuse
            ledger.db().execute(sql)
        ledger.db().rollback()


def test_people_are_not_expenses():
    r = talk("Ramesh chai stall ne 100 diye")
    assert r["state"] == "confirm" and r["pending"]["entry"]["type"] == "credit_received"
    talk("cancel")
    r = talk("Raju chai wale ne 100 diye")
    assert r["state"] == "confirm"


def test_count_without_opening_asks_for_it():
    assert "2000 से शुरू" in talk("galle mein 500 hai")["reply"]["text"]


def test_closing_summary_includes_drawer_and_expenses():
    talk("galle mein 1000 se shuru", "chai ka kharcha 50", "haan", "galle mein 950 hai")
    r = talk("dukaan band")
    assert "₹950" in r["action"]["text"] and "₹50" in r["reply"]["text"]
    assert r["action"]["summary"]["galla"]["diff"] == 0


def test_galla_api_is_per_shop():
    a = client()
    a.post("/api/auth/demo")
    a.post("/api/galla", json={"kind": "open", "amount": 1000})
    x = a.post("/api/expenses", json={"amount": 120, "category": "safai"}).json()
    assert a.get("/api/galla").json()["expected"] == 880
    b = client()
    assert sign_up(b, "9876500077").status_code == 200
    assert b.get("/api/galla").json()["opening"] is None
    assert b.post(f"/api/expenses/{x['id']}/reverse").status_code == 404
    assert a.post(f"/api/expenses/{x['id']}/reverse").status_code == 200
    assert a.get("/api/galla").json()["expected"] == 1000


@pytest.mark.parametrize("q", ["galle mein kitna hona chahiye?", "गल्ले में कितना होना चाहिए", "galle mein kitna hai"])
def test_asking_what_the_drawer_should_have_tells_it(q):
    talk("galle mein 2000 se shuru", "chai ka kharcha 50", "haan")
    r = talk(q)
    assert "₹1,950" in r["reply"]["text"] and r["state"] == "idle"
    assert galla.today()["counted"] is None                                   # a question records no count


def test_asking_before_the_morning_cash_says_to_note_it_first():
    r = talk("galle mein kitna hona chahiye?")
    assert "सुबह" in r["reply"]["text"] and galla.today()["opening"] is None


@pytest.mark.parametrize("said", ["gale mein 2000 se shuru", "गले में 2000 से शुरू"])
def test_phone_spellings_of_galla_are_understood(said):
    talk(said)
    assert galla.today()["opening"] == 2000
