"""Counter billing and stock: bills, payment modes, stock in/out, undo, append-only books."""
import os
import sqlite3
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import billing, db, dialog, ledger  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def pid(name):
    return next(p["id"] for p in ledger.list_products() if p["label"].startswith(name))


def talk(*lines, sid="b", lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line, reply_lang=lang)
    return out


@pytest.mark.parametrize("text,name,qty,amount,need", [
    ("tata salt 1 kg 90 Rs", "Tata Salt 1 kg", 1, 90, None),           # the spoken price is the price
    ("टाटा नमक एक किलो अट्ठाईस रुपये", "Tata Salt 1 kg", 1, 28, None),
    ("tata namak 2 packet 56", "Tata Salt 1 kg", 2, 56, None),
    ("maggi 3 packet 14 wala", "Maggi Noodles 70 g", 3, 42, None),     # 14 each
    ("do packet maggi", "Maggi Noodles 70 g", 2, 28, None),            # no price said: the saved price (₹14)
    ("cheeni 2 kilo 90", "Cheeni (loose)", 2, 90, None),
    ("cheeni 90 ka", "Cheeni (loose)", None, 90, "qty"),                # loose, weight not said: ask
    ("toor dal aadha kilo 75", "Toor Dal (loose)", 0.5, 75, None),
    ("5 kilo aashirvaad aata 285", "Aashirvaad Atta 5 kg", 1, 285, None),  # 5 kg = one 5 kg pack
    ("3 parle g 30", "Parle-G", 3, 30, None),
])
def test_bill_line_parsing(text, name, qty, amount, need):
    r = billing.parse_items(text)
    assert len(r["lines"]) == 1
    l = r["lines"][0]
    assert (l["name"], l["qty"], l["amount"], l["need"]) == (name, qty, amount, need)


def test_products_keep_a_selling_price():
    assert "sell_paise" in ledger.columns("products")


def test_many_items_in_one_breath_and_brand_choice():
    r = billing.parse_items("tata namak 2 packet 56, maggi 3 packet 42 aur cheeni 2 kilo 90, dhaniya 20")
    assert [l["amount"] for l in r["lines"]] == [56, 42, 90, 20]
    assert r["lines"][-1]["product_id"] is None            # not in the product list: billed, no stock change
    r = billing.parse_items("namak 2 packet")
    assert not r["lines"] and len(r["choices"][0]["options"]) == 2   # two brands of salt: ask


def test_missing_price_and_weight_are_asked():
    # Tata Salt has a saved price (₹28 a packet), so only the weight of the loose sugar is asked
    r = talk("tata namak 2 packet, cheeni 90 ka", sid="m")
    assert r["state"] == "bill_ask" and "किलो" in r["reply"]["text"] and "₹56" in r["reply"]["text"]
    r = talk("2 kilo", sid="m")
    assert r["state"] == "bill" and r["pending"]["total"] == 146
    r = talk("bas", sid="m")
    assert r["state"] == "bill_pay"


def test_cash_bill_reduces_stock_and_counts_as_sale():
    before = ledger.stock_of(pid("Tata Salt"))
    r = talk("tata namak 2 packet 56 aur maggi 1 packet 14", "bas")
    assert r["state"] == "bill_pay" and r["pending"]["total"] == 70
    r = talk("nakad")
    assert r["state"] == "bill_confirm"
    assert ledger.stock_of(pid("Tata Salt")) == before        # nothing saved before 'haan'
    r = talk("haan")
    assert r["changed"] and r["action"]["type"] == "bill_saved"
    assert ledger.stock_of(pid("Tata Salt")) == before - 2
    s = ledger.sales_today()
    assert s["cash"] == 70 and s["bills"] == 1


def test_udhaar_and_part_payment_go_to_khata():
    bal = ledger.balance(3)
    talk("parle g 3 packet 30, amul doodh 2 packet 56", "Anup ke khate mein", "haan", sid="u")
    assert ledger.balance(3) == bal + 86
    bal1 = ledger.balance(1)
    r = talk("cheeni 2 kilo 90 aur dhaniya 20", "100 nakad baaki Anu ke khate mein", sid="p")
    assert r["state"] == "bill_customer"                     # two customers called Anu
    talk("1", "haan", sid="p")
    assert ledger.balance(1) == bal1 + 10
    b = ledger.list_bills()[0]
    assert b["mode"] == "part" and b["paid"] == 100 and b["due"] == 10


def test_upi_in_same_sentence_and_price_correction():
    r = talk("tata namak 2 packet 90", sid="x")
    r = talk("nahi tata namak 56", sid="x")                  # same product again: new price, count kept
    assert r["pending"]["total"] == 56 and r["pending"]["lines"][0]["qty"] == 2
    r = talk("lux sabun 2 piece 76, UPI", sid="x")
    assert r["state"] == "bill_confirm" and r["pending"]["pay"]["method"] == "upi"
    talk("haan", sid="x")
    assert ledger.sales_today()["upi"] == 132


def test_remove_line_and_cancel_bill():
    r = talk("maggi 2 packet 28 aur parle g 1 packet 10", "maggi hatao", sid="r")
    assert [l["name"] for l in r["pending"]["lines"]] == ["Parle-G"]
    n = len(ledger.list_entries())
    r = talk("bill cancel", sid="r")
    assert r["state"] == "idle" and len(ledger.list_entries()) == n


def test_undo_voids_whole_bill_and_returns_stock():
    m = ledger.stock_of(pid("Maggi"))
    bal = ledger.balance(3)
    talk("maggi 2 packet 28", "Anup ke khate mein", "haan", sid="v")
    r = talk("pichla hata do", sid="v")
    assert r["state"] == "confirm_void"
    talk("haan", sid="v")
    assert ledger.stock_of(pid("Maggi")) == m and ledger.balance(3) == bal
    assert ledger.list_bills()[0]["voided_at"]


def test_stock_arrival_by_voice_and_questions():
    t = pid("Tata Salt")
    before = ledger.stock_of(t)
    r = talk("tata namak 1 kilo 20 packet aaya", sid="s")
    assert r["state"] == "stock_confirm" and ledger.stock_of(t) == before
    talk("haan", sid="s")
    assert ledger.stock_of(t) == before + 20
    assert "44" in talk("tata namak kitna bacha", sid="s")["reply"]["text"]
    assert "Maggi" in talk("kya khatam ho raha hai", sid="s")["reply"]["text"]


def test_khata_entry_for_catalogue_item_moves_stock():
    c = pid("Chawal")
    before = ledger.stock_of(c)
    talk("Anup ko 3 kilo chawal 200 ka udhaar", "haan", sid="k")
    assert ledger.stock_of(c) == before - 3
    talk("pichla hata do", "haan", sid="k")
    assert ledger.stock_of(c) == before


def test_udhaar_flows_without_products_are_unchanged():
    r = talk("Anup ko 200 ka udhaar", sid="z")
    assert r["state"] == "confirm"
    r = talk("Priya ne 3 kilo aata liya 135 rupaye", sid="z2")
    assert r["state"] == "confirm" and r["pending"]["entry"]["new_customer"]["name"] == "Priya"   # a khata, not a bill


def test_stock_and_bills_are_append_only():
    talk("maggi 1 packet 14", "nakad", "haan", sid="a")
    conn = ledger.db()
    for sql in ("UPDATE stock_moves SET qty = 0", "DELETE FROM stock_moves", "UPDATE bills SET total_paise = 1",
                "DELETE FROM bill_lines"):
        with pytest.raises(ledger.IntegrityError):
            conn.execute(sql)


def test_product_and_stock_api():
    c = TestClient(app)
    assert c.post("/api/auth/demo").status_code == 200      # the demo shop, as judges open it
    r = c.post("/api/products", json={"category": "salt", "brand": "Catch", "name": "Catch Salt", "size": 1,
                                      "size_unit": "kg", "unit": "packet", "opening_stock": 10})
    assert r.status_code == 200 and r.json()["stock"] == 10
    p = r.json()["id"]
    assert c.post(f"/api/products/{p}/stock", json={"qty": 5, "cost": 100}).json()["product"]["stock"] == 15
    assert c.post(f"/api/products/{p}/stock", json={"qty": -3, "kind": "adjust"}).json()["product"]["stock"] == 12
    assert c.patch(f"/api/products/{p}", json={"low_stock": 3}).json()["low_stock"] == 3
    assert c.post(f"/api/products/{p}/stock", json={"qty": -1}).status_code == 422   # arrivals are positive
    # the new brand is understood by voice straight away
    assert billing.parse_items("catch namak 2 packet 44")["lines"][0]["product_id"] == p
    s = c.get("/api/summary").json()
    assert "sales" in s and s["low_stock"] >= 1


@pytest.mark.skipif(db.is_postgres(), reason="upgrading an old SQLite file")
def test_old_database_gets_bill_column(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, nickname TEXT, phone TEXT,
        lang TEXT NOT NULL DEFAULT 'hi', verified INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, customer_id INTEGER, type TEXT NOT NULL, amount_paise INTEGER NOT NULL,
        effect_paise INTEGER NOT NULL, item TEXT, quantity REAL, unit TEXT, language TEXT, transcript TEXT, source TEXT,
        reverses_id INTEGER UNIQUE, created_at TEXT NOT NULL);""")
    ledger._migrate(conn)
    assert "bill_id" in [r[1] for r in conn.execute("PRAGMA table_info(entries)")]
