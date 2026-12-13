"""Damaged / expired goods: out of stock with a reason, never a sale or an expense, never below zero."""
import pytest

from app import closing, dialog, ledger
from tests.test_accounts import client


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("d", line, reply_lang=lang)
    return out


def prod(part):
    return next(p for p in ledger.list_products() if part in p["label"])


@pytest.mark.parametrize("said,reason", [
    ("maggi 2 packet kharab ho gaye", "spoiled"), ("2 maggi expire ho gaye", "expired"),
    ("maggi ke 2 packet phat gaye", "broken"), ("chuhe ne maggi ke 2 packet kaat diye", "rats"),
    ("2 मैगी खराब हो गई", "spoiled"),
])
def test_damage_by_voice_takes_goods_out_with_the_reason(said, reason):
    before = prod("Maggi")["stock"]
    r = talk(said)
    assert r["state"] == "stock_confirm" and "→" in r["reply"]["text"]
    assert "→" not in r["reply"]["speak"]
    r = talk("haan")
    assert prod("Maggi")["stock"] == before - 2
    m = ledger.stock_moves(prod("Maggi")["id"])[0]
    assert m["kind"] == "adjust" and m["qty"] == -2 and m["reason"] == reason and m["after"] == before - 2


def test_damage_is_not_a_sale_or_an_expense():
    t0 = closing.day_summary()["totals"]
    talk("maggi 2 packet kharab ho gaye", "haan")
    t1 = closing.day_summary()
    assert t1["totals"]["sales"] == t0["sales"] and t1["totals"]["expenses"] == t0["expenses"]
    row = next(r for r in t1["stock"]["rows"] if "Maggi" in r["label"])
    assert row["adjust"] == -2
    tx = next(x for x in t1["transactions"] if x["kind"] == "stock_adjust")
    assert tx["reason"] == "spoiled" and tx["note"] is None


def test_more_lost_than_in_stock_removes_only_what_is_there():
    have = prod("Parle")["stock"]
    r = talk(f"parle g ke {int(have) + 50} packet kharab")
    assert "सिर्फ़" in r["reply"]["text"]
    talk("haan")
    assert prod("Parle")["stock"] == 0


def test_no_means_nothing_changes():
    before = prod("Maggi")["stock"]
    talk("maggi 2 packet kharab ho gaye", "nahi")
    assert prod("Maggi")["stock"] == before


def test_how_many_is_asked_when_not_said():
    r = talk("maggi kharab ho gaya")
    assert r["state"] == "idle" and "कितने खराब" in r["reply"]["text"]


def test_rats_are_not_a_customer():
    names = {c["name"] for c in ledger.list_customers()}
    talk("chuhe ne maggi ka 1 packet kaat diya", "haan")
    assert {c["name"] for c in ledger.list_customers()} == names


@pytest.mark.parametrize("said", ["gale mein 2000 hai", "Ramesh ko 50 ka udhaar", "meri tabiyat kharab hai"])
def test_other_talk_is_not_damage(said):
    r = talk(said)
    assert r["state"] != "stock_confirm"


def test_damage_form_and_history():
    c = client()
    c.post("/api/auth/demo")
    pid = prod("Maggi")["id"]
    before = prod("Maggi")["stock"]
    r = c.post(f"/api/products/{pid}/damage", json={"qty": 1, "reason": "expired"})
    assert r.status_code == 200 and r.json()["product"]["stock"] == before - 1
    moves = c.get(f"/api/products/{pid}/moves").json()
    assert moves[0]["reason"] == "expired" and moves[0]["after"] == before - 1
    assert all(abs(moves[i]["after"] - moves[i]["qty"] - moves[i + 1]["after"]) < 1e-9 for i in range(len(moves) - 1))
    assert c.post(f"/api/products/{pid}/damage", json={"qty": 0}).status_code == 422


def test_tamil_damage():
    r = talk("2 அமுல் பால் கெட்டுப்போச்சு", lang="ta")
    assert r["state"] == "stock_confirm" and "கெட்டுப்போனது" in r["reply"]["text"]


def test_do_is_two_for_damaged_goods_and_kaat_is_rats():
    before = prod("Maggi")["stock"]
    r = talk("दो मैगी एक्सपायर हो गए")
    assert r["state"] == "stock_confirm" and "2 पैकेट" in r["reply"]["text"]
    talk("haan")
    r = talk("मैगी का एक पैकेट काट दिया")
    assert r["state"] == "stock_confirm" and "चूहों" in r["reply"]["text"]
    talk("haan")
    assert prod("Maggi")["stock"] == before - 3
    assert talk("50 kaat do")["state"] != "stock_confirm"        # a deduction, not damage


def test_english_replies_give_english_examples():
    from app import galla
    t = galla.TEXT["en"]
    assert all("galle" not in v and "kharcha" not in v for v in t.values())


@pytest.mark.parametrize("stock_after", [0, -4])     # -4: more was sold than the book had
def test_damage_when_stock_is_already_zero_says_nothing_to_remove(stock_after):
    p = prod("Maggi")
    ledger.add_stock(p["id"], stock_after - p["stock"], note="test", kind="adjust")
    assert prod("Maggi")["stock"] == stock_after
    r = talk("दो मैगी खराब हो गए")
    t = r["reply"]["text"]
    assert "पहले से 0" in t and "-4" not in t and r["state"] == "idle"
    assert prod("Maggi")["stock"] == stock_after          # nothing written
    assert "। ।" not in talk("हाँ")["reply"]["text"]


def test_the_damage_card_is_marked_as_damage_not_stock_in():
    """The screen draws "2 Maggi खराब" as goods going out (−2 → 2), never as "स्टॉक आया +2"."""
    from app import dialog as d
    d.reset_sessions()
    r = d.handle("dcard", "2 Maggi खराब हो गए")
    assert r["state"] == "stock_confirm"
    assert r["pending"]["kind"] == "stock" and r["pending"]["damage"] is True
    d.reset_sessions()
    r = d.handle("dcard", "maggi 12 aaye")
    assert r["pending"]["damage"] is False
