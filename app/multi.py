"""Several khata entries in one sentence:
"Anu tailor 50, Ramesh 100, Lakshmi ne 200 diye" -> three entries, one read-back, one "haan".

split() finds the entries in two ways:
  1. separators: commas, "aur", "phir", "and", "और", "आणि", "আর", "மற்றும்" ...
  2. no separators (speech recognition often drops commas): each known customer's name starts a new entry.
  3. no separators and new names: "<name> ne/ko" after an amount starts a new entry
     ("रमेश को 200 का उधार सीता ने सौ दिए").
It returns entries only when there are 2 to 8 of them and EVERY part is a complete entry (a name and an
amount). Anything else ("doodh aur bread 80", "50 aur 30") stays one sentence for the normal flow.

A part without "udhaar" / "jama" gets no type here: the dialogue asks once for all such parts, because
guessing which way money moved is not safe.
"""
from __future__ import annotations

import re
from datetime import date

from . import dates
from . import lexicon as L
from . import nlu
from .numbers import parse_numbers
from .textnorm import normalize

MAX_ENTRIES = 8
SEP_RE = re.compile(r"[,;\n।|]|\b(?:aur|and|phir|then|plus|baaki|baki)\b|और|फिर|आणि|এবং|\bআর\b|மற்றும்|அப்புறம்"
                    r"|(?<!\S)(?:बाकी|बाक़ी|উর্বরিত|বাকি)(?!\S)", re.I)
REMOVE = L.REMOVE_WORDS | L._n(["hatao", "हटाओ", "remove", "nikalo", "निकालो", "काढा", "বাদ", "নীক্কু", "நீக்கு"])


def _complete(p: nlu.Parsed) -> bool:
    return p.intent in ("entry", "unknown") and p.amount is not None and bool(p.customer) and p.type != "sale"


def _promise(part: str, p: nlu.Parsed) -> date | None:
    """'…बाकी 300 अगले हफ्ते देगा': a promise inside the sentence (a name, an amount and a date)."""
    if not (p.customer and p.amount is not None and p.intent in ("promise", "entry", "unknown")):
        return None
    if p.intent != "promise" and not (set(normalize(part).split()) & PROMISE_VERBS):
        return None
    f = dates.find_due(normalize(dates.rewrite_numeric(part)).split())
    return f[0] if f and f[0] > dates.today_ist() else None


# "देगा / देंगे / will pay / देईल / দেবে / தருவார்": the money comes later, so it is a promise, not a payment
PROMISE_VERBS = L._n(["dega", "degi", "denge", "dedega", "chukayega", "देगा", "देगी", "देंगे", "दे देगा", "चुकाएगा", "लौटाएगा",
                      "will", "pay", "देईल", "देतील", "দেবে", "দেবেন", "தருவார்", "தருவாங்க", "kudupaar"])
GOODS = ("item", "quantity")
# a part that names no person carries on with the person before it: "रमेश ने 50 दिए और 100 लिए"
_PARTICLE_WORDS = L._n(["ne", "ko", "ne", "ला", "ने", "को", "ना", "নে", "কে", "க்கு", "kitta", "ட"])


def _particle(part: str) -> str | None:
    for w in normalize(part).split():
        if w in L.PARTICLES:
            return w
    return None


def _has_type_word(part: str) -> bool:
    return nlu.parse(part, []).type in ("credit_given", "credit_received")


def _read(parts: list[str], customers: list[dict]) -> list[dict] | None:
    """Understand the parts together, the way a person hears the whole sentence:
    - a part with no name is about the person before it ("रमेश ने 50 दिए और 100 लिए", "Ramesh paid 50 and took 100")
    - a part with no verb takes the verb before it when it is built the same way ("रमेश ने 100 दिए और अनूप ने 50")
    - '…बाकी 300 अगले हफ्ते देगा' is a promise with a date, not money received."""
    out, prev, prev_part = [], None, None
    for part in parts:
        p = nlu.parse(part, customers)
        if (prev is not None and not p.customer and prev.customer
                and prev.type in ("credit_given", "credit_received")      # the first part says what happened
                and (p.amount is not None or p.intent == "promise") and not any(getattr(p, g) for g in GOODS)):
            q = nlu.parse(f"{prev.customer} {part}", customers)
            if q.customer:
                p = q
        if any(getattr(p, g) for g in GOODS) and len(parts) > 1 and prev is not None:
            return None                      # goods: a bill, not a list of payments (billing handles it)
        # "Ramesh took 50, he will pay on Monday": a promise with no amount of its own is for the udhaar just said
        if prev is not None and p.amount is None and prev.type == "credit_given" and prev.amount is not None \
                and (p.intent == "promise" or set(normalize(part).split()) & PROMISE_VERBS):
            if not p.customer:
                q = nlu.parse(f"{prev.customer} {part}", customers)
                if q.customer:
                    p = q
            if p.customer and p.amount is None:
                p.amount = prev.amount
        due = _promise(part, p) if prev is not None else None
        if due:
            out.append({"text": part, "parsed": p, "promise_due": due})
            prev, prev_part = p, part
            continue
        if (prev is not None and p.type is None and prev.type in ("credit_given", "credit_received")
                and p.customer and p.amount is not None and not _has_type_word(part)
                and _particle(part) and _particle(part) == _particle(prev_part or "")):
            p.type = prev.type
        if not _complete(p):
            return None
        out.append({"text": part, "parsed": p})
        prev, prev_part = p, part
    if not any("promise_due" not in o for o in out):
        return None
    return out


_NUM_AND = re.compile(r"(?<=\S)\s+(and|aur|और|ani|আর)\s+(?=\S)", re.I)


def _keep_numbers(text: str) -> str:
    """'two hundred and fifty', 'teen sau aur pachaas': an 'and' between number words is part of the number."""
    def is_num(w: str) -> bool:
        w = normalize(w)
        return bool(w) and (w.isdigit() or w in L.NUMBER_WORDS or w in L.MULTIPLIERS if hasattr(L, "MULTIPLIERS") else w in L.NUMBER_WORDS)

    def sub(m: re.Match) -> str:
        before = text[:m.start()].split()[-1:] or [""]
        after = text[m.end():].split()[:1] or [""]
        return f" {m.group(1)}\u2063 " if is_num(before[0]) and is_num(after[0]) else m.group(0)
    return _NUM_AND.sub(sub, text)


def _by_separators(text: str) -> list[str]:
    kept = _keep_numbers(text)
    if "\u2063" in kept:
        return []                                  # a number with 'and' in it: one entry, the normal flow
    return [s.strip() for s in SEP_RE.split(text) if s and s.strip()]


def _by_names(text: str, customers: list[dict]) -> list[str]:
    """No separators: cut the sentence where each known customer's name begins."""
    toks = normalize(text).split()
    raw = text.split()
    if len(toks) != len(raw):           # normalisation changed the word count: cannot map back safely
        raw = toks
    starts, used = [], set()
    while True:
        span, cands = nlu._match_known(toks, customers, used)
        if not span or not cands or cands[0][1] < 0.85:
            break
        starts.append(span[0])
        used |= set(range(*span))
    starts = sorted(set(starts))
    if len(starts) < 2:
        return []
    starts[0] = 0
    bounds = starts + [len(toks)]
    return [" ".join(raw[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]


def _by_particles(text: str) -> list[str]:
    """No separators, names not in the khata yet: a word followed by ne/ko/se, after an amount, starts a new entry."""
    toks = normalize(text).split()
    raw = text.split()
    if len(toks) != len(raw):
        raw = toks
    num_at = {i for sp in parse_numbers(toks) for i in range(sp.start, sp.end)}
    starts, seen_amount = [0], False
    for i, t in enumerate(toks):
        if (seen_amount and i > starts[-1] and i + 1 < len(toks) and toks[i + 1] in L.PARTICLES
                and i not in num_at and t not in L.STOPWORDS and not any(ch.isdigit() for ch in t)):
            starts.append(i)
            seen_amount = False
        if i in num_at:
            seen_amount = True
    if len(starts) < 2:
        return []
    bounds = starts + [len(toks)]
    return [" ".join(raw[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]


def split(text: str, customers: list[dict]) -> list[dict] | None:
    """[{text, parsed[, promise_due]}, ...] when the sentence holds 2-8 entries (or entries and a promise), else None."""
    for parts in (_by_separators(text), _by_names(text, customers), _by_particles(text)):
        if not 2 <= len(parts) <= MAX_ENTRIES:
            continue
        got = _read(parts, customers)
        if got:
            return got
    return None



# ---------------------------------------------------------------- when the rules cannot split it: ask the LLM
def _said(name: str, text: str) -> bool:
    """Every word of the name is in the sentence (as written, or sounding the same)."""
    from .nlu import phonetic_key
    toks = normalize(text).split()
    keys = {phonetic_key(t) for t in toks} | set(toks)
    return all(w in keys or phonetic_key(w) in keys for w in normalize(name).split())


KINDS = {"credit_given", "credit_received", "promise"}


def split_llm(text: str, customers: list[dict]) -> list[dict] | None:
    """The LLM lists the actions; each one is checked before it may become a line in the read-back:
    its amount must be a number the shopkeeper said, its name must be in the sentence, and a promise's date is
    worked out by our own date code from the time words. Any doubt: None (the normal flow takes over)."""
    from . import llm
    if not llm.enabled():
        return None
    toks = normalize(text).split()
    heard = {round(sp.value, 2) for sp in parse_numbers(toks)}
    if len(heard) < 2 or not SEP_RE.search(text):
        return None                                   # one amount, or no joining word: the normal flow is right
    acts = llm.read_actions(text)
    if not acts or not 2 <= len(acts) <= MAX_ENTRIES:
        return None
    low = text.lower()
    out = []
    for a in acts:
        if not isinstance(a, dict) or a.get("kind") not in KINDS:
            return None
        name, amt = str(a.get("customer") or "").strip(), a.get("amount")
        if not name or not isinstance(amt, (int, float)) or round(float(amt), 2) not in heard:
            return None                               # a name or an amount that was not said
        if not _said(name, text):
            return None                               # a name that is not in the sentence
        part = f"{name} {int(amt) if float(amt).is_integer() else amt}"
        if a["kind"] == "promise":
            f = dates.find_due(normalize(dates.rewrite_numeric(str(a.get("when") or ""))).split())
            if not f or f[0] <= dates.today_ist():
                return None
            p = nlu.parse(part + " dega", customers)
            if not p.customer:
                return None
            p.amount = float(amt)
            out.append({"text": text, "parsed": p, "promise_due": f[0]})
            continue
        p = nlu.parse(part + (" udhaar" if a["kind"] == "credit_given" else " jama"), customers)
        if not p.customer or p.amount is None or p.type != a["kind"]:
            return None
        out.append({"text": text, "parsed": p})
    if not any("promise_due" not in o for o in out):
        return None
    return out
