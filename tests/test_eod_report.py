"""End-of-day WhatsApp report: bold section headings, only sections with something in them, every language."""
import re
from urllib.parse import parse_qs, urlparse

import pytest

from app import closing, dialog, ledger


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def day(*said, lang="hi"):
    for s in said:
        dialog.handle("eod", s, reply_lang=lang)
    return closing.day_summary()


BUSY = ("रमेश को 50 उधार", "हाँ", "नहीं", "अनूप ने 100 दिए", "हाँ", "नहीं",
        "2 maggi 1 parle g", "28", "10", "बस", "नकद", "हाँ", "चाय 50 खर्चा", "हाँ")


@pytest.mark.parametrize("lang", ["hi", "en", "mr", "ta", "bn"])
def test_busy_day_has_every_section(lang):
    t = closing.report_text(day(*BUSY), lang)
    r = closing.REPORT[lang]
    for key in ("sales", "khata", "exp", "oldest", "sup", "low", "buy"):
        assert f"*{r[key]}" in t, (lang, key)
    assert "₹88" in t and "₹50" in t and "₹100" in t and r["sign"] in t
    assert "\n\n\n" not in t and "{" not in t                     # no empty section, no unfilled template


def test_quiet_day_is_short_and_has_no_sales_line():
    t = closing.report_text(closing.day_summary(), "hi")
    assert closing.REPORT["hi"]["quiet"] in t and "*बिक्री" not in t and "*खर्च" not in t
    assert "आज," not in t.split("\n")[1]                         # the date line shows the weekday, not "आज"


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_telugu_kannada_screens_get_english(lang):
    assert closing.report_text(closing.day_summary(), lang).split("\n")[1].startswith("Today's hisaab")


def test_bought_items_leave_the_buy_list():
    from app import kharid
    first = kharid.get_list()[0]
    kharid.mark_bought(first["id"], True)
    t = closing.report_text(closing.day_summary(), "en")
    assert first["name"] not in t.split("*To buy tomorrow*")[1]


def test_whatsapp_self_message_is_the_report_and_keeps_emoji():
    s = closing.self_whatsapp(day(*BUSY), "hi")
    q = parse_qs(urlparse(s["whatsapp_url"]).query)
    assert s["whatsapp_url"].startswith("https://api.whatsapp.com/send?") and q["text"][0] == s["message"]
    assert "🧾" in q["text"][0] and "💰" in q["text"][0]
    assert "phone" not in q                                        # the demo shop has no number: WhatsApp asks whom


def test_said_by_voice():
    dialog.handle("v", "dukaan band", reply_lang="hi")
    r = dialog.handle("v", "mujhe whatsapp karo", reply_lang="hi")
    assert r["action"]["type"] == "whatsapp_self" and "*" in r["action"]["message"]
