"""Supplier khata: what the shop owes its wholesalers, by voice in five languages and from the screen."""
import pytest

from app import closing, dialog, kharid, ledger, supplier
from tests.test_accounts import client


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("sup", line, reply_lang=lang)
    return out


def sup(name):
    return next(s for s in supplier.list_suppliers() if s["name"].startswith(name))


def maggi():
    return next(p for p in ledger.list_products() if p["name"] == "Maggi Noodles")


def test_demo_suppliers():
    assert sup("Sharma")["balance"] == 2200 and sup("Sharma")["due_days"] == 3 and not sup("Sharma")["overdue"]
    assert sup("Gupta")["balance"] == 1150 and sup("Gupta")["overdue"]


def test_goods_on_a_supplier_bill_add_stock_and_what_is_owed():
    r = talk("Sharma Traders se 12 Maggi aaye, 1680 ka bill, 1000 diye")
    assert r["state"] == "sup_confirm" and r["pending"]["kind"] == "supplier"
    assert "Maggi" in r["reply"]["text"] and "₹1,680" in r["reply"]["text"] and "₹680" in r["reply"]["text"]
    r = talk("haan")
    assert maggi()["stock"] == 16
    assert sup("Sharma")["balance"] == 2200 + 680
    assert "₹2,880" in r["reply"]["text"]
    e = supplier.entries(sup("Sharma")["id"])
    assert [x["type"] for x in e[:2]] == ["paid", "goods"] and e[1]["items"][0]["qty"] == 12


def test_the_purchase_price_is_kept_with_the_stock():
    talk("Sharma se 12 maggi aaye 1680 baaki", "haan")
    moves = ledger.stock_moves(maggi()["id"])
    assert moves[0]["cost"] == 1680


def test_two_items_and_all_on_credit():
    talk("Sharma se 12 maggi aur 10 parle g aaye 1680 baaki", "haan")
    assert sup("Sharma")["balance"] == 2200 + 1680
    assert next(p for p in ledger.list_products() if p["name"] == "Parle-G")["stock"] == 50


def test_a_bill_with_no_goods_named_and_a_due_date():
    r = talk("Gupta ka 5000 ka maal aaya udhaar, 15 din mein dena hai")
    assert r["state"] == "sup_confirm" and r["pending"]["due"]
    talk("haan")
    assert sup("Gupta")["balance"] == 6150


def test_paying_a_supplier():
    r = talk("Sharma ko 2000 diye")
    assert r["state"] == "sup_confirm" and "₹2,200" in r["reply"]["text"] and "₹200" in r["reply"]["text"]
    talk("haan")
    assert sup("Sharma")["balance"] == 200


def test_a_new_supplier_from_the_sentence_and_by_name():
    r = talk("Verma Traders se 10 maggi aaye 1400 baaki")
    assert "नया सप्लायर" in r["reply"]["text"] and r["pending"]["new"]
    talk("haan")
    assert sup("Verma")["balance"] == 1400
    talk("naya supplier Mehta Agency 9876543210")
    m = sup("Mehta")
    assert m["phone"] == "9876543210" and m["balance"] == 0


def test_questions():
    assert "₹2,200" in talk("Sharma ka kitna dena hai?")["reply"]["text"]
    r = talk("suppliers ko kitna dena hai?")
    assert "₹3,350" in r["reply"]["text"] and "Gupta" in r["reply"]["text"]
    assert "₹3,350" in talk("kisko kitna dena hai")["reply"]["text"]


def test_cancel_and_a_new_sentence_while_waiting():
    talk("Sharma ko 2000 diye", "nahi")
    assert sup("Sharma")["balance"] == 2200
    r = talk("Sharma ko 2000 diye", "Ramesh ko 50 udhaar")
    assert r["state"] == "confirm" and "Ramesh" in r["reply"]["text"]
    assert sup("Sharma")["balance"] == 2200


@pytest.mark.parametrize("lang,said,yes,owe", [
    ("en", "12 Maggi came from Sharma Traders, 1680 on credit", "yes", 3880),
    ("mr", "Sharma kadun 12 Maggi aale, 1680 baaki", "हो", 3880),
    ("hi", "Sharma से बारह मैगी आई सोलह सौ अस्सी रुपये बाकी", "हाँ", 3880),
    ("ta", "Sharma ko 500 diye", "ஆம்", 1700),
    ("bn", "Sharma ko 500 diye", "হ্যাঁ", 1700),
])
def test_in_every_language(lang, said, yes, owe):
    r = talk(said, lang=lang)
    assert r["state"] == "sup_confirm" and r["reply"]["lang"] == lang
    talk(yes, lang=lang)
    assert sup("Sharma")["balance"] == owe


def test_customers_and_plain_stock_are_untouched():
    assert talk("Ramesh ko 200 diye")["state"] == "confirm"
    dialog.reset_sessions()
    assert talk("maggi 12 aaye")["state"] == "stock_confirm"


def test_goods_from_a_supplier_tick_the_shopping_list():
    kharid.get_list()
    talk("Sharma se 12 maggi aaye 1680 baaki", "haan")
    assert next(i for i in kharid.get_list() if "Maggi" in i["name"])["bought"]


def test_closing_mentions_suppliers():
    talk("Sharma ko 500 diye", "haan")
    d = closing.day_summary()
    assert d["suppliers"]["paid_today"] == 500 and d["suppliers"]["owe_total"] == 2850
    assert d["suppliers"]["due"][0]["name"] == "Gupta Wholesale"
    txt = closing.render_summary(d, "hi")
    assert "सप्लायर: आज ₹500 दिए" in txt and "Gupta Wholesale" in txt and "तारीख निकल गई" in txt


def test_undo_and_append_only():
    sid = sup("Sharma")["id"]
    e = supplier.add_entry(sid, "paid", 200)
    assert sup("Sharma")["balance"] == 2000
    supplier.undo(e["id"])
    assert sup("Sharma")["balance"] == 2200
    with pytest.raises(ValueError):
        supplier.undo(e["id"])
    with pytest.raises(Exception):
        with ledger._lock:
            ledger.db().execute("DELETE FROM supplier_entries WHERE id = ?", (e["id"],))
            ledger.db().commit()
    ledger.db().rollback()


def test_the_screen():
    c = client()
    c.post("/api/auth/demo")
    d = c.get("/api/suppliers").json()
    assert d["total"] == 3350 and [x["name"] for x in d["due"]] == ["Gupta Wholesale"]
    new = c.post("/api/suppliers", json={"name": "Verma Traders", "phone": "98765 43210", "upi": "verma@upi"}).json()
    assert new["phone"] == "9876543210"
    sid = new["id"]
    c.post(f"/api/suppliers/{sid}/entries", json={"type": "goods", "amount": 900, "due_date": "2026-12-20"})
    c.post(f"/api/suppliers/{sid}/entries", json={"type": "paid", "amount": 400})
    one = c.get(f"/api/suppliers/{sid}").json()
    assert one["supplier"]["balance"] == 500 and len(one["entries"]) == 2
    eid = one["entries"][0]["id"]
    assert c.post(f"/api/suppliers/entries/{eid}/undo").json()["balance"] == 900
    assert c.post(f"/api/suppliers/entries/{eid}/undo").status_code == 409
    assert c.patch(f"/api/suppliers/{sid}", json={"upi": "verma2@upi"}).json()["upi"] == "verma2@upi"
    assert c.post(f"/api/suppliers/{sid}/entries", json={"type": "gift", "amount": 1}).status_code == 422
    assert c.get("/api/suppliers/9999").status_code == 404


@pytest.mark.parametrize("heard,owe,qty", [
    ("वर्मा ट्रेडर्स से 12 मई आए 1680 का बिल 1000 दिए", 680, 12),     # Maggi heard as मई (May): not a due date
    ("शर्मा ट्रेडर्स से पारा मैगी आए 1680 का बिल 1000 दिए", 680, 12),  # बारह heard as पारा
    ("शर्मा का दुम 12 मॅगी आले 16 सो अस्सी बाकी", 1680, 12),            # कडून heard as "का दुम", सौ as सो
    ("Sharma kadun 12 Maggi aale, सोळाशे ऐंशी बाकी", 1680, 12),         # Marathi 1680 in words
])
def test_what_the_phone_mishears(heard, owe, qty):
    r = talk(heard)
    assert r["state"] == "sup_confirm", r["reply"]["text"]
    pend = r["pending"]
    assert pend["owe"] == owe and pend["due"] is None and pend["lines"][0]["qty"] == qty


def test_goods_without_an_amount_ask_for_the_bill():
    r = talk("Sharma se 12 maggi aaye")
    assert r["state"] == "sup_confirm" and r["pending"]["ask_bill"] and "बिल कितने का" in r["reply"]["text"]
    r = talk("1680 ka bill 1000 diye")
    assert r["pending"]["owe"] == 680 and not r["pending"]["ask_bill"]
    talk("haan")
    assert sup("Sharma")["balance"] == 2880


def test_only_the_goods_when_there_is_no_bill():
    talk("Sharma se 12 maggi aaye", "haan")
    assert sup("Sharma")["balance"] == 2200 and maggi()["stock"] == 16


def test_a_half_heard_bill_is_corrected_on_the_card():
    r = talk("शर्मा का दो 12 मॅगी आले. ऐशी बाकी.", lang="mr")     # the phone dropped "सोळाशे"
    assert r["pending"]["bill"] == 80
    r = talk("नाही, सोळाशे ऐंशी बाकी", lang="mr")
    assert r["state"] == "sup_confirm" and r["pending"]["bill"] == 1680
    talk("हो", lang="mr")
    assert sup("Sharma")["balance"] == 2200 + 1680


def test_a_payment_amount_is_corrected_and_a_customer_starts_fresh():
    talk("Sharma ko 2000 diye", "nahi 700", "haan")
    assert sup("Sharma")["balance"] == 1500
    r = talk("Sharma se 12 maggi aaye", "Ramesh ko 50 udhaar")
    assert r["state"] == "confirm" and "Ramesh" in r["reply"]["text"]
    assert sup("Sharma")["balance"] == 1500


# seen on a phone: a bare "कब तक" after asking about a supplier got "आवाज़ साफ़ नहीं आई"
def test_kab_tak_after_a_supplier_answers_for_that_supplier():
    talk("Verma Traders se 10 maggi aaye 500 ka bill")
    talk("haan")
    r = talk("कब तक")
    assert "Verma" in r["reply"]["text"] and "कोई तारीख तय नहीं" in r["reply"]["text"]
    assert "Sharma" in talk("शर्मा को कब तक देना है")["reply"]["text"]       # "कब" with a name is a question too


def test_kab_tak_after_a_customer_entry_is_not_about_the_supplier():
    talk("Sharma ka kitna dena hai")
    talk("रमेश को 50 उधार", "हाँ", "नहीं")
    assert "Sharma" not in talk("कब तक")["reply"]["text"]
