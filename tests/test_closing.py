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
    assert "₹200" in r["reply"]["text"] and "Maggi" in r["reply"]["text"]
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
    assert r["action"]["type"] == "whatsapp_self" and "wa.me" in r["action"]["whatsapp_url"]
    assert r["state"] == "offer_remind"                          # "okay" can still close the shop after
    talk("nahi")
    talk("dukaan band")
    r = talk("Anup ko 50 ka udhaar")                           # the offer is dropped, the entry goes on
    assert r["state"] == "confirm"


@pytest.mark.parametrize("lang,word", [("en", "Today's hisaab"), ("ta", "இன்றைய கணக்கு"),
                                       ("mr", "आजचा हिशोब"), ("bn", "আজকের হিসাব")])
def test_summary_in_shop_language(lang, word):
    assert word in talk("dukaan band", lang=lang)["reply"]["text"]


def test_customer_hisaab_question():
    assert "₹450" in talk("Anup ka hisaab")["reply"]["text"]


def test_day_close_api_is_per_shop():
    a = client()
    a.post("/api/auth/demo")
    assert a.get("/api/day-close").json()["summary"]["customers_owing"] == 5
    b = client()
    assert sign_up(b, "9876500055").status_code == 200
    d = b.get("/api/day-close?lang=en").json()
    assert d["summary"]["customers_owing"] == 0 and d["summary"]["overdue"] == [] and "Today's hisaab" in d["text"]
    assert "wa.me/919876500055" in d["self"]["whatsapp_url"]   # a real shop's summary goes to its own number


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
