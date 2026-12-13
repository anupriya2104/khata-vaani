"""Rule-based understanding of one shopkeeper utterance.

Produces the strict structure the rest of the app relies on:
    {intent, customer, item, quantity, unit, amount, type, language, confidence, ...}
It is deterministic, works offline and is the safety net for the optional LLM:
the LLM may only propose money amounts that also appear in this parse.
"""
from __future__ import annotations

import re

from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from . import dates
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
# longest first: "சுனிதாவுக்கு" -> "சுனிதா", "ரமேஷுக்கு" -> "ரமேஷ்", "லட்சுமிக்கு" -> "லட்சுமி"
TAMIL_SUFFIXES = ("ukku", "kku", "ku", "kitta", "kitte", "oda", "ode", "idam", "வுக்கு", "யுக்கு", "ுக்கு", "க்கு",
                  "கிட்ட", "இடம்", "ோட")

# Vaada (promise to pay): "Ramesh bola 15 tareekh ko dega", "Anup will pay next Monday"
PROMISE_VERBS = L._n(["dega", "degi", "denge", "dengi", "dunga", "dungi", "dunge", "doonga", "doongi", "chukayega", "chukaega",
                      "chukayegi", "chukaegi", "chukayenge", "chukaenge", "lautayega", "lautaega", "lautayegi", "bharega",
                      "bharegi", "bharenge", "karega", "karegi", "karenge", "karoonga", "karunga", "करेगा", "करेगी",
                      "करेंगे", "करूंगा", "करूँगा", "देगा", "देगी", "देंगे", "दूंगा", "दूँगा", "दूंगी", "दूँगी",
                      "चुकाएगा", "चुकाएगी", "चुकाएंगे", "चुकायेगा", "लौटाएगा", "लौटाएगी", "भरेगा", "भरेगी", "देईल", "देतील",
                      "देणार", "भरेल", "फेडेल", "चुकवेल", "দেবে", "দেবেন", "দেবো", "দিয়ে দেবে", "মেটাবে", "শোধ",
                      "tharuvaar", "tharuvaanga", "tharuven", "tharuvanga", "kudupaar", "kudupaanga", "kudupen",
                      "தருவார்", "தருவாங்க", "தருவேன்", "கொடுப்பார்", "கொடுப்பாங்க", "கொடுப்பேன்", "தருவதாக"])
PROMISE_NOUNS = L._n(["vaada", "vada", "waada", "wada", "vaadaa", "vayda", "waayda", "वादा", "वादे", "वायदा", "promise",
                      "promised", "promises", "vachan", "वचन", "প্রতিশ্রুতি", "வாக்குறுதி"])
PROMISE_SAY = L._n(["bola", "boli", "bole", "bolta", "kaha", "kahaa", "kahe", "said", "says", "told", "बोला", "बोली",
                    "बोले", "कहा", "म्हणाला", "म्हणाली", "বলেছে", "বলল", "சொன்னார்", "sonnaar", "kiya", "किया", "kar", "कर",
                    "karta", "hai", "है", "ne", "ने", "का", "ka", "ki", "की", "ke", "के"])
VWRITE = L._n(["likho", "likh", "likhna", "likhiye", "likhdo", "लिखो", "लिख", "लिखिए", "note", "add", "write", "jodo",
                "जोड़ो", "लिहा", "লেখো", "লিখুন", "ezhuthu", "எழுது"])
ENGLISH_PROMISE_VERBS = L._n(["pay", "give", "clear", "return", "settle", "repay"])
VQUERY = L._n(["kab", "kiska", "kiske", "kiski", "kis", "kaun", "kon", "kaunsa", "konsa", "kitne", "kya", "dikhao",
               "batao", "list", "show", "when", "whose", "who", "which", "any", "कब", "किसका", "किसके", "किसकी", "कौन",
               "कितने", "क्या", "दिखाओ", "बताओ", "केव्हा", "कोणाचे", "कोणाचा", "কবে", "কার", "কে", "எப்போது",
               "யாருடைய", "யார்", "eppo", "yaar"])
VCANCEL = L.REMOVE_WORDS | L._n(["radd", "khatam", "khatm", "खत्म", "ख़त्म"])
# "pichla theek karo": fix the last entry. "theek" alone means "okay", so it needs "karo" too.
FIX_PAIR = (L._n(["theek", "thik", "theekh", "sahi", "ठीक", "सही"]), L._n(["karo", "kar", "kariye", "kardo", "karna", "करो", "कर", "करिए", "कीजिए"]))


# "रकम बदलो", "naam galat hai": the shopkeeper wants to change one field of the entry being read back.
# These words are never a customer's name.
FIELD_AMOUNT = L._n(["rakam", "raqam", "rakkam", "रकम", "रक़म", "amount", "paisa", "paise", "पैसे", "पैसा", "रक्कम", "தொகை",
                     "thogai", "টাকা", "টাকার", "rupaye", "rupees", "रुपये", "दाम", "daam", "price"])
FIELD_NAME = L._n(["naam", "nam", "नाम", "name", "नाव", "பெயர்", "peyar", "নাম", "grahak", "ग्राहक", "customer", "khata", "खाता"])
CHANGE_WORDS = L._n(["badlo", "badal", "badlav", "badlaav", "badlna", "badliye", "बदलो", "बदल", "बदलाव", "बदलें", "बदलिए",
                     "बदलना", "change", "edit", "galat", "ghalat", "गलत", "ग़लत", "wrong",
                     "बदला", "बदला", "மாற்று", "மாத்து", "தப்பு", "বদলাও", "বদল", "ভুল", "बदला", "चुकीचे", "चुकीची", "बदल"])
FUTURE_OK = L._n(["jama", "जमा", "pay", "pays", "bhare", "bhara", "भरे"])
PAST_DONE = L._n(["kiye", "kiya", "kie", "किए", "किये", "किया", "diye", "diya", "दिए", "दिया"])
# words that point back at a person already named ("अनु को 300 और उसने 500 लिए"): never a customer's name
PRONOUNS = L._n([
    "उसने", "उसको", "उसे", "उसका", "उसकी", "उसके", "वो", "वह", "उन्होंने", "उनको", "उन्हें", "उनका", "उनकी",
    "इसने", "इन्होंने", "इनको", "usne", "usko", "uska", "uski", "uske", "wo", "woh", "unhone", "unhonne", "unko",
    "unhe", "unka", "isne", "inhone", "he", "she", "him", "her", "they", "them", "his",
    "त्याने", "तिने", "त्याला", "तिला", "त्यांनी", "त्यांना", "त्याचे", "সে", "ওকে", "তাকে", "তিনি", "উনি", "ওর", "তার",
    "অவர்", "அவர்", "அவன்", "அவள்", "அவருக்கு", "அவனுக்கு", "அவளுக்கு", "அவங்க", "அவங்களுக்கு", "avar", "avan",
    "aval", "avanga"])
# date words are never a customer's name ("20 tareekh" is not a new customer called Tareekh)
NOT_A_NAME = (PRONOUNS | dates.DATE_MARKERS | frozenset(dates.MONTH) | frozenset(dates.WEEKDAY) | dates.TOMORROW | dates.DAY_AFTER
              | dates.WEEK_WORDS | dates.DAY_WORDS | dates.MONTH_WORDS | PROMISE_NOUNS
              | FIELD_AMOUNT | FIELD_NAME | CHANGE_WORDS | L.CANCEL_WORDS | L.REMOVE_WORDS | L.ENTRY_WORDS
              | L.COMMAND_VERBS
              # "some / any / all": the app's own "कुछ सेव नहीं हुआ" heard back became a customer called कुछ
              | L._n(["कुछ", "kuch", "kuchh", "कोई", "koi", "सब", "sab", "sabhi", "सभी",
                      # "was / happened / went": verb endings, not people
                      "हुआ", "हुई", "हुए", "hua", "hui", "hue", "गया", "गई", "गए", "gaya", "gayi", "था", "थी", "थे",
                      # "came": "आज रमेश आया था 50" had made a customer called "रमेश आया"
                      "आया", "आई", "आए", "आये", "aaya", "aya", "aayi", "aaye", "aye", "आला", "आली", "এসেছিল", "வந்தார்",
                      # "Ramesh came today, he took..." had made a customer called "Ramesh Came"
                      "came", "come", "comes", "went", "visited", "stopped", "dropped", "picked", "grabbed",
                      "collected", "bought", "took", "takes", "taken", "buys", "এসে", "வந்து",
                      "க்கு", "கு",
                      # "said that": "रमेश भाई बोले कि बाकी..." had made "रमेश बोले कि बाकी", "...जैसा बोला" a customer "बो"
                      "बोला", "बोले", "बोली", "बोलो", "कहा", "कहे", "कहती", "कि", "bola", "bole", "boli", "kaha", "kahe"]))


def _promise_words(s: set) -> bool:
    return bool(s & (PROMISE_VERBS | PROMISE_NOUNS)) or ("will" in s and bool(s & ENGLISH_PROMISE_VERBS))


@dataclass
class Parsed:
    text: str
    intent: str = "unknown"          # entry | query | undo | fix | remind | settle | promise | promise_query | promise_cancel | unknown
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
    due: str | None = None           # promise due date, YYYY-MM-DD (India time)
    change_field: str | None = None  # "amount" / "customer": "रकम बदलो", "naam galat hai"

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


def _skeleton(key: str) -> str:
    from .billing import skeleton
    return skeleton(key)


def _match_known(toks: list[str], customers: list[dict], used: set[int]):
    """Scan 1-3 token windows against known names / nicknames. Returns (span, candidates)."""
    best_score, best_span, cands, csize, cspan = 0.0, None, {}, {}, {}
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
            # a word that is never a name ("आया", "था", "उधार") never joins a name: "रमेश आया" is Ramesh
            if size > 1 and any(w in NOT_A_NAME for w in window):
                continue
            # try the window as spoken and with a case ending removed; the better match wins
            variants = {phonetic_key(" ".join(window)),
                        phonetic_key(" ".join(window[:-1] + [_strip_suffix(window[-1], "mr")])),
                        phonetic_key(" ".join(_strip_suffix(w) for w in window))}
            variants = {v for v in variants if len(v) >= 2}
            if not variants:
                continue
            # a name typed in an Indian script ("அனு டெய்லர்") is also compared by its consonant outline,
            # because these scripts do not mark t/d, k/g, p/b and vowels drift between scripts
            indic = any(re.search(r"[^\x00-\x7f]", w) for w in window)
            sk_variants = {_skeleton(v) for v in variants} if indic else set()
            for cid, keys in alias_keys:
                for k, weight in keys:
                    if not k:
                        continue
                    score = 0.0
                    for key in variants:
                        sc = 1.0 if key == k else SequenceMatcher(None, key, k).ratio()
                        if key != k and sc < 0.9 and min(len(k), len(key)) <= 4:
                            continue        # short names: "Sita" is not "Sunita", "Anu" is not "Anup"
                        if key != k and sc < 0.95 and _skeleton(key)[:1] != _skeleton(k)[:1]:
                            continue        # a different first sound is a different person: "Mohan" / "Sohan"
                        score = max(score, sc)
                    if indic and score < 0.95:
                        ks = _skeleton(k)
                        if len(ks) >= 3 and ks in sk_variants:
                            # name + nickname both matched by sound ("அனு டெய்லர்" = "Anu tailor"): as good as exact
                            score = 1.0 if size >= 2 else 0.95
                    if not score:
                        continue
                    score *= weight
                    if score >= 0.8:
                        if score > cands.get(cid, 0) or (score == cands.get(cid) and size > csize.get(cid, 0)):
                            cands[cid] = score
                            csize[cid] = size
                            cspan[cid] = (i, i + size)
                        if score > best_score or (score == best_score and best_span and size > best_span[1] - best_span[0]):
                            best_score, best_span = score, (i, i + size)
    if not cands:
        return None, []
    # only names said at the same place compete: "रमेश को 200 ... सीता को" is not "which of 2 accounts?"
    b0, b1 = best_span
    cands = {cid: sc for cid, sc in cands.items() if cspan[cid][0] < b1 and cspan[cid][1] > b0}
    # "Anu tailor": the customer whose name AND nickname were said beats one who only matched "Anu"
    if best_span and best_span[1] - best_span[0] > 1:
        full = best_span[1] - best_span[0]
        for cid in cands:
            if csize.get(cid, 0) < full and cands[cid] >= best_score - 0.001:
                cands[cid] = round(cands[cid] * 0.9, 4)
    ranked = sorted(cands.items(), key=lambda kv: -kv[1])
    return best_span, ranked


def _guess_new_name(toks: list[str], used: set[int], lang: str | None = None, has_amount: bool = False) -> str | None:
    def ok(i: int) -> bool:
        t = _strip_suffix(toks[i], lang)
        return (i not in used and t not in L.STOPWORDS and toks[i] not in L.STOPWORDS and not t.isdigit() and len(t) >= 2
                and toks[i] not in NOT_A_NAME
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
    # two or three unknown words side by side: a full name ("Suresh Yadav 70 credit")
    if has_amount and 2 <= len(free) <= 3 and free == list(range(free[0], free[0] + len(free))):
        return " ".join(toks[i] for i in free)
    return None


def _pretty(name: str) -> str:
    return name if (has_devanagari(name) or has_tamil(name) or has_bengali(name)) else name.title()


def parse(text: str, customers: list[dict] | None = None) -> Parsed:
    customers = customers or []
    toks = normalize(text).split()
    p = Parsed(text=text)
    p.language = detect_language(text, toks)
    if not toks:
        return p

    # promise to pay: take the date out first, so "15" in "15 tareekh" is not read as an amount
    promise = None
    s0 = set(toks)
    if _promise_words(s0):
        dtoks = normalize(dates.rewrite_numeric(text)).split()
        ds = set(dtoks)
        if ds & PROMISE_NOUNS and ds & VCANCEL:
            promise = "promise_cancel"
        elif ds & PROMISE_NOUNS and ds & VQUERY:
            promise = "promise_query"
        else:
            found = dates.find_due(dtoks)
            verb = bool(ds & PROMISE_VERBS) or ("will" in ds and bool(ds & ENGLISH_PROMISE_VERBS))
            strong = set(ds & STRONG_RECEIVED)
            if ds & PROMISE_VERBS or "will" in ds:      # "will pay", "jama karega" are promises, not payments
                strong -= FUTURE_OK
                if ds & {"jama", "जमा"} and ds & PAST_DONE:
                    strong.add("jama")
            paid_now = strong or (ds & L.RECEIVED_VERBS and ds & NE_PARTICLES)
            if found and paid_now:
                # "200 diye, baaki 15 tareekh ko dega": the payment is the entry; the promise is offered after it
                p.due = found[0].isoformat()
                toks = [t for i, t in enumerate(dtoks) if i not in found[1] and t not in PROMISE_VERBS]
            elif found or verb:
                promise = "promise"
                if found:
                    p.due = found[0].isoformat()
                    dtoks = [t for i, t in enumerate(dtoks) if i not in found[1]]
            elif ds & PROMISE_NOUNS and ds & VWRITE:
                promise = "promise"            # "Lakshmi ka vaada likho": ask the date
            elif ds & PROMISE_NOUNS:
                promise = "promise_query"      # "Ramesh ka vaada?"
        if promise:
            # keep the name and any amount; drop the promise and "he said" words
            toks = [t for t in dtoks if t not in PROMISE_VERBS and t not in PROMISE_NOUNS and t not in PROMISE_SAY
                    and t not in VQUERY and t not in VCANCEL and t not in VWRITE
                    and t not in {"will", "shall"} | ENGLISH_PROMISE_VERBS]
    s = set(toks)

    phone, phone_idx = find_phone(toks)
    p.phone = phone
    timey = dates.not_money(toks)            # "dedh mahine me", "shaam 5 baje": not ₹1.50 / ₹5
    spans = parse_numbers(toks, phone_idx | timey)
    p.number_values = [sp.value for sp in spans]
    amt, qty = pick_amount(spans), pick_quantity(spans)
    used = set(phone_idx) | timey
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
        guess = _guess_new_name(toks, used, p.language, has_amount=bool(amt))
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
    joined = " " + " ".join(toks) + " "
    low = " " + " ".join(str(text or "").lower().split()) + " "
    if any(f" {ph} " in joined or f" {ph} " in low for ph in L.YES_PHRASES):
        p.yes = True
    # "मत लिखो", "don't save", "never mind": cancel, and never yes
    if (s & L.NEGATION_WORDS and s & L.WRITE_WORDS and not amt) or any(f" {ph} " in joined or f" {ph} " in low
                                                          for ph in L.CANCEL_PHRASES):
        p.cancel, p.yes = True, False
    if p.cancel:
        p.yes = False
    # "not correct", "सही नहीं है", "ठीक नहीं": a "not" with a yes word is a no
    elif p.yes and s & L.NEGATION_WORDS and not any(f" {ph} " in low for ph in L.YES_PHRASES):
        p.yes, p.no = False, True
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
    elif s & L.CREDIT_VERBS and p.customer and p.amount is not None:
        p.type, p.type_explicit = "credit_given", True       # "Ramesh ke 50 chadha do", "Ramesh ka 50 jod do"
    elif s & L.BALANCE_WORDS and p.customer and p.amount is not None and not s & L.QUERY_WORDS:
        p.type = "credit_given"                              # "Ramesh pe 50 baaki": read back before saving
    elif s & L.SALE_WORDS:
        p.type, p.type_explicit = "sale", True
    elif s & L.PURCHASE_VERBS and p.customer:
        p.type = "credit_given"     # named customer took goods -> almost always credit; read back to confirm
    if p.type == "credit_given" and s & L.SALE_WORDS and not s & L.GIVEN_WORDS:
        p.type = "sale"

    # "रकम बदलो" / "naam galat hai": which field to change (used while an entry is being read back)
    # "sahi" / "theek" alone mean "correct"; only "sahi karo" / "theek karo" asks for a change
    fix = bool(s & FIX_PAIR[0] and s & FIX_PAIR[1])
    if s & CHANGE_WORDS or s & L.WRONG_WORDS or fix:
        if s & FIELD_AMOUNT:
            p.change_field = "amount"
        elif s & FIELD_NAME:
            p.change_field = "customer"
        elif s & CHANGE_WORDS or fix:
            p.change_field = "any"          # just "बदलाव" / "change": ask what to change
    elif len(toks) <= 2 and s & FIELD_AMOUNT:
        p.change_field = "amount"           # the answer to "what to change?": "रकम"
    elif len(toks) <= 2 and s & FIELD_NAME:
        p.change_field = "customer"         # "नाम"

    # intent
    if promise:
        p.intent = promise
        p.type, p.type_explicit = None, False
    elif s & L.UNDO_WORDS or (s & (L.LAST_WORDS | L.ENTRY_WORDS | L.JUST_WRITTEN) and s & L.REMOVE_WORDS) \
            or (s & L.ENTRY_WORDS and s & L.CANCEL_WORDS) \
            or (s & (L.WRONG_WORDS | L.NO_WORDS) and s & L.REMOVE_WORDS and p.amount is None and not p.customer_candidates):
        p.intent = "undo"            # "galat ho gaya, hata do", "that was wrong, delete it"
    elif (s & L.LAST_WORDS or (s & L.ENTRY_WORDS and p.amount is None and not p.customer_candidates)) \
            and (s & L.WRONG_WORDS or (s & FIX_PAIR[0] and s & FIX_PAIR[1])):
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
    # A sentence that is only a yes / cancel / don't-write phrase ("लिख दो", "मत लिखो", "leave it", "ரத்து செய்")
    # carries no name and no amount: "दो" there is not ₹2, and "मत" is not a new customer.
    if (p.yes or p.cancel) and not p.customer_candidates and not any(ch.isdigit() for ch in str(text)) \
            and _only_command_words(toks):
        p.amount, p.amount_explicit, p.customer, p.new_name, p.item, p.quantity = None, False, None, False, None, None
        p.type_explicit = False
    return p


_COMMAND_FILL = None


def _only_command_words(toks: list[str]) -> bool:
    """True when every word is a yes / no / cancel / write / filler word (nothing that could be a name)."""
    global _COMMAND_FILL
    if _COMMAND_FILL is None:
        _COMMAND_FILL = (L.YES_WORDS | L.NO_WORDS | L.CANCEL_WORDS | L.NEGATION_WORDS | L.WRITE_WORDS | L.COMMAND_VERBS
                         | L.FILLER | L.SKIP_WORDS | L.ENTRY_WORDS | L.REMOVE_WORDS
                         | L._n(["it", "this", "that", "please", "leave", "forget", "never", "mind", "go", "ahead", "do",
                                 "don", "t", "dont", "not", "is", "its",
                                 "दो", "दे", "दें", "जी", "भाई", "bhai", "करा", "दाओ", "দাও", "করো", "কর", "করুন",
                                 "செய்", "செய்யுங்க", "பண்ணு", "சொல்", "रहने", "जाने", "बस", "bas"]))
    words = {t for ph in L.CANCEL_PHRASES + L.YES_PHRASES for t in ph.lower().split()}
    return all(t in _COMMAND_FILL or t in words for t in toks)
