"""Polite payment reminders in each customer's language, sent by the shopkeeper.

Each reminder carries the shop's UPI ID and a link to a small pay page with the UPI QR code and the
amount filled in. On a phone, the app can also share the QR image itself to WhatsApp (share sheet).
We never auto-send: the WhatsApp Business API and SMS (DLT registration) are out of scope.
"""
from __future__ import annotations

import contextvars
import os
from urllib.parse import quote

from . import accounts, dates, ledger, vaada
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


# The customer's own promise, said back politely. Their promise record is never put in a message.
PROMISE_LINE = {
    "due_today": {
        "hi": "आज {amount} देने की बात हुई थी।", "en": "As agreed, {amount} is due today.",
        "ta": "இன்று {amount} தருவதாக சொன்னீர்கள்.", "mr": "आज {amount} देण्याचे ठरले होते.",
        "bn": "আজ {amount} দেওয়ার কথা ছিল।",
    },
    "missed": {
        "hi": "{date} तक {amount} देने की बात हुई थी, वह अभी बाकी है।", "en": "{amount} was due by {date} as agreed; it is still pending.",
        "ta": "{date} க்குள் {amount} தருவதாக சொன்னீர்கள், இன்னும் வரவில்லை.",
        "mr": "{date} पर्यंत {amount} देण्याचे ठरले होते, ते अजून बाकी आहे.",
        "bn": "{date}-এর মধ্যে {amount} দেওয়ার কথা ছিল, এখনও বাকি আছে।",
    },
    "open": {
        "hi": "जैसा तय हुआ, {date} तक {amount}।", "en": "As agreed: {amount} by {date}.",
        "ta": "பேசியபடி {date} க்குள் {amount}.", "mr": "ठरल्याप्रमाणे {date} पर्यंत {amount}.",
        "bn": "কথামতো {date}-এর মধ্যে {amount}।",
    },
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
    promise = vaada.active(c["id"]) if c["balance"] > 0 else None
    if promise:
        due_left = min(promise["amount"] - promise["paid_total"], c["balance"])
        if due_left > 0:
            line = PROMISE_LINE[promise["status"] if promise["status"] in PROMISE_LINE else "open"][lang].format(
                amount=money(due_left, lang), date=dates.show(promise["due_date"], lang))
            lines = msg.split("\n")
            lines.insert(2, line)          # after the balance, before the polite request
            msg = "\n".join(lines)
        else:
            promise = None
    pay_url = None
    if shop.get("upi_id") and c["balance"] > 0:
        pay_url = accounts.pay_link(c, shop, base_url())
        msg += "\n\n" + PAY_LINE[lang].format(upi=shop["upi_id"], link=pay_url)
    phone = c.get("phone")
    link = f"https://wa.me/91{phone}?text={quote(msg)}" if phone else f"https://wa.me/?text={quote(msg)}"
    return {"customer_id": c["id"], "label": c["label"], "balance": c["balance"], "lang": lang, "phone": phone,
            "message": msg, "whatsapp_url": link, "upi_id": shop.get("upi_id"), "pay_url": pay_url,
            "qr_url": f"/api/customers/{c['id']}/qr.png" if pay_url else None,
            "promise": {"id": promise["id"], "amount": promise["amount"], "due": promise["due_date"],
                        "status": promise["status"], "paid": promise["paid_total"]} if promise else None}


PROMISE_ORDER = {"due_today": 0, "missed": 1, "open": 2}


def all_drafts() -> list[dict]:
    """Promises due today come first, then missed promises, then everyone else by balance."""
    out = [draft(c) for c in ledger.list_customers() if c["balance"] > 0]
    return sorted(out, key=lambda d: (PROMISE_ORDER.get((d["promise"] or {}).get("status"), 3), -d["balance"]))
