"""The customer's own hisaab: a private link, receipts on WhatsApp, and "sahi hai / galat hai".

Disputes ("maine itna nahi liya tha") are the biggest pain of a paper khata, because only the shopkeeper
can see it. Here every customer gets one unguessable link to a read-only page of their own entries.
Under each entry they can press "Sahi hai" or "Galat hai" (with an optional line). Nothing in the ledger
changes because of a customer: a "galat" only raises a question ("sawal") for the shopkeeper, who then
keeps the entry, cancels it, or corrects the amount. Feedback and resolutions are append-only rows.

Privacy: the page shows the shop name, the customer's first name, their entries and balance. No phone
numbers, no other customers. The shopkeeper can turn a link off; a new one is made when it is turned on.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from urllib.parse import quote

from . import accounts, ledger
from .replies import money

TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]{16,48}")
MAX_NOTE = 200
MAX_PER_ENTRY = 6          # a customer may change their mind a few times, not spam
MAX_PER_DAY = 60           # per link
PAGE_ENTRIES = 20
LANGS = ("hi", "en", "ta", "mr", "bn")


# ------------------------------------------------------------------ links (shopkeeper side)
def _active(cid: int, sid: int | None = None) -> str | None:
    r = ledger._one("""SELECT token FROM hisaab_links WHERE shop_id = ? AND customer_id = ? AND revoked_at IS NULL
                       ORDER BY created_at DESC LIMIT 1""", (sid or ledger.shop_id(), cid))
    return r[0] if r else None


def url(token: str, base: str) -> str:
    return f"{base.rstrip('/')}/h/{token}"


def link_for(cid: int, base: str) -> str:
    """The customer's link, made on first use and reused after that."""
    if not ledger.get_customer(cid):
        raise ValueError("no such customer")
    with ledger._lock:
        token = _active(cid)
        if not token:
            token = secrets.token_urlsafe(18)
            ledger.db().execute("INSERT INTO hisaab_links(token, shop_id, customer_id, created_at) VALUES (?,?,?,?)",
                                (token, ledger.shop_id(), cid, ledger._now()))
            ledger.db().commit()
    return url(token, base)


def status(cid: int, base: str) -> dict:
    token = _active(cid)
    ever = bool(ledger._one("SELECT 1 FROM hisaab_links WHERE shop_id = ? AND customer_id = ?", (ledger.shop_id(), cid)))
    return {"active": bool(token), "url": url(token, base) if token else None, "ever": ever}


def turn_off(cid: int) -> dict:
    if not ledger.get_customer(cid):
        raise ValueError("no such customer")
    with ledger._lock:
        ledger.db().execute("UPDATE hisaab_links SET revoked_at = ? WHERE shop_id = ? AND customer_id = ? "
                            "AND revoked_at IS NULL", (ledger._now(), ledger.shop_id(), cid))
        ledger.db().commit()
    return {"active": False, "url": None}


def turn_on(cid: int, base: str) -> dict:
    """A fresh link: whoever had the old one can no longer open it."""
    return {"active": True, "url": link_for(cid, base)}


# ------------------------------------------------------------------ receipts
RECEIPT = {
    "hi": "नमस्ते {name} जी 🙏\n{shop}\n{date}: {what}\nअब {bal_line}\n\nपूरा हिसाब देखें, सही/गलत बताएं:\n{link}",
    "en": "Namaste {name} ji 🙏\n{shop}\n{date}: {what}\nNow {bal_line}\n\nSee your full hisaab and mark it right or wrong:\n{link}",
    "ta": "வணக்கம் {name} 🙏\n{shop}\n{date}: {what}\nஇப்போது {bal_line}\n\nமுழு கணக்கைப் பாருங்கள், சரி/தவறு சொல்லுங்கள்:\n{link}",
    "mr": "नमस्कार {name} 🙏\n{shop}\n{date}: {what}\nआता {bal_line}\n\nपूर्ण हिशोब पहा, बरोबर/चूक सांगा:\n{link}",
    "bn": "নমস্কার {name} 🙏\n{shop}\n{date}: {what}\nএখন {bal_line}\n\nপুরো হিসাব দেখুন, ঠিক/ভুল জানান:\n{link}",
}
WHAT = {
    "credit_given": {"hi": "{amt} उधार लिखा", "en": "{amt} written as udhaar", "ta": "{amt} கடன் எழுதப்பட்டது",
                     "mr": "{amt} उधार लिहिले", "bn": "{amt} ধার লেখা হল"},
    "credit_received": {"hi": "{amt} जमा हुए", "en": "{amt} received", "ta": "{amt} வரவு வைக்கப்பட்டது",
                        "mr": "{amt} जमा झाले", "bn": "{amt} জমা হল"},
    "sale": {"hi": "{amt} नकद खरीद", "en": "{amt} cash purchase", "ta": "{amt} ரொக்க வாங்குதல்",
             "mr": "{amt} रोख खरेदी", "bn": "{amt} নগদ কেনা"},
}
BAL = {
    "due": {"hi": "कुल बाकी: {amt}", "en": "total due: {amt}", "ta": "மொத்த மீதி: {amt}", "mr": "एकूण बाकी: {amt}",
            "bn": "মোট বাকি: {amt}"},
    "adv": {"hi": "आपका {amt} जमा (एडवांस) है", "en": "you have {amt} in advance", "ta": "உங்கள் முன்பணம் {amt}",
            "mr": "तुमचे {amt} आगाऊ जमा आहेत", "bn": "আপনার {amt} অগ্রিম জমা"},
    "zero": {"hi": "कुछ बाकी नहीं", "en": "nothing due", "ta": "மீதி இல்லை", "mr": "काही बाकी नाही", "bn": "কিছু বাকি নেই"},
}


def first_name(c: dict) -> str:
    return (c.get("name") or "").strip().split(" ")[0] or "—"


def _bal_line(bal: float, lang: str) -> str:
    key = "due" if bal > 0 else "adv" if bal < 0 else "zero"
    return BAL[key][lang].format(amt=money(abs(bal), lang))


def receipt(entry_id: int, base: str) -> dict:
    """WhatsApp message for one entry, in the customer's language, with their hisaab link."""
    e = ledger.get_entry(entry_id)
    if not e or not e.get("customer_id") or e["type"] not in WHAT:
        raise ValueError("no receipt for this entry")
    c = ledger.get_customer(e["customer_id"])
    lang = c.get("lang") if c.get("lang") in LANGS else ("en" if c.get("lang") in ("te", "kn") else "hi")
    shop = accounts.get_shop(ledger.shop_id()) or {}
    what = WHAT[e["type"]][lang].format(amt=money(e["amount"], lang))
    if e.get("item"):
        what += f" ({e['item']})"
    link = link_for(c["id"], base)
    msg = RECEIPT[lang].format(name=first_name(c), shop=shop.get("shop_name", ""),
                               date=_date(e["created_at"]), what=what, bal_line=_bal_line(c["balance"], lang), link=link)
    phone = c.get("phone")
    wa = f"https://wa.me/91{phone}?text={quote(msg)}" if phone else f"https://wa.me/?text={quote(msg)}"
    return {"entry_id": e["id"], "customer_id": c["id"], "label": c["label"], "message": msg,
            "whatsapp_url": wa, "hisaab_url": link, "has_phone": bool(phone)}


def _date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y")
    except ValueError:
        return iso[:10]


# ------------------------------------------------------------------ the public page
def open_link(token: str) -> dict | None:
    """Token -> {shop_id, customer_id} for an active link, else None."""
    if not TOKEN_RE.fullmatch(token or ""):
        return None
    r = ledger._one("SELECT shop_id, customer_id FROM hisaab_links WHERE token = ? AND revoked_at IS NULL", (token,))
    return dict(r) if r else None


def _latest_feedback(sid: int, entry_ids: list[int]) -> dict[int, dict]:
    if not entry_ids:
        return {}
    marks = ",".join("?" * len(entry_ids))
    rows = ledger._all(f"""SELECT f.*, r.action AS resolution FROM entry_feedback f
                           LEFT JOIN feedback_resolutions r ON r.feedback_id = f.id
                           WHERE f.shop_id = ? AND f.entry_id IN ({marks}) ORDER BY f.id""", (sid, *entry_ids))
    out: dict[int, dict] = {}
    for r in rows:
        out[r["entry_id"]] = dict(r)          # later rows win: the customer's latest word counts
    return out


def page_data(token: str) -> dict | None:
    link = open_link(token)
    if not link:
        return None
    sid, cid = link["shop_id"], link["customer_id"]
    t = ledger.CURRENT_SHOP.set(sid)
    try:
        c = ledger.get_customer(cid)
        if not c:
            return None
        shop = accounts.get_shop(sid) or {}
        rows = [e for e in ledger.list_entries(cid, limit=PAGE_ENTRIES * 3) if e["type"] != "reversal"][:PAGE_ENTRIES]
        fb = _latest_feedback(sid, [e["id"] for e in rows])
        bills = {}
        for e in rows:
            if e.get("bill_id") and e["bill_id"] not in bills:
                bills[e["bill_id"]] = ledger.get_bill(e["bill_id"])
        entries = []
        for e in rows:
            f = fb.get(e["id"])
            b = bills.get(e.get("bill_id"))
            entries.append({
                "id": e["id"], "type": e["type"], "amount": e["amount"], "item": e.get("item"),
                "date": _date(e["created_at"]), "cancelled": bool(e.get("reversed_by")),
                "lines": [{"name": l["name"], "qty": l.get("qty"), "unit": l.get("unit"), "amount": l["amount"]}
                          for l in (b["lines"] if b else [])],
                "verdict": f["verdict"] if f else None, "note": f["note"] if f else None,
                "resolution": f["resolution"] if f else None,
            })
        pay = None
        if c["balance"] > 0 and shop.get("upi_id"):
            pay = accounts.pay_link(c, shop, "")
        return {"shop_name": shop.get("shop_name", ""), "is_demo": bool(shop.get("is_demo")),
                "name": first_name(c), "lang": c.get("lang") if c.get("lang") in LANGS else ("en" if c.get("lang") in ("te", "kn") else "hi"),
                "balance": c["balance"], "entries": entries, "pay_path": pay, "upi_id": shop.get("upi_id")}
    finally:
        ledger.CURRENT_SHOP.reset(t)


def give_feedback(token: str, entry_id: int, verdict: str, note: str | None = None) -> dict:
    """The customer presses Sahi hai / Galat hai. Only on their own, not-cancelled entries."""
    link = open_link(token)
    if not link:
        raise LookupError("link not found")
    if verdict not in ("ok", "wrong"):
        raise ValueError("verdict must be ok or wrong")
    sid, cid = link["shop_id"], link["customer_id"]
    note = re.sub(r"\s+", " ", (note or "")).strip()[:MAX_NOTE] or None
    t = ledger.CURRENT_SHOP.set(sid)
    try:
        e = ledger.get_entry(entry_id)
        if not e or e.get("customer_id") != cid or e["type"] == "reversal":
            raise LookupError("entry not found")
        if e.get("reversed_by"):
            raise ValueError("entry was cancelled")
        n_entry = ledger._one("SELECT COUNT(*) FROM entry_feedback WHERE shop_id = ? AND entry_id = ?", (sid, entry_id))[0]
        since = (ledger.now_ist() - timedelta(days=1)).isoformat(timespec="seconds")   # stored times are India time
        n_day = ledger._one("SELECT COUNT(*) FROM entry_feedback WHERE shop_id = ? AND customer_id = ? AND created_at > ?",
                            (sid, cid, since))[0]
        if n_entry >= MAX_PER_ENTRY or n_day >= MAX_PER_DAY:
            raise PermissionError("too many answers")
        with ledger._lock:
            cur = ledger.db().execute("""INSERT INTO entry_feedback(shop_id, entry_id, customer_id, verdict, note, created_at)
                                         VALUES (?,?,?,?,?,?)""", (sid, entry_id, cid, verdict, note, ledger._now()))
            ledger.db().commit()
        return {"id": cur.lastrowid, "entry_id": entry_id, "verdict": verdict}
    finally:
        ledger.CURRENT_SHOP.reset(t)


# ------------------------------------------------------------------ questions for the shopkeeper
def entry_marks(entry_ids: list[int]) -> dict[int, str]:
    """For the shopkeeper's lists: 'ok' (customer agreed), 'wrong' (open question), 'resolved'."""
    out = {}
    for eid, f in _latest_feedback(ledger.shop_id(), entry_ids).items():
        out[eid] = "resolved" if f["resolution"] else f["verdict"]
    return out


def open_questions() -> list[dict]:
    """Entries whose latest customer word is 'galat hai', not yet handled and not cancelled."""
    sid = ledger.shop_id()
    rows = ledger._all("""SELECT f.* FROM entry_feedback f
        WHERE f.shop_id = ? AND f.verdict = 'wrong'
          AND f.id = (SELECT MAX(g.id) FROM entry_feedback g WHERE g.shop_id = f.shop_id AND g.entry_id = f.entry_id)
          AND NOT EXISTS (SELECT 1 FROM feedback_resolutions r WHERE r.feedback_id = f.id)
          AND NOT EXISTS (SELECT 1 FROM entries x WHERE x.reverses_id = f.entry_id)
        ORDER BY f.id DESC""", (sid,))
    out = []
    for f in rows:
        e = ledger.get_entry(f["entry_id"])
        c = ledger.get_customer(f["customer_id"])
        if e and c:
            out.append({"id": f["id"], "note": f["note"], "created_at": f["created_at"], "entry": e,
                        "customer_id": c["id"], "customer_label": c["label"], "balance": c["balance"]})
    return out


def resolve(feedback_id: int, action: str, amount: float | None = None) -> dict:
    """kept: the entry stands. reversed: cancel it (a whole bill if it came from one).
    corrected: cancel it and write the right amount. Always new rows; the old entry stays on record."""
    sid = ledger.shop_id()
    q = next((x for x in open_questions() if x["id"] == feedback_id), None)
    if not q:
        raise LookupError("question not found or already handled")
    if action not in ("kept", "reversed", "corrected"):
        raise ValueError("action must be kept, reversed or corrected")
    e = q["entry"]
    new_id = None
    if action == "corrected":
        if not amount or amount <= 0 or amount > 10_000_000:
            raise ValueError("amount must be positive")
        if e.get("bill_id"):
            raise ValueError("a bill cannot be corrected here: cancel it and bill again")
    if action in ("reversed", "corrected"):
        if e.get("bill_id"):
            ledger.void_bill(e["bill_id"], transcript="(customer question)")
        else:
            ledger.reverse_entry(e["id"], transcript="(customer question)")
        if action == "corrected":
            new = ledger.add_entry(e["type"], amount, customer_id=e.get("customer_id"), item=e.get("item"),
                                   quantity=e.get("quantity"), unit=e.get("unit"), language=e.get("language"),
                                   transcript=f"correction after customer question #{feedback_id}", source="dispute")
            new_id = new["id"]
    with ledger._lock:
        ledger.db().execute("""INSERT INTO feedback_resolutions(shop_id, feedback_id, action, new_entry_id, created_at)
                               VALUES (?,?,?,?,?)""", (sid, feedback_id, action, new_id, ledger._now()))
        ledger.db().commit()
    c = ledger.get_customer(e["customer_id"])
    return {"id": feedback_id, "action": action, "new_entry_id": new_id, "balance": c["balance"] if c else None}
