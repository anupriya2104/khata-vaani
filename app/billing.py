"""Understanding shop-counter speech: bill lines, stock arriving, stock questions.

    "tata namak 2 packet, maggi 3 aur cheeni 90 ka"  -> three bill lines
    "tata namak 1 kilo 20 packet aaya"                -> +20 packets of Tata Salt 1 kg
    "maggi kitni bachi" / "kya khatam ho raha hai"    -> stock answers

Rule based and deterministic, like the udhaar parser. The app stores products and stock, never prices:
every rupee on a bill is a number the shopkeeper actually said.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from . import ledger
from . import lexicon as L
from .numbers import parse_numbers
from .textnorm import normalize, phonetic_key

# what customers ask for -> catalogue category
CATEGORY_WORDS = {
    "salt": ["namak", "salt", "सॉल्ट", "साल्ट", "सोल्ट", "salts", "मीठ्", "loon", "uppu", "नमक", "मीठ", "நமக்", "உப்பு", "নুন", "লবণ"],
    "sugar": ["cheeni", "chini", "sugar", "शुगर", "sugars", "shakkar", "चीनी", "शक्कर", "साखर", "sakkarai", "சர்க்கரை", "চিনি"],
    "atta": ["aata", "atta", "flour", "wheat", "अट्टा", "फ्लोर", "कणीक", "kanik", "gehun", "आटा", "पीठ", "আটা"],
    "oil": ["tel", "oil", "ऑयल", "आयल", "oils", "refined", "रिफाइंड", "तेल", "ennai", "எண்ணெய்", "তেল"],
    "milk": ["doodh", "dudh", "milk", "मिल्क", "दूध", "paal", "பால்", "দুধ"],
    "biscuit": ["biscuit", "biscuits", "biskut", "cookie", "cookies", "बिस्किट", "बिस्कीट", "बिस्कुट", "বিস্কুট"],
    "noodles": ["noodles", "noodle", "नूडल", "नूडल्स्", "नूडल्स"],
    "detergent": ["detergent", "washing", "powder", "surf", "पाउडर", "वाशिंग", "डिटर्जेंट"],
    "soap": ["sabun", "saabun", "soap", "soaps", "सोप", "bathing", "साबुन", "साबण", "sopu", "சோப்பு", "সাবান"],
    "tea": ["chai", "chaipatti", "tea", "टी", "tealeaves", "patti", "चाय", "पत्ती", "चहा", "டீ", "চা"],
    "rice": ["chawal", "chaawal", "rice", "राइस", "basmati", "चावल", "तांदूळ", "arisi", "அரிசி", "চাল"],
    "dal": ["dal", "daal", "lentil", "lentils", "pulses", "pulse", "डाल", "दाल", "डाळ", "paruppu", "பருப்பு", "ডাল"],
}
CATEGORY_NAME = {"hi": {"salt": "नमक", "sugar": "चीनी", "atta": "आटा", "oil": "तेल", "milk": "दूध", "biscuit": "बिस्कुट",
                        "noodles": "नूडल्स", "detergent": "सर्फ", "soap": "साबुन", "tea": "चाय पत्ती", "rice": "चावल",
                        "dal": "दाल"},
                 "en": {"salt": "salt", "sugar": "sugar", "atta": "atta", "oil": "oil", "milk": "milk", "biscuit": "biscuit",
                        "noodles": "noodles", "detergent": "detergent", "soap": "soap", "tea": "tea", "rice": "rice", "dal": "dal"},
                 "ta": {"salt": "உப்பு", "sugar": "சர்க்கரை", "atta": "மாவு", "oil": "எண்ணெய்", "milk": "பால்", "biscuit": "பிஸ்கட்",
                        "noodles": "நூடுல்ஸ்", "detergent": "சோப்புத்தூள்", "soap": "சோப்பு", "tea": "டீத்தூள்", "rice": "அரிசி",
                        "dal": "பருப்பு"},
                 "mr": {"salt": "मीठ", "sugar": "साखर", "atta": "पीठ", "oil": "तेल", "milk": "दूध", "biscuit": "बिस्किट",
                        "noodles": "नूडल्स", "detergent": "डिटर्जंट", "soap": "साबण", "tea": "चहा पावडर", "rice": "तांदूळ", "dal": "डाळ"},
                 "bn": {"salt": "নুন", "sugar": "চিনি", "atta": "আটা", "oil": "তেল", "milk": "দুধ", "biscuit": "বিস্কুট",
                        "noodles": "নুডলস", "detergent": "ডিটারজেন্ট", "soap": "সাবান", "tea": "চা পাতা", "rice": "চাল", "dal": "ডাল"}}

_GENERIC = {phonetic_key(w): cat for cat, ws in CATEGORY_WORDS.items() for w in ws}

STOCK_IN_WORDS = L._n(["aaya", "aayi", "aaye", "aya", "aayaa", "aagaya", "aagaye", "arrived", "kharida", "kharide",
                       "kharidi", "mangaya", "mangwaya", "restock", "आया", "आई", "आए", "आये", "खरीदा", "खरीदे",
                       "मंगाया", "आला", "आली", "आले", "এসেছে", "এল", "vandhuchu", "vanthathu", "வந்தது", "வந்துச்சு",
                       "வாங்கினேன்", "घेतले", "কিনলাম", "এসেছে",
                       "came", "come", "delivered", "received", "bought", "purchased", "restocked", "got"])
STOCK_WORDS = L._n(["stock", "स्टॉक", "maal", "माल", "inventory", "ஸ்டாக்", "স্টক", "சரக்கு"])
STOCK_ADD = L._n(["add", "added", "in", "into", "refill", "increase", "jodo", "जोड़ो", "daalo", "dalo", "badhao", "बढ़ाओ"])
LEFT_WORDS = L._n(["bacha", "bache", "bachi", "bachaa", "बचा", "बचे", "बची", "left", "remaining", "baaki", "बाकी",
                   "kitna", "kitne", "kitni", "कितना", "कितने", "कितनी", "how", "many", "much", "மீதி", "எவ்வளவு",
                   "எத்தனை", "किती", "उरले", "उरला", "उरली", "কত", "কতটা", "বাকি", "আছে"])
# goods lost: "2 doodh kharab ho gaye", "1 bread expire ho gaya", "3 ande toot gaye", "chuhe ne 1 packet kaat diya"
DAMAGE_REASONS = {
    "expired": L._n(["expire", "expired", "expiry", "expair", "एक्सपायर", "एक्सपायरी", "एक्स्पायर", "date", "डेट", "कालबाह्य",
                     "காலாவதி", "மேயாத", "মেয়াদ", "মেয়াদোত্তীর্ণ"]),
    "broken": L._n(["toot", "toota", "toote", "tooti", "tut", "tuta", "tute", "टूट", "टूटा", "टूटे", "टूटी", "फूट", "फूटा", "फूटे",
                    "phoot", "phat", "fat", "फट", "फटा", "फटे", "broken", "broke", "leak", "लीक", "फुटले", "फुटली", "உடைந்து",
                    "உடைஞ்சு", "ভেঙে", "ভাঙা", "ফেটে"]),
    "rats": L._n(["chuha", "chuhe", "chuhon", "चूहा", "चूहे", "चूहों", "उंदीर", "उंदराने", "எலி", "ইঁদুর", "rat", "rats",
                  "kaat", "kaata", "kaate", "kutar", "kutra", "काट", "काटा", "काटे", "काटी", "कुतर", "कुतरा", "कुतरे",
                  "कुरतडले", "கடித்தது", "কেটেছে", "কেটে"]),
    "spoiled": L._n(["kharab", "kharaab", "khraab", "khrab", "kharap", "खराब", "ख़राब", "sad", "sada", "sade", "sadi", "सड़",
                     "सड़ा", "सड़े", "सड़ी", "सड", "सडा", "सडे", "बेकार", "bekaar",
                     "spoil", "spoiled", "spoilt", "rotten", "damaged", "damage", "waste", "wasted", "nuksan", "नुकसान",
                     "phenk", "phenka", "फेंक", "फेंका", "सडले", "सडलं", "கெட்டு", "கெட்டுப்போச்சு", "அழுகி", "নষ্ট", "পচে", "পচা"]),
}
DAMAGE_WORDS = frozenset().union(*DAMAGE_REASONS.values())
CUT_WORDS = L._n(["kaat", "kaata", "kaate", "काट", "काटा", "काटे", "काटी"])


def damage_reason(toks) -> str:
    s = set(toks)
    for reason in ("expired", "broken", "rats", "spoiled"):
        if s & DAMAGE_REASONS[reason]:
            return reason
    return "spoiled"


def parse_damage(text: str, products: list[dict] | None = None) -> dict:
    """'2 doodh kharab ho gaye, 1 bread expire' -> lines like stock arriving, with a reason; qty is what was lost"""
    products = products if products is not None else ledger.list_products()
    out = {"lines": [], "choices": [], "unknown": []}
    for toks in segments(text):
        reason = damage_reason(toks)
        body = [t for t in toks if t not in DAMAGE_WORDS | STOCK_WORDS]
        if not body:
            continue
        cands, used, cat = match(body, products)
        cands = narrow_by_size(cands, body)
        if len(cands) != 1:
            if cands:
                out["choices"].append({"toks": body, "used": sorted(used), "options": [c["id"] for c in cands],
                                       "category": cat, "reason": reason})
            else:
                out["unknown"].append(" ".join(body))
            continue
        line = stock_line(cands[0], body)
        if not line.get("qty"):
            # "दो मैगी खराब": with goods, दो/do is 2 (it can't mean "give" here)
            two = L._n(["do", "दो", "dho"])
            if any(t in two for t in body):
                line["qty"] = 2 * (1 if not cands[0]["loose"] else 1)
        line["reason"], line["cost"] = reason, None
        out["lines"].append(line)
    return out


LOW_WORDS = L._n(["khatam", "khatm", "khtm", "kam", "low", "finish", "finished", "खतम", "खत्म", "कम", "shortage",
                  "मंगाना", "mangana", "order", "தீர்ந்து", "தீர்ந்தது", "குறைவு", "कमी", "संपले", "संपत", "শেষ", "কম",
                  "ফুরিয়ে"])
SALES_WORDS = L._n(["bikri", "bikree", "becha", "bechi", "beche", "sale", "sales", "dhandha", "dhanda", "kamai",
                    "galla", "bik", "बिक्री", "बेचा", "धंधा", "कमाई", "गल्ला", "बिका", "विक्री", "বিক্রি", "விற்பனை",
                    "virpanai", "धंदा"])
CASH_WORDS = L._n(["nakad", "naqad", "nagad", "cash", "rokda", "rokra", "rokada", "नकद", "नगद", "कैश", "रोकड़ा",
                   "rokkam", "ரொக்கம்", "रोख", "নগদ", "ক্যাশ"])
UPI_WORDS = L._n(["upi", "gpay", "googlepay", "google", "phonepe", "paytm", "online", "scan", "qr", "bhim",
                  "यूपीआई", "यूपीआय", "युपीआय", "यू पी आय", "ऑनलाइन", "पेटीएम", "फोनपे", "gpay", "யூபிஐ", "ইউপিআই", "অনলাইন"])
UDHAAR_WORDS = L.GIVEN_WORDS | L._n(["account", "tab", "khata", "khate", "खाते", "खाता", "खात्यावर", "खात्यात"])
DONE_WORDS = L._n(["bas", "बस", "total", "टोटल", "kul", "कुल", "hogaya", "itna", "itnaa", "इतना", "bill", "बिल",
                   "finish", "done", "that's", "thats", "bus", "पूरा", "poora", "pura", "போதும்", "pothum", "podhum",
                   "அவ்வளவுதான்", "மொத்தம்", "झाले", "एवढेच", "एकूण", "ব্যস", "মোট", "এইটুকু"])
BILL_WORDS = L._n(["bill", "बिल", "billing", "receipt", "रसीद", "பில்", "বিল"])
SPLIT_RE = re.compile(r",|;|\+|\n|\b(?:and|aur|phir|plus|aani|ani|matrum|mattrum|maththum|apram|appuram|ar|aar|ebong)\b"
                      r"|और|फिर|आणि|आणखी|আর|এবং|மற்றும்|அப்புறம்", re.I)
COUNT_UNITS = {"packet": 1, "piece": 1, "bottle": 1, "dozen": 12, "bori": 1}
BASE = {"kg": ("g", 1000), "g": ("g", 1), "l": ("ml", 1000), "ml": ("ml", 1)}


# ----------------------------------------------------------------- product matching
def _keys(text: str) -> set[str]:
    return {k for k in (phonetic_key(w) for w in normalize(text).split()) if len(k) >= 2}


def _index(products: list[dict]) -> list[tuple[dict, set[str]]]:
    out = []
    for p in products:
        brand = _keys(" ".join(x for x in (p.get("brand"), p["name"], p.get("aliases")) if x))
        out.append((p, {k for k in brand if k not in _GENERIC}))
    return out


def skeleton(key: str) -> str:
    """Consonant outline of a sound key. Tamil script does not mark g/k, b/p or d/t, and vowels drift
    between scripts ('maggi' / 'मॅगी' / 'மேகி' / 'ম্যাগি' -> 'mk'), so names typed in Indian scripts
    are also compared by this outline."""
    s = re.sub(r"(?<=[^aeiou ])j", "", key.replace(" ", ""))          # Bengali ya-phala: 'mjagi' -> 'magi'
    for a, b in (("g", "k"), ("b", "p"), ("d", "t"), ("f", "p"), ("c", "s"), ("z", "s"), ("q", "k"), ("w", "v"),
                 ("y", ""), ("h", "")):
        s = s.replace(a, b)
    s = re.sub(r"[aeiou]", "", s)
    return re.sub(r"(.)\1+", r"\1", s)


def _hit(key: str, keys: set[str]) -> bool:
    if key in keys:
        return True
    return len(key) >= 4 and any(len(k) >= 4 and SequenceMatcher(None, key, k).ratio() >= 0.8 for k in keys)


def _same_size(p: dict, size: tuple[str, float] | None) -> bool:
    if not size or not p.get("size") or p.get("size_unit") not in BASE:
        return False
    base, mul = BASE[p["size_unit"]]
    return base == size[0] and abs(p["size"] * mul - size[1]) < 1e-6


# Words that are never goods, however they sound: khata words and the places in a nickname. Without this,
# Marathi "उधार" and Tamil "தெரு" (street) sounded like "तूर" and started a Toor Dal bill.
PLACE_WORDS = L._n(["gali", "galli", "gully", "mohalla", "mohalle", "street", "road", "chowk", "mandir", "masjid", "school",
                    "गली", "गल्ली", "मोहल्ला", "चौक", "रोड", "मंदिर", "मंदिरवाली", "मंदिरवाला", "मस्जिद", "स्कूल", "शाळा",
                    "तेरु", "தெரு", "கோவில்", "கோயில்", "பள்ளி", "ரோடு", "மந்திர்", "মন্দির", "পাড়া", "পাডা", "গলি",
                    "রাস্তা", "স্কুল", "para", "teru"])
NOT_GOODS = L.GIVEN_WORDS | L.RECEIVED_VERBS | L.NEW_CUSTOMER_WORDS | PLACE_WORDS | L._n(
    ["wala", "wali", "wale", "vala", "vali", "वाला", "वाली", "वाले", "கடன்", "kadan", "ধার", "धार", "बाकी", "baaki"])


def match(toks: list[str], products: list[dict]) -> tuple[list[dict], set[int], str | None]:
    """Products this text names -> (candidates, token positions used, category)."""
    # number words ("अर्धा", "dedh", "two") are never part of a product's name
    nums = {i for sp in parse_numbers(toks) for i in range(sp.start, sp.end)}
    keys = [phonetic_key(t) if not t.isdigit() and t not in NOT_GOODS and i not in nums else ""
            for i, t in enumerate(toks)]
    used: set[int] = set()
    cats = set()
    for i, k in enumerate(keys):
        if k in _GENERIC:
            cats.add(_GENERIC[k])
            used.add(i)
    indic = [bool(re.search(r"[^\x00-\x7f]", t)) for t in toks]
    skels = [skeleton(k) if k and indic[i] else "" for i, k in enumerate(keys)]
    branded = []
    for p, bkeys in _index(products):
        bsk = {skeleton(k) for k in bkeys}
        pos = {i for i, k in enumerate(keys) if k and len(k) >= 2 and (_hit(k, bkeys) or (len(skels[i]) >= 2 and skels[i] in bsk))}
        if pos:
            branded.append((p, pos))
    cat = next(iter(cats)) if len(cats) == 1 else None
    if branded:
        if cats:
            narrowed = [(p, pos) for p, pos in branded if p["category"] in cats]
            if not narrowed:
                # "Aashirvaad salt" when the shop has Aashirvaad only as atta: that item is not in stock.
                # Never offer a different thing (the atta, or Tata salt) for it: no candidates, but the words
                # that named it and its kind come back, so callers know goods were asked for.
                for _, pos in branded:
                    used |= pos
                return [], used, next(iter(cats))
            branded = narrowed
        best = max(len(pos) for _, pos in branded)
        branded = [(p, pos) for p, pos in branded if len(pos) == best]
        for _, pos in branded:
            used |= pos
        return [p for p, _ in branded], used, cat or branded[0][0]["category"]
    if cats:
        in_cat = [p for p in products if p["category"] in cats]
        guess = _brand_by_sound(toks, keys, used, in_cat)
        if guess:                                # "Starter salt" (Tata salt, misheard): the salt brand it sounds like
            pos, picked = guess
            return picked, used | pos, cat
        return in_cat, used, cat
    return [], set(), None


def _brand_by_sound(toks, keys, used, in_cat):
    """With a kind said ('salt') but no brand heard, a word next to it that sounds like one of that kind's brands
    ('starter' ~ 'tata', 'data' ~ 'tata', 'anapurn' ~ 'annapurna'). Only a clear winner counts."""
    import difflib
    brands = {}
    for p in in_cat:
        b = phonetic_key(normalize(p.get("brand") or p["name"]).split()[0]) if (p.get("brand") or p["name"]) else ""
        if b:
            brands.setdefault(b, []).append(p)
    if len(brands) < 2:
        return None
    best = []
    for i, k in enumerate(keys):
        if not k or i in used or len(k) < 3 or k in _GENERIC or toks[i] in L.UNITS or toks[i] in L.STOPWORDS:
            continue
        for b, ps in brands.items():
            best.append((difflib.SequenceMatcher(None, k, b).ratio(), i, b))
    if not best:
        return None
    best.sort(reverse=True)
    top = best[0]
    second = next((x for x in best[1:] if x[2] != top[2]), (0, 0, ""))
    if top[0] >= 0.5 and top[0] - second[0] >= 0.2:
        return {top[1]}, brands[top[2]]
    return None


def _size_span(spans):
    for s in spans:
        if s.kind == "qty" and s.unit in BASE:
            base, mul = BASE[s.unit]
            return s, (base, s.value * mul)
    return None, None


def narrow_by_size(cands: list[dict], toks: list[str]) -> list[dict]:
    _, size = _size_span(parse_numbers(toks))
    if size and len(cands) > 1:
        same = [p for p in cands if _same_size(p, size)]
        return same or cands
    return cands


# ----------------------------------------------------------------- one bill line
EACH_WORDS = L._n(["each", "har", "per", "wala", "waala", "vala", "wali", "हर", "वाला", "वाली", "प्रति"])


def line_for(p: dict, toks: list[str], used: set[int]) -> dict:
    """Quantity and price for product p from the words of its segment.

    The app keeps no prices: the amount is what the shopkeeper says. "tata namak 2 packet 56" -> 2 packs, Rs 56.
    "maggi 3 packet, 14 wala" -> 14 each = Rs 42. If a price (or, for loose goods, a weight) was not said,
    the line is marked `need` and the shopkeeper is asked for it."""
    spans = parse_numbers(toks)
    s = set(toks)
    first_prod = min(used) if used else len(toks)
    qty = spoken = None
    size_sp, size = _size_span(spans)
    count_sp = next((x for x in spans if x.kind == "qty" and x.unit in COUNT_UNITS), None)
    amt = [x for x in spans if x.kind == "amount" and x.strong] or [x for x in spans if x.kind == "amount"]
    plains = [x for x in spans if x.kind == "plain" and x.value > 0]
    if amt:
        spoken = amt[-1].value
    if p["loose"]:
        if size_sp is not None:
            qty = size[1] / 1000
        elif count_sp is not None:
            qty = count_sp.value
    else:
        if count_sp is not None:
            qty = count_sp.value * COUNT_UNITS[count_sp.unit]
        elif size_sp is not None and p.get("size"):
            base, mul = BASE[p["size_unit"]]
            if base == size[0]:
                ratio = size[1] / (p["size"] * mul)
                if ratio >= 1 and abs(ratio - round(ratio)) < 0.01:
                    qty = round(ratio)
    from_pack_size = qty == 1 and count_sp is None and size_sp is not None and not p["loose"]
    rest = []
    for x in plains:
        if qty is None and x.start < first_prod and x.value <= 50 and x.value == int(x.value):
            qty = x.value                                   # "3 parle g"
        else:
            rest.append(x)
    if qty is None and len(rest) >= 2 and rest[0].value <= 50 and spoken is None:
        qty = rest.pop(0).value                             # "maggi 3 42"
    if rest and spoken is None:
        v = rest[-1].value
        if qty is None and v < 10 and v == int(v):
            qty = v                                         # "maggi 3": a count, the price is asked
        else:
            spoken = v
    qty_said = qty is not None and not from_pack_size     # "tata salt 1 kg" names the pack, not a count
    if qty is None and not p["loose"]:
        qty = 1
    amount = None
    if spoken is not None:
        each = bool(s & EACH_WORDS) and qty and qty > 1
        amount = round(spoken * qty, 2) if each else round(spoken, 2)
    price_said = amount is not None
    auto_each = p.get("price") if not price_said else None
    if auto_each and qty is not None:
        amount = round(auto_each * qty, 2)          # no price said: the item's saved price (read back before saving)
    if p["loose"] and qty is None and amount is None:
        need = "qty"           # "चीनी" alone: ask "कितने किलो?" first; the saved rate then gives the price
    else:
        need = "amount" if amount is None else ("qty" if qty is None else None)
    line = {"product_id": p["id"], "name": p["label"], "category": p["category"],
            "qty": round(qty, 3) if qty is not None else None, "unit": p["unit"], "amount": amount,
            "need": need, "qty_said": qty_said, "price_said": price_said, "stock_before": p["stock"]}
    if auto_each:
        line["auto_each"] = auto_each
    if qty is not None and p["stock"] < qty and p.get("counted", True):
        line["short"] = True
    return line


def free_line(toks: list[str]) -> dict | None:
    """An item that is not in the catalogue, sold for a spoken price: 'dhaniya 20'."""
    spans = parse_numbers(toks)
    amt = [s for s in spans if s.kind == "amount"] or [s for s in spans if s.kind == "plain" and s.value > 0]
    if not amt:
        return None
    covered = set()
    for s in spans:
        covered |= set(range(s.start, s.end + (1 if s.kind == "qty" else 0)))
    words = [t for i, t in enumerate(toks) if i not in covered and (t in L.ITEMS or t not in L.STOPWORDS)
             and not t.isdigit() and t not in CASH_WORDS | UPI_WORDS]
    if not words:
        return None
    q = next((s for s in spans if s.kind == "qty"), None)
    name = " ".join(words[:3])
    name = name if not name.isascii() else name.title()
    return {"product_id": None, "name": name, "category": None, "qty": q.value if q else None,
            "unit": q.unit if q else None, "amount": round(amt[-1].value, 2), "need": None,
            "qty_said": bool(q), "price_said": True}


def segments(text: str) -> list[list[str]]:
    """Split a spoken list on 'aur', commas ...; number-only pieces join the next piece."""
    raw = [normalize(x).split() for x in SPLIT_RE.split(text or "")]
    raw = [r for r in raw if r]
    out: list[list[str]] = []
    carry: list[str] = []
    for r in raw:
        numeric = all(t.isdigit() or t in L.NUMBER_WORDS or t in L.MULTIPLIERS or t in L.UNITS
                      or t in L.FIXED_FRACTIONS or t in L.FRACTION_PREFIX for t in r)
        if numeric:
            carry += r
            continue
        out.append(carry + r)
        carry = []
    if carry:
        if out:
            out[-1] += carry
        else:
            out.append(carry)
    return out


def _numish(t: str) -> bool:
    return t.isdigit() or t in L.NUMBER_WORDS or t in L.MULTIPLIERS or t in L.FIXED_FRACTIONS or t in L.FRACTION_PREFIX


# "दो"/"do" also means "give", and Chrome hears English "two" in Hindi/Bengali as "टू"/"তু"/"টু": right before
# goods each of these is the count 2 ("दो मैगी एक पारले जी" is 2 Maggi, 1 Parle-G)
TWO_BEFORE_GOODS = L._n(["do", "दो", "dho", "टू", "तु", "তু", "টু", "too"])


def two_before_goods(toks: list[str], products: list[dict]) -> list[str]:
    out = list(toks)
    for i, t in enumerate(toks[:-1]):
        nxt = toks[i + 1]
        if t in TWO_BEFORE_GOODS and not _numish(nxt) and nxt not in L.UNITS and match([nxt], products)[0]:
            out[i] = "2"
    return out


def split_products(toks: list[str], products: list[dict]) -> list[list[str]]:
    """One piece naming two different goods without 'aur' in between ("2 maggi 1 parle g", which Tamil and
    Bengali speakers often say without 'and') -> one piece per product. When the count comes before the goods
    ("2 maggi"), the count in front of the second product moves with it."""
    if len(toks) < 2 or not products:
        return [toks]
    ids = []
    for t in toks:
        if _numish(t) or t in L.UNITS or t in NOT_GOODS or phonetic_key(t) in _GENERIC:
            ids.append(set())
            continue
        ids.append({p["id"] for p in match([t], products)[0]})
    starts, cur = [], None
    for i, ps in enumerate(ids):
        if not ps:
            continue
        if cur is not None and ps & cur:
            cur = cur & ps
            continue
        starts.append(i)
        cur = ps
    if len(starts) < 2:
        return [toks]
    count_first = any(_numish(t) for t in toks[:starts[0]])
    cuts, prev = [], starts[0]
    for st in starts[1:]:
        c = st
        if count_first:
            while c - 1 > prev and toks[c - 1] in L.UNITS and not toks[c - 1].isdigit():
                c -= 1                                   # "1 packet parle g": the unit ...
            if c - 1 > prev and _numish(toks[c - 1]):
                c -= 1                                   # ... and one number go with it
        cuts.append(c)
        prev = st
    bounds = [0] + cuts + [len(toks)]
    return [toks[a:b] for a, b in zip(bounds, bounds[1:]) if toks[a:b]]


def parse_items(text: str, products: list[dict] | None = None) -> dict:
    """-> {lines: [...], choices: [{toks, used, options, category}], unknown: [segment text]}"""
    products = products if products is not None else ledger.list_products()
    out = {"lines": [], "choices": [], "unknown": [], "missing": []}
    pieces = [part for seg in segments(text) for part in split_products(two_before_goods(seg, products), products)]
    for toks in pieces:
        body = [t for t in toks if t not in CASH_WORDS | UPI_WORDS | STOCK_IN_WORDS | STOCK_WORDS | STOCK_ADD | BILL_WORDS]
        if not body:
            continue
        cands, used, cat = match(body, products)
        cands = narrow_by_size(cands, body)
        if len(cands) == 1:
            out["lines"].append(line_for(cands[0], body, used))
        elif cands:
            out["choices"].append({"toks": body, "used": sorted(used), "options": [c["id"] for c in cands],
                                   "category": cat})
        elif used and cat:                      # a brand + kind the shop does not stock ("Aashirvaad salt")
            # sold only if a price was said after the name ("aashirvaad salt 25"); "एक" before it is a count
            after = [sp for sp in parse_numbers(body) if sp.kind == "amount" or sp.start > max(used)]
            fl = free_line(body) if after else None
            if fl:
                out["lines"].append(fl)          # with a price said it is sold as a loose item
            else:
                said = " ".join(body[i] for i in sorted(used))
                cw = next((t for t in body if phonetic_key(t) in _GENERIC), "")
                out["missing"].append(f"{said} {cw}".strip() if cw and cw not in said.split() else said)
        else:
            fl = free_line(body)
            if fl:
                out["lines"].append(fl)
            elif any(t not in L.STOPWORDS and not t.isdigit() for t in body):
                out["unknown"].append(" ".join(body))
    return out


def mentions_product(text: str, products: list[dict] | None = None) -> bool:
    products = products if products is not None else ledger.list_products()
    return bool(match(normalize(text).split(), products)[0])


# ----------------------------------------------------------------- stock arriving
def parse_stock_in(text: str, products: list[dict] | None = None) -> dict:
    """'tata namak 1 kilo 20 packet aaya, cheeni 50 kilo' -> [{product, qty, cost}]"""
    products = products if products is not None else ledger.list_products()
    out = {"lines": [], "choices": [], "unknown": []}
    for toks in (part for seg in segments(text) for part in split_products(two_before_goods(seg, products), products)):
        body = [t for t in toks if t not in STOCK_IN_WORDS | STOCK_WORDS | STOCK_ADD]
        if not body:
            continue
        cands, used, cat = match(body, products)
        cands = narrow_by_size(cands, body)
        if len(cands) != 1:
            if cands:
                out["choices"].append({"toks": body, "used": sorted(used), "options": [c["id"] for c in cands],
                                       "category": cat})
            else:
                out["unknown"].append(" ".join(body))
            continue
        out["lines"].append(stock_line(cands[0], body))
    return out


def stock_line(p: dict, toks: list[str]) -> dict:
    spans = parse_numbers(toks)
    cost = next((s.value for s in spans if s.kind == "amount" and s.strong), None)
    qty = None
    count_sp = next((s for s in spans if s.kind == "qty" and s.unit in COUNT_UNITS), None)
    size_sp, size = _size_span(spans)
    if p["loose"]:
        if size_sp is not None:
            qty = size[1] / 1000
        elif count_sp is not None:
            qty = count_sp.value
    else:
        if count_sp is not None:
            qty = count_sp.value * COUNT_UNITS[count_sp.unit]
        elif size_sp is not None and p.get("size") and not _same_size(p, size):
            base, mul = BASE[p["size_unit"]]
            r = size[1] / (p["size"] * mul) if base == size[0] else 0
            qty = round(r) if r >= 1 else None
    if qty is None:
        plain = [s for s in spans if s.kind == "plain" and s.value > 0]
        if plain:
            qty = plain[0].value
            if cost is None and len(plain) > 1:
                cost = plain[-1].value
    return {"product_id": p["id"], "name": p["label"], "qty": qty, "unit": p["unit"], "cost": cost,
            "stock_before": p["stock"]}


# ----------------------------------------------------------------- what kind of shop talk is this?
def has_amount_word(s: set) -> bool:
    """'rupaye / ka / ke' next to goods: a sale or a price, not goods being thrown away"""
    return bool(s & L._n(["rupaye", "rupay", "rupees", "rs", "₹", "रुपये", "रुपए", "रुपया"]))


def classify(text: str, has_known_customer: bool, has_amount: bool, products: list[dict]) -> str | None:
    """'bill' | 'stock_in' | 'stock_query' | 'low_stock' | 'sales_today' | None (leave it to the khata flow)."""
    toks = normalize(text).split()
    s = set(toks)
    m = match(toks, products)
    named = bool(m[0]) or bool(m[1] and m[2])          # also goods the shop does not stock ("Aashirvaad salt")
    if s & SALES_WORDS and not has_amount and not has_known_customer and (s & (L.QUERY_WORDS | L.TOTAL_WORDS | LEFT_WORDS)):
        return "sales_today"
    if has_known_customer or s & L.REMOVE_WORDS or s & L.UNDO_WORDS:
        return None
    # "kaat" (cut) is damage only next to goods: "50 kaat do" is a deduction
    # a count said in words counts too: "two packet got damaged"
    if s & DAMAGE_WORDS and not has_amount_word(s) and (named or ((any(t.isdigit() for t in toks) or parse_numbers(toks))
                                                              and s & (DAMAGE_WORDS - CUT_WORDS))):
        return "stock_damage"          # also for goods not in the catalogue: the reply says so
    if named and s & STOCK_IN_WORDS and not (s & LEFT_WORDS - {"baaki", "बाकी"}):
        return "stock_in"
    if named and s & STOCK_WORDS and s & STOCK_ADD:
        return "stock_in"
    if named and (s & LEFT_WORDS or s & STOCK_WORDS) and not has_amount:
        return "stock_query"
    if s & LOW_WORDS and (not named or s & STOCK_WORDS) and not has_amount and not (s & L.GIVEN_WORDS):
        return "low_stock"
    if named or (s & BILL_WORDS):
        return "bill"
    return None


def payment(text: str) -> dict:
    """Payment words in one utterance: method and an amount paid now, if spoken."""
    toks = normalize(text).split()
    s = set(toks)
    spans = parse_numbers(toks)
    amt = [x for x in spans if x.kind in ("amount", "plain") and x.value > 0]
    return {"cash": bool(s & CASH_WORDS), "upi": bool(s & UPI_WORDS), "udhaar": bool(s & UDHAAR_WORDS),
            "amount": amt[0].value if amt else None, "done": bool(s & DONE_WORDS)}
