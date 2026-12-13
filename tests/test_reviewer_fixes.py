"""What a shopkeeper reviewer asked for: GST number, the shop's own bill numbers, a PDF invoice, saved prices,
purchase invoices that fill the stock, and taking back a wrong stock entry."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import accounts, dialog, invoice, ledger, supplier  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield
    with ledger._lock:
        ledger.db().execute("UPDATE shops SET gstin = NULL WHERE id = 1")
        ledger.db().commit()


def pid(name):
    return next(p["id"] for p in ledger.list_products() if p["label"].startswith(name))


def talk(*lines, sid="r", lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line, reply_lang=lang)
    return out


def client():
    c = TestClient(app)
    c.post("/api/auth/demo", json={})
    return c


# ----------------------------------------------------------------- GST number
@pytest.mark.parametrize("g,ok", [
    ("27AAPFU0939F1ZV", True), ("29AAGCB7383J1Z4", True), ("27aapfu0939f1zv", True),
    ("27AAPFU0939F1ZW", False),        # one wrong character: the check character catches it
    ("27AAPFU0939F1Z", False), ("99AAPFU0939F1ZV", False), ("ABCDEFGHIJKLMNO", False),
])
def test_gstin_check(g, ok):
    assert accounts.gstin_ok(g.upper()) is ok


def test_gstin_is_optional_and_checked():
    assert accounts.validate_profile({"gstin": ""}, partial=True)["gstin"] is None
    assert accounts.validate_profile({"gstin": " 27aapfu 0939f1zv "}, partial=True)["gstin"] == "27AAPFU0939F1ZV"
    with pytest.raises(accounts.ValidationError):
        accounts.validate_profile({"gstin": "27AAPFU0939F1ZW"}, partial=True)
    shop = accounts.update_profile(1, {"gstin": "27AAPFU0939F1ZV"})
    assert shop["gstin"] == "27AAPFU0939F1ZV"
    assert accounts.update_profile(1, {"gstin": ""})["gstin"] is None


# ----------------------------------------------------------------- bill numbers
def test_bill_numbers_count_per_shop():
    n = len(ledger.list_bills(500))
    b = ledger.save_bill([{"product_id": None, "name": "dhaniya", "amount": 20}], 20, "cash")
    assert b["no"] == n + 1
    other = ledger.new_demo_shop()
    tok = ledger.CURRENT_SHOP.set(other)
    try:
        m = len(ledger.list_bills(500))
        b2 = ledger.save_bill([{"product_id": None, "name": "dhaniya", "amount": 20}], 20, "cash")
        assert b2["no"] == m + 1                           # counted in this shop alone, not across shops
    finally:
        ledger.CURRENT_SHOP.reset(tok)
        from tests.test_accounts import _wipe_real_shops
        _wipe_real_shops()


def test_spoken_bill_number_is_the_shops_number():
    r = talk("maggi 2 packet 28", "bas", "nakad", "haan")
    b = r["action"]["bill"]
    assert f"#{b['no']}" in r["reply"]["text"] and b["invoice_url"].endswith(".pdf")


# ----------------------------------------------------------------- PDF invoice
def test_invoice_pdf_and_signed_link():
    ramesh = next(c for c in ledger.list_customers() if c["name"] == "Ramesh")
    b = ledger.save_bill([{"product_id": pid("Tata Salt"), "name": "Tata Salt 1 kg", "qty": 2, "unit": "packet",
                           "amount": 50}], 30, "cash", customer_id=ramesh["id"])
    data = invoice.pdf(b["id"])
    assert data[:5] == b"%PDF-" and len(data) > 2000
    c = client()
    r = c.get(f"/api/bills/{b['id']}/invoice.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    path = invoice.path_for(b["id"])
    assert TestClient(app).get(path).status_code == 200            # the customer's link needs no login
    bad = path.replace(path.split("-")[-1], "0" * 20 + ".pdf")
    assert TestClient(app).get(bad).status_code == 404               # a guessed link opens nothing


@pytest.mark.parametrize("v,words", [
    (50, "Rupees Fifty Only"), (2310, "Rupees Two Thousand Three Hundred Ten Only"),
    (150000, "Rupees One Lakh Fifty Thousand Only"), (12.5, "Rupees Twelve and Fifty Paise Only"),
])
def test_amount_in_words(v, words):
    assert invoice.in_words(v) == words


# ----------------------------------------------------------------- saved price
def test_saved_price_is_used_when_no_price_is_said():
    r = talk("tata salt 1 kg 2 packet")
    assert r["state"] == "bill" and r["pending"]["total"] == 56        # ₹28 a packet, from the last bill


def test_a_new_price_said_becomes_the_saved_price():
    talk("tata salt 2 packet 60", "bas", "nakad", "haan")
    assert ledger.get_product(pid("Tata Salt"))["price"] == 30
    dialog.reset_sessions()
    r = talk("tata salt 1 packet")
    assert r["pending"]["total"] == 30


def test_price_set_in_the_stock_form():
    p = ledger.update_product(pid("Tata Salt"), price=32)
    assert p["price"] == 32
    r = talk("tata salt 3 packet")
    assert r["pending"]["total"] == 96


def test_never_priced_item_asks_the_price():
    ledger.create_product("balm", "Zandu Balm", "piece", brand="Zandu")
    r = talk("zandu balm 2")
    assert r["state"] == "bill_ask" and "रुपये" in r["reply"]["text"]


def test_said_price_kept_when_only_the_count_changes():
    talk("tata salt 1 packet 40")
    r = talk("tata salt 3 packet")
    assert r["pending"]["total"] == 120


# ----------------------------------------------------------------- purchase invoice and stock undo
def test_purchase_invoice_fills_stock_and_supplier_khata():
    before = ledger.stock_of(pid("Maggi"))
    c = client()
    r = c.post("/api/purchases", json={"supplier": "Mehta Agencies", "invoice_no": "GW-114", "paid": 100,
                                       "lines": [{"product_id": pid("Maggi"), "qty": 24, "amount": 288},
                                                 {"name": "Vim Bar Jumbo", "qty": 5, "amount": 650}]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total"] == 938 and d["supplier"]["balance"] == 838
    assert ledger.stock_of(pid("Maggi")) == before + 24
    vim = next(p for p in ledger.list_products() if p["name"] == "Vim Bar Jumbo")   # a new item is added
    assert vim["stock"] == 5
    e = supplier.entries(d["supplier"]["id"])
    assert any(x["invoice_no"] == "GW-114" and x["type"] == "goods" for x in e)


def test_purchase_paid_more_than_total_is_refused():
    with pytest.raises(ValueError):
        supplier.purchase("Gupta", [{"product_id": pid("Maggi"), "qty": 1, "amount": 10}], paid=50)


def test_wrong_stock_entry_can_be_undone():
    p = pid("Maggi")
    before = ledger.stock_of(p)
    mid = ledger.add_stock(p, 20, cost=240)["move_id"]
    c = client()
    r = c.post(f"/api/stock-moves/{mid}/undo")
    assert r.status_code == 200 and ledger.stock_of(p) == before
    assert c.post(f"/api/stock-moves/{mid}/undo").status_code == 409     # only once
    sale = next(m for m in ledger.stock_moves(p) if m["kind"] == "sale")
    assert c.post(f"/api/stock-moves/{sale['id']}/undo").status_code == 409


def test_new_columns_exist():
    assert "gstin" in ledger.columns("shops")
    assert "invoice_no" in ledger.columns("supplier_entries")


# ----------------------------------------------------------------- Sarvam: the key alone keeps the browser mic
def test_sarvam_key_alone_keeps_the_browser_mic(monkeypatch):
    from app import speech
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.delenv("SARVAM_STT", raising=False)
    assert speech.stt_available() and not speech.stt_enabled() and speech.tts_enabled()
    monkeypatch.setenv("SARVAM_STT", "on")
    assert speech.stt_enabled()
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert not speech.stt_available() and not speech.stt_enabled() and not speech.tts_enabled()


# ----------------------------------------------------------------- stock value: weighted average cost
def test_stock_value_uses_weighted_average_cost():
    p = ledger.create_product("dal", "Toor Dal", "kg")["id"]
    ledger.add_stock(p, 10, cost=1000)          # ₹100 a kg
    ledger.add_stock(p, 10, cost=1200)          # ₹120 a kg  -> average ₹110
    ledger.save_bill([{"product_id": p, "name": "Toor Dal", "qty": 5, "unit": "kg", "amount": 650}], 650, "cash")
    d = ledger.get_product(p)
    assert d["avg_cost"] == 110 and d["stock"] == 15 and d["value"] == 1650
    wrong = ledger.add_stock(p, 50, cost=99999)["move_id"]
    ledger.undo_stock_move(wrong)                # an undone entry does not count in the average
    assert ledger.get_product(p)["avg_cost"] == 110
    v = client().get("/api/stock/value").json()
    assert v["method"] == "weighted_average" and v["value"] >= 1650
