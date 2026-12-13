"""13 Dec 1 pm phone test: 'Starter salt' (Tata salt misheard), 'send this bill on WhatsApp'."""
import pytest

from app import dialog, ledger


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()


@pytest.mark.parametrize("text", ["Starter salt two packets", "data salt two packets", "tatha salt 2 packet"])
def test_misheard_brand_next_to_its_kind(text):
    dialog.handle("b", "new bill", "en", "en")
    dialog.handle("b", text, "en", "en")
    lines = dialog.get_session("b").bill["lines"]
    assert lines and lines[0]["name"].startswith("Tata Salt") and lines[0]["qty"] == 2


def test_a_plain_kind_still_asks_which():
    r = dialog.handle("b", "two packets of salt", "en", "en")
    assert r["state"] == "bill_choose"


@pytest.mark.parametrize("text,lang", [("Send this bill on WhatsApp", "en"), ("send bill on whatsapp", "en"),
                                       ("ये बिल व्हाट्सएप पर भेजो", "hi"), ("bill whatsapp pe bhejo", "hi")])
def test_send_on_whatsapp_says_where_the_button_is(text, lang):
    r = dialog.handle("w", text, lang, lang)
    assert "WhatsApp" in r["reply"]["text"] and "account" not in r["reply"]["text"].lower()
    assert "खाता नहीं" not in r["reply"]["text"]


def test_reminder_on_whatsapp_still_makes_the_reminder():
    r = dialog.handle("w", "Ramesh ko reminder bhejo", "en", "en")
    assert "Reminder" in r["reply"]["text"]
