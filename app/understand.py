"""The AI reads what the shopkeeper meant, when the fixed rules are unsure or got it wrong.

The rules stay the first step: they are instant and they never invent anything. When an AI key is set, this
module is asked for a second reading in the cases where the rules are weakest:

  * the rules did not understand the sentence at all (in any state, also while a question is waiting);
  * a long, free sentence from idle whose rule reading opens a NEW customer, has several parts, asks
    "which one?", or comes back with a non-answer ("nothing is waiting", "no account found");
  * a sentence with a pronoun ("उसने", "he", "त्याने") or a describing word for the customer.

The AI does not write anything itself. It returns what it understood (entries, a question about the
ledger, an answer to a waiting question, or plain talk), and this module rewrites that as a short, standard
sentence that the rules already handle perfectly ("Anu tailor ko 300 udhaar, Anu tailor ko 500 udhaar").
The rules then make the read-back card, so every entry is still read back and needs a "हाँ".

Guard rails (anything that fails one is dropped and the rules' own answer stands):
  * an amount must be a number that was actually said;
  * a customer must be one from the shop's list, or a new name that was actually said;
    pronouns never become names;
  * a promise date is worked out by our own date code, never by the AI;
  * plain-talk replies never claim that anything was saved, and are at most two short sentences.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata

import httpx

from . import dates, llm, nlu
from .numbers import parse_numbers
from .textnorm import normalize, phonetic_key

PRONOUNS = nlu.PRONOUNS

KINDS = ("credit_given", "credit_received", "promise")

SYSTEM = """You are the ears of "Khata Vaani", a voice app that runs an Indian kirana shop's counter: the udhaar khata
(credit ledger), bills with stock, stock questions, suppliers, the cash drawer (galla), expenses, payment
reminders and the day's close. The shopkeeper talks to it. You get ONE thing the shopkeeper said (Hindi, English, Marathi, Bengali, Tamil or a mix, any
script; speech recognition may have mangled words, e.g. "Taylor" for "tailor"), the shop's customer list, and
the question the app is waiting on (if any). Understand it the way a sensible shop assistant would: by meaning,
not by keywords. Reply with ONLY one JSON object:
{"kind":"entries|answer|question|chat","actions":[],"answer":null,"choice":null,"rewrite":null,"reply":null}

kind = "entries": money or goods with customers. "actions" lists EVERY one in the order said:
 {"kind":"credit_given|credit_received|promise","customer_id":<id from the list or null>,"name":"<person as spoken>",
  "amount":<rupees or null>,"item":null,"quantity":null,"unit":null,"when":null}
 - credit_given: customer took goods/money on udhaar ("ko 50 udhaar", "le gaye", "liya", "pehle liya tha" = an
   older udhaar still to record, "took", "ghetle", "nilo", "vaanginaar").
 - credit_received: customer paid / returned money ("ne 50 diye", "lauta diye", "jama", "paid", "dile", "dilo").
 - promise: customer WILL pay later ("baaki 300 agle hafte dega", "will pay Monday"); "when" = the time words as said.
   "paise baad mein denge" with no date is NOT a promise; it only means the goods were on udhaar.
 - Pronouns (usne, uska, wo, he, she, त्याने, সে, அவர்) mean the person named before them.
 - customer_id: pick from the list using the name AND any describing words (tailor, chai wala, mandir gali,
   dudh wala). If the name fits two customers and nothing says which, customer_id = null (the app will ask).
   If the person is not in the list, customer_id = null and "name" = the name as spoken (without ji/bhai/didi).
 - amount: only a number that was said (dedh sau=150, dhai sau=250, sava sau=125, paune do sau=175). Never guess.
   item/quantity/unit: goods if said (unit one of kg,g,l,ml,packet,dozen,piece,bottle).
kind = "answer": the app is waiting on a question and this answers it. "answer" = "yes" | "no" | "cancel", or
 "choice" = the option number they picked (they may say the describing word, e.g. "Anu Taylor" -> the tailor one).
kind = "question": they ask about the shop's records (who owes what, balances, totals, sales, today, a customer's
 khata, promises, stock of an item, what to buy) or give a command to the app (make a bill, undo last entry, send
 reminder, add an expense, close the day, open a page).
 "rewrite" = the same thing as a short plain Hinglish sentence, e.g. "Ramesh ka kitna baaki hai",
 "sabse zyada baaki kiska hai", "aaj kitna udhaar gaya", "aaj ki bikri kitni", "pichli entry hatao",
 "Ramesh ko reminder bhejo", "dukaan band karo", "Ramesh ke naam pe bill banao", "naya bill", "Maggi kitna stock hai",
 "kal kya lana hai", "chai ka kharcha 100", "stock dikhao", "home".
kind = "chat": anything else - a greeting, a question about the app or about you, a general question, small
 talk, or they are confused. "reply" = a short friendly answer (at most 2 short sentences) in REPLY_LANG, as the
 shop's voice helper. You cannot know news, weather or prices outside this shop: say so in a few words. When it
 helps, end with one example of what they can say (e.g. "रमेश को 50 उधार"). Never say anything was saved, and never
 say the app cannot do bills, stock, suppliers, cash or expenses: it can.
Never invent a name, an amount or an id that is not there."""

SHOTS = [
    ({"said": "अनु को तीन सौ रुपया उधार और उसने पाँच सौ रुपया पहले लिया था", "waiting_on": None},
     {"kind": "entries", "actions": [
         {"kind": "credit_given", "customer_id": None, "name": "अनु", "amount": 300, "item": None, "quantity": None,
          "unit": None, "when": None},
         {"kind": "credit_given", "customer_id": None, "name": "अनु", "amount": 500, "item": None, "quantity": None,
          "unit": None, "when": None}]}),
    ({"said": "वो जो चाय वाला रमेश है ना उसको 80 रुपये लिख दो", "waiting_on": None},
     {"kind": "entries", "actions": [{"kind": "credit_given", "customer_id": 3, "name": "रमेश", "amount": 80,
                                      "item": None, "quantity": None, "unit": None, "when": None}]}),
    ({"said": "Anu Taylor", "waiting_on": "₹300 वाली एंट्री किसकी है? 1. Anu (tailor); 2. Anu (mandir gali)"},
     {"kind": "answer", "choice": 1}),
    ({"said": "भाई आज कितना पैसा आया", "waiting_on": None}, {"kind": "question", "rewrite": "aaj kitna jama hua"}),
    ({"said": "तुम क्या क्या कर सकते हो", "waiting_on": None},
     {"kind": "chat", "reply": "मैं आपका उधार-खाता बोलकर लिखता हूँ और हिसाब बताता हूँ। जैसे बोलिए: 'रमेश को 50 उधार'।"}),
]
SHOT_CUSTOMERS = "1 | Anu | tailor\n2 | Anu | mandir gali\n3 | Ramesh | chai stall"

LANG_NAMES = {"hi": "Hindi", "en": "English", "mr": "Marathi", "bn": "Bengali", "ta": "Tamil"}


def _customer_list(customers: list[dict], limit: int = 120) -> str:
    rows = []
    for c in customers[:limit]:
        rows.append(f"{c['id']} | {c.get('name') or ''} | {c.get('nickname') or ''}")
    return "\n".join(rows) or "(no customers yet)"


def ask(text: str, customers: list[dict], reply_lang: str, waiting_on: str | None = None,
        timeout: float | None = None) -> dict | None:
    """The AI's reading as a dict, or None on any error / timeout / no key."""
    cfg = llm.config()
    if not cfg["key"]:
        return None
    timeout = timeout or float(os.environ.get("LLM_TIMEOUT", "6"))
    sys_msg = SYSTEM.replace("REPLY_LANG", LANG_NAMES.get(reply_lang, "Hindi"))
    msgs = [{"role": "system", "content": sys_msg}]
    for u, a in SHOTS:
        msgs.append({"role": "user", "content": json.dumps({"customers": SHOT_CUSTOMERS, **u}, ensure_ascii=False)})
        msgs.append({"role": "assistant", "content": json.dumps(a, ensure_ascii=False)})
    msgs.append({"role": "user", "content": json.dumps(
        {"customers": _customer_list(customers), "said": text, "waiting_on": waiting_on}, ensure_ascii=False)})
    headers = {"Authorization": f"Bearer {cfg['key']}", "Content-Type": "application/json"}
    if "sarvam.ai" in cfg["base"]:
        headers["api-subscription-key"] = cfg["key"]
    body = {"model": cfg["model"], "messages": msgs, "temperature": 0, "max_tokens": 500,
            "response_format": {"type": "json_object"}}
    LAST.clear()
    url = f"{cfg['base']}/chat/completions"
    deadline = time.monotonic() + timeout
    j = None
    try:
        with httpx.Client(timeout=timeout) as client:
            for model in models(cfg):
                # providers differ: JSON mode with little thinking, then plainer requests (a 400 moves on)
                b0 = {**body, "model": model}
                tries = [llm._tune(dict(b0), model), {**b0, "max_tokens": 2000},
                         llm._tune({k: v for k, v in b0.items() if k != "response_format"}, model),
                         {**{k: v for k, v in b0.items() if k != "response_format"}, "max_tokens": 2000}]
                busy = False
                for b in tries:
                    left = deadline - time.monotonic()
                    if left < 0.5:
                        LAST["error"] = (LAST.get("error", "") + " | out of time")[:300]
                        return None
                    r = client.post(url, headers=headers, json=b, timeout=left)
                    if r.status_code >= 400:
                        LAST["error"] = f"{model}: HTTP {r.status_code}: {r.text[:240]}"
                        if r.status_code in (400, 422):
                            continue
                        busy = r.status_code in (429, 500, 502, 503, 504)   # quota / overloaded: next model
                        break
                    msg = (r.json().get("choices") or [{}])[0].get("message") or {}
                    content = msg.get("content") or ""
                    LAST["raw"], LAST["model"] = content[:600], model
                    j = llm._extract_json(content)
                    if isinstance(j, dict):
                        return _tidy(j)
                if not busy:
                    return None
    except Exception as e:                       # timeout, no network: the rules' answer stands
        LAST["error"] = (LAST.get("error", "") + f" | {type(e).__name__}: {e}")[:300]
        return None
    return None


def models(cfg: dict) -> list[str]:
    """The main model, then backups with their own quota (LLM_FALLBACK_MODELS, comma-separated).
    For Gemini the backups default to gemini-3.5-flash and gemini-3-flash: when one is busy or out of
    free quota (503 / 429), the next one answers."""
    main = cfg["model"]
    extra = os.environ.get("LLM_FALLBACK_MODELS")
    if extra is None:
        extra = "gemini-3.5-flash,gemini-3-flash" if main.lower().startswith("gemini") else ""
    out = [main]
    for m in extra.split(","):
        m = m.strip()
        if m and m not in out:
            out.append(m)
    return out


LAST: dict = {}          # what the AI last said, or why it failed (eval/offscript_live.py prints it)


def _tidy(j: dict) -> dict:
    """Numbers and ids sometimes come back as text ("3", "300", "₹300"): make them numbers."""
    def num(v):
        if isinstance(v, str):
            v = re.sub(r"[^\d.]", "", v)
            try:
                return float(v) if v else None
            except ValueError:
                return None
        return v
    j["kind"] = str(j.get("kind") or "").strip().lower()
    acts = j.get("actions")
    if isinstance(acts, list):
        for a in acts:
            if not isinstance(a, dict):
                continue
            a["kind"] = str(a.get("kind") or "").strip().lower()
            cid = a.get("customer_id")
            if isinstance(cid, str) and cid.strip().isdigit():
                a["customer_id"] = int(cid.strip())
            elif isinstance(cid, float) and cid.is_integer():
                a["customer_id"] = int(cid)
            a["amount"] = num(a.get("amount"))
            a["quantity"] = num(a.get("quantity"))
    ch = j.get("choice")
    if isinstance(ch, str) and ch.strip().isdigit():
        j["choice"] = int(ch.strip())
    elif isinstance(ch, float) and ch.is_integer():
        j["choice"] = int(ch)
    return j


# ---------------------------------------------------------------- checking what the AI said
def _skeleton(w: str) -> str:
    """Consonants only, in Latin letters: 'taylor', 'tailor', 'टेलर' -> 'tlr'."""
    k = phonetic_key(normalize(w))
    k = unicodedata.normalize("NFKD", k)
    k = "".join(ch for ch in k if ch.isalpha() and ch.isascii())
    return re.sub(r"[aeiouyhw]", "", k)


def _close(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b or phonetic_key(a) == phonetic_key(b):
        return True
    sa, sb = _skeleton(a), _skeleton(b)
    return len(sa) >= 2 and sa == sb


def said_word(word: str, text: str) -> bool:
    toks = normalize(text).split()
    return any(_close(word, t) or (len(word) >= 4 and word in t) for t in toks)


def said_name(name: str, text: str) -> bool:
    words = [w for w in normalize(name).split() if w]
    return bool(words) and all(said_word(w, text) for w in words)


def heard_amounts(text: str) -> set[float]:
    toks = normalize(dates.rewrite_numeric(text)).split() if hasattr(dates, "rewrite_numeric") else normalize(text).split()
    out = {round(sp.value, 2) for sp in parse_numbers(toks)}
    out |= {round(sp.value, 2) for sp in parse_numbers(normalize(text).split())}
    return out


def _num(v) -> str:
    v = float(v)
    return str(int(v)) if v.is_integer() else str(v)


def _no(why: str):
    LAST["why"] = why
    return None


def entries_to_sentence(j: dict, text: str, customers: list[dict]) -> tuple[str, list[int | None]] | None:
    """A standard sentence the rules read reliably, and the customer id meant for each part (None = new / ask).
    None when anything fails a guard rail."""
    acts = j.get("actions")
    if not isinstance(acts, list) or not 1 <= len(acts) <= 8:
        return _no("no actions")
    by_id = {c["id"]: c for c in customers}
    heard = heard_amounts(text)
    parts, ids, prev_who, prev_id = [], [], None, None
    for a in acts:
        if not isinstance(a, dict) or a.get("kind") not in KINDS:
            return _no(f"unknown kind {a!r}"[:120])
        amt = a.get("amount")
        if amt is not None:
            if not isinstance(amt, (int, float)) or amt <= 0 or round(float(amt), 2) not in heard:
                return _no(f"amount {amt} not said (heard {sorted(heard)})")
        name = str(a.get("name") or "").strip()
        cid = a.get("customer_id")
        who, wid = None, None
        if isinstance(cid, int) and cid in by_id:
            c = by_id[cid]
            nick_said = bool(c.get("nickname")) and any(said_word(w, text) for w in normalize(c["nickname"]).split())
            if said_name(c["name"], text) or nick_said or (prev_id == cid):
                who = f"{c['name']} {c['nickname']}" if c.get("nickname") else c["name"]
                wid = cid
        if who is None and name:
            if normalize(name) in PRONOUNS or all(w in PRONOUNS for w in normalize(name).split()):
                who, wid = prev_who, prev_id                 # "उसने" = the person before
            elif said_name(name, text):
                who = name
        if who is None and prev_who is not None and not name:
            who, wid = prev_who, prev_id
        if not who:
            return _no(f"name {name!r} / id {cid!r} not said")
        qty = a.get("quantity")
        goods = ""
        if a.get("item") and str(a["item"]).strip() and said_name(str(a["item"]), text):
            if isinstance(qty, (int, float)) and qty > 0:
                goods = f"{_num(qty)} {a.get('unit') or ''} ".replace("  ", " ")
            goods += str(a["item"]).strip() + " "
        if a["kind"] == "promise":
            when = str(a.get("when") or "").strip()
            f = dates.find_due(normalize(dates.rewrite_numeric(when)).split()) if when else None
            if amt is None or not f or f[0] <= dates.today_ist():
                return _no(f"promise date {when!r} not understood")
            parts.append(f"{who} {_num(amt)} {when} dega")
        elif a["kind"] == "credit_given":
            if amt is None and not goods:
                return _no("credit with no amount and no goods")
            parts.append(f"{who} ko {goods}{_num(amt) + ' ' if amt is not None else ''}udhaar".replace("  ", " "))
        else:
            if amt is None:
                return _no("payment with no amount")
            parts.append(f"{who} ne {_num(amt)} diye")
        ids.append(wid)
        prev_who, prev_id = who, wid
    return ", ".join(parts), ids


ANSWER_WORDS = {"yes": "haan", "no": "nahi", "cancel": "cancel"}


def answer_to_sentence(j: dict, n_options: int) -> str | None:
    ch = j.get("choice")
    if isinstance(ch, int) and 1 <= ch <= max(n_options, 0):
        return str(ch)
    return ANSWER_WORDS.get(str(j.get("answer") or "").lower())


# a chat reply must never sound like something was written down
BANNED_IN_CHAT = re.compile(r"(सेव (?:हो गया|कर दिया|कर लिया)|लिख दिया|लिख लिया|जमा कर दिया|\bsaved\b|have (?:written|recorded))", re.I)


def chat_reply(j: dict) -> str | None:
    r = str(j.get("reply") or "").strip()
    if not r or len(r) > 320 or BANNED_IN_CHAT.search(r):
        return None
    return r


def pick_by_words(text: str, cands: list[dict]) -> dict | None:
    """'Anu Taylor', 'टेलर वाली', 'mandir wali' -> the one candidate whose describing words were said.
    Words every candidate shares (the name 'Anu') do not count; spellings are compared by sound and by
    consonant outline, so 'Taylor' finds 'tailor' and 'टेलर' finds it too."""
    if len(cands) < 2:
        return None
    toks = [t for t in normalize(text).split() if len(t) >= 2]
    def words(c):
        return [w for w in normalize(f"{c.get('name') or ''} {c.get('nickname') or ''}").split() if w]
    shared = set.intersection(*[set(words(c)) for c in cands])
    hits = []
    for c in cands:
        own = [w for w in words(c) if w not in shared]
        if own and any(_close(w, t) or (len(w) >= 4 and (w in t or t in w)) for w in own for t in toks):
            hits.append(c)
    return hits[0] if len(hits) == 1 else None


def _known_words() -> frozenset:
    from . import lexicon as L
    names = ("STOPWORDS", "PARTICLES", "HONORIFICS", "FILLER", "GIVEN_WORDS", "RECEIVED_VERBS", "CURRENCY_AFTER",
             "CURRENCY_BEFORE", "NUMBER_JOINERS", "AMOUNT_PARTICLES", "ITEMS", "GOODS_WORDS", "SALE_WORDS",
             "PURCHASE_VERBS", "GAVE_BY_ME", "YES_WORDS", "NO_WORDS", "CANCEL_WORDS", "SKIP_WORDS", "REMOVE_WORDS",
             "ENTRY_WORDS", "COMMAND_VERBS", "WRITE_WORDS", "QUERY_WORDS", "TOTAL_WORDS", "BALANCE_WORDS",
             "UNITS", "UNIT_WORDS", "NEGATION_WORDS")
    from . import poochho
    out = set(nlu.NOT_A_NAME)
    for n in names:
        v = getattr(L, n, None)
        if isinstance(v, (set, frozenset)):
            out |= v
        elif isinstance(v, dict):
            out |= set(v)
    for mod in (poochho, nlu, dates):            # every word list the rules read questions and dates with
        for v in vars(mod).values():
            if isinstance(v, frozenset) and v and all(isinstance(x, str) for x in list(v)[:3]):
                out |= v
    return frozenset(out)


_KNOWN: frozenset | None = None


def unexplained(text: str, customers: list[dict]) -> list[str]:
    """Words the rules have no meaning for: not a number, not a known word, not a customer's name.
    A long sentence with several of these is where the rules may have guessed."""
    global _KNOWN
    if _KNOWN is None:
        _KNOWN = _known_words()
    toks = normalize(text).split()
    nums = set()
    for sp in parse_numbers(toks):
        nums |= set(range(sp.start, sp.end)) if hasattr(sp, "start") else set()
    keys = set()
    for c in customers:
        for w in normalize(f"{c.get('name') or ''} {c.get('nickname') or ''}").split():
            keys.add(phonetic_key(w))
    out = []
    for i, t in enumerate(toks):
        if i in nums or t in _KNOWN or any(ch.isdigit() for ch in t) or len(t) <= 1:
            continue
        k = phonetic_key(t)
        if k in keys or any(len(key) >= 3 and k.startswith(key) for key in keys):
            continue
        out.append(t)
    return out
