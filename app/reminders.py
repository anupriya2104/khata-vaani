"""Polite payment reminders in each customer's language, sent by the shopkeeper.

Each reminder carries the shop's UPI ID and a link to a small pay page with the UPI QR code and the
amount filled in. On a phone, the app can also share the QR image itself to WhatsApp (share sheet).
We never auto-send: the WhatsApp Business API and SMS (DLT registration) are out of scope.
"""
from __future__ import annotations

import contextvars
import os
from urllib.parse import quote

from . import accounts, ledger
from .replies import money

# set per request by the web layer, so pay links point at the address the shop actually uses
BASE_URL: contextvars.ContextVar[str] = contextvars.ContextVar("base_url", default="")

TEMPLATES = {
    "hi": "नमस्ते {name} जी 🙏\n{shop} में आपके खाते में {bal} बाकी है।\nसुविधा हो तो जल्द चुका दीजिए। धन्यवाद!",
    "en": "Namaste {name} ji 🙏\nYour balance at {shop} is {bal}.\nPlease clear it when convenient. Thank you!",
    "ta": "வணக்கம் {name} 🙏\n{shop} கடையில் உங்கள் கணக்கில் {bal} மீதி உள்ளது.\nவசதிப்படும்போது செலுத்துங்கள். நன்றி!",
    "mr": "नमस्कार {name} 🙏\n{shop} मध्ये तुमच्या खात्यावर {bal} बाकी आहे.\nसोयीनुसार लवकर भरावे ही विनंती. धन्यवाद!",
    "bn": "নমস্কার {name} 🙏\n{shop}-এ আপনার খাতায় {bal} বাকি আছে।\nসুবিধামতো মিটিয়ে দেবেন। ধন্যবাদ!",
}
PAY_LINE = {
    "hi": "UPI: {upi}\nQR से भुगतान: {link}",
    "en": "UPI: {upi}\nPay by QR: {link}",
    "ta": "UPI: {upi}\nQR மூலம் செலுத்த: {link}",
    "mr": "UPI: {upi}\nQR ने पेमेंट: {link}",
    "bn": "UPI: {upi}\nQR দিয়ে পেমেন্ট: {link}",
}


def current_shop() -> dict:
    return accounts.get_shop(ledger.shop_id()) or {}


def shop_name() -> str:
    return current_shop().get("shop_name") or os.environ.get("SHOP_NAME", "").strip() or "Apna Kirana Store"


def base_url() -> str:
    return os.environ.get("PUBLIC_BASE_URL", "").strip() or BASE_URL.get() or "http://localhost:3000"


def draft(c: dict) -> dict:
    lang = c.get("lang") if c.get("lang") in TEMPLATES else "hi"
    shop = current_shop()
    msg = TEMPLATES[lang].format(name=c["name"], shop=shop.get("shop_name") or shop_name(),
                                 bal=money(c["balance"], lang))
    pay_url = None
    if shop.get("upi_id") and c["balance"] > 0:
        pay_url = accounts.pay_link(c, shop, base_url())
        msg += "\n\n" + PAY_LINE[lang].format(upi=shop["upi_id"], link=pay_url)
    phone = c.get("phone")
    link = f"https://wa.me/91{phone}?text={quote(msg)}" if phone else f"https://wa.me/?text={quote(msg)}"
    return {"customer_id": c["id"], "label": c["label"], "balance": c["balance"], "lang": lang, "phone": phone,
            "message": msg, "whatsapp_url": link, "upi_id": shop.get("upi_id"), "pay_url": pay_url,
            "qr_url": f"/api/customers/{c['id']}/qr.png" if pay_url else None}


def all_drafts() -> list[dict]:
    return [draft(c) for c in ledger.list_customers() if c["balance"] > 0]
