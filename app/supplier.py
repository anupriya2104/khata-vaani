"""Supplier khata: what the shop owes its wholesalers.

    "Sharma Traders se 12 Maggi aaye, 1680 ka bill, 1000 diye"  -> stock +12, Sharma: bill 1680, paid 1000, owe 680
    "Sharma ko 680 diye"                                       -> Sharma: paid 680
    "Sharma ka kitna dena hai?" / "suppliers ko kitna dena hai?"

Kept apart from the customer khata (customers owe the shop; the shop owes suppliers), so the two balances never
mix. Supplier entries are append-only like the rest of the ledger: a mistake is undone with a reversal row.
The supplier list itself (name, phone, UPI id) can be edited.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, timedelta

from . import dates, ledger
from . import lexicon as L
from .numbers import parse_numbers
from .accounts import gstin_ok, gstin_shape_ok
from .textnorm import normalize, phonetic_key

SCHEMA = ledger.SUPPLIER_SCHEMA


def _rs(paise) -> float:
    return round((paise or 0) / 100, 2)


def _p(rupees: float) -> int:
    return int(round(float(rupees) * 100))


def _today() -> date:
    return ledger.now_ist().date()


# ----------------------------------------------------------------- the book
def _row(r) -> dict:
    g = r["gstin"] if "gstin" in r.keys() else None
    return {"id": r["id"], "name": r["name"], "phone": r["phone"], "upi": r["upi"], "gstin": g,
            "gst_ok": bool(g) and gstin_ok(g)}


def clean_gstin(v: str | None) -> str | None:
    """'27abcde1234f1z5 ' -> '27ABCDE1234F1Z5'; '' -> None; a wrong one -> ValueError('invalid_gstin').
    The format and the official check character are tested here; whether the number is active is checked on
    the GST portal (the 'Verify GST' link)."""
    v = re.sub(r"[\s-]", "", v or "").upper()
    if not v:
        return None
    # the shape must be right; a check character that does not match is saved but shown as 'verify on the
    # portal' (gst_ok False) - the shopkeeper is never blocked from writing down the number on the supplier's bill
    if not gstin_shape_ok(v):
        raise ValueError("invalid_gstin")
    return v


def list_suppliers() -> list[dict]:
    """Every supplier with what the shop owes and the nearest open due date, largest balance first."""
    rows = ledger._all("SELECT id, name, phone, upi, gstin FROM suppliers WHERE shop_id = ? ORDER BY id", (ledger.shop_id(),))
    out = []
    for r in rows:
        s = _row(r)
        s.update(_standing(s["id"]))
        out.append(s)
    out.sort(key=lambda s: (-s["balance"], s["name"].lower()))
    return out


def get(sid: int) -> dict | None:
    r = ledger._one("SELECT id, name, phone, upi, gstin FROM suppliers WHERE id = ? AND shop_id = ?", (sid, ledger.shop_id()))
    if not r:
        return None
    s = _row(r)
    s.update(_standing(sid))
    return s


def _live_entries(sid: int) -> list[dict]:
    rows = ledger._all("""SELECT e.* FROM supplier_entries e WHERE e.shop_id = ? AND e.supplier_id = ?
                          ORDER BY e.id""", (ledger.shop_id(), sid))
    undone = {r["reverses_id"] for r in rows if r["type"] == "reversal"}
    return [dict(r) for r in rows if r["type"] != "reversal" and r["id"] not in undone], undone


def _standing(sid: int, today: date | None = None) -> dict:
    """Balance, and when the oldest unpaid bill is due (bills are paid off oldest first)."""
    today = today or _today()
    live, _ = _live_entries(sid)
    bal = sum(e["effect_paise"] for e in live)
    paid = sum(-e["effect_paise"] for e in live if e["type"] == "paid")
    due = None
    for e in live:                       # oldest goods first; payments clear them in that order
        if e["type"] != "goods":
            continue
        if paid >= e["amount_paise"]:
            paid -= e["amount_paise"]
            continue
        due = e["due_date"]
        break
    out = {"balance": _rs(max(bal, 0)), "advance": _rs(max(-bal, 0)), "due_date": due if bal > 0 else None}
    out["overdue"] = bool(out["due_date"] and date.fromisoformat(out["due_date"]) < today)
    out["due_days"] = (date.fromisoformat(out["due_date"]) - today).days if out["due_date"] else None
    return out


def entries(sid: int) -> list[dict]:
    rows = ledger._all("SELECT * FROM supplier_entries WHERE shop_id = ? AND supplier_id = ? ORDER BY id DESC",
                       (ledger.shop_id(), sid))
    undone = {r["reverses_id"] for r in rows if r["type"] == "reversal"}
    out = []
    for r in rows:
        if r["type"] == "reversal":
            continue
        out.append({"id": r["id"], "type": r["type"], "amount": _rs(r["amount_paise"]), "due_date": r["due_date"],
                    "items": json.loads(r["items"]) if r["items"] else [], "created_at": r["created_at"],
                    "invoice_no": r["invoice_no"] if "invoice_no" in r.keys() else None,
                    "undone": r["id"] in undone})
    return out


def create(name: str, phone: str | None = None, upi: str | None = None, gstin: str | None = None) -> dict:
    name = " ".join((name or "").split())[:60]
    if not name:
        raise ValueError("supplier needs a name")
    g = clean_gstin(gstin)
    same = find_by_name(name)
    # "Gupta Agencies" is not "Gupta Wholesale": a different word in the name means a different supplier
    if same and not (set(normalize(name).split()) - set(normalize(same["name"]).split())):
        return update(same["id"], gstin=g) if g and not same.get("gstin") else same
    with ledger._lock:
        cur = ledger.db().execute("INSERT INTO suppliers(shop_id, name, phone, upi, gstin, created_at) VALUES (?,?,?,?,?,?)",
                                  (ledger.shop_id(), name, _phone(phone), (upi or "").strip() or None, g, ledger._now()))
        ledger.db().commit()
    return get(cur.lastrowid)


def update(sid: int, phone: str | None = None, upi: str | None = None, name: str | None = None,
           gstin: str | None = None) -> dict:
    """None leaves a field as it is; for the GSTIN an empty string removes it."""
    s = get(sid)
    if not s:
        raise KeyError("no such supplier")
    g = s.get("gstin") if gstin is None else clean_gstin(gstin)
    with ledger._lock:
        ledger.db().execute("UPDATE suppliers SET name = ?, phone = ?, upi = ?, gstin = ? WHERE id = ? AND shop_id = ?",
                            ((name or s["name"]).strip()[:60], _phone(phone) if phone is not None else s["phone"],
                             ((upi or "").strip() or None) if upi is not None else s["upi"], g, sid, ledger.shop_id()))
        ledger.db().commit()
    return get(sid)


def _phone(v: str | None) -> str | None:
    d = re.sub(r"\D", "", v or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    return d if len(d) == 10 else None


def add_entry(sid: int, kind: str, amount: float, due: str | None = None, items: list[dict] | None = None,
              transcript: str | None = None, lang: str | None = None, invoice_no: str | None = None) -> dict:
    if kind not in ("goods", "paid") or amount is None or amount <= 0:
        raise ValueError("a supplier entry needs goods or paid and an amount")
    if not get(sid):
        raise KeyError("no such supplier")
    a = _p(amount)
    with ledger._lock:
        cur = ledger.db().execute(
            """INSERT INTO supplier_entries(shop_id, supplier_id, type, amount_paise, effect_paise, due_date, items,
               transcript, language, invoice_no, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (ledger.shop_id(), sid, kind, a, a if kind == "goods" else -a, due if kind == "goods" else None,
             json.dumps(items, ensure_ascii=False) if items else None, (transcript or "")[:300] or None, lang,
             invoice_no, ledger._now()))
        ledger.db().commit()
    return {"id": cur.lastrowid, "supplier": get(sid)}


def purchase(name: str, lines: list[dict], invoice_no: str | None = None, paid: float = 0,
             due: str | None = None) -> dict:
    """A purchase invoice typed in: stock goes up item by item (with its cost), the invoice total goes on the
    supplier's khata, and anything paid now comes off it. A new item name becomes a new stock item."""
    name = (name or "").strip()
    if not name:
        raise ValueError("supplier name is needed")
    total = round(sum(float(l.get("amount") or 0) for l in lines), 2)
    if paid and paid > total:
        raise ValueError("paid is more than the invoice total")
    s = find_by_name(name) or create(name)
    no = (invoice_no or "").strip() or None
    items = []
    for l in lines:
        pid = l.get("product_id")
        if pid and not ledger.get_product(pid):
            raise ValueError("no such product in this shop")
        if not pid:
            nm = (l.get("name") or "").strip()
            if not nm:
                raise ValueError("every line needs an item")
            hit = next((p for p in ledger.list_products() if p["label"].lower() == nm.lower()
                        or p["name"].lower() == nm.lower()), None)
            pid = hit["id"] if hit else ledger.create_product(nm.lower(), nm, l.get("unit") or "packet")["id"]
        note = f"{s['name']}" + (f" · invoice {no}" if no else "")
        p = ledger.add_stock(pid, float(l["qty"]), cost=float(l.get("amount") or 0) or None, note=note)["product"]
        items.append({"name": p["label"], "qty": float(l["qty"]), "unit": p["unit"], "cost": float(l.get("amount") or 0)})
    eid = None
    if total > 0:
        eid = add_entry(s["id"], "goods", total, due=due, items=items, invoice_no=no)["id"]
    if paid:
        add_entry(s["id"], "paid", paid, transcript=f"invoice {no}" if no else None)
    return {"supplier": get(s["id"]), "entry_id": eid, "total": total, "items": items}


def undo(eid: int) -> dict:
    r = ledger._one("SELECT * FROM supplier_entries WHERE id = ? AND shop_id = ?", (eid, ledger.shop_id()))
    if not r or r["type"] == "reversal":
        raise KeyError("no such entry")
    if ledger._one("SELECT 1 FROM supplier_entries WHERE reverses_id = ?", (eid,)):
        raise ValueError("already undone")
    with ledger._lock:
        ledger.db().execute(
            """INSERT INTO supplier_entries(shop_id, supplier_id, type, amount_paise, effect_paise, reverses_id, created_at)
               VALUES (?,?,?,?,?,?,?)""", (ledger.shop_id(), r["supplier_id"], "reversal", r["amount_paise"],
                                           -r["effect_paise"], eid, ledger._now()))
        ledger.db().commit()
    return get(r["supplier_id"])


def today_summary(today: date | None = None) -> dict:
    """For the closing card: paid to suppliers today, goods that came on a supplier bill today, what is owed,
    and bills due by tomorrow."""
    today = today or _today()
    d = today.isoformat()
    rows = ledger._all("SELECT * FROM supplier_entries WHERE shop_id = ? AND substr(created_at,1,10) = ?",
                       (ledger.shop_id(), d))
    undone = {r["reverses_id"] for r in rows if r["type"] == "reversal"}
    live = [r for r in rows if r["type"] != "reversal" and r["id"] not in undone]
    sups = list_suppliers()
    due = [{"name": s["name"], "amount": s["balance"], "due_date": s["due_date"], "overdue": s["overdue"]}
           for s in sups if s["balance"] > 0 and s["due_date"] and s["due_days"] is not None and s["due_days"] <= 1]
    return {"paid_today": _rs(sum(r["amount_paise"] for r in live if r["type"] == "paid")),
            "goods_today": _rs(sum(r["amount_paise"] for r in live if r["type"] == "goods")),
            "owe_total": round(sum(s["balance"] for s in sups), 2), "due": due}


# ----------------------------------------------------------------- understanding what is said
SUP_WORDS = L._n(["supplier", "suppliers", "wholesaler", "wholesalers", "wholesale", "distributor", "dealer", "vyapari",
                  "सप्लायर", "सप्लायरों", "सप्लायरो", "होलसेल", "होलसेलर", "थोक", "डीलर", "पुरवठादार", "घाऊक",
                  "சப்ளையர்", "சப்ளையர்கள்", "மொத்த", "সাপ্লায়ার", "পাইকার", "মহাজন"])
BIZ_WORDS = L._n(["traders", "trader", "trading", "agency", "agencies", "enterprises", "distributors", "mart", "bhandar",
                  "wholesale", "ट्रेडर्स", "ट्रेडर", "एजेंसी", "भंडार", "एंटरप्राइजेज", "होलसेल"])
ARRIVE = L._n(["aaye", "aaya", "aayi", "aai", "aale", "aali", "ale", "aye", "aya", "ayi", "mila", "mile", "aagaye", "aagaya", "arrived", "came",
               "received", "delivered", "delivery", "आए", "आये", "आया", "आई", "आयी", "मिला", "मिले", "आले", "आला", "आली",
               "मिळाले", "मिळाला", "வந்தது", "வந்துச்சு", "வந்தன", "এল", "এসেছে", "পেলাম",
               # "Sharma sent 12 Maggi", "शर्माकडून 12 मॅगी आल्या"
               "sent", "supplied", "आल्या", "आलेत", "आलं", "आलेले", "भेजे", "भेजा"])
PAID = L._n(["diye", "diya", "diyе", "dediye", "dediya", "paid", "pay", "bheje", "bheja", "chukaye", "chukaya",
             "दिए", "दिये", "दिया", "भेजे", "भेजा", "चुकाए", "चुकाया", "चुकता", "दिले", "दिला", "भरले",
             "கொடுத்தேன்", "கொடுத்தோம்", "கட்டினேன்", "দিলাম", "দিয়েছি", "শোধ"])
OWE = L._n(["baaki", "baki", "udhaar", "udhar", "बाकी", "बाक़ी", "उधार", "बकाया", "उधारी", "due", "credit", "owe",
            "கடன்", "பாக்கி", "বাকি", "ধার"])
BILLW = L._n(["bill", "बिल", "maal", "माल", "saman", "samaan", "सामान", "total", "कुल", "invoice", "பில்", "বিল", "মাল"])
DENA = L._n(["dena", "dene", "deni", "देना", "देने", "देनी", "owe", "payable", "देणे", "द्यायचे", "द्यायचं",
             "கொடுக்கணும்", "கொடுக்க", "দিতে", "দেব"])
WHEN = L._n(["kab", "कब", "when", "कधी", "kadhi", "எப்போ", "எப்போது", "eppo", "কবে", "kobe"])
QUESTION = L._n(["kitna", "kitne", "kitni", "कितना", "कितने", "कितनी", "how", "much", "किती", "எவ்வளவு", "কত", "kisko",
                 "किसको", "kiska", "किसका"]) | WHEN


def is_when_question(text: str) -> bool:
    """"कब तक?", "kab tak dena hai", "Sharma ko kab dena hai" """
    return bool(set(normalize(text).split()) & WHEN)
NEW = L._n(["naya", "nayi", "new", "नया", "नई", "नवीन", "नवा", "புதிய", "নতুন", "jodo", "जोड़ो", "add"])
FROM = L._n(["se", "से", "kadun", "कडून", "kadoon", "from", "இருந்து", "கிட்ட", "থেকে"])
GLUE = L._n(["ka", "ki", "ke", "का", "की", "के", "rs", "rupaye", "rupay", "रुपये", "रुपए", "रुपया", "taka", "টাকা",
             "ரூபாய்", "रुपये", "रु", "₹", "ko", "को", "ला", "la", "से", "se", "हैं", "है", "hai", "hain", "चे", "ची",
             "चा", "আর", "and", "aur", "और", "आणि"])
DUE_CUE = L._n(["tak", "तक", "tareekh", "tarikh", "तारीख", "tarik", "din", "दिन", "mein", "में", "baad", "बाद", "hafte",
                "हफ्ते", "हफ़्ते", "week", "mahine", "महीने", "month", "by", "till", "due", "पर्यंत", "आत", "दिवसांत",
                "க்குள்", "நாளில்", "மধ্যে", "মধ্যে", "দিনে", "ko", "को"])
CASH_ALL = L._n(["cash", "nakad", "nagad", "नकद", "नक़द", "रोख", "ரொக்கம்", "নগদ"])


# Marathi joins the case ending to the name: "शर्माला 500 दिले", "शर्माकडून माल आला"
_MR_ENDS = ("कडून", "कडे", "च्या", "ला", "ना", "चे", "ची", "चा", "ने", "नी",
            "কে", "কাছে", "এর", "র")                 # Bengali does the same: "শর্মাকে 500 দিলাম"


def _bare(t: str) -> str:
    for e in _MR_ENDS:
        if t.endswith(e) and len(t) > len(e) + 1:
            return t[: -len(e)]
    return t


def _name_hit(toks: list[str], s: dict) -> set[int]:
    want = [phonetic_key(w) for w in normalize(s["name"]).split() if w not in BIZ_WORDS] or \
        [phonetic_key(w) for w in normalize(s["name"]).split()]
    keys = [phonetic_key(t) if phonetic_key(t) in want else phonetic_key(_bare(t)) for t in toks]
    if not want or want[0] not in keys:
        return set()
    hit = {i for i, k in enumerate(keys) if k in want}
    biz = {phonetic_key(w) for w in normalize(s["name"]).split() if w in BIZ_WORDS}
    hit |= {i for i, k in enumerate(keys) if k in biz}
    return hit


def find(toks: list[str], suppliers: list[dict] | None = None) -> tuple[dict | None, set[int]]:
    suppliers = suppliers if suppliers is not None else list_suppliers()
    best, used = None, set()
    for s in suppliers:
        h = _name_hit(toks, s)
        if len(h) > len(used):
            best, used = s, h
    return best, used


def find_by_name(name: str) -> dict | None:
    s, used = find(normalize(name).split())
    return s if s and used else None


def _money(toks: list[str], skip: set[int]) -> tuple[dict, set[int]]:
    """Amounts in a supplier sentence and what each one is: the bill, what was paid, what is left owing."""
    got: dict = {}
    used: set[int] = set()
    from .billing import match  # late import: billing imports the ledger too
    for sp in parse_numbers(toks, skip):
        nxt = [t for t in toks[sp.end:sp.end + 3] if t not in GLUE]
        prev = [t for t in toks[max(0, sp.start - 2):sp.start] if t not in GLUE]
        after = set(nxt[:2])
        if nxt and (nxt[0] in L.UNITS or match([nxt[0]], ledger.list_products())[0]):
            continue                                   # "12 Maggi", "5 kilo": goods, not money
        if after & PAID:
            kind = "paid"
        elif after & OWE:
            kind = "owe"
        elif after & BILLW or set(prev) & BILLW or sp.kind == "amount":
            kind = "bill"
        elif after & ARRIVE or not nxt:
            kind = "bill" if "bill" not in got else "paid"
        else:
            continue
        if kind in got:
            continue
        got[kind] = sp.value
        used |= set(range(sp.start, sp.end))
        used |= {i for i in range(sp.end, min(len(toks), sp.end + 3))
                 if toks[i] in GLUE | PAID | OWE | BILLW | CASH_ALL}
        used |= {i for i in range(max(0, sp.start - 2), sp.start) if toks[i] in BILLW}
    return got, used


def _first_name_before(t: str, sup: dict) -> bool:
    """Is this word (just before the supplier's name) someone's first name? Not a filler, a number, a date
    word, or a word of the supplier's own name."""
    if t in L.STOPWORDS or t in GLUE or t in FROM or t in ARRIVE or t in PAID or t in SUP_WORDS or t in BIZ_WORDS:
        return False
    if any(ch.isdigit() for ch in t) or dates._num(t) is not None or len(t) < 2:
        return False
    if phonetic_key(t) in {phonetic_key(w) for w in normalize(sup["name"]).split()}:
        return False
    # letters and vowel signs only (Python's isalpha() says no to "गुड्डू": its ु and ू are marks)
    return all(unicodedata.category(ch)[0] in "LM" for ch in t)


GOODS_IN = L._n(["add", "added", "got", "bought", "buy", "purchased", "purchase", "kharida", "kharide", "kharidi",
                  "mangaya", "mangwaya", "mangvaya", "liya", "liye", "lia", "le", "khareedi", "खरीदा", "खरीदे", "खरीदी",
                  "मंगाया", "मंगवाया", "लिया", "लिए", "घेतले", "घेतला", "आणले", "কিনলাম", "வாங்கினேன்"])


def _names_item(toks: list[str]) -> bool:
    """The sentence names a stock item or a quantity of goods (kg, packet ...)."""
    if set(toks) & L._n(["kg", "kilo", "किलो", "packet", "packets", "पैकेट", "litre", "liter", "लीटर", "piece", "pieces",
                         "bori", "बोरी", "dozen", "दर्जन", "carton", "box", "gram", "ग्राम"]):
        return True
    from . import billing
    try:
        return bool(billing.match(toks, ledger.list_products())[0])
    except Exception:
        return False


def understand(text: str, customers: list[dict] | None = None) -> dict | None:
    """None when the sentence is not about a supplier. Otherwise one of:
    {"kind": "ask", "supplier": s|None}                         "Sharma ka kitna dena hai?" / all suppliers
    {"kind": "add", "name", "phone"}                            "naya supplier Verma Traders 9876543210"
    {"kind": "pay", "supplier", "amount"}                       "Sharma ko 2000 diye"
    {"kind": "goods", "supplier"|"name", "rest", "bill", "paid", "owe", "due"}
    """
    raw = dates.rewrite_numeric(text)
    toks = normalize(raw).split()
    if not toks:
        return None
    s = set(toks)
    sups = list_suppliers()
    sup, used = find(toks, sups)
    supword = bool(s & SUP_WORDS)
    # "add rice 1 kg from Sharma Traders", "bought 10 kg rice from Sharma": goods in, even with no "came"/"aaya"
    arrive = bool(s & ARRIVE) or (bool(s & FROM) and bool(sup or s & BIZ_WORDS or supword)
                                  and (bool(s & GOODS_IN) or _names_item(toks)))
    # "गुड्डू शर्मा को 50 उधार": a first name right before the supplier's name means a person with that surname
    # (it was taken as a ₹50 bill from Sharma Traders). Unless the sentence says it is about a supplier.
    if sup and used and not supword and not (s & BIZ_WORDS):
        i = min(used)
        if i > 0 and _first_name_before(toks[i - 1], sup):
            return None
    # a customer with the same name wins unless the sentence says it is about a supplier
    if sup and not supword and not (s & BIZ_WORDS) and customers:
        first = phonetic_key(normalize(sup["name"]).split()[0])
        if any(phonetic_key(normalize(c["name"]).split()[0]) == first for c in customers):
            if not (arrive and s & FROM):
                return None
    if s & QUESTION and s & DENA:
        if sup or supword or s & {"kisko", "किसको", "kiska", "किसका"}:
            return {"kind": "ask", "supplier": sup}
    if supword and s & NEW and not arrive:
        words = [w for w in re.sub(r"[,.!?।]", " ", raw).split()]
        nm = [w for w in words if normalize(w) not in SUP_WORDS | NEW and not re.search(r"\d", w)
              and normalize(w) not in GLUE and normalize(w) not in {"a", "an", "the", "add", "please", "called", "named"}]
        phone = re.search(r"(?:\+?91)?[6-9]\d{9}", re.sub(r"[\s-]", "", raw))
        return {"kind": "add", "name": " ".join(nm[:4]), "phone": phone.group(0) if phone else None} if nm else None
    if not sup:
        # an unknown business sending goods: "Verma Traders se 10 Maggi aaye, 1400 baaki"
        if not (s & FROM and arrive and (s & BIZ_WORDS or supword)):
            return None
        cut = next(i for i, t in enumerate(toks) if t in FROM)
        words = re.sub(r"[,.!?।]", " ", raw).split()[:cut]
        name = " ".join(w for w in words if normalize(w) not in SUP_WORDS)
        if not name:
            return None
        used = set(range(cut + 1))
    due = None
    found = dates.find_due(toks)
    if found and s & DUE_CUE:            # "15 din mein", "Friday tak" -- but not "12 मई आए" (Maggi heard as May)
        due, dused = found[0].isoformat(), found[1]
        used |= dused
    money, mused = _money(toks, used)
    used |= mused
    if arrive or (money.get("bill") and s & BILLW) or (money.get("owe") and not s & PAID):
        # "aur" / "and" stay: they split "12 Maggi aur 10 Parle-G" into two lines
        rest = [t for i, t in enumerate(toks) if i not in used and t not in FROM | SUP_WORDS | BIZ_WORDS | ARRIVE | GOODS_IN]
        bill, paid, owe = money.get("bill"), money.get("paid"), money.get("owe")
        if bill is None and owe is not None:
            bill = owe + (paid or 0)
        if bill is not None and paid is None and s & CASH_ALL:
            paid = bill
        out = {"kind": "goods", "supplier": sup, "name": sup["name"] if sup else name, "rest": " ".join(rest),
               "bill": bill, "paid": paid or 0.0, "due": due}
        out["owe"] = round(max((bill or 0) - (paid or 0), 0), 2)
        return out
    if sup and (s & PAID or money.get("paid")):
        amt = money.get("paid") or money.get("bill")
        return {"kind": "pay", "supplier": sup, "amount": amt}
    if sup and (s & QUESTION or s & L.BALANCE_WORDS):
        return {"kind": "ask", "supplier": sup}
    return None


# ----------------------------------------------------------------- words, in the shop's language
TEXT = {
    "hi": {
        "ask_bill": "{name} से माल: {items}। बिल कितने का है? रकम बोलिए, जैसे '1680 बाकी' या '1680 का बिल, 1000 दिए'। सिर्फ़ माल लिखना हो तो 'हाँ'।",
        "goods": "{name}{new} से माल: {items}। {money}। सही है?", "goods_noitems": "{name}{new} का माल: {money}। सही है?",
        "bill": "बिल {v}", "paid": "दिए {v}", "owe": "उधार {v}", "due": "{d} तक देना है", "new": " (नया सप्लायर)",
        "pay": "{name} को {amt} दिए — लिख दूँ? {name} का देना {b} से {a} होगा।",
        "saved": "लिख दिया। {name} का अब {bal} देना है।", "saved_zero": "लिख दिया। {name} का पूरा हिसाब साफ़।",
        "bal": "{name} का {bal} देना है{due}।", "bal_zero": "{name} का कुछ देना नहीं है।", "bal_due": ", {d} तक", "no_due": " — कोई तारीख तय नहीं हुई",
        "all": "सप्लायरों का कुल {total} देना है: {lines}।", "all_zero": "किसी सप्लायर का कुछ देना नहीं है।",
        "added": "नया सप्लायर जोड़ दिया: {name}। अब बोलिए, जैसे '{name} से 12 Maggi आए, 1680 बाकी'।",
        "pay_amt": "{name} को कितने दिए? रकम बोलिए।", "overdue": " (तारीख निकल गई)",
        "close": "सप्लायर:", "close_paid": " आज {paid} दिए।", "close_goods": " आज {goods} का माल आया।", "close_owe": " कुल {owe} देना है।", "close_due": " {name} का {amt} {d} तक देना है।",
        "advance": "{name} को {adv} ज़्यादा दिए गए हैं।",
    },
    "en": {
        "ask_bill": "Goods from {name}: {items}. How much is the bill? Say the amount, like '1680 on credit' or '1680 bill, paid 1000'. Only the goods? Say 'yes'.",
        "goods": "Goods from {name}{new}: {items}. {money}. Correct?", "goods_noitems": "Goods from {name}{new}: {money}. Correct?",
        "bill": "bill {v}", "paid": "paid {v}", "owe": "on credit {v}", "due": "due by {d}", "new": " (new supplier)",
        "pay": "Paid {amt} to {name} — shall I write it? {name}'s balance goes from {b} to {a}.",
        "saved": "Written. You now owe {name} {bal}.", "saved_zero": "Written. {name}'s account is clear.",
        "bal": "You owe {name} {bal}{due}.", "bal_zero": "You owe {name} nothing.", "bal_due": ", due by {d}", "no_due": " — no due date was set",
        "all": "You owe suppliers {total} in all: {lines}.", "all_zero": "You owe no supplier anything.",
        "added": "New supplier added: {name}. Now say, for example, '12 Maggi came from {name}, 1680 on credit'.",
        "pay_amt": "How much did you pay {name}? Say the amount.", "overdue": " (overdue)",
        "close": "Suppliers:", "close_paid": " paid {paid} today.", "close_goods": " Goods worth {goods} came in today.", "close_owe": " You owe {owe} in all.",
        "close_due": " {amt} to {name} is due by {d}.", "advance": "{name} has been paid {adv} extra.",
    },
    "mr": {
        "ask_bill": "{name} कडून माल: {items}. बिल किती रुपयांचे? रक्कम सांगा, जसे '1680 बाकी' किंवा '1680 चे बिल, 1000 दिले'. फक्त माल लिहायचा असेल तर 'हो'.",
        "goods": "{name}{new} कडून माल: {items}. {money}. बरोबर आहे का?", "goods_noitems": "{name}{new} चा माल: {money}. बरोबर आहे का?",
        "bill": "बिल {v}", "paid": "दिले {v}", "owe": "उधार {v}", "due": "{d} पर्यंत द्यायचे", "new": " (नवा पुरवठादार)",
        "pay": "{name} ला {amt} दिले — लिहू का? {name} चे देणे {b} वरून {a} होईल.",
        "saved": "लिहिले. {name} चे आता {bal} देणे आहे.", "saved_zero": "लिहिले. {name} चा पूर्ण हिशोब साफ.",
        "bal": "{name} चे {bal} देणे आहे{due}.", "bal_zero": "{name} चे काही देणे नाही.", "bal_due": ", {d} पर्यंत", "no_due": " — तारीख ठरलेली नाही",
        "all": "पुरवठादारांचे एकूण {total} देणे आहे: {lines}.", "all_zero": "कोणत्याही पुरवठादाराचे देणे नाही.",
        "added": "नवा पुरवठादार जोडला: {name}. आता सांगा, जसे '{name} कडून 12 Maggi आले, 1680 बाकी'.",
        "pay_amt": "{name} ला किती दिले? रक्कम सांगा.", "overdue": " (तारीख उलटली)",
        "close": "पुरवठादार:", "close_paid": " आज {paid} दिले.", "close_goods": " आज {goods} चा माल आला.", "close_owe": " एकूण {owe} देणे आहे.",
        "close_due": " {name} चे {amt} {d} पर्यंत द्यायचे.", "advance": "{name} ला {adv} जास्त दिले आहेत.",
    },
    "ta": {
        "ask_bill": "{name} இடமிருந்து சரக்கு: {items}. பில் எவ்வளவு? தொகையைச் சொல்லுங்கள், உதா: '1680 பாக்கி'. சரக்கு மட்டும் என்றால் 'ஆமாம்'.",
        "goods": "{name}{new} இடமிருந்து சரக்கு: {items}. {money}. சரியா?", "goods_noitems": "{name}{new} சரக்கு: {money}. சரியா?",
        "bill": "பில் {v}", "paid": "கொடுத்தது {v}", "owe": "கடன் {v}", "due": "{d} க்குள் கொடுக்க வேண்டும்", "new": " (புதிய சப்ளையர்)",
        "pay": "{name} க்கு {amt} கொடுத்தது — எழுதவா? {name} பாக்கி {b} இலிருந்து {a} ஆகும்.",
        "saved": "எழுதிவிட்டேன். {name} க்கு இப்போது {bal} கொடுக்க வேண்டும்.", "saved_zero": "எழுதிவிட்டேன். {name} கணக்கு முடிந்தது.",
        "bal": "{name} க்கு {bal} கொடுக்க வேண்டும்{due}.", "bal_zero": "{name} க்கு எதுவும் கொடுக்க வேண்டாம்.", "bal_due": ", {d} க்குள்", "no_due": " — தேதி எதுவும் சொல்லவில்லை",
        "all": "சப்ளையர்களுக்கு மொத்தம் {total} கொடுக்க வேண்டும்: {lines}.", "all_zero": "எந்த சப்ளையருக்கும் கொடுக்க வேண்டியது இல்லை.",
        "added": "புதிய சப்ளையர் சேர்த்தேன்: {name}.", "pay_amt": "{name} க்கு எவ்வளவு கொடுத்தீர்கள்?", "overdue": " (தேதி தாண்டியது)",
        "close": "சப்ளையர்:", "close_paid": " இன்று {paid} கொடுத்தோம்.", "close_goods": " இன்று {goods} சரக்கு வந்தது.", "close_owe": " மொத்தம் {owe} கொடுக்க வேண்டும்.",
        "close_due": " {name} க்கு {amt} {d} க்குள்.", "advance": "{name} க்கு {adv} அதிகம் கொடுத்துள்ளோம்.",
    },
    "bn": {
        "ask_bill": "{name} থেকে মাল: {items}। বিল কত টাকার? টাকা বলুন, যেমন '1680 বাকি'। শুধু মাল লিখতে চাইলে 'হ্যাঁ'।",
        "goods": "{name}{new} থেকে মাল: {items}। {money}। ঠিক আছে?", "goods_noitems": "{name}{new}-এর মাল: {money}। ঠিক আছে?",
        "bill": "বিল {v}", "paid": "দিলাম {v}", "owe": "ধার {v}", "due": "{d} এর মধ্যে দিতে হবে", "new": " (নতুন সাপ্লায়ার)",
        "pay": "{name}-কে {amt} দিলাম — লিখব? {name}-এর দেনা {b} থেকে {a} হবে।",
        "saved": "লিখে রাখলাম। {name}-কে এখন {bal} দিতে হবে।", "saved_zero": "লিখে রাখলাম। {name}-এর হিসাব পরিষ্কার।",
        "bal": "{name}-কে {bal} দিতে হবে{due}।", "bal_zero": "{name}-কে কিছু দিতে হবে না।", "bal_due": ", {d} এর মধ্যে", "no_due": " — কোনো তারিখ ঠিক হয়নি",
        "all": "সাপ্লায়ারদের মোট {total} দিতে হবে: {lines}।", "all_zero": "কোনো সাপ্লায়ারকে কিছু দিতে হবে না।",
        "added": "নতুন সাপ্লায়ার যোগ হল: {name}।", "pay_amt": "{name}-কে কত দিলেন?", "overdue": " (তারিখ পেরিয়ে গেছে)",
        "close": "সাপ্লায়ার:", "close_paid": " আজ {paid} দিলাম।", "close_goods": " আজ {goods}-এর মাল এল।", "close_owe": " মোট {owe} দিতে হবে।",
        "close_due": " {name}-কে {amt} {d} এর মধ্যে।", "advance": "{name}-কে {adv} বেশি দেওয়া হয়েছে।",
    },
}


def tx(key: str, lang: str, **kw) -> str:
    T = TEXT.get(lang) or TEXT["hi"]
    return (T.get(key) or TEXT["hi"][key]).format(**kw)


# ----------------------------------------------------------------- demo shop
def seed_demo(conn, shop: int) -> None:
    """Two wholesalers for the demo shop: Sharma Traders (₹2,200 due in 3 days) and Gupta Wholesale
    (₹1,150, due yesterday)."""
    now = ledger.now_ist()
    t = lambda days: (now - timedelta(days=days)).replace(hour=11, minute=0, second=0).isoformat(timespec="seconds")  # noqa: E731
    d = lambda days: (now.date() + timedelta(days=days)).isoformat()  # noqa: E731
    sh = conn.execute("INSERT INTO suppliers(shop_id, name, phone, upi, created_at) VALUES (?,?,?,?,?)",
                      (shop, "Sharma Traders", "9000010001", "sharma.traders@okaxis", t(30))).lastrowid
    gu = conn.execute("INSERT INTO suppliers(shop_id, name, phone, upi, created_at) VALUES (?,?,?,?,?)",
                      (shop, "Gupta Wholesale", "9000010002", None, t(30))).lastrowid
    rows = [(sh, "goods", 320000, 320000, d(3), t(5)), (sh, "paid", 100000, -100000, None, t(2)),
            (gu, "goods", 115000, 115000, d(-1), t(12))]
    for sid, typ, a, eff, due, at in rows:
        conn.execute("""INSERT INTO supplier_entries(shop_id, supplier_id, type, amount_paise, effect_paise, due_date,
                        transcript, language, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                     (shop, sid, typ, a, eff, due, "seed", "hi", at))
    conn.commit()
