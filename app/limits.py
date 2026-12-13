"""Credit limits and how old a customer's unpaid udhaar is (Step 6).

    "Ramesh ki limit 1000"   -> the shopkeeper sets a limit (append-only: the newest row counts)
    "Ramesh ki limit hatao"  -> the limit is removed (a row with no amount)
    an udhaar that crosses the limit -> a warning on the read-back; "haan" saves, "nahi" cancels

Age of unpaid udhaar: payments clear the oldest udhaar first, so the oldest unpaid entry is found by
walking the customer's udhaar from newest to oldest until it adds up to what they owe today.
Reminders use it: 7+, 15+ and 30+ days, with a firmer (always respectful) message as it grows.
"""
from __future__ import annotations

from datetime import date

from . import dates, ledger
from .textnorm import normalize
from . import lexicon as L

_n = L._n
LIMIT_WORDS = _n(["limit", "लिमिट", "लिमीट", "maryada", "मर्यादा", "লিমিট", "லிமிட்", "வரம்பு", "credit limit"])
# "सीमा"/"seema" is also a common name, "हद" is "हद हो गई": these mean limit only right after
# की/ki/का/के or a Marathi/Bengali possessive ("रमेश की सीमा 1000", "रमेशची सीमा", "রমেশের সীমা").
# English "had" is never a limit word ("Anup had taken 200").
MAYBE_LIMIT = _n(["सीमा", "seema", "sima", "हद", "সীমা"])
OF = _n(["की", "का", "के", "ki", "ka", "ke", "kee", "of"])
_OF_ENDS = ("ची", "चा", "चे", "ের", "র")


# An udhaar / jama word means the sentence is an entry, even if it also says "limit"
# ("Ramesh ko 100 udhaar, limit 500" saves the udhaar). "उधार लिमिट" / "credit limit" and
# "limit likho" / "limit hata de" are still limit talk, so those words don't count.
ENTRY_CUES = (L.GIVEN_WORDS | L.RECEIVED_VERBS) - _n([
    "de", "दे", "di", "दी", "dia", "do", "khata", "khate", "khaate", "khaata", "खाता", "खाते",
    "likh", "likho", "likhna", "likhdo", "likhiye", "लिख", "लिखो", "लिखिए", "लिखना", "लिखें"])


def said(text: str) -> bool:
    """Is this sentence about a credit limit? ("Ramesh ki limit 1000", "रमेश की सीमा 1000")"""
    toks = normalize(text).split()
    at = [i for i, t in enumerate(toks)
          if t in LIMIT_WORDS or (t in MAYBE_LIMIT and i > 0
                                  and (toks[i - 1] in OF or toks[i - 1].endswith(_OF_ENDS)))]
    if not at:
        return False
    near = {j for i in at for j in (i - 1, i - 2)}      # "उधार लिमिट", "udhaar ki limit"
    for j, t in enumerate(toks):
        if t in ENTRY_CUES and (j not in near or any(x.isdigit() for x in toks[:j])):
            return False                                # "Ramesh ko 100 udhaar, limit 500"
    return True


REMOVE = L.REMOVE_WORDS | _n(["no", "नहीं", "नही", "बिना", "without", "खत्म", "khatam", "हटा", "remove", "नको", "বাদ",
                              "வேண்டாம்"])
BUCKETS = ((30, "30"), (15, "15"), (7, "7"))


# ------------------------------------------------------------------ limits
def get(cid: int) -> float | None:
    r = ledger._one("""SELECT limit_paise FROM credit_limits WHERE shop_id = ? AND customer_id = ?
                       ORDER BY id DESC LIMIT 1""", (ledger.shop_id(), cid))
    return r["limit_paise"] / 100 if r and r["limit_paise"] else None


def all_map() -> dict[int, float]:
    """customer_id -> limit, for every customer that has one now."""
    rows = ledger._all("""SELECT customer_id, limit_paise FROM credit_limits WHERE shop_id = ? ORDER BY id""",
                       (ledger.shop_id(),))
    out: dict[int, float] = {}
    for r in rows:
        if r["limit_paise"]:
            out[r["customer_id"]] = r["limit_paise"] / 100
        else:
            out.pop(r["customer_id"], None)
    return out


def set_limit(cid: int, rupees: float | None, source: str = "voice") -> float | None:
    paise = int(round(rupees * 100)) if rupees else None
    with ledger._lock:
        ledger.db().execute(
            "INSERT INTO credit_limits(shop_id, customer_id, limit_paise, source, created_at) VALUES (?,?,?,?,?)",
            (ledger.shop_id(), cid, paise, source, ledger._now()))
        ledger.db().commit()
    return get(cid)


def check(entry_type: str | None, amount: float | None, cid: int | None) -> dict | None:
    """{"limit", "old", "new"} when this udhaar would take the customer past their limit."""
    if entry_type != "credit_given" or not amount or not cid:
        return None
    lim = get(cid)
    if not lim:
        return None
    old = ledger.balance(cid)
    new = old + amount
    return {"limit": lim, "old": old, "new": new} if new > lim + 0.001 else None


# ------------------------------------------------------------------ how old the unpaid udhaar is
LIVE = "id NOT IN (SELECT reverses_id FROM entries WHERE reverses_id IS NOT NULL) AND type != 'reversal'"


def unpaid_since(balances: dict[int, float] | None = None) -> dict[int, str]:
    """customer_id -> date (YYYY-MM-DD) of their oldest unpaid udhaar, for everyone who owes money."""
    if balances is None:
        balances = {c["id"]: c["balance"] for c in ledger.list_customers()}
    owing = {cid: b for cid, b in balances.items() if b > 0}
    if not owing:
        return {}
    rows = ledger._all(f"""SELECT customer_id, effect_paise, created_at FROM entries
                           WHERE shop_id = ? AND effect_paise > 0 AND customer_id IS NOT NULL AND {LIVE}
                           ORDER BY customer_id, created_at DESC, id DESC""", (ledger.shop_id(),))
    out: dict[int, str] = {}
    acc: dict[int, float] = {}
    for r in rows:
        cid = r["customer_id"]
        if cid not in owing or cid in out:
            continue
        acc[cid] = acc.get(cid, 0) + r["effect_paise"] / 100
        if acc[cid] >= owing[cid] - 0.001:
            out[cid] = r["created_at"][:10]
    for cid in owing:                      # owes more than their recorded udhaar (opening balance): oldest one
        if cid not in out:
            last = [r for r in rows if r["customer_id"] == cid]
            if last:
                out[cid] = last[-1]["created_at"][:10]
    return out


def age_days(since: str | None, today: date | None = None) -> int | None:
    if not since:
        return None
    today = today or dates.today_ist()
    return max(0, (today - date.fromisoformat(since)).days)


def bucket(days: int | None) -> str:
    """"30" / "15" / "7" for 30+, 15+ and 7+ days unpaid, else "new"."""
    for n, name in BUCKETS:
        if days is not None and days >= n:
            return name
    return "new"


def strip_limit_tail(text: str) -> str | None:
    """"Ramesh ko 100 udhaar, limit 500" -> "Ramesh ko 100 udhaar" (the entry is kept, the limit
    words are dropped: a limit is set with its own sentence). None when there is nothing to drop."""
    words = text.split()
    for i, w in enumerate(words):
        if normalize(w).strip() in LIMIT_WORDS:
            rest = [x for x in words[i + 1:] if not normalize(x).strip().replace(" ", "").isdigit()]
            kept = " ".join(words[:i] + rest).strip(" ,;।")
            return kept or None
    return None
