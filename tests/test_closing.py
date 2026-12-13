"""'Dukaan band': the closing summary reads the day's ledger, bills and stock, and writes nothing."""
import os
import tempfile
from datetime import date, timedelta

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""
os.environ["OTP_MODE"] = "demo"
os.environ["DEMO_MODE"] = "true"

import pytest  # noqa: E402

from app import closing, dialog, ledger  # noqa: E402
from tests.test_accounts import _wipe_real_shops, client, sign_up  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    dialog.reset_sessions()
    yield
    _wipe_real_shops()


def talk(*lines, sid="c", lang="hi"):
    r = None
    for line in lines:
        r = dialog.handle(sid, line, reply_lang=lang)
    return r


@pytest.mark.parametrize("text,yes", [
    ("dukaan band", True), ("dukan band karo", True), ("aaj ka hisaab", True), ("दुकान बंद", True),
    ("आज का हिसाब बताओ", True), ("kadai moodu", True), ("আজকের হিসাব", True), ("आजचा हिशोब", True),
    ("close the day", True), ("Anup ka hisaab", False), ("Anup ko 200 udhaar", False), ("band karo", False),
])
def test_close_words(text, yes):
    assert closing.is_close_request(text) is yes


def test_summary_counts_today_and_writes_nothing():
    talk("Anup ko 200 ka udhaar", "haan", "nahi")
    talk("Ramesh ne 100 diye", "haan", "nahi")
    talk("maggi 2 packet 28", "bas", "upi", "haan")
    n = len(ledger.list_entries(limit=500))
    r = talk("dukaan band")
    d = r["action"]["summary"]
    assert d["given"] == 200 and d["received"] == 100 and d["sales"]["upi"] == 28 and d["sales"]["bills"] == 1
    assert "₹200" in r["action"]["text"] and "Maggi" in r["action"]["text"]
    assert len(r["reply"]["text"]) < len(r["action"]["text"])          # the chat line is short, the card has the rest
    assert len(ledger.list_entries(limit=500)) == n            # reading only


def test_oldest_unpaid_is_first_in_first_out():
    # Anup: ₹600 udhaar long ago, ₹150 paid -> the old udhaar is still partly open
    anup = 3
    days = closing.oldest_unpaid_days(anup)
    first = min(e["created_at"] for e in ledger.list_entries(anup) if e["type"] == "credit_given")
    assert days == (date.today() - date.fromisoformat(first[:10])).days
    talk("Anup ne 450 diye", "haan", "nahi")                   # clears it all
    assert closing.oldest_unpaid_days(anup) == 0
    assert closing.oldest_unpaid_days(anup, date.today() + timedelta(days=5)) == 0


def test_offer_reminders_for_the_oldest_dues():
    r = talk("dukaan band")
    ids = [o["id"] for o in r["action"]["summary"]["overdue"]]
    assert r["state"] == "offer_remind" and len(ids) == 3 and r["pending"]["kind"] == "offer_remind"
    r = talk("yaad dilao")
    assert r["action"] == {"type": "remind_list", "customer_ids": ids}


@pytest.mark.parametrize("answer", ["okay", "theek hai", "haan", "ओके", "dukaan band karo", "சரி"])
def test_okay_closes_the_shop(answer):
    talk("dukaan band")
    r = talk(answer)
    assert r["action"] == {"type": "shop_close"} and r["state"] == "idle"


def test_nahi_keeps_the_shop_open_and_lists_the_day():
    talk("Anup ko 200 ka udhaar", "haan", "nahi", "chai ka kharcha 50", "haan")
    r = talk("dukaan band")
    tx = r["action"]["summary"]["transactions"]
    assert [t["kind"] for t in tx] == ["credit_given", "expense"] and tx[0]["who"] == "Anup"
    r = talk("nahi")
    assert r["state"] == "idle" and r["action"] is None and "खुली" in r["reply"]["text"]


def test_send_summary_to_own_whatsapp_and_new_sentence_after_offer():
    r = talk("dukaan band", "mujhe whatsapp karo")
    assert r["action"]["type"] == "whatsapp_self" and "api.whatsapp.com/send" in r["action"]["whatsapp_url"]
    assert r["state"] == "offer_remind"                          # "okay" can still close the shop after
    talk("nahi")
    talk("dukaan band")
    r = talk("Anup ko 50 ka udhaar")                           # the offer is dropped, the entry goes on
    assert r["state"] == "confirm"


@pytest.mark.parametrize("lang,word", [("en", "Today's accounts"), ("ta", "இன்றைய கணக்கு"),
                                       ("mr", "आजचा हिशोब"), ("bn", "আজকের হিসাব")])
def test_summary_in_shop_language(lang, word):
    r = talk("dukaan band", lang=lang)
    assert word in r["action"]["text"]                                  # the full summary (WhatsApp, card)
    assert r["reply"]["text"] == closing.headline(r["action"]["summary"], lang) + " " + closing.ask_line(r["action"]["summary"], lang)


def test_customer_hisaab_question():
    assert "₹450" in talk("Anup ka hisaab")["reply"]["text"]


def test_day_close_api_is_per_shop():
    a = client()
    a.post("/api/auth/demo")
    assert a.get("/api/day-close").json()["summary"]["customers_owing"] == 5
    b = client()
    assert sign_up(b, "9876500055").status_code == 200
    d = b.get("/api/day-close?lang=en").json()
    assert d["summary"]["customers_owing"] == 0 and d["summary"]["overdue"] == [] and "Today's accounts" in d["text"]
    assert "phone=919876500055" in d["self"]["whatsapp_url"]   # a real shop's summary goes to its own number


def test_close_request_during_an_open_entry_asks_about_it_first():
    r = talk("Kavya mandir gali ko 300 udhaar", "haan", "nahi", "Kavya school wali ko 200 udhaar")
    assert r["state"] == "choose_customer"
    r = talk("dukaan band")
    assert r["state"] == "choose_customer" and "Kavya (mandir gali)" in r["reply"]["text"]   # not cancelled
    r = talk("nayi", "haan", "dukaan band")                    # the receipt question is skipped, summary comes
    assert r["action"]["type"] == "day_close"
    talk("cancel")
    r = talk("Anup ko 100 udhaar", "dukaan band")
    assert r["state"] == "confirm" and r["pending"]["entry"]["amount"] == 100
    r = talk("maggi 2 packet 28", sid="b2")
    r = talk("dukaan band", sid="b2")
    assert r["state"] == "bill" and len(r["pending"]["lines"]) == 1


# ------------------------------------------------------------------ closing card v2
def _totals():
    return closing.day_summary()["totals"]


def test_cash_upi_udhaar_kept_apart_and_nothing_counts_twice():
    before = _totals()
    pid = ledger.list_products()[0]["id"]
    ledger.save_bill([{"product_id": pid, "name": "x", "qty": 1, "unit": "packet", "amount": 100}], 100, "cash")
    ledger.save_bill([{"product_id": None, "name": "chai patti", "qty": None, "unit": None, "amount": 60}], 60, "upi")
    ledger.save_bill([{"product_id": None, "name": "atta", "qty": None, "unit": None, "amount": 300}], 100, "cash",
                     customer_id=3)                                        # ₹100 paid, ₹200 on khata
    gone = ledger.save_bill([{"product_id": None, "name": "oil", "qty": None, "unit": None, "amount": 500}], 500, "cash")
    ledger.void_bill(gone["id"])                                           # cancelled: counts nowhere
    talk("Ramesh ko 50 ka udhaar", "haan", "nahi")                         # udhaar sale without a bill
    talk("Anup ne 70 diye", "haan", "nahi")                                # old udhaar coming in: not a sale
    talk("Anu tailor ne 30 UPI se diye", "haan", "nahi")
    talk("chai ka kharcha 40", "haan")
    ledger.add_stock(pid, 10, cost=90)                                     # stock bought: not a sale, not an expense
    t = _totals()
    d = {k: round(t[k] - before[k], 2) for k in ("sales", "cash", "upi", "udhaar", "collected", "collected_cash",
                                                 "collected_upi", "expenses", "count")}
    assert d["cash"] == 200 and d["upi"] == 60 and d["udhaar"] == 250
    assert d["sales"] == d["cash"] + d["upi"] + d["udhaar"] == 510
    assert d["collected"] == 100 and d["collected_cash"] == 70 and d["collected_upi"] == 30
    assert d["expenses"] == 40
    assert d["count"] == 3 + 1 + 2 + 1 + 1                                 # 3 bills, udhaar, 2 payments, expense, stock in
    assert t["profit"] is None                                             # no cost data yet: never invented


def test_entry_list_shows_a_bill_once_with_its_items_and_method():
    ledger.save_bill([{"product_id": None, "name": "sabun", "qty": 2, "unit": "piece", "amount": 80},
                      {"product_id": None, "name": "biscuit", "qty": None, "unit": None, "amount": 20}], 0, None,
                     customer_id=3)
    tx = closing.transactions()
    bills = [r for r in tx if r["kind"] == "bill" and r["amount"] == 100 and r["method"] == "udhaar"]
    assert len(bills) == 1 and [i["name"] for i in bills[-1]["items"]] == ["sabun", "biscuit"]
    assert not any(r["kind"] == "credit_given" and r["amount"] == 100 and r["at"] >= bills[-1]["at"] for r in tx)
    assert all(len(r["at"]) >= 16 for r in tx)                              # date and time on every row


def test_okay_twice_saves_one_closing_and_history_keeps_it():
    c = client()
    assert sign_up(c, "9876500071").status_code == 200
    first = c.post("/api/shop/close").json()
    assert first["result"] == "logged_out" and first["closing"]["repeat"] is False
    shop = ledger._one("SELECT shop_id FROM day_closings WHERE id = ?", (first["closing"]["id"],))[0]
    ledger.CURRENT_SHOP.set(shop)
    try:
        rec = closing.record_closing()                                      # the double tap
    finally:
        ledger.CURRENT_SHOP.set(ledger.DEMO_SHOP_ID)
    assert rec["repeat"] is True and rec["id"] == first["closing"]["id"]


def test_closing_history_lists_past_days():
    ledger.CURRENT_SHOP.set(ledger.DEMO_SHOP_ID)
    n = len(closing.list_closings(365))
    closing.record_closing.__globals__["DOUBLE_TAP_SECONDS"] = 0
    try:
        closing.record_closing()
    finally:
        closing.record_closing.__globals__["DOUBLE_TAP_SECONDS"] = 120
    h = closing.list_closings(365)
    assert len(h) == n + 1 and "sales" in h[0]["figures"] and h[0]["day"] == closing.today_ist().isoformat()


# ------------------------------------------------------------------ day stock report
def _row(st, label_part):
    return next(r for r in st["rows"] if label_part in r["label"])


def test_stock_table_morning_plus_in_minus_sold_is_left():
    maggi = next(p for p in ledger.list_products() if "Maggi" in p["label"])
    morning = ledger.stock_of(maggi["id"])
    ledger.add_stock(maggi["id"], 10)
    ledger.save_bill([{"product_id": maggi["id"], "name": "Maggi", "qty": 8, "unit": "packet", "amount": 112}], 112, "cash")
    gone = ledger.save_bill([{"product_id": maggi["id"], "name": "Maggi", "qty": 1, "unit": "packet", "amount": 14}], 14, "cash")
    ledger.void_bill(gone["id"])                                           # cancelled bill: not sold
    ledger.add_stock(maggi["id"], -1, note="kharab", kind="adjust")
    st = closing.day_summary()["stock"]
    r = _row(st, "Maggi")
    assert (r["opening"], r["in"], r["sold"], r["adjust"]) == (morning, 10, 8, -1)
    assert r["closing"] == morning + 10 - 8 - 1 == ledger.stock_of(maggi["id"])
    assert r["revenue"] == 112 and st["top"][0]["label"] == r["label"]
    assert st["rows"][0]["label"] == r["label"]                            # sold items come first


def test_sales_without_an_item_are_not_guessed_into_stock():
    before = {r["id"]: r["sold"] for r in closing.stock_day()["rows"]}
    ledger.save_bill([{"product_id": None, "name": "kuch saaman", "qty": None, "unit": None, "amount": 60}], 60, "cash")
    talk("100 ka saman becha cash", "haan")
    st = closing.stock_day()
    assert all(r["sold"] == before[r["id"]] for r in st["rows"])
    assert st["unlinked"]["count"] >= 2 and "kuch saaman" in st["unlinked"]["names"]


def test_never_counted_stock_is_unknown_not_zero():
    p = ledger.create_product("namkeen", "Haldiram Bhujia", "packet")    # added, never counted
    r = _row(closing.stock_day(), "Haldiram")
    assert r["opening"] is None and r["closing"] is None and r["status"] == "unknown"


def test_finished_and_low_items_are_flagged():
    p = next(p for p in ledger.list_products() if "Parle" in p["label"])
    ledger.add_stock(p["id"], -ledger.stock_of(p["id"]), kind="adjust", note="count")
    st = closing.stock_day()
    assert p["label"] in st["out"] and _row(st, "Parle")["status"] == "out"


def test_low_and_finished_stock_is_spoken_with_what_is_left():
    p = next(p for p in ledger.list_products() if "Parle" in p["label"])
    ledger.add_stock(p["id"], -ledger.stock_of(p["id"]), kind="adjust", note="count")
    r = talk("dukaan band")
    assert "माल कम है" in r["reply"]["speak"] and "Maggi" in r["reply"]["speak"] and "बचा" in r["reply"]["speak"]
    assert "Parle-G खत्म हो गया है" in r["reply"]["speak"]
    assert r["reply"]["speak"].index("माल कम है") < r["reply"]["speak"].index("सबसे पुराना बाकी")   # before the dues


def test_stock_in_is_spoken_without_signs():
    r = talk("maggi 10 packet aaye")
    assert "+10" in r["reply"]["text"] and "→" in r["reply"]["text"]           # the screen keeps the short form
    assert "+" not in r["reply"]["speak"] and "→" not in r["reply"]["speak"]
    assert "अब कुल" in r["reply"]["speak"]


def test_plain_udhaar_is_not_flagged_as_a_sale_without_an_item():
    before = closing.stock_day()["unlinked"]["count"]
    talk("Ramesh ko 50 ka udhaar", "haan", "nahi")
    assert closing.stock_day()["unlinked"]["count"] == before
