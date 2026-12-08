"""UPI SMS matching: a bank or UPI-app message pasted into the box becomes a "jama" entry.

    "Rs.200.00 credited to a/c XX1234 by VPA ramesh.k@okhdfc (UPI Ref No 412345678901)"
    -> "Ramesh ne 200 UPI se diye"  -> the usual read-back and "हाँ"

Only money coming IN is taken (credited / received), never a debit. The sender's name comes from the
message ("from RAMESH KUMAR") or from the UPI id ("ramesh.k@okhdfc"), and is matched to a customer by
sound; with no match the entry asks whose account it is, like any spoken entry.
"""
from __future__ import annotations

import re

from .textnorm import normalize, phonetic_key

_AMOUNT = re.compile(r"(?:rs\.?|inr|₹|रु\.?|রুপি|ரூ\.?)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
_IN = re.compile(r"\b(?:credited|received|deposited|credit(?:ed)? to|added to)\b|जमा|प्राप्त|मिले", re.I)
_OUT = re.compile(r"\b(?:debited|debit(?:ed)? from|sent to|paid to|withdrawn|spent)\b|डेबिट|कटे", re.I)
_UPI = re.compile(r"\b(?:upi|vpa|a/c|acct|account|bank|gpay|google pay|phonepe|paytm|bhim|ref|utr|imps)\b", re.I)
_REF = re.compile(r"(?:upi\s*ref(?:erence)?(?:\s*no)?|ref(?:erence)?\s*no|utr|txn\s*id|transaction\s*id)\s*[:.#-]?\s*(\d{6,})", re.I)
_VPA = re.compile(r"\b([a-z][a-z0-9._-]{1,40})@[a-z]{2,20}\b", re.I)
_FROM = re.compile(r"\b(?:from|by)\s+(?:vpa\s+)?([A-Za-z][A-Za-z .'-]{1,40}?)(?=\s*(?:\(|,|\.\s|\bvia\b|\bon\b|\bupi\b|\bref\b|\bto\b|"
                   r"\bin\b|\bfor\b|-|$|\d))", re.I)
_NOT_NAMES = {"vpa", "upi", "a", "ac", "acct", "account", "bank", "your", "the", "mr", "mrs", "ms", "shri", "smt", "dear",
              "customer", "gpay", "phonepe", "paytm", "bhim", "google", "pay", "neft", "imps", "rtgs"}


def parse(text: str) -> dict | None:
    """{amount, name (or None), ref (or None)} for a pasted credit SMS; None for anything else."""
    t = " ".join((text or "").split())
    if len(t) < 20 or not _IN.search(t) or _OUT.search(t) or not _UPI.search(t):
        return None
    m = _AMOUNT.search(t)
    if not m:
        return None
    try:
        amount = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    if amount <= 0:
        return None
    ref = _REF.search(t)
    name = None
    f = _FROM.search(t)
    if f and "@" not in f.group(1):
        words = [w for w in re.split(r"[\s.'-]+", f.group(1)) if w and w.lower() not in _NOT_NAMES and len(w) > 1]
        name = " ".join(words[:3]) or None
    if not name:
        v = _VPA.search(t)
        if v:
            words = [w for w in re.split(r"[._\d-]+", v.group(1)) if len(w) > 2 and w.lower() not in _NOT_NAMES]
            name = " ".join(words[:2]) or None
    return {"amount": round(amount, 2), "name": name.title() if name else None, "ref": ref.group(1) if ref else None}


def match(sms: dict, customers: list[dict]) -> list[dict]:
    """Customers whose first name sounds like the sender's first name (more than one = ask which)."""
    if not sms or not sms.get("name"):
        return []
    want = phonetic_key(normalize(sms["name"].split()[0]))
    return [c for c in customers if phonetic_key(normalize(c["name"].split()[0])) == want]


def as_sentence(sms: dict, customers: list[dict]) -> str:
    """The SMS said the way a shopkeeper would: '<name> ne <amount> UPI se diye'."""
    amt = f"{sms['amount']:g}"
    hits = match(sms, customers)
    if hits:
        rest = {phonetic_key(normalize(w)) for w in sms["name"].split()[1:]}
        best = next((c for c in hits if c.get("nickname") and phonetic_key(normalize(c["nickname"].split()[0])) in rest),
                    None)                # "anu.tailor@okicici" is Anu (tailor), not the other Anu
        if best:
            return f"{best['name']} {best['nickname']} ne {amt} UPI se diye"
        return f"{hits[0]['name']} ne {amt} UPI se diye"
    return f"{amt} jama"                 # no customer by that name: the entry asks whose account it is


NOTE = {
    "hi": "📩 UPI SMS: {amt}, भेजने वाला {who}{ref}।", "en": "📩 UPI SMS: {amt} from {who}{ref}.",
    "mr": "📩 UPI SMS: {amt}, पाठवणारे {who}{ref}.", "ta": "📩 UPI SMS: {amt}, அனுப்பியவர் {who}{ref}.",
    "bn": "📩 UPI SMS: {amt}, পাঠিয়েছেন {who}{ref}।",
}
UNKNOWN = {"hi": "(नाम नहीं)", "en": "(no name)", "mr": "(नाव नाही)", "ta": "(பெயர் இல்லை)", "bn": "(নাম নেই)"}
