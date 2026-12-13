"""Khata se poochho: the shopkeeper asks about the shop in plain words, in any of the 5 languages.

    "Is hafte kitna udhaar gaya?"          -> total credit given this week
    "Pichle mahine Ramesh ne kitna liya?"  -> one customer's credit last month
    "Is hafte sabse zyada udhaar kisne liya?" -> ranking, with a short table
    "Kal kitni cheeni biki?"               -> quantity of one item sold yesterday

How it works:
  1. Rules turn the question into a small spec: what (credit given / paid back / sales / an item /
     balance / customers), when (today, yesterday, this week ... last N days), for whom, ranking or not.
  2. Only when the rules cannot tell what is asked, and an AI key is set, the AI fills the same spec
     (fixed choices only). It never writes SQL and never gives a number.
  3. Every number comes from this shop's rows, added up here in code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import billing, dates, ledger, llm, nlu
from . import lexicon as L
from .numbers import parse_numbers
from .replies import LANGS, Money, money, render
from .textnorm import normalize, phonetic_key

_n = L._n

# ------------------------------------------------------------------ words
QUESTION = _n([
    "kitna", "kitni", "kitne", "kitnaa", "kaun", "kaunsa", "kaunse", "kisne", "kisko", "kiska", "kiske", "kiski", "kya",
    "कितना", "कितनी", "कितने", "कौन", "कौनसा", "किसने", "किसको", "किसका", "किसके", "किसकी", "क्या",
    "how", "much", "many", "who", "which", "what",
    "किती", "कोणी", "कोणाला", "कोणाचे", "कोणत्या", "काय",
    "কত", "কতো", "কে", "কার", "কাকে", "কোন", "কী", "কি",
    "எவ்வளவு", "எத்தனை", "யார்", "யாரு", "யாருக்கு", "எது", "என்ன", "evvalavu", "ethanai", "yaar", "yaaru",
])
TOP = _n(["sabse", "सबसे", "zyada", "jyada", "ज़्यादा", "ज्यादा", "most", "top", "highest", "biggest",
          "सर्वात", "সবচেয়ে", "সবথেকে", "அதிகம்", "அதிக", "adhigam"])
# periods ---------------------------------------------------------------------------------------
TODAY = _n(["aaj", "आज", "today", "இன்று", "இன்னைக்கு", "inniki", "indru", "আজ", "आजचा", "आजची"])
YESTERDAY = _n(["kal", "कल", "yesterday", "काल", "நேற்று", "netru", "nethu", "গতকাল", "কাল"])
THIS = _n(["is", "iss", "इस", "this", "current", "या", "ह्या", "এই", "இந்த", "intha", "indha"])
LAST = _n(["pichle", "pichhle", "pichla", "pichhla", "पिछले", "पिछला", "last", "previous", "मागच्या", "मागील", "गेल्या",
           "গত", "আগের", "போன", "pona", "கடந்த", "kadandha"])
WEEK = _n(["hafte", "hafta", "haftey", "हफ्ते", "हफ़्ते", "हफ्ता", "week", "आठवड्यात", "आठवडा", "आठवड्याचा", "সপ্তাহে",
           "সপ্তাহ", "வாரம்", "வாரத்தில்", "vaaram"])
MONTH = _n(["mahine", "mahina", "महीने", "महीना", "month", "महिन्यात", "महिना", "মাসে", "মাস", "மாதம்", "மாதத்தில்",
            "maasam", "masam"])
DAYS = _n(["din", "दिन", "days", "day", "दिवसांत", "दिवस", "দিনে", "দিন", "நாள்", "நாட்களில்", "naal"])
# what is asked ---------------------------------------------------------------------------------
GIVEN = _n(["udhaar", "udhar", "उधार", "उधारी", "credit", "liya", "li", "liye", "लिया", "ली", "लिए", "took", "borrowed",
            "taken", "घेतले", "घेतली", "ধার", "নিয়েছে", "নিল", "নিয়েছেন", "கடன்", "kadan", "வாங்கினார்", "வாங்கினாங்க",
            "vaanginaar", "gaya", "गया", "gayi", "गई"])
RECEIVED = _n(["jama", "जमा", "mila", "mile", "मिला", "मिले", "aaya", "aaye", "आया", "आए", "paid", "received", "payment",
               "payments", "मिळाले", "जमा", "জমা", "দিয়েছে", "দিল", "দিয়েছেন", "வரவு", "வந்தது", "கொடுத்தார்",
               "கொடுத்தாங்க", "koduthaar", "varavu"])
GAVE = _n(["diya", "diye", "दिया", "दिए", "दिये", "gave", "दिले", "दिली"])
SALES = _n(["bikri", "बिक्री", "bika", "biki", "bike", "बिका", "बिकी", "बिके", "sale", "sales", "sold", "becha", "bechi",
            "बेचा", "बेची", "dhandha", "धंधा", "विक्री", "विकले", "विकली", "বিক্রি", "বিকল", "বিক্রি", "விற்பனை", "விற்றது",
            "vitrathu", "virpanai"])
# "बिक्री" (sales, a noun) asks for the total; "बिकी / sold" with a word asks about an item
SALES_NOUN = _n(["bikri", "बिक्री", "sale", "sales", "dhandha", "धंधा", "विक्री", "বিক্রি", "விற்பனை", "virpanai"])
BALANCE = L.BALANCE_WORDS
EXPENSE = _n(["kharcha", "kharch", "kharche", "kharchaa", "expense", "expenses", "spent", "खर्च", "खर्चा", "खर्चे",
              "செலவு", "খরচ", "খরচা"])
GALLA = _n(["galla", "galle", "gala", "गल्ला", "गल्ले", "drawer", "cashbox", "கல்லா", "ক্যাশবাক্স"])
CUSTOMERS = _n(["grahak", "ग्राहक", "customers", "customer", "khate", "खाते", "ग्राहकांचे", "খদ্দের", "কাস্টমার",
                "வாடிக்கையாளர்", "வாடிக்கையாளர்கள்", "log", "लोग"])
# "kal kya lana hai?", "what should I buy?": the shopping list (kharid.py)
BUY = _n(["lana", "laana", "lani", "laani", "lane", "laane", "लाना", "लानी", "लाने", "kharidna", "kharidni", "kharidne",
          "khareedna", "khareedni", "खरीदना", "खरीदनी", "खरीदने", "mangana", "mangaana", "mangani", "mangwana", "mangwani",
          "मँगाना", "मंगाना", "मँगानी", "मंगानी", "मंगवाना", "मँगवाना", "मंगवानी", "buy", "bring", "purchase", "restock",
          "shopping", "आणायचं", "आणायचे", "आणायची", "आणायला", "आणावे", "आणावं", "खरेदी", "मागवायचं", "मागवायचे",
          "வாங்கணும்", "வாங்கனும்", "வாங்க", "வாங்கவேண்டும்", "vaanganum", "vanganum", "আনতে", "কিনতে", "আনব", "কিনব"])
# "कुल कितना उधार दिया / gaya", "how much credit was given": the total given, not what is still owed
_GIVEN_PAST = _n(["given", "gave", "liya", "लिया", "ली", "लिए", "took", "taken", "gaya", "गया", "gayi", "गई", "दिले",
                  "घेतले", "घेतली"])
NE, KO = _n(["ne", "ने", "नी", "यांनी"]), _n(["ko", "को", "ला", "কে"])
# words never taken as an item name
_GRAMMAR = QUESTION | TOP | TODAY | YESTERDAY | THIS | LAST | WEEK | MONTH | DAYS | GIVEN | RECEIVED | GAVE | SALES \
    | BALANCE | EXPENSE | CUSTOMERS | NE | KO | L.STOPWORDS | _n(["hua", "hui", "hue", "हुआ", "हुई", "हुए", "hai", "है", "tha", "था",
                                                       "thi", "थी", "batao", "बताओ", "bataiye", "बताइए", "maal", "माल",
                                                       "saman", "सामान", "item", "items", "cheez", "चीज़", "चीज"])


@dataclass
class Spec:
    metric: str                          # given | received | sales | item | balance | customers | expenses | buy
    period: str = "all"                  # today | yesterday | week | last_week | month | last_month | days | all
    days: int = 0
    customer_ids: list[int] = field(default_factory=list)
    products: list[dict] = field(default_factory=list)
    item_word: str | None = None
    top: bool = False
    rank: int = 0                        # "second most" -> 1, "third most" -> 2


# ------------------------------------------------------------------ understanding
def is_question(text: str) -> bool:
    return bool(set(normalize(text).split()) & QUESTION)


def _period(s: set[str], toks: list[str]) -> tuple[str, int]:
    for sp in parse_numbers(toks):
        nxt = toks[sp.end] if sp.end < len(toks) else ""
        if nxt in DAYS and 1 <= sp.value <= 366:
            return "days", int(sp.value)
    if s & WEEK:
        return ("last_week" if s & LAST else "week"), 0
    if s & MONTH:
        return ("last_month" if s & LAST else "month"), 0
    if s & TODAY:
        return "today", 0
    if s & YESTERDAY:
        return "yesterday", 0
    return "all", 0


def _range(period: str, days: int, today: date) -> tuple[date, date]:
    if period == "today":
        return today, today
    if period == "yesterday":
        y = today - timedelta(days=1)
        return y, y
    if period == "week":
        return today - timedelta(days=today.weekday()), today
    if period == "last_week":
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=6)
    if period == "month":
        return today.replace(day=1), today
    if period == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if period == "days":
        return today - timedelta(days=days - 1), today
    return date(2000, 1, 1), today


def understand(text: str, customers: list[dict], products: list[dict]) -> Spec | None:
    """The rule reading of a question, or None when it is not clear what is asked."""
    toks = normalize(text).split()
    s = set(toks)
    if not s & QUESTION and not (s & TOP):
        return None
    if s & GALLA:
        return None                           # "galle mein kitna hona chahiye?" is the galla match's question
    if s & BUY:                               # "kal kya lana hai?", "maggi kitni laani hai?"
        products = products or []
        left = [t for t in toks if t not in BUY]
        prods = billing.match(left, products)[0] if products else []
        return Spec(metric="buy", products=prods)
    period, days = _period(s, toks)
    # any other number ("kisne 500 se zyada liya") is a question these rules do not answer
    nums = [sp for sp in parse_numbers(toks) if not (period == "days" and sp.value == days)]
    if nums:
        return None
    span, cands = nlu._match_known(toks, customers, set())
    cids = [cid for cid, sc in cands if sc >= 0.85 and sc >= cands[0][1] - 0.001] if cands else []
    used = set(range(*span)) if span and cids else set()
    top = bool(s & TOP) or (not cids and bool(s & _n(["kisne", "किसने", "kisko", "किसको", "who", "कोणी", "কে", "யார்",
                                                        "யாரு", "kaun", "कौन"])))

    # an item: a product the shop keeps, or a leftover word next to a sales word
    prods, item_word = [], None
    if s & SALES:                         # "kitni cheeni biki", "sabse zyada kya bika" (not "kya haal hai")
        keep = [i for i in range(len(toks)) if i not in used]
        left = [toks[i] for i in keep]
        cand, hit, _cat = billing.match(left, products) if products else ([], set(), None)
        prods = cand
        if prods:
            # name the item the way the shopkeeper said it ("cheeni", "चीनी", "maggi"), not by its category
            raw = text.split()
            words = raw if len(raw) == len(toks) else toks
            said = [words[keep[j]].strip("?,.।!") for j in sorted(hit)]
            item_word = " ".join(said) or None
        if not prods and not (s & SALES_NOUN):
            rest = [t for t in left if t not in _GRAMMAR and not t.isdigit() and len(t) >= 2]
            item_word = rest[0] if len(rest) == 1 else None

    if s & EXPENSE:
        metric = "expenses"
    elif s & CUSTOMERS and s & QUESTION and not (s & (GIVEN | RECEIVED | SALES | GAVE)) and not cids:
        metric = "customers"
    elif prods or item_word:
        metric = "item"
    elif s & SALES:
        metric = "sales"
    elif s & RECEIVED:
        metric = "received"
    elif s & GIVEN:
        metric = "given"
    elif s & GAVE:
        # "Ramesh ne kitna diya" = he paid; "Ramesh ko kitna diya" = I gave him credit
        metric = "given" if s & KO and not s & NE else "received"
    elif s & BALANCE:
        metric = "balance"
    else:
        return None
    if metric == "balance" and not top:
        return None                           # "Ramesh ka kitna baaki?" is answered by the usual balance reply
    # "how much total credit is due", "कुल कितना उधार है", "एकूण किती उधार बाकी": what is still owed, not
    # everything ever given, so the usual total-balance reply answers it
    if metric == "given" and period == "all" and not cids and not top and (s & (BALANCE | L.TOTAL_WORDS)) \
            and not (s & (GAVE | _GIVEN_PAST)):
        return None
    return Spec(metric=metric, period=period, days=days, customer_ids=cids, products=prods, item_word=item_word,
                top=top and not cids)


# what the AI may answer: fixed choices only, checked below
AI_PROMPT = """You read one question a kirana shopkeeper asks about their own shop (Hindi, English, Marathi, Bengali,
Tamil or a mix). Reply with ONLY one JSON object:
{"metric":"given|received|sales|item|balance|customers|expenses|unknown","period":"today|yesterday|week|last_week|month|last_month|days|all",
 "days":0,"customer":null,"item":null,"top":false}
given = credit (udhaar) given to customers, received = money customers paid back, sales = total sales,
item = how much of one product was sold, balance = what customers still owe, customers = how many customers,
expenses = the shop's own spending (bijli, kiraya, chai ...).
customer / item: the word exactly as said, or null. top = the question asks who/what is highest.
Never answer the question and never give a number other than days."""


def understand_ai(text: str, customers: list[dict], products: list[dict]) -> Spec | None:
    if not llm.enabled():
        return None
    out = llm.ask_json(AI_PROMPT, text)
    if not isinstance(out, dict) or out.get("metric") not in ("given", "received", "sales", "item", "balance", "customers",
                                                              "expenses"):
        return None
    period = out.get("period") if out.get("period") in ("today", "yesterday", "week", "last_week", "month",
                                                          "last_month", "days", "all") else "all"
    try:
        days = int(out.get("days") or 0)
    except (TypeError, ValueError):
        days = 0
    if period == "days" and not 1 <= days <= 366:
        period, days = "all", 0
    cids = []
    if out.get("customer"):
        span, cands = nlu._match_known(normalize(str(out["customer"])).split(), customers, set())
        cids = [cands[0][0]] if cands and cands[0][1] >= 0.85 else []
        if not cids:
            return None                       # a name the shop does not have: do not guess
    prods, item_word = [], None
    if out["metric"] == "item":
        word = normalize(str(out.get("item") or "")).split()
        if not word:
            return None
        prods = billing.match(word, products)[0] if products else []
        item_word = None if prods else word[0]
    return Spec(metric=out["metric"], period=period, days=days, customer_ids=cids, products=prods,
                item_word=item_word, top=bool(out.get("top")) and not cids)


# ------------------------------------------------------------------ numbers (code, never the AI)
LIVE = "id NOT IN (SELECT reverses_id FROM entries WHERE reverses_id IS NOT NULL) AND type != 'reversal'"
NOT_VOID = "b.id NOT IN (SELECT bill_id FROM bill_voids)"


def _sum_entries(kind: str, a: str, b: str, cid: int | None = None) -> tuple[float, int]:
    sql = f"""SELECT COALESCE(SUM(amount_paise),0) AS s, COUNT(*) AS n FROM entries
              WHERE shop_id = ? AND type = ? AND substr(created_at,1,10) BETWEEN ? AND ? AND {LIVE}"""
    args = [ledger.shop_id(), kind, a, b]
    if cid is not None:
        sql += " AND customer_id = ?"
        args.append(cid)
    r = ledger._one(sql, tuple(args))
    return r["s"] / 100, int(r["n"])


def _by_customer(kind: str, a: str, b: str, limit: int = 5) -> list[tuple[int, float, int]]:
    rows = ledger._all(f"""SELECT customer_id, SUM(amount_paise) AS s, COUNT(*) AS n FROM entries
                           WHERE shop_id = ? AND type = ? AND customer_id IS NOT NULL
                           AND substr(created_at,1,10) BETWEEN ? AND ? AND {LIVE}
                           GROUP BY customer_id ORDER BY SUM(amount_paise) DESC, customer_id LIMIT ?""",
                       (ledger.shop_id(), kind, a, b, limit))
    return [(r["customer_id"], r["s"] / 100, int(r["n"])) for r in rows]


def _expenses(a: str, b: str) -> list[tuple[str, float]]:
    """Shop expenses by category (an expense that was taken back is left out)."""
    rows = ledger._all("""SELECT category, SUM(amount_paise) AS s FROM expenses x
                          WHERE shop_id = ? AND reverses_id IS NULL AND substr(created_at,1,10) BETWEEN ? AND ?
                          AND NOT EXISTS (SELECT 1 FROM expenses r WHERE r.reverses_id = x.id)
                          GROUP BY category ORDER BY SUM(amount_paise) DESC""", (ledger.shop_id(), a, b))
    return [(r["category"], r["s"] / 100) for r in rows]


def _sales(a: str, b: str) -> tuple[float, int]:
    bills = ledger._one(f"""SELECT COALESCE(SUM(total_paise),0) AS s, COUNT(*) AS n FROM bills b
                            WHERE b.shop_id = ? AND substr(b.created_at,1,10) BETWEEN ? AND ? AND {NOT_VOID}""",
                        (ledger.shop_id(), a, b))
    loose = ledger._one(f"""SELECT COALESCE(SUM(amount_paise),0) AS s, COUNT(*) AS n FROM entries
                            WHERE shop_id = ? AND type = 'sale' AND bill_id IS NULL
                            AND substr(created_at,1,10) BETWEEN ? AND ? AND {LIVE}""", (ledger.shop_id(), a, b))
    return (bills["s"] + loose["s"]) / 100, int(bills["n"]) + int(loose["n"])


def _item_rows(a: str, b: str) -> list[dict]:
    """Every item sold in the period: bill lines, and spoken entries that named an item and a quantity."""
    rows = [dict(r) for r in ledger._all(f"""SELECT l.product_id, l.name, l.qty, l.unit, l.line_paise AS paise
                                             FROM bill_lines l JOIN bills b ON b.id = l.bill_id
                                             WHERE b.shop_id = ? AND substr(b.created_at,1,10) BETWEEN ? AND ?
                                             AND {NOT_VOID}""", (ledger.shop_id(), a, b))]
    rows += [{"product_id": None, "name": r["item"], "qty": r["quantity"], "unit": r["unit"], "paise": r["amount_paise"]}
             for r in ledger._all(f"""SELECT item, quantity, unit, amount_paise FROM entries
                                      WHERE shop_id = ? AND bill_id IS NULL AND item IS NOT NULL
                                      AND type IN ('sale','credit_given') AND substr(created_at,1,10) BETWEEN ? AND ?
                                      AND {LIVE}""", (ledger.shop_id(), a, b))]
    return rows


def _same_item(row: dict, spec: Spec, products: list[dict]) -> bool:
    ids = {p["id"] for p in spec.products}
    if row["product_id"] is not None:
        return row["product_id"] in ids
    toks = normalize(row["name"] or "").split()
    if spec.products and products:
        hit = billing.match(toks, products)[0]
        if {p["id"] for p in hit} & ids:
            return True
    word = spec.item_word or (spec.products[0]["category"] if spec.products else None)
    return bool(word) and phonetic_key(word) in {phonetic_key(t) for t in toks}


def _qty_text(by_unit: dict[str, float], lang: str) -> str:
    from .replies import qty_text
    parts = [qty_text(round(q, 3), u or None, lang) for u, q in by_unit.items() if q]
    return " + ".join(p for p in parts if p)


# ------------------------------------------------------------------ the answer
PERIOD_TXT = {
    "hi": {"today": "आज", "yesterday": "कल", "week": "इस हफ्ते", "last_week": "पिछले हफ्ते", "month": "इस महीने",
           "last_month": "पिछले महीने", "days": "पिछले {n} दिन में", "all": "अब तक"},
    "en": {"today": "Today", "yesterday": "Yesterday", "week": "This week", "last_week": "Last week",
           "month": "This month", "last_month": "Last month", "days": "In the last {n} days", "all": "So far"},
    "mr": {"today": "आज", "yesterday": "काल", "week": "या आठवड्यात", "last_week": "मागच्या आठवड्यात",
           "month": "या महिन्यात", "last_month": "मागच्या महिन्यात", "days": "मागील {n} दिवसांत", "all": "आतापर्यंत"},
    "bn": {"today": "আজ", "yesterday": "গতকাল", "week": "এই সপ্তাহে", "last_week": "গত সপ্তাহে", "month": "এই মাসে",
           "last_month": "গত মাসে", "days": "গত {n} দিনে", "all": "এখন পর্যন্ত"},
    "ta": {"today": "இன்று", "yesterday": "நேற்று", "week": "இந்த வாரம்", "last_week": "போன வாரம்",
           "month": "இந்த மாதம்", "last_month": "போன மாதம்", "days": "கடந்த {n} நாட்களில்", "all": "இதுவரை"},
}
WHAT_TXT = {
    "hi": {"given": "उधार", "received": "जमा", "sales": "बिक्री", "expenses": "खर्चा"},
    "en": {"given": "credit given", "received": "payments", "sales": "sales", "expenses": "expenses"},
    "mr": {"given": "उधार", "received": "जमा", "sales": "विक्री", "expenses": "खर्च"},
    "bn": {"given": "ধার", "received": "জমা", "sales": "বিক্রি", "expenses": "খরচ"},
    "ta": {"given": "கடன்", "received": "வரவு", "sales": "விற்பனை", "expenses": "செலவு"},
}


def _p(spec: Spec, lang: str) -> str:
    return PERIOD_TXT.get(lang, PERIOD_TXT["en"])[spec.period].format(n=spec.days)


def _label(cid: int) -> str:
    c = ledger.get_customer(cid)
    return c["label"] if c else "?"


def answer(spec: Spec, lang: str, products: list[dict]) -> tuple[dict, dict]:
    """(reply, table) for a spec. The table is shown on screen under the spoken answer."""
    lang = lang if lang in LANGS else "hi"
    a, b = (d.isoformat() for d in _range(spec.period, spec.days, dates.today_ist()))
    p = _p(spec, lang)
    title = render("q_title", lang, p=p)["text"]

    if spec.metric == "buy":
        from . import kharid
        reply, table = kharid.answer(lang, spec.products)
        return reply, {**table, "buy": True}           # the screen reloads the list

    if spec.metric == "customers":
        custs = ledger.list_customers()
        owing = [c for c in custs if c["balance"] > 0]
        return render("q_count", lang, n=len(custs), m=len(owing)), {"title": "", "rows": []}

    if spec.metric == "expenses":
        from . import galla
        cats = _expenses(a, b)
        if not cats:
            return render("q_zero", lang, p=p, what=WHAT_TXT[lang]["expenses"]), {"title": "", "rows": []}
        gl = lang if lang in galla.TEXT else "en"
        rows = [[galla.cat_name(c, gl), money(v, lang)] for c, v in cats]
        return render("q_expenses", lang, p=p, amt=Money(sum(v for _c, v in cats))), \
            {"title": title, "rows": rows if len(rows) > 1 else []}

    if spec.metric == "balance":
        owing = sorted((c for c in ledger.list_customers() if c["balance"] > 0), key=lambda c: -c["balance"])
        if not owing:
            return render("query_total_zero", lang), {"title": "", "rows": []}
        rows = [[c["label"], money(c["balance"], lang)] for c in owing[:5]]
        if spec.rank and spec.rank < len(owing):
            c = owing[spec.rank]
            return (render("q_rank_bal", lang, n=spec.rank + 1, name=c["label"], amt=Money(c["balance"])),
                    {"title": render("q_title_bal", lang)["text"], "rows": rows})
        return (render("q_top_bal", lang, name=owing[0]["label"], amt=Money(owing[0]["balance"])),
                {"title": render("q_title_bal", lang)["text"], "rows": rows})

    if spec.metric in ("given", "received"):
        kind = "credit_given" if spec.metric == "given" else "credit_received"
        if spec.customer_ids:
            rows, first = [], None
            for cid in spec.customer_ids:
                amt, n = _sum_entries(kind, a, b, cid)
                rows.append([_label(cid), money(amt, lang)])
                first = first or (cid, amt, n)
            cid, amt, n = first
            if not amt:
                return render("q_zero_cust", lang, p=p, name=_label(cid), what=WHAT_TXT[lang][spec.metric]), \
                    {"title": "", "rows": []}
            key = "q_given_cust" if spec.metric == "given" else "q_recv_cust"
            return render(key, lang, p=p, name=_label(cid), amt=Money(amt), n=n), \
                {"title": title, "rows": rows if len(rows) > 1 else []}
        if spec.top:
            ranked = _by_customer(kind, a, b)
            if not ranked:
                return render("q_zero", lang, p=p, what=WHAT_TXT[lang][spec.metric]), {"title": "", "rows": []}
            key = "q_top_given" if spec.metric == "given" else "q_top_recv"
            return render(key, lang, p=p, name=_label(ranked[0][0]), amt=Money(ranked[0][1])), \
                {"title": title, "rows": [[_label(c), money(v, lang)] for c, v, _n in ranked]}
        amt, n = _sum_entries(kind, a, b)
        if not amt:
            return render("q_zero", lang, p=p, what=WHAT_TXT[lang][spec.metric]), {"title": "", "rows": []}
        key = "q_given_total" if spec.metric == "given" else "q_recv_total"
        ranked = _by_customer(kind, a, b)
        return render(key, lang, p=p, amt=Money(amt), n=n), \
            {"title": title, "rows": [[_label(c), money(v, lang)] for c, v, _n in ranked]}

    if spec.metric == "sales" and not spec.top:
        amt, n = _sales(a, b)
        if not amt:
            return render("q_zero", lang, p=p, what=WHAT_TXT[lang]["sales"]), {"title": "", "rows": []}
        return render("q_sales_total", lang, p=p, amt=Money(amt), n=n), {"title": "", "rows": []}

    # items: one named item, or "what sold most"
    rows = _item_rows(a, b)
    if spec.metric == "item":
        name = spec.item_word or (spec.products[0]["name"] if spec.products else "?")
        mine = [r for r in rows if _same_item(r, spec, products)]
        if not mine:
            return render("q_item_zero", lang, p=p, item=name), {"title": "", "rows": []}
        by_unit: dict[str, float] = {}
        per_name: dict[str, float] = {}
        for r in mine:
            if r["qty"]:
                by_unit[r["unit"] or ""] = by_unit.get(r["unit"] or "", 0) + float(r["qty"])
            per_name[r["name"]] = per_name.get(r["name"], 0) + r["paise"] / 100
        amt = sum(r["paise"] for r in mine) / 100
        qty = _qty_text(by_unit, lang) or "—"
        table = [[k, money(v, lang)] for k, v in sorted(per_name.items(), key=lambda kv: -kv[1])]
        return render("q_item", lang, p=p, item=name, qty=qty, amt=Money(amt)), \
            {"title": title, "rows": table if len(table) > 1 else []}
    # "sabse zyada kya bika"
    per: dict[str, float] = {}
    for r in rows:
        key = r["name"] or "?"
        if r["product_id"] is not None:
            prod = next((x for x in products if x["id"] == r["product_id"]), None)
            key = prod["name"] if prod else key
        per[key] = per.get(key, 0) + r["paise"] / 100
    if not per:
        return render("q_zero", lang, p=p, what=WHAT_TXT[lang]["sales"]), {"title": "", "rows": []}
    ranked = sorted(per.items(), key=lambda kv: -kv[1])[:5]
    return render("q_top_item", lang, p=p, item=ranked[0][0], amt=Money(ranked[0][1])), \
        {"title": title, "rows": [[k, money(v, lang)] for k, v in ranked]}


def ask(text: str, customers: list[dict], lang: str) -> tuple[dict, dict] | None:
    """(reply, table) when the sentence is a question about the shop, else None (the normal flow goes on)."""
    if not is_question(text):
        return None
    products = ledger.list_products()
    spec = understand(text, customers, products)
    if spec is None:
        spec = understand_ai(text, customers, products)
    if spec is None:
        return None
    w = set(normalize(text).split())
    for n, words in ((1, RANK2), (2, RANK3)):
        if w & words:
            spec.rank = n
    return answer(spec, lang, products)


RANK2 = _n(["second", "2nd", "doosra", "dusra", "doosre", "dusre", "दूसरा", "दूसरे", "दूसरी", "दुसरा", "दुसऱ्या", "দ্বিতীয়",
            "இரண்டாவது"])
RANK3 = _n(["third", "3rd", "teesra", "tisra", "teesre", "तीसरा", "तीसरे", "तिसरा", "তৃতীয়", "மூன்றாவது"])


def help_reply(lang: str) -> dict:
    return render("q_help", lang)
