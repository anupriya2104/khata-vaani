"""Galla match: does the cash drawer add up?

Morning:  "galle mein 2000 se shuru"          -> opening cash
Day:      "chai ka kharcha 150", "bijli ka bill 1200"  -> shop expenses (cash, or UPI if said)
Evening:  "galle mein 4350 hai"               -> "Hona chahiye ₹4,500. ₹150 kam hai."

Expected cash = opening + cash sales (bills paid in cash, plain cash sales) + udhaar paid back in cash
               - expenses paid in cash.
Udhaar payments said with UPI words ("Anup ne 200 UPI se diye") count as UPI, not cash.
Expenses and counts are append-only rows like the ledger; a wrong expense is cancelled by a reversal.
"""
from __future__ import annotations

import re
from .dates import today_ist

from . import ledger
from . import lexicon as L
from .billing import CASH_WORDS, UPI_WORDS
from .numbers import parse_numbers
from .textnorm import normalize

GALLA_WORDS = L._n(["galla", "galle", "gala", "galaa", "galley", "gale", "galay", "galle", "gallay", "gallaa", "गले", "गल्लें",
                    "गल्ल्यात", "गल्ल्यात", "गल्ला", "गल्ला", "गल्ले", "गल्ले", "गला", "drawer", "kallaa",
                    "kalla", "கல்லா", "கல்லாவில்", "கல்லாப்பெட்டி", "கல்லாப்பெட்டியில்", "ক্যাশবাক্স", "ক্যাশবাক্সে", "গল্লা",
                    "cashbox", "till", "counter"])
# English: "opening cash 2000", "cash in drawer 1600"
EN_OPEN_PHRASES = ("opening cash", "opening balance", "started the day with", "start the day with", "morning cash")
OPEN_WORDS = L._n(["shuru", "start", "opening", "subah", "sawere", "savere", "khola", "kholte", "शुरू", "सुबह", "सवेरे",
                   "सकाळी", "सुरुवात", "காலை", "ஆரம்பம்", "தொடக்கம்", "துவக்கம்", "সকালে", "শুরু"])
EXPENSE_WORDS = L._n(["kharcha", "kharch", "kharche", "kharchaa", "kharchi", "expense", "expenses", "खर्च", "खर्चा",
                      "खर्चे", "செலவு", "খরচ", "খরচা"])
CATEGORIES = {
    "bijli": ["bijli", "light", "electricity", "बिजली", "लाइट", "वीज", "மின்சாரம்", "கரண்ட்", "বিদ্যুৎ", "কারেন্ট"],
    "kiraya": ["kiraya", "kiraaya", "rent", "bhada", "bhaada", "किराया", "भाड़ा", "भाडे", "வாடகை", "ভাড়া"],
    "chai-nashta": ["chai", "nashta", "naashta", "khana", "tea", "चाय", "नाश्ता", "खाना", "चहा", "चहाचा", "चहाचे", "नाश्त्याचा",
                    "டீ", "காபி", "চা", "চায়ের", "চায়ের", "চাযের", "জলখাবার"],
    "tankhwah": ["salary", "tankhwah", "tankha", "pagaar", "pagar", "majduri", "mazdoori", "तनख्वाह", "पगार", "मजदूरी",
                 "சம்பளம்", "বেতন"],
    "aana-jaana": ["auto", "rickshaw", "petrol", "diesel", "transport", "gaadi", "ऑटो", "पेट्रोल", "भाड़ा-गाड़ी",
                   "பெட்ரோல்", "পেট্রোল"],
    "paani": ["paani", "pani", "water", "पानी", "पाणी", "தண்ணீர்", "জল"],
    "safai": ["safai", "cleaning", "सफाई", "சுத்தம்", "পরিষ্কার"],
    "phone": ["recharge", "phone", "mobile", "internet", "रिचार्ज"],
}
_CAT = {w: c for c, ws in CATEGORIES.items() for w in L._n(ws)}


ASK_WORDS = L._n(["kitna", "kitne", "kitni", "kitnaa", "kya", "how", "much", "hona", "chahiye", "chaiye", "should",
                  "कितना", "कितने", "कितनी", "क्या", "होना", "चाहिए", "किती", "हवे", "हवेत", "எவ்வளவு", "கத", "কত", "থাকার"])


def _amount(toks: list[str]) -> float | None:
    vals = [s for s in parse_numbers(toks) if s.kind in ("amount", "plain") and s.value > 0]
    strong = [s for s in vals if s.kind == "amount"]
    pick = (strong or vals)
    return round(pick[-1].value, 2) if pick else None


def parse(text: str) -> dict | None:
    """-> {"kind": "open"|"count"|"expense", "amount", "category", "method", "note"} or None."""
    toks = normalize(text).split()
    s = set(toks)
    amt = _amount(toks)
    low = " ".join(str(text or "").lower().split())
    if any(ph in low for ph in EN_OPEN_PHRASES) and not s & EXPENSE_WORDS:
        return {"kind": "open", "amount": amt}                  # "opening cash 2000"
    if s & GALLA_WORDS:
        if s & EXPENSE_WORDS:
            pass  # "galle se 150 kharcha": an expense
        else:
            if amt is None and s & ASK_WORDS and not s & OPEN_WORDS:
                return {"kind": "ask", "amount": None}   # "galle mein kitna hona chahiye?": tell, don't ask
            return {"kind": "open" if s & OPEN_WORDS else "count", "amount": amt}
    cat = next((_CAT[t] for t in toks if t in _CAT), None)
    is_bill_word = bool(s & {"bill", "बिल", "billu"})
    if s & EXPENSE_WORDS or (cat and (is_bill_word or s & L._n(["diya", "diye", "di", "दिया", "दिए", "दी", "bhara",
                                                               "bhare", "भरा", "भरे", "bharna", "paid", "kata"]))):
        note_words = [t for t in toks if t not in EXPENSE_WORDS and t not in L.PARTICLES and t not in L.STOPWORDS
                      and not t.isdigit() and t not in CASH_WORDS | UPI_WORDS and t not in _CAT
                      and t not in GALLA_WORDS and t not in {"bill", "बिल", "diya", "diye", "bhara", "दिया", "भरा"}]
        return {"kind": "expense", "strong": bool(s & EXPENSE_WORDS), "amount": amt, "category": cat or "kharcha",
                "method": "upi" if s & UPI_WORDS else "cash", "note": " ".join(note_words[:4]) or None}
    return None


# ------------------------------------------------------------------ storage
def add_expense(amount: float, category: str, method: str = "cash", note: str | None = None,
                transcript: str | None = None) -> dict:
    if not amount or amount <= 0 or amount > 10_000_000:
        raise ValueError("amount must be positive")
    if method not in ("cash", "upi"):
        raise ValueError("method must be cash or upi")
    category = re.sub(r"[^\w\- ]", "", (category or "kharcha"))[:30] or "kharcha"
    with ledger._lock:
        cur = ledger.db().execute(
            """INSERT INTO expenses(shop_id, amount_paise, category, method, note, transcript, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (ledger.shop_id(), int(round(amount * 100)), category, method, (note or "")[:80] or None,
             (transcript or "")[:300] or None, ledger._now()))
        ledger.db().commit()
    return get_expense(cur.lastrowid)


def get_expense(xid: int) -> dict | None:
    r = ledger._one("""SELECT x.*, (SELECT r.id FROM expenses r WHERE r.reverses_id = x.id) AS reversed_by
                       FROM expenses x WHERE x.id = ? AND x.shop_id = ?""", (xid, ledger.shop_id()))
    if not r:
        return None
    d = dict(r)
    d["amount"] = d.pop("amount_paise") / 100
    return d


def reverse_expense(xid: int) -> dict:
    x = get_expense(xid)
    if not x or x["reverses_id"]:
        raise ValueError("no such expense")
    if x["reversed_by"]:
        raise ValueError("already cancelled")
    with ledger._lock:
        ledger.db().execute("""INSERT INTO expenses(shop_id, amount_paise, category, method, note, transcript,
                               reverses_id, created_at) VALUES (?,?,?,?,?,?,?,?)""",
                            (ledger.shop_id(), int(round(x["amount"] * 100)), x["category"], x["method"], x["note"],
                             "(undo)", xid, ledger._now()))
        ledger.db().commit()
    return get_expense(xid)


def list_expenses(day: str | None = None, limit: int = 100) -> list[dict]:
    q = """SELECT x.id FROM expenses x WHERE x.shop_id = ? AND x.reverses_id IS NULL"""
    args: tuple = (ledger.shop_id(),)
    if day:
        q += " AND substr(x.created_at,1,10) = ?"
        args += (day,)
    return [get_expense(r[0]) for r in ledger._all(q + " ORDER BY x.id DESC LIMIT ?", args + (limit,))]


def last_expense() -> dict | None:
    r = ledger._one("""SELECT id FROM expenses x WHERE shop_id = ? AND reverses_id IS NULL
                       AND NOT EXISTS (SELECT 1 FROM expenses r WHERE r.reverses_id = x.id)
                       ORDER BY id DESC LIMIT 1""", (ledger.shop_id(),))
    return get_expense(r[0]) if r else None


def record_count(kind: str, amount: float, transcript: str | None = None) -> None:
    if kind not in ("open", "close") or amount is None or amount < 0 or amount > 100_000_000:
        raise ValueError("bad count")
    with ledger._lock:
        ledger.db().execute("""INSERT INTO galla_counts(shop_id, kind, amount_paise, transcript, created_at)
                               VALUES (?,?,?,?,?)""",
                            (ledger.shop_id(), kind, int(round(amount * 100)), (transcript or "")[:200] or None,
                             ledger._now()))
        ledger.db().commit()


# ------------------------------------------------------------------ the day's cash
def _is_upi(transcript: str | None) -> bool:
    return bool(set(normalize(transcript or "").split()) & UPI_WORDS)


def today(day: str | None = None) -> dict:
    """Everything that moved cash in or out of the drawer today, and what should be in it now."""
    day = day or today_ist().isoformat()
    sid = ledger.shop_id()

    def last_count(kind):
        r = ledger._one("""SELECT amount_paise, created_at FROM galla_counts WHERE shop_id = ? AND kind = ?
                           AND substr(created_at,1,10) = ? ORDER BY id DESC LIMIT 1""", (sid, kind, day))
        return (r[0] / 100, r[1]) if r else (None, None)

    opening, opened_at = last_count("open")
    counted, counted_at = last_count("close")
    bill_cash = ledger._one("""SELECT COALESCE(SUM(paid_paise),0) FROM bills b WHERE shop_id = ? AND method = 'cash'
                               AND substr(created_at,1,10) = ?
                               AND NOT EXISTS (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id)""", (sid, day))[0] / 100
    live = """FROM entries e WHERE shop_id = ? AND substr(created_at,1,10) = ? AND type = ?
              AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)"""
    plain_sales = ledger._one(f"SELECT COALESCE(SUM(amount_paise),0) {live} AND bill_id IS NULL",
                              (sid, day, "sale"))[0] / 100
    received = ledger._all(f"SELECT amount_paise, transcript {live}", (sid, day, "credit_received"))
    recv_cash = sum(r["amount_paise"] for r in received if not _is_upi(r["transcript"])) / 100
    recv_upi = sum(r["amount_paise"] for r in received if _is_upi(r["transcript"])) / 100
    exp = [x for x in list_expenses(day, 500) if not x["reversed_by"]]
    exp_cash = round(sum(x["amount"] for x in exp if x["method"] == "cash"), 2)
    exp_all = round(sum(x["amount"] for x in exp), 2)
    cash_in = round(bill_cash + plain_sales + recv_cash, 2)
    expected = round((opening or 0) + cash_in - exp_cash, 2) if opening is not None else None
    diff = round(counted - expected, 2) if (counted is not None and expected is not None) else None
    return {"date": day, "opening": opening, "cash_sales": round(bill_cash + plain_sales, 2),
            "cash_received": round(recv_cash, 2), "upi_received": round(recv_upi, 2), "cash_in": cash_in,
            "expenses_cash": exp_cash, "expenses_total": exp_all, "expenses": exp[:20], "expected": expected,
            "counted": counted, "diff": diff}


TEXT = {
    "hi": dict(open_saved="सुबह का गल्ला {amt} लिखा। शाम को गल्ला गिनकर बोलिए, जैसे 'गल्ले में 4350 है' — मिलान हो जाएगा। कितना होना चाहिए, ये भी पूछ सकते हैं।",
               need_open="आज सुबह का गल्ला नहीं लिखा। पहले बोलिए, जैसे 'गल्ले में 2000 से शुरू'।",
               need_amount="गल्ले में कितने रुपये? जैसे 'गल्ले में 4350 है'।",
               match="गल्ला मिल गया ✓ {amt} होना चाहिए था, {amt} है।",
               short="होना चाहिए {exp}, गल्ले में {cnt} है — {d} कम है।",
               extra="होना चाहिए {exp}, गल्ले में {cnt} है — {d} ज़्यादा है।",
               expect="अभी गल्ले में {exp} होना चाहिए।", parts="(सुबह {o} + नकद बिक्री {s} + उधार के नकद {r} − नकद खर्च {x})",
               hint=" कोई खर्च लिखना रह गया? बोलिए, जैसे 'चाय का खर्चा 150'। UPI से आया पैसा गल्ले में नहीं गिना जाता।",
               exp_confirm="खर्चा: {cat}{note}, {amt} ({method})। लिखूँ?",
               exp_saved="खर्चा लिखा: {cat} {amt}। आज कुल खर्च {total}।",
               exp_need="खर्चा कितने रुपये का? जैसे 'चाय का खर्चा 150'।",
               exp_undo="पिछला खर्चा: {cat} {amt}। हटा दूँ? (उलटी एंट्री लिखी जाएगी)",
               exp_undone="खर्चा हटाया: {cat} {amt}।", cash="नकद", upi="UPI",
               rematch=" अब गल्ला मिलान: "),
    "en": dict(open_saved="Morning cash {amt} noted. In the evening count the drawer and say it, like 'galle mein 4350 hai', to match. You can also ask how much it should have.",
               need_open="No opening cash today. First say, for example, 'galle mein 2000 se shuru'.",
               need_amount="How much is in the drawer? For example 'galle mein 4350 hai'.",
               match="Drawer matches ✓ Should be {amt}, and it is {amt}.",
               short="Should be {exp}, the drawer has {cnt} — {d} short.",
               extra="Should be {exp}, the drawer has {cnt} — {d} extra.",
               expect="The drawer should have {exp} now.", parts="(morning {o} + cash sales {s} + udhaar paid in cash {r} − cash expenses {x})",
               hint=" Any expense not written down? Say e.g. 'chai ka kharcha 150'. Money that came by UPI is not in the drawer.",
               exp_confirm="Expense: {cat}{note}, {amt} ({method}). Save it?",
               exp_saved="Expense saved: {cat} {amt}. Total spent today {total}.",
               exp_need="How much was the expense? For example 'chai ka kharcha 150'.",
               exp_undo="Last expense: {cat} {amt}. Remove it? (a reversal is written)",
               exp_undone="Expense removed: {cat} {amt}.", cash="cash", upi="UPI", rematch=" Drawer check now: "),
    "ta": dict(open_saved="காலை கல்லா {amt} எழுதப்பட்டது. மாலை கல்லாவை எண்ணிச் சொல்லுங்கள், 'கல்லாவில் 4350 இருக்கு' போல — சரிபார்க்கிறேன்.",
               need_open="இன்று காலை கல்லா எழுதவில்லை. முதலில் சொல்லுங்கள், உதா: 'கல்லா 2000 ஆரம்பம்'.",
               need_amount="கல்லாவில் எவ்வளவு? உதா: 'கல்லாவில் 4350'.",
               match="கல்லா சரியாக உள்ளது ✓ {amt} இருக்க வேண்டும், {amt} உள்ளது.",
               short="{exp} இருக்க வேண்டும், கல்லாவில் {cnt} — {d} குறைவு.",
               extra="{exp} இருக்க வேண்டும், கல்லாவில் {cnt} — {d} அதிகம்.",
               expect="இப்போது கல்லாவில் {exp} இருக்க வேண்டும்.", parts="(காலை {o} + ரொக்க விற்பனை {s} + கடன் ரொக்க வரவு {r} − ரொக்கச் செலவு {x})",
               hint=" எழுதாத செலவு ஏதாவது? உதா: 'டீ செலவு 150'. UPI பணம் கல்லாவில் இருக்காது.",
               exp_confirm="செலவு: {cat}{note}, {amt} ({method}). எழுதவா?",
               exp_saved="செலவு எழுதப்பட்டது: {cat} {amt}. இன்றைய மொத்தச் செலவு {total}.",
               exp_need="செலவு எவ்வளவு? உதா: 'டீ செலவு 150'.",
               exp_undo="கடைசிச் செலவு: {cat} {amt}. நீக்கவா?", exp_undone="செலவு நீக்கப்பட்டது: {cat} {amt}.",
               cash="ரொக்கம்", upi="UPI", rematch=" இப்போது கல்லா: "),
    "mr": dict(open_saved="सकाळचा गल्ला {amt} लिहिला. संध्याकाळी गल्ला मोजून सांगा, जसे 'गल्ल्यात 4350 आहेत' — जुळवून देतो.",
               need_open="आज सकाळचा गल्ला लिहिला नाही. आधी सांगा, जसे 'गल्ला 2000 ने सुरुवात'.",
               need_amount="गल्ल्यात किती रुपये? जसे 'गल्ल्यात 4350 आहेत'.",
               match="गल्ला जुळला ✓ {amt} हवे होते, {amt} आहेत.",
               short="{exp} हवे होते, गल्ल्यात {cnt} आहेत — {d} कमी.",
               extra="{exp} हवे होते, गल्ल्यात {cnt} आहेत — {d} जास्त.",
               expect="आत्ता गल्ल्यात {exp} असायला हवेत.", parts="(सकाळ {o} + रोख विक्री {s} + उधारीचे रोख {r} − रोख खर्च {x})",
               hint=" एखादा खर्च लिहायचा राहिला? सांगा, जसे 'चहाचा खर्च 150'. UPI ने आलेले पैसे गल्ल्यात नसतात.",
               exp_confirm="खर्च: {cat}{note}, {amt} ({method}). लिहू?",
               exp_saved="खर्च लिहिला: {cat} {amt}. आजचा एकूण खर्च {total}.",
               exp_need="खर्च किती रुपयांचा? जसे 'चहाचा खर्च 150'.",
               exp_undo="मागचा खर्च: {cat} {amt}. काढू?", exp_undone="खर्च काढला: {cat} {amt}.",
               cash="रोख", upi="UPI", rematch=" आता गल्ला: "),
    "bn": dict(open_saved="সকালের ক্যাশবাক্স {amt} লেখা হল। সন্ধ্যায় গুনে বলুন, যেমন 'ক্যাশবাক্সে 4350 আছে' — মিলিয়ে দেব।",
               need_open="আজ সকালের ক্যাশ লেখা হয়নি। আগে বলুন, যেমন 'ক্যাশবাক্সে 2000 দিয়ে শুরু'।",
               need_amount="ক্যাশবাক্সে কত টাকা? যেমন 'ক্যাশবাক্সে 4350 আছে'।",
               match="ক্যাশ মিলে গেছে ✓ {amt} থাকার কথা, {amt} আছে।",
               short="{exp} থাকার কথা, আছে {cnt} — {d} কম।", extra="{exp} থাকার কথা, আছে {cnt} — {d} বেশি।",
               expect="এখন ক্যাশবাক্সে {exp} থাকার কথা।", parts="(সকাল {o} + নগদ বিক্রি {s} + ধারের নগদ {r} − নগদ খরচ {x})",
               hint=" কোনো খরচ লিখতে বাকি? বলুন, যেমন 'চা খরচ 150'। UPI-তে আসা টাকা ক্যাশবাক্সে থাকে না।",
               exp_confirm="খরচ: {cat}{note}, {amt} ({method})। লিখব?",
               exp_saved="খরচ লেখা হল: {cat} {amt}। আজ মোট খরচ {total}।",
               exp_need="খরচ কত টাকার? যেমন 'চা খরচ 150'।",
               exp_undo="আগের খরচ: {cat} {amt}। সরাব?", exp_undone="খরচ সরানো হল: {cat} {amt}।",
               cash="নগদ", upi="UPI", rematch=" এখন ক্যাশ: "),
}
CAT_NAME = {
    "hi": {"bijli": "बिजली", "kiraya": "किराया", "chai-nashta": "चाय-नाश्ता", "tankhwah": "तनख्वाह", "aana-jaana": "आना-जाना",
           "paani": "पानी", "safai": "सफ़ाई", "phone": "फ़ोन", "kharcha": "खर्चा"},
    "mr": {"bijli": "वीज", "kiraya": "भाडे", "chai-nashta": "चहा-नाश्ता", "tankhwah": "पगार", "aana-jaana": "प्रवास",
           "paani": "पाणी", "safai": "साफसफाई", "phone": "फोन", "kharcha": "खर्च"},
    "ta": {"bijli": "மின்சாரம்", "kiraya": "வாடகை", "chai-nashta": "டீ-சிற்றுண்டி", "tankhwah": "சம்பளம்",
           "aana-jaana": "போக்குவரத்து", "paani": "தண்ணீர்", "safai": "சுத்தம்", "phone": "போன்", "kharcha": "செலவு"},
    "bn": {"bijli": "বিদ্যুৎ", "kiraya": "ভাড়া", "chai-nashta": "চা-জলখাবার", "tankhwah": "বেতন", "aana-jaana": "যাতায়াত",
           "paani": "জল", "safai": "পরিষ্কার", "phone": "ফোন", "kharcha": "খরচ"},
    "en": {"bijli": "electricity", "kiraya": "rent", "chai-nashta": "tea and snacks", "tankhwah": "salary",
           "aana-jaana": "transport", "paani": "water", "safai": "cleaning", "phone": "phone", "kharcha": "expense"},
}


def cat_name(cat: str, lang: str) -> str:
    return CAT_NAME.get(lang, CAT_NAME["en"]).get(cat, cat)
