"""Gaps after Anu's ui27: 'remind everyone' in Hinglish / Bengali / Tamil, and a Bengali supplier payment."""
import pytest

from app import dialog, ledger


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()


@pytest.mark.parametrize("lang,text", [
    ("hi", "sabko yaad dilao"), ("hi", "sabhi ko reminder bhejo"), ("hi", "सबको याद दिलाओ"),
    ("bn", "সবাইকে রিমাইন্ডার পাঠাও"), ("ta", "எல்லாருக்கும் reminder அனுப்பு"),
    ("en", "remind everyone"), ("en", "Send reminders"),
])
def test_remind_everyone(lang, text):
    n = len(ledger.list_customers())
    r = dialog.handle("s", text, reply_lang=lang)
    assert (r.get("action") or {}).get("tab") == "remind", r["reply"]["text"]
    assert len(ledger.list_customers()) == n


@pytest.mark.parametrize("lang,text", [("bn", "শর্মাকে 500 দিলাম"), ("mr", "शर्माला 500 दिले")])
def test_paying_supplier_not_new_customer(lang, text):
    n = len(ledger.list_customers())
    r = dialog.handle("s", text, reply_lang=lang)
    assert r["state"] == "sup_confirm" and "Sharma Traders" in r["reply"]["text"]
    assert len(ledger.list_customers()) == n


@pytest.mark.parametrize("lang,text", [("hi", "Ramesh ko 50 udhaar"), ("bn", "রমেশকে 50 টাকা বাকি"),
                                       ("hi", "sabka total kitna hai"), ("hi", "Ramesh ko remind karo")])
def test_neighbours_unchanged(lang, text):
    r = dialog.handle("s", text, reply_lang=lang)
    assert r["state"] in ("confirm", "idle", "ask_field") and "Sharma" not in r["reply"]["text"]
