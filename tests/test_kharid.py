"""Kal kya lana hai: the shopping list made from the last 7 days of sales, changed freely by the shopkeeper."""
import pytest

from app import dialog, kharid, ledger
from tests.test_accounts import client


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("k", line, reply_lang=lang)
    return out


def item(part):
    return next(i for i in kharid.get_list() if part in i["name"])


def names():
    return [i["name"] for i in kharid.open_items()]


def test_the_list_is_last_weeks_sales_minus_what_is_left():
    # demo week: Maggi 16 sold in the last 7 days, 4 left -> 12; Amul 24 - 20 -> 4; Toor 18 - 15 -> 3; Fortune 12 - 10 -> 2
    got = {i["name"]: i["qty"] for i in kharid.open_items()}
    assert got == {"Maggi Noodles 70 g": 12, "Amul Taaza 500 ml": 4, "Toor Dal (loose)": 3, "Fortune Sunflower Oil 1 L": 2}
    m = item("Maggi")
    assert m["sold"] == 16 and m["left"] == 4 and m["low"]
    assert names()[0].startswith("Maggi")          # running low comes first


def test_an_item_at_its_alert_level_is_on_the_list_even_without_sales():
    lux = next(p for p in ledger.list_products() if p["name"] == "Lux Soap")
    ledger.add_stock(lux["id"], -12, kind="adjust", note="count")      # 15 -> 3, alert at 5, no sales
    assert item("Lux")["qty"] == 2                                     # back up to the alert level


def test_an_item_never_counted_is_left_out():
    ledger.create_product("snacks", "Kurkure", "packet")               # no stock known yet
    assert not any("Kurkure" in n for n in names())


def test_a_sale_today_raises_the_need_and_an_undone_sale_does_not():
    maggi = item("Maggi")["pid"]
    bill = ledger.save_bill([{"product_id": maggi, "name": "Maggi", "qty": 2, "unit": "packet", "amount": 28}], 28, "cash")
    assert item("Maggi")["qty"] == 16                                  # 18 sold, 2 left
    ledger.void_bill(bill["id"])
    assert item("Maggi")["qty"] == 12


@pytest.mark.parametrize("lang,said,word", [
    ("hi", "कल क्या लाना है?", "कल लाना है"), ("hi", "kal kya kharidna hai?", "कल लाना है"),
    ("hi", "kya mangwana hai?", "कल लाना है"), ("en", "what should I buy tomorrow?", "To buy"),
    ("mr", "उद्या काय आणायचं आहे?", "उद्या आणायचं"), ("ta", "நாளைக்கு என்ன வாங்கணும்?", "வாங்க வேண்டியது"),
    ("bn", "কাল কী আনতে হবে?", "আনতে হবে"),
])
def test_asking_by_voice_in_every_language(lang, said, word):
    r = talk(said, lang=lang)
    assert r["state"] == "idle" and word in r["reply"]["text"] and "Maggi" in r["reply"]["text"]
    assert r["action"]["type"] == "answer" and r["action"]["buy"] and len(r["action"]["rows"]) == 4


def test_asking_about_one_item():
    r = talk("maggi kitni laani hai?")
    assert "12 पैकेट" in r["reply"]["text"] and "16 पैकेट" in r["reply"]["text"] and "4 पैकेट" in r["reply"]["text"]
    r = talk("parle g kitna lana hai?")
    assert "ज़रूरत नहीं" in r["reply"]["text"] and "40" in r["reply"]["text"]


def test_other_questions_are_not_taken_as_the_list():
    assert "बचा" in talk("Maggi kitni bachi?")["reply"]["text"]
    assert "कम स्टॉक" in talk("kya khatam hone wala hai?")["reply"]["text"]
    r = talk("pichle 7 din mein kitni maggi biki?")      # not "is hafte": on a Monday this week has no sales yet
    assert "16 पैकेट" in r["reply"]["text"]


def test_a_changed_quantity_and_a_removed_item_stay_that_way():
    m, a = item("Maggi"), item("Amul")
    kharid.set_qty(m["id"], 20)
    kharid.remove(a["id"])
    assert item("Maggi")["qty"] == 20 and item("Maggi")["edited"]
    assert "Amul Taaza 500 ml" not in names()
    assert talk("कल क्या लाना है?")["reply"]["text"].count("Amul") == 0
    assert "Maggi Noodles 70 g 20 पैकेट" in talk("कल क्या लाना है?")["reply"]["text"]


def test_an_item_added_by_hand_and_ticked():
    kharid.add("dhaniya", 2)
    kharid.add("lux", 6)                              # a catalogue item: matched to it
    lux = item("Lux")
    assert lux["pid"] and lux["qty"] == 6 and item("dhaniya")["pid"] is None
    kharid.add("lux", 8)                              # said again: changed, not added twice
    assert sum("Lux" in n for n in names()) == 1 and item("Lux")["qty"] == 8
    kharid.mark_bought(item("dhaniya")["id"])
    assert "dhaniya" not in names() and item("dhaniya")["bought"]
    kharid.mark_bought(item("dhaniya")["id"], False)
    assert "dhaniya" in names()


def test_goods_arriving_by_voice_tick_the_item():
    talk("kal kya lana hai?")                         # the list was seen
    talk("maggi 12 packet aaye", "haan")
    m = item("Maggi")
    assert m["bought"] and "Maggi Noodles 70 g" not in names()
    assert ledger.get_product(m["pid"])["stock"] == 16


def test_the_list_from_the_screen():
    c = client()
    c.post("/api/auth/demo")
    d = c.get("/api/buylist").json()
    assert d["days"] == 7 and len(d["items"]) == 4
    mid = next(i["id"] for i in d["items"] if "Maggi" in i["name"])
    d = c.patch(f"/api/buylist/items/{mid}", json={"qty": 15}).json()
    assert next(i for i in d["items"] if i["id"] == mid)["qty"] == 15
    d = c.patch(f"/api/buylist/items/{mid}", json={"bought": True}).json()
    assert next(i for i in d["items"] if i["id"] == mid)["bought"]
    d = c.post("/api/buylist/items", json={"name": "agarbatti", "qty": 3}).json()
    aid = next(i["id"] for i in d["items"] if i["name"] == "agarbatti")
    d = c.delete(f"/api/buylist/items/{aid}").json()
    assert next(i for i in d["items"] if i["id"] == aid)["removed"]
    assert c.patch("/api/buylist/items/9999", json={"qty": 1}).status_code == 404
    assert c.post("/api/buylist/items", json={"name": ""}).status_code == 422


def test_a_new_day_starts_with_yesterdays_ticks_cleared(monkeypatch):
    kharid.mark_bought(item("Maggi")["id"])
    kharid.remove(item("Amul")["id"])
    from datetime import timedelta
    real = ledger.now_ist
    monkeypatch.setattr(ledger, "now_ist", lambda: real() + timedelta(days=1))
    # next day: the ticked / removed rows are gone; Maggi still low (no goods came) so it is suggested again
    assert "Maggi Noodles 70 g" in names() and not item("Maggi").get("bought")
