"""Polite payment reminders in each customer's language, sent by the shopkeeper via a wa.me link.

We never auto-send: the WhatsApp Business API and SMS (DLT registration) are out of scope.
"""
from __future__ import annotations

import os
from urllib.parse import quote

from . import ledger
from .replies import money

TEMPLATES = {
    "hi": "नमस्ते {name} जी 🙏\n{shop} में आपके खाते में {bal} बाकी है।\nसुविधा हो तो जल्द चुका दीजिए। धन्यवाद!",
    "en": "Namaste {name} ji 🙏\nYour balance at {shop} is {bal}.\nPlease clear it when convenient. Thank you!",
    "ta": "வணக்கம் {name} 🙏\n{shop} கடையில் உங்கள் கணக்கில் {bal} மீதி உள்ளது.\nவசதிப்படும்போது செலுத்துங்கள். நன்றி!",
    "mr": "नमस्कार {name} 🙏\n{shop} मध्ये तुमच्या खात्यावर {bal} बाकी आहे.\nसोयीनुसार लवकर भरावे ही विनंती. धन्यवाद!",
    "bn": "নমস্কার {name} 🙏\n{shop}-এ আপনার খাতায় {bal} বাকি আছে।\nসুবিধামতো মিটিয়ে দেবেন। ধন্যবাদ!",
}


def shop_name() -> str:
    return os.environ.get("SHOP_NAME", "").strip() or "Apna Kirana Store"


def draft(c: dict) -> dict:
    lang = c.get("lang") if c.get("lang") in TEMPLATES else "hi"
    msg = TEMPLATES[lang].format(name=c["name"], shop=shop_name(), bal=money(c["balance"], lang))
    phone = c.get("phone")
    link = f"https://wa.me/91{phone}?text={quote(msg)}" if phone else f"https://wa.me/?text={quote(msg)}"
    return {"customer_id": c["id"], "label": c["label"], "balance": c["balance"], "lang": lang, "phone": phone,
            "message": msg, "whatsapp_url": link}


def all_drafts() -> list[dict]:
    return [draft(c) for c in ledger.list_customers() if c["balance"] > 0]
