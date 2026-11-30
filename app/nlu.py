"""Rule-based understanding of one shopkeeper utterance.

Produces the strict structure the rest of the app relies on:
    {intent, customer, item, quantity, unit, amount, type, language, confidence, ...}
It is deterministic, works offline and is the safety net for the optional LLM:
the LLM may only propose money amounts that also appear in this parse.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from . import lexicon as L
from .numbers import find_phone, parse_numbers, pick_amount, pick_quantity
from .textnorm import has_bengali, has_devanagari, has_tamil, normalize, phonetic_key

STRONG_RECEIVED = L._n(["mil", "मिल", "jama", "chukaye", "chaukaye", "chukaya", "chukai", "lautaye", "lautaya", "wapas", "wapis", "vapas",
                        "paid", "pays", "pay", "returned", "repaid", "deposited", "received", "mile", "mila",
                        "cleared", "bhare", "bhara", "जमा", "चुकाए", "चुकाया", "लौटाए", "लौटाया", "वापस", "मिले",
                        "मिला", "भरे", "kattinaar", "kattinanga", "kattunaanga", "vanthathu", "vandhuchu", "vanthuchu",
                        "கட்டினார்", "கட்டினாங்க", "வந்தது", "வந்துச்சு"]) | L.MR_BN_STRONG_RECEIVED
HINDI_CASE = L._n(["ne", "ko", "ka", "ke", "ki", "se", "ने", "को", "का", "के", "की", "से"])
TO_PARTICLES = L._n(["ko", "को", "ku", "kku", "க்கு", "to"])
NE_PARTICLES = L._n(["ne", "ने"])
EXTRA_GIVEN = L._n(["add", "write", "jodo", "जोड़ो", "daal", "daalo", "dalo"])
TAMIL_SUFFIXES = ("ukku", "kku", "ku", "kitta", "kitte", "oda", "ode", "idam", "க்கு", "கிட்ட", "இடம்", "ோட")


@dataclass
class Parsed:
    text: str
    intent: str = "unknown"          # entry | query | undo | fix | remind | settle | unknown
    language: str | None = None      # hi | en | ta (None = could not tell)
    customer: str | None = None      # name as spoken
    customer_candidates: list = field(default_factory=list)  # [(customer_id, score)]
    new_name: bool = False
    item: str | None = None
    quantity: float | None = None
    unit: str | None = None
    amount: float | None = None
    amount_explicit: bool = False
    amount_unverified: bool = False
    number_values: list = field(default_factory=list)
    type: str | None = None          # sale | credit_given | credit_received
    type_explicit: bool = False
    phone: str | None = None
    ordinal: int | None = None
    query_scope: str | None = None   # customer | total
    yes: bool = False
    no: bool = False
    cancel: bool = False
    skip: bool = False
    new_customer: bool = False
    confidence: float = 0.0
    source: str = "rules"

    def has_fields(self) -> bool:
        return any(v is not None for v in (self.amount, self.customer, self.quantity, self.item)) or self.type_explicit

    def public(self) -> dict:
        d = asdict(self)
        d.pop("customer_candidates", None)
        return d


def detect_language(text: str, toks: list[str]) -> str | None:
    if has_bengali(text):
        return "bn"
    if has_devanagari(text):
        s = set(toks)
        mr = len(s & L.MARATHI_MARKERS) + sum(1 for t in toks if t.endswith(L.TO_SUFFIXES["mr"]) and len(t) > 3)
        return "mr" if mr > len(s & L.HINDI_DEV_MARKERS) else "hi"
    if has_tamil(text):
        return "ta"
    s = set(toks)
    hi, ta, en = len(s & L.HINGLISH_MARKERS), len(s & L.TANGLISH_MARKERS), len(s & L.ENGLISH_MARKERS)
    best = max(hi, ta, en)
    if best == 0:
        return None
    if ta == best:
        return "ta"
    if hi == best:
        return "hi"
    return "en"


def _suffixes_for(tok: str, lang: str | None) -> tuple:
    if has_bengali(tok):
        return L.BENGALI_SUFFIXES
    if has_devanagari(tok):
        return L.MARATHI_SUFFIXES if lang == "mr" else ()
    return TAMIL_SUFFIXES


def _strip_suffix(tok: str, lang: str | None = None) -> str:
    """Case endings glued to names: Tamil 'Rameshukku', Marathi 'अनुला', Bengali 'অনুকে' / 'রমেশের'."""
    for suf in _suffixes_for(tok, lang):
        if tok.endswith(suf) and len(tok) - len(suf) >= 2:
            return tok[: -len(suf)]
    return tok


def _match_known(toks: list[str], customers: list[dict], used: set[int]):
    """Scan 1-3 token windows against known names / nicknames. Returns (span, candidates)."""
    best_score, best_span, cands = 0.0, None, {}
    alias_keys = []
    for c in customers:
        keys = [(phonetic_key(c["name"]), 1.0)]
        if c.get("nickname"):
            keys.append((phonetic_key(f"{c['name']} {c['nickname']}"), 1.0))
            keys.append((phonetic_key(c["nickname"]), 0.97))
        alias_keys.append((c["id"], keys))
    for size in (3, 2, 1):
        for i in range(0, len(toks) - size + 1):
            idx = set(range(i, i + size))
            if idx & used:
                continue
            window = toks[i:i + size]
            if all(w in L.STOPWORDS for w in window) or any(w.isdigit() for w in window):
                continue
            # try the window as spoken and with a case ending removed; the better match wins
            variants = {phonetic_key(" ".join(window)),
                        phonetic_key(" ".join(window[:-1] + [_strip_suffix(window[-1], "mr")])),
                        phonetic_key(" ".join(_strip_suffix(w) for w in window))}
            variants = {v for v in variants if len(v) >= 2}
            if not variants:
                continue
            for cid, keys in alias_keys:
                for k, weight in keys:
                    if not k:
                        continue
                    score = 0.0
                    for key in variants:
                        sc = 1.0 if key == k else SequenceMatcher(None, key, k).ratio()
                        if len(k) <= 4 and key != k and sc < 0.9:
                            continue
                        score = max(score, sc)
                    if not score:
                        continue
                    score *= weight
                    if score >= 0.8:
                        if score > cands.get(cid, 0):
                            cands[cid] = score
                        if score > best_score or (score == best_score and best_span and size > best_span[1] - best_span[0]):
                            best_score, best_span = score, (i, i + size)
    if not cands:
        return None, []
    ranked = sorted(cands.items(), key=lambda kv: -kv[1])
    return best_span, ranked


def _guess_new_name(toks: list[str], used: set[int], lang: str | None = None) -> str | None:
    def ok(i: int) -> bool:
        t = _strip_suffix(toks[i], lang)
        return (i not in used and t not in L.STOPWORDS and toks[i] not in L.STOPWORDS and not t.isdigit() and len(t) >= 2
                and not any(ch.isdigit() for ch in t))

    # "<name> ne/ko/ka ..."
    for i, t in enumerate(toks):
        if t in L.PARTICLES and i > 0:
            for j in range(max(0, i - 3), i):
                if ok(j):
                    # A Hindi particle already marks the case ("Rinku ko", "Pinku ne"), so keep
                    # the name whole; strip Tamil/Marathi endings only when no Hindi particle follows.
                    return toks[j] if t in HINDI_CASE else _strip_suffix(toks[j], lang)
    # English: "<name> paid/took/gave", "to/for/from <name>"
    for i, t in enumerate(toks):
        if t in {"paid", "took", "gave", "owes", "borrowed", "bought", "returned"} and i > 0 and ok(i - 1):
            return toks[i - 1]
        if t in {"to", "for", "from"} and i + 1 < len(toks):
            j = i + 1
            while j < len(toks) and toks[j] in {"the", "mr", "mrs", "ms", "shri"}:
                j += 1
            if j < len(toks) and ok(j):
                return toks[j]
    # Tamil suffix forms: "rameshukku"
    for i, t in enumerate(toks):
        if t != _strip_suffix(t, lang) and ok(i):
            return _strip_suffix(t, lang)
    # a single unknown word next to an amount: "Lakshmi 200 kuduthaar"
    free = [i for i in range(len(toks)) if ok(i)]
    if len(free) == 1:
        return _strip_suffix(toks[free[0]], lang)
    return None


def _pretty(name: str) -> str:
    return name if (has_devanagari(name) or has_tamil(name) or has_bengali(name)) else name.title()


def parse(text: str, customers: list[dict] | None = None) -> Parsed:
    customers = customers or []
    toks = normalize(text).split()
    s = set(toks)
    p = Parsed(text=text)
    p.language = detect_language(text, toks)
    if not toks:
        return p

    phone, phone_idx = find_phone(toks)
    p.phone = phone
    spans = parse_numbers(toks, phone_idx)
    p.number_values = [sp.value for sp in spans]
    amt, qty = pick_amount(spans), pick_quantity(spans)
    used = set(phone_idx)
    for sp in spans:
        used |= set(range(sp.start, sp.end + (1 if sp.kind == "qty" else 0)))
    if amt:
        p.amount, p.amount_explicit = round(amt.value, 2), amt.strong
    if qty:
        p.quantity, p.unit = qty.value, qty.unit

    # customer
    span, cands = _match_known(toks, customers, used)
    if span:
        p.customer = " ".join(toks[span[0]:span[1]])
        p.customer_candidates = cands
        used |= set(range(*span))
    else:
        guess = _guess_new_name(toks, used, p.language)
        if guess:
            p.customer, p.new_name = _pretty(guess), True

    # item
    for i, t in enumerate(toks):
        if t in L.ITEMS and i not in used:
            p.item = t + (" " + toks[i + 1] if i + 1 < len(toks) and toks[i + 1] in {"patti", "पत्ती"} else "")
            used.add(i)
            break
    if not p.item and qty and qty.end + 1 < len(toks):
        cand = toks[qty.end + 1]
        if cand not in L.STOPWORDS and not cand.isdigit():
            p.item = cand
            used.add(qty.end + 1)

    # dialogue flags
    p.yes = bool(s & L.YES_WORDS)
    p.no = bool(s & L.NO_WORDS)
    p.cancel = bool(s & L.CANCEL_WORDS)
    p.skip = bool(s & L.SKIP_WORDS) or "nahi hai" in " ".join(toks)
    p.new_customer = bool(s & L.NEW_CUSTOMER_WORDS)
    for t in toks:
        if t in L.ORDINALS:
            p.ordinal = L.ORDINALS[t]
            break
    if p.ordinal is None and len(toks) <= 2 and amt and amt.value in (1, 2, 3) and not amt.strong:
        p.ordinal = int(amt.value)

    # transaction type
    to_sufs = L.TO_SUFFIXES.get(p.language or "", ())
    has_to = bool(s & TO_PARTICLES) or any(t.endswith(to_sufs) and len(t) > 3 for t in toks if to_sufs)
    weak_recv = bool(s & L.RECEIVED_VERBS) and not (s & STRONG_RECEIVED)
    if s & STRONG_RECEIVED:
        p.type, p.type_explicit = "credit_received", True
    elif s & L.GAVE_BY_ME:
        p.type, p.type_explicit = "credit_given", True
    elif weak_recv and has_to:
        p.type, p.type_explicit = "credit_given", True
    elif weak_recv and not (s & L.GIVEN_WORDS):
        p.type, p.type_explicit = "credit_received", True
    elif s & (L.GIVEN_WORDS | EXTRA_GIVEN):
        p.type, p.type_explicit = "credit_given", True
    elif s & L.SALE_WORDS:
        p.type, p.type_explicit = "sale", True
    elif s & L.PURCHASE_VERBS and p.customer:
        p.type = "credit_given"     # named customer took goods -> almost always credit; read back to confirm
    if p.type == "credit_given" and s & L.SALE_WORDS and not s & L.GIVEN_WORDS:
        p.type = "sale"

    # intent
    if s & L.UNDO_WORDS or (s & L.LAST_WORDS and s & L.REMOVE_WORDS):
        p.intent = "undo"
    elif s & L.LAST_WORDS and s & L.WRONG_WORDS:
        p.intent = "fix"
    elif s & L.REMIND_WORDS:
        p.intent = "remind"
    elif (s & L.QUERY_WORDS or (s & L.BALANCE_WORDS and not p.type_explicit)) and p.amount is None:
        p.intent = "query"
        p.query_scope = "customer" if p.customer and not p.new_name else "total"
        if p.customer and p.new_name and not (s & L.TOTAL_WORDS):
            p.query_scope = "customer"
    elif p.amount is None and (s & L.SETTLE_WORDS or (s & L.FULL_WORDS and s & (L.RECEIVED_VERBS | {"saaf", "barabar", "clear", "साफ", "बराबर"}))
                               or (s & {"hisaab", "hisab", "हिसाब"} and s & {"saaf", "barabar", "clear", "साफ", "बराबर"})):
        p.intent = "settle"
    elif p.amount is not None or p.type_explicit or (p.customer and (p.quantity or p.item)):
        p.intent = "entry"

    # confidence
    c = 0.35
    if p.amount is not None:
        c += 0.25 if amt and amt.strong else 0.2
        if amt and amt.ambiguous:
            c -= 0.1
    if p.type:
        c += 0.2 if p.type_explicit else 0.1
    if p.customer or p.type == "sale":
        c += 0.15 if (p.customer_candidates or p.type == "sale") else 0.1
    if (s & STRONG_RECEIVED or weak_recv) and s & L.GIVEN_WORDS and not has_to:
        c -= 0.15  # mixed signals, e.g. "udhaar ... diye"
    p.confidence = round(max(0.0, min(c, 0.95)), 2)
    return p
