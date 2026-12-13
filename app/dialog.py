"""Conversation engine: one utterance in, one reply out.

States
  idle -> (missing info) ask_field / choose_customer / ask_phone / ask_nickname / phone_dup
       -> overpay -> confirm -> saved
  idle -> confirm_undo | confirm_fix | fix_wait
Nothing is written to the ledger until the shopkeeper confirms a full read-back.
"""
from __future__ import annotations

import copy
import re
import threading
import time
from dataclasses import dataclass, field

from . import navigate, billing, closing, dates, galla, guard, hisaab, ledger, limits, llm, multi, poochho, reminders, supplier, understand, upi_sms, vaada
from . import lexicon as L
from .nlu import NOT_A_NAME, Parsed, _only_command_words, parse
from .numbers import parse_numbers, valid_phone
from .replies import FALLBACK, SCREEN_ONLY, TYPE_WORD, Money, describe_entry, item_part, join, money, qty_text, render
from .textnorm import has_devanagari, normalize, phonetic_key
from difflib import SequenceMatcher

LOW_CONFIDENCE = 0.7
MAX_FAILS = 2
RECENT_SECONDS = 600      # a follow-up without a name refers to the customer of the last 10 minutes


@dataclass
class Session:
    id: str
    lang: str = "hi"
    spoke: bool = False             # a full sentence has set the reply language (Telugu / Kannada screen)
    state: str = "idle"
    pending: dict | None = None
    asking: str | None = None
    candidates: list = field(default_factory=list)
    fails: int = 0
    phone_tries: int = 0
    target: dict | None = None      # entry being undone / fixed
    dup: dict | None = None         # customer sharing a phone number
    bill: dict | None = None        # open bill at the counter
    new_hint: dict | None = None    # "Kavya mandir gali": the name and landmark of a possible new customer
    stock: dict | None = None       # stock arrival waiting for a yes
    vaada: dict | None = None       # promise to pay, being written
    multi: dict | None = None       # several entries said in one sentence
    last_q: str = ""                # the question the app last asked (for the AI's second look)
    not_understood: bool = False    # this turn ended in "समझ नहीं आया" (then the LLM gets one try, see handle())
    limit: dict | None = None       # a credit limit being set or removed
    sup: dict | None = None         # a supplier entry waiting for a yes (supplier khata)
    last_sup: dict | None = None    # {id, at}: a bare "कब तक?" right after a supplier talk means this supplier
    last_customer: dict | None = None   # {id, at}: "baaki 20 tareekh ko dega" right after an entry means this customer
    touched: float = field(default_factory=time.time)


_sessions: dict[str, Session] = {}
_lock = threading.Lock()


def get_session(sid: str) -> Session:
    with _lock:
        now = time.time()
        for k in [k for k, s in _sessions.items() if now - s.touched > 6 * 3600]:
            _sessions.pop(k, None)
        s = _sessions.get(sid)
        if s is None:
            s = _sessions[sid] = Session(id=sid)
        s.touched = now
        return s


def reset_sessions() -> None:
    with _lock:
        _sessions.clear()


# ----------------------------------------------------------------- helpers
def _resp(sess: Session, reply: dict, action: dict | None = None, changed: bool = False,
          parsed: Parsed | None = None) -> dict:
    return {
        "reply": reply,
        "state": sess.state,
        "pending": _pending_view(sess),
        "action": action,
        "changed": changed,
        "parsed": parsed.public() if parsed else None,
    }


def _pending_view(sess: Session) -> dict | None:
    if sess.bill is not None and sess.state.startswith("bill"):
        return _bill_view(sess)
    if sess.state == "sup_confirm" and sess.sup:
        u = sess.sup
        return {"kind": "supplier", "what": u["kind"], "name": u["name"], "new": not u.get("sid"),
                "lines": u.get("lines", []), "bill": u.get("bill"), "paid": u.get("paid"), "owe": u.get("owe"),
                "amount": u.get("amount"), "due": u.get("due"), "before": u.get("before"), "after": u.get("after"),
                "ask_bill": bool(u.get("ask_bill"))}
    if sess.state in ("stock_confirm", "stock_choose") and sess.stock:
        return {"kind": "stock", "lines": sess.stock["lines"], "choice": _choice_view(sess.stock),
                "damage": bool(sess.stock.get("damage"))}
    if sess.state == "confirm_void" and sess.target:
        return {"kind": "confirm_void", "bill": sess.target}
    if sess.state.startswith("vaada") and sess.vaada:
        return _vaada_view(sess)
    if sess.state.startswith("multi") and sess.multi:
        return _multi_view(sess)
    if sess.state == "offer_remind" and sess.target:
        return {"kind": "offer_remind", "summary": sess.target["summary"]}
    if sess.state == "offer_receipt" and sess.target:
        return {"kind": "offer_receipt", "entry_id": sess.target["entry_id"], "label": sess.target["label"]}
    if sess.state in ("choose_customer", "vaada_choose"):
        return {"kind": "choose", "options": [
            {"n": i + 1, "id": c["id"], "label": c["label"], "balance": c["balance"]} for i, c in enumerate(sess.candidates)]}
    if sess.state in ("confirm_undo", "confirm_fix", "fix_wait") and sess.target:
        v = {"kind": sess.state, "target": sess.target}
        if sess.pending:
            v["entry"] = _entry_view(sess.pending)
        return v
    if sess.pending:
        return {"kind": "entry", "entry": _entry_view(sess.pending), "asking": sess.asking or sess.state}
    return None


def _entry_view(p: dict) -> dict:
    old = ledger.balance(p["customer_id"]) if p.get("customer_id") else 0.0
    delta = ledger.EFFECT_SIGN.get(p.get("type") or "", 0) * (p.get("amount") or 0)
    nc = p.get("new_customer")
    return {
        "type": p.get("type"), "amount": p.get("amount"), "item": p.get("item"), "quantity": p.get("quantity"),
        "unit": p.get("unit"), "customer_id": p.get("customer_id"),
        "customer_label": p.get("customer_label") or (nc and nc["name"]),
        "new_customer": nc, "old_balance": old, "new_balance": old + delta,
        "confidence": p.get("confidence"), "language": p.get("language"),
        "guard": p.get("guard"),
        "limit": p.get("limit"),
    }


def _fail(sess: Session, lang: str, parsed: Parsed | None = None) -> dict:
    sess.not_understood = True
    sess.fails += 1
    if sess.fails >= MAX_FAILS:
        prefill = _entry_view(sess.pending) if sess.pending else None
        sess.fails, sess.state, sess.pending, sess.asking = 0, "idle", None, None
        return _resp(sess, render("give_up", lang), {"type": "open_form", "prefill": prefill}, parsed=parsed)
    return _resp(sess, render("retry", lang), parsed=parsed)


def _clear(sess: Session) -> None:
    sess.state, sess.pending, sess.asking, sess.candidates = "idle", None, None, []
    sess.target, sess.dup, sess.phone_tries = None, None, 0
    sess.bill, sess.stock, sess.vaada, sess.multi, sess.new_hint = None, None, None, None, None
    sess.limit, sess.sup = None, None


def _resolve(p: Parsed, customers: list[dict]) -> tuple[str, object]:
    """('ok', customer) | ('choose', [customers]) | ('new', name) | ('none', None)"""
    if not p.customer:
        return "none", None
    if not p.customer_candidates:
        return "new", p.customer
    by_id = {c["id"]: c for c in customers}
    exact = [cid for cid, s in p.customer_candidates if s >= 0.99]
    if exact:
        pool = exact
    else:
        top = p.customer_candidates[0][1]
        pool = [cid for cid, s in p.customer_candidates if s >= top - 0.05]
    pool = [cid for cid in pool if cid in by_id]
    if len(pool) == 1:
        return "ok", by_id[pool[0]]
    return "choose", [by_id[cid] for cid in pool]


def _set_customer(sess: Session, c: dict) -> None:
    sess.pending["customer_id"] = c["id"]
    sess.pending["customer_label"] = c["label"]
    sess.pending["customer_name"] = c["name"]
    sess.pending["new_customer"] = None


def _apply_customer(sess: Session, p: Parsed, customers: list[dict]) -> str:
    kind, val = _resolve(p, customers)
    if kind == "ok":
        _set_customer(sess, val)
    elif kind == "choose":
        sess.candidates = [ledger.customer_row(c) for c in val]
    elif kind == "new":
        sess.pending["customer_id"] = None
        sess.pending["customer_label"] = None
        sess.pending["new_customer"] = _new_account(val, None, p.phone)
    return kind


def _new_account(name: str, nickname: str | None, phone: str | None) -> dict:
    """A new khata in one step: name (+ landmark), no phone question. The number can be added later."""
    return {"name": name, "nickname": nickname, "phone": phone if phone and valid_phone(phone) else None,
            "stage": "done"}


# words that end the "who" part of a sentence: "Kavya mandir gali | ko 300 udhaar"
def _who_zone(text: str) -> list[str]:
    zone = []
    toks = normalize(text).split()
    numeric = {i for sp in parse_numbers(toks) for i in range(sp.start, sp.end + 1)}
    for i, w in enumerate(toks):
        if (i in numeric or w in L.PARTICLES or w.isdigit() or w in L.NUMBER_WORDS or w in L.MULTIPLIERS or w in L.GIVEN_WORDS
                or w in L.RECEIVED_VERBS or w in L.PURCHASE_VERBS or w in L.CURRENCY_AFTER or w in L.CURRENCY_BEFORE
                or w in L.UNITS):
            break
        if (w in L.HONORIFICS or w in L.FILLER) and w not in WALA:
            continue
        zone.append(w)
    return zone


WALA = L._n(["wala", "wali", "wale", "waala", "waali", "vala", "vali", "वाला", "वाली", "वाले", "वाल्या", "वाले"])


def _same_name(a: str, b: str) -> bool:
    ka, kb = phonetic_key(a), phonetic_key(b)
    return ka == kb or (min(len(ka), len(kb)) >= 4 and SequenceMatcher(None, ka, kb).ratio() >= 0.85)


_CASE_ENDS = tuple(normalize(x) for x in ("ला", "ना", "কে", "வுக்கு", "ுக்கு", "க்கு"))


def _strip_case_end(w: str) -> str:
    """Marathi 'ला', Bengali 'কে', Tamil 'க்கு' at the end of a name or place word"""
    for suf in _CASE_ENDS:
        if w.endswith(suf) and len(w) - len(suf) >= 2 and not w.isascii():
            w = w[: -len(suf)]
            if suf == normalize("ுக்கு"):
                w += "்"            # ரமேஷுக்கு -> ரமேஷ்
            return w
    return w


# words that make "Ramesh chai stall" a nickname and not a surname ("Ramesh Kumar Sharma" is a full name)
PLACE_TRADE = L._n([
    "gali", "galli", "chowk", "chauk", "mandir", "masjid", "gurudwara", "church", "market", "bazar", "bazaar", "stall",
    "dukan", "dukaan", "shop", "store", "tailor", "darzi", "doodh", "dudh", "chai", "tea", "sabzi", "sabji", "kirana",
    "dhobi", "nai", "barber", "driver", "auto", "rickshaw", "teacher", "master", "doctor", "nagar", "colony", "road",
    "side", "ghar", "house", "school", "station", "petrol", "pump", "corner", "temple", "bus", "stand", "near", "paas",
    "samne", "saamne", "opposite", "wali", "wala", "wale", "ke", "ki", "ka", "upar", "niche", "neeche", "building",
    "flat", "block", "sector", "gaon", "village", "mohalla", "basti", "chawl", "society", "apartment", "naka", "phatak",
    "गली", "चौक", "मंदिर", "मस्जिद", "मार्केट", "बाजार", "बाज़ार", "स्टॉल", "दुकान", "शॉप", "टेलर", "दर्जी", "दूध", "चाय",
    "सब्जी", "सब्ज़ी", "किराना", "धोबी", "नाई", "ड्राइवर", "ऑटो", "मास्टर", "टीचर", "डॉक्टर", "नगर", "कॉलोनी", "रोड",
    "साइड", "घर", "स्कूल", "स्टेशन", "पंप", "कॉर्नर", "पास", "सामने", "के", "की", "का", "ऊपर", "नीचे", "गांव", "गाँव",
    "मोहल्ला", "बस्ती", "सोसाइटी", "नाका", "फाटक", "वाला", "वाली", "वाले",
])


def _surname_words(land: list[str], customers: list[dict]) -> bool:
    """'kumar sharma' after 'Ramesh' is the rest of a full name; 'chai stall' or a known nickname is not."""
    if not land or len(land) > 2:
        return False
    nick_words = set()
    for c in customers:
        if c.get("nickname"):
            nick_words |= set(normalize(c["nickname"]).split())
    for w in land:
        if (w in PLACE_TRADE or w in WALA or w in nick_words or w in L.STOPWORDS or w in L.ITEMS or len(w) < 2
                or any(ch.isdigit() for ch in w) or not (w.isascii() or has_devanagari(w))):
            return False
    return True


def _name_with_landmark(p: Parsed, text: str, customers: list[dict]):
    """'Kavya mandir gali ko 300' -> ('new', 'Kavya', 'mandir gali') when no Kavya exists,
    ('ok', customer) when the landmark matches one, ('same', [Kavyas], 'Kavya', 'mandir gali') when Kavya exists
    but with another landmark. None when there is no landmark (the usual matching applies)."""
    zone = _who_zone(text)
    if len(zone) < 2:
        return None
    # item words are not landmarks ("Anup doodh ka 50"), unless they name a trade ("doodh wali")
    land = [w for i, w in enumerate(zone[1:], 1) if w not in L.NEW_CUSTOMER_WORDS and
            (w not in L.ITEMS or (i + 1 < len(zone) and zone[i + 1] in WALA))]
    land = [w for w in land if w not in WALA] and land
    # "रमेश आया था 50": a verb is not a surname or a place ("रमेश आया" was offered as a new customer)
    if land and any(w in NOT_A_NAME for w in land):
        land = land[:next(i for i, w in enumerate(land) if w in NOT_A_NAME)]
    name = zone[0]
    if not land or name in L.STOPWORDS:
        return None
    # a case ending glued to the last word belongs to the sentence, not the place: "मंदिरवालीला" -> "मंदिरवाली"
    land[-1] = _strip_case_end(land[-1])
    name = _strip_case_end(name)
    landmark = " ".join(land)[:30]
    same = [c for c in customers if _same_name(c["name"].split(" ")[0], name)]
    display = name.title() if name.isascii() else name
    if _surname_words(land, customers):
        # a full name ("Ramesh Kumar Sharma", "सुरेश यादव"): the whole of it is the name, there is no landmark
        full = " ".join([name] + land)
        full_d = full.title() if full.isascii() else full
        fk = phonetic_key(full)
        for c in customers:
            if phonetic_key(c["name"]) == fk or (c.get("nickname") and phonetic_key(f"{c['name']} {c['nickname']}") == fk):
                return ("ok", c)
        return ("same", same, full_d, None) if same else ("new", full_d, None)
    if not same:
        # the words after the name may themselves be a known customer's nickname ("Kavya mandir gali" while
        # "Anu (mandir gali)" exists): the spoken first name decides, so this is a new customer
        return ("new", display, landmark)
    lk = phonetic_key(landmark)
    for c in same:
        if c.get("nickname") and (phonetic_key(c["nickname"]) == lk or set(normalize(c["nickname"]).split()) & set(land)):
            return ("ok", c)
    # "டெய்லர்" / "टेलर" / "Taylor" for "tailor": compared by sound and consonant outline
    near = [c for c in same if c.get("nickname") and any(
        understand._close(w, t) for w in normalize(c["nickname"]).split() for t in land)]
    if len(near) == 1:
        return ("ok", near[0])
    return ("same", same, display, landmark)


def _who(pend: dict, lang: str) -> str:
    nc = pend.get("new_customer")
    if nc:
        phone = f", {nc['phone'][:5]} {nc['phone'][5:]}" if nc.get("phone") else ""
        nick = f" ({nc['nickname']})" if nc.get("nickname") else ""
        return nc["name"] + nick + render("new_account_note", lang, phone=phone)["text"]
    return pend.get("customer_label") or ""


def _guard_reply(pend: dict, lang: str) -> dict | None:
    """Unusual-amount guard: one extra question before the read-back, said once per amount.
    The card keeps showing the warning until the amount changes."""
    g = guard.check(pend.get("type"), pend.get("amount"), pend.get("customer_id"))
    pend["guard"] = g
    if not g or pend.get("warned_amount") == pend.get("amount"):
        return None
    pend["warned_amount"] = pend["amount"]
    kind = TYPE_WORD.get(pend["type"], {}).get(lang if lang in TYPE_WORD["sale"] else "hi", "")
    amount = Money(g["amount"])
    if g["scope"] == "default":
        return render("guard_default", lang, amount=amount)
    if g["scope"] == "shop":
        return render("guard_shop_high", lang, kind=kind, lo=Money(g["lo"]), hi=Money(g["hi"]), amount=amount)
    name = pend.get("customer_name") or pend.get("customer_label") or ""
    key = "guard_cust_high" if g["direction"] == "high" else "guard_cust_low"
    return render(key, lang, name=name, kind=kind, lo=Money(g["lo"]), hi=Money(g["hi"]), amount=amount)


def pend_over_limit(sess: Session) -> bool:
    return bool(sess.pending and sess.pending.get("limit"))


def _readback(sess: Session, lang: str) -> dict:
    pend = sess.pending
    sess.state, sess.asking = "confirm", None
    it = item_part(pend.get("item"), pend.get("quantity"), pend.get("unit"), lang)
    warn = _guard_reply(pend, lang)
    pend["limit"] = limits.check(pend.get("type"), pend.get("amount"), pend.get("customer_id"))
    if pend["limit"]:
        lw = render("limit_warn", lang, name=pend.get("customer_name") or pend.get("customer_label") or "",
                    limit=Money(pend["limit"]["limit"]), new=Money(pend["limit"]["new"]))
        lw["text"] += " "
        warn = join(warn, lw) if warn else lw
    if pend["type"] == "sale":
        r = render("confirm_sale", lang, amount=Money(pend["amount"]), item=it)
    else:
        old = ledger.balance(pend["customer_id"]) if pend.get("customer_id") else 0.0
        new = old + ledger.EFFECT_SIGN[pend["type"]] * pend["amount"]
        r = render(f"confirm_{pend['type']}", lang, who=_who(pend, lang), amount=Money(pend["amount"]),
                   item=it, old=Money(old), new=Money(new))
    return join(warn, r) if warn else r


def _advance(sess: Session, lang: str, parsed: Parsed | None = None, prefix: dict | None = None) -> dict:
    """Ask for the next missing piece, or read the full entry back for confirmation."""
    pend = sess.pending

    def out(reply: dict) -> dict:
        return _resp(sess, join(prefix, reply) if prefix else reply, parsed=parsed)

    if sess.state == "choose_customer":
        opts = "; ".join(f"{i + 1}. {c['label']}, {money(c['balance'], lang)}" for i, c in enumerate(sess.candidates))
        opts_s = "; ".join(f"{i + 1}. {c['label']}, {money(c['balance'], lang, True)}" for i, c in enumerate(sess.candidates))
        if sess.new_hint:
            h = sess.new_hint
            new = f"{h['name']} ({h['nickname']})" if h.get("nickname") else h["name"]
            r = render("same_or_new", lang, name=h["name"], options=opts, new=new)
            r["speak"] = render("same_or_new", lang, name=h["name"], options=opts_s, new=new)["speak"]
            return out(r)
        r = render("choose_customer", lang, n=len(sess.candidates), options=opts)
        r["speak"] = render("choose_customer", lang, n=len(sess.candidates), options=opts_s)["speak"]
        return out(r)
    needs_customer = pend.get("type") != "sale"
    if needs_customer and not pend.get("customer_id") and not pend.get("new_customer"):
        sess.state, sess.asking = "ask_field", "customer"
        return out(render("ask_customer", lang))
    if pend.get("amount") is None or pend.get("amount_unverified"):
        sess.state, sess.asking = "ask_field", "amount"
        who = _who(pend, lang)
        return out(render("ask_amount", lang, who=who) if who else render("ask_amount_noname", lang))
    if pend.get("type") is None:
        sess.state, sess.asking = "ask_field", "type"
        return out(render("ask_type", lang, who=_who(pend, lang) or "—", amount=Money(pend["amount"])))
    nc = pend.get("new_customer")
    if nc and nc.get("phone") and not nc.get("dup_checked"):
        nc["dup_checked"] = True
        dups = ledger.find_by_phone(nc["phone"])
        if dups:
            sess.dup, sess.state = dups[0], "phone_dup"
            return out(render("phone_duplicate", lang, other=dups[0]["label"], bal=Money(dups[0]["balance"])))
    if nc and nc["stage"] == "phone":
        sess.state, sess.asking = "ask_phone", None
        return out(render("ask_phone", lang, name=nc["name"]))
    if nc and nc["stage"] == "nickname":
        sess.state, sess.asking = "ask_nickname", None
        return out(render("ask_nickname", lang))
    if pend["type"] == "credit_received" and pend.get("customer_id") and not pend.get("overpay_ok"):
        bal = ledger.balance(pend["customer_id"])
        if pend["amount"] > bal + 0.001:
            sess.state = "overpay"
            if bal <= 0:   # already in advance or zero: the whole amount is advance
                return out(render("overpay", lang, name=pend["customer_label"], bal=Money(max(bal, 0)),
                                  amount=Money(pend["amount"]), extra=Money(pend["amount"])))
            return out(render("overpay", lang, name=pend["customer_label"], bal=Money(bal),
                              amount=Money(pend["amount"]), extra=Money(pend["amount"] - bal)))
    return out(_readback(sess, lang))


def _commit(sess: Session, lang: str, parsed: Parsed | None) -> dict:
    pend = sess.pending
    cid = pend.get("customer_id")
    nc = pend.get("new_customer")
    if nc:
        c = ledger.create_customer(nc["name"], nc.get("nickname"), nc.get("phone"), lang=lang,
                                   verified=bool(nc.get("phone") or nc.get("nickname")))
        cid = c["id"]
        pend["customer_label"] = c["label"]
    e = ledger.add_entry(pend["type"], pend["amount"], customer_id=cid, item=pend.get("item"),
                         quantity=pend.get("quantity"), unit=pend.get("unit"), language=lang,
                         transcript=pend.get("transcript"), source=pend.get("source", "voice"))
    name = pend.get("customer_label") or ""
    note = _stock_hook(e, pend.get("transcript"), lang)
    due = pend.get("due")
    _clear(sess)
    sess.fails = 0
    if cid:
        sess.last_customer = {"id": cid, "at": time.time()}
    if e["type"] == "sale" and not cid:
        reply = render("saved_sale", lang)
    else:
        bal = ledger.balance(cid)
        if bal > 0:
            reply = render("saved", lang, name=name, bal=Money(bal))
        elif bal < 0:
            reply = render("saved_advance", lang, name=name, adv=Money(-bal))
        else:
            reply = render("saved_zero", lang, name=name)
    if note:
        reply = join(reply, note)
    if due and cid and e["type"] == "credit_received" and ledger.balance(cid) > 0:
        # "200 diye, baaki 15 tareekh ko dega": the payment is saved; now offer the promise for the rest
        c = ledger.get_customer(cid)
        sess.vaada = {"customer_id": cid, "label": c["label"], "name": c["name"], "amount": None, "due": due,
                      "transcript": pend.get("transcript")}
        nxt = _vaada_next(sess, lang, parsed)
        return dict(nxt, reply=_join_r(reply, nxt["reply"]), action={"type": "saved", "entry_id": e["id"]}, changed=True)
    reply = _offer_receipt(sess, e, cid, name, lang, reply)
    return _resp(sess, reply, {"type": "saved", "entry_id": e["id"]}, changed=True, parsed=parsed)


# ----------------------------------------------------------------- receipt for the customer
SEND_WORDS = {"bhejo", "bhej", "bhejdo", "send", "भेजो", "भेज", "भेजें", "anuppu", "அனுப்பு", "पाठवा", "পাঠাও", "পাঠান"}


def ask_receipt_on(shop: int | None = None) -> bool:
    r = ledger._one("SELECT value FROM app_settings WHERE key = ?", (f"shop:{shop or ledger.shop_id()}:ask_receipt",))
    return not r or r[0] != "0"


def set_ask_receipt(on: bool) -> None:
    with ledger._lock:
        ledger.db().execute("INSERT INTO app_settings(key, value) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                            (f"shop:{ledger.shop_id()}:ask_receipt", "1" if on else "0"))
        ledger.db().commit()


def _offer_receipt(sess: Session, e: dict, cid: int | None, name: str, lang: str, reply: dict) -> dict:
    """After a khata entry: 'Anup ko WhatsApp par raseed bhejun?' Silence or anything else means no."""
    if not cid or e["type"] not in ("credit_given", "credit_received") or not ask_receipt_on():
        return reply
    sess.state = "offer_receipt"
    sess.target = {"entry_id": e["id"], "label": name}
    return join(reply, render("ask_receipt", lang, name=name.split(" (")[0]))


def _on_offer_receipt(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    toks = set(normalize(text).split())
    target = sess.target
    named = p.customer and not (p.new_name and set(normalize(p.customer).split()) <= SEND_WORDS | {"haan", "ha", "han"})
    plain = p.amount is None and not named and p.intent not in ("undo", "fix", "remind", "settle", "query")
    if plain and (toks & SEND_WORDS or (p.yes and not p.no)):
        _clear(sess)
        try:
            r = hisaab.receipt(target["entry_id"], reminders.base_url())
        except ValueError:
            return _resp(sess, render("receipt_skip", lang), parsed=p)
        return _resp(sess, render("receipt_ready", lang), {"type": "receipt", "receipt": r}, parsed=p)
    _clear(sess)
    if plain and (p.no or p.cancel):
        return _resp(sess, render("receipt_skip", lang), parsed=p)
    # something new: forget the offer and handle it as usual
    return handle_parsed(sess, p, text, lang, customers)


def _new_pending(p: Parsed, text: str) -> dict:
    return {"type": p.type, "amount": p.amount, "amount_unverified": p.amount_unverified, "item": p.item,
            "quantity": p.quantity, "unit": p.unit, "transcript": text, "language": p.language,
            "confidence": p.confidence, "customer_id": None, "customer_label": None, "new_customer": None,
            "source": p.source, "due": p.due}


# ----------------------------------------------------------------- main entry point
SUPPORTED_LANGS = ("hi", "en", "ta", "mr", "bn")


# scripts the app does not speak: Gurmukhi, Gujarati, Odia, Malayalam, Sinhala (Telugu/Kannada only on their screens)
_OTHER_SCRIPT = re.compile(r"[\u0A00-\u0B7F\u0D00-\u0DFF\u0C00-\u0CFF]")
_SCRIPT_OF = {"te": r"[\u0C00-\u0C7F]", "kn": r"[\u0C80-\u0CFF]"}


def _shop_script(lang: str | None):
    return re.compile(_SCRIPT_OF.get(lang or "", r"(?!x)x"))


_GIVE_TO = re.compile(r"\b(give|gave|add|sell|sold|take|took|bought|buy|put)\b((?:\s+[A-Za-z]+){0,2}?)\s+(?:to|too)\s+([A-Za-z]+)", re.I)


_GIVE_NAME = re.compile(r"^\s*(?:please\s+)?give\s+([A-Za-z]{3,})\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+(.+?)\s*$", re.I)


def _give_name_goods(text: str) -> str:
    """"give Himesh 2 peanut" / "give Himesh 2 parle g" -> "Himesh ko 2 peanut udhaar": a customer and goods on credit
    (the English word order hid the new name). Money said ("give Himesh 50") is left alone."""
    m = _GIVE_NAME.match(text or "")
    if not m:
        return text
    name, n, rest = m.group(1), m.group(2), m.group(3)
    if normalize(name) in L.STOPWORDS or normalize(name) in ("it", "him", "her", "them", "me", "the"):
        return text
    if re.search(r"\b(?:rs|rupees?|₹)\b", rest, re.I):
        return text
    rest = re.sub(r"\s*\bon\s+credit\b|\s*\bon\s+(?:his|her)\s+account\b", "", rest, flags=re.I)
    return f"{name} ko {n} {rest} udhaar"


PAY_MODE = L._n(["upi", "online", "paytm", "gpay", "phonepe", "cash", "nakad", "cheque", "card", "qr", "se", "ka", "ki",
                  "ke", "wala", "wali", "rupay", "rupaye", "rupees", "rs", "baaki", "baki", "bacha", "aur", "and"])


def _count_of_goods(text: str, p: Parsed, customers: list[dict]) -> str | None:
    """'Himesh ko 2 peanut udhaar': the 2 counts peanuts (not ₹2) - a small plain number right before a word that is
    not a name, unit, particle or known word. Returns '2 peanut' to keep as the item; the amount is then asked."""
    if p.amount is None or p.amount_explicit or p.type == "credit_received":
        return None                     # money paid in is always money
    toks = normalize(text).split()
    spans = [sp for sp in parse_numbers(toks)]
    if len(spans) != 1 or spans[0].kind != "plain" or spans[0].value > 50 or spans[0].end >= len(toks):
        return None
    nxt = toks[spans[0].end]
    if nxt in billing.CASH_WORDS or nxt in billing.UPI_WORDS or nxt in PAY_MODE:
        return None
    if nxt in L.STOPWORDS or nxt in L.UNITS or nxt in L.PARTICLES or nxt in L.GIVEN_WORDS:
        return None
    if any(normalize(c["name"]).split()[:1] == [nxt] for c in customers if c.get("name")):
        return None
    if nxt not in understand.unexplained(" ".join(toks), customers):
        return None
    return f"{spans[0].value:g} {nxt}"


def _two_not_to(text: str) -> str:
    """English 'two' written as 'to': "give Himesh to peanut" -> "give Himesh 2 peanut". Only with no other number
    in the sentence and when the word after 'to' is not a customer ("give 50 to Ramesh", "give it to Anup" stay)."""
    if not text or re.search(r"\d", text) or not re.search(r"[A-Za-z]", text):
        return text
    m = _GIVE_TO.search(text)
    if not m:
        return text
    nxt = normalize(m.group(3))
    if nxt in L.STOPWORDS or nxt in ("me", "him", "her", "them", "us", "the", "a", "an", "his", "my", "account", "khata"):
        return text
    try:
        names = {normalize(c["name"]).split()[0] for c in ledger.list_customers() if c.get("name")}
    except Exception:
        names = set()
    if nxt in names:
        return text
    return text[:m.start()] + f"{m.group(1)}{m.group(2)} 2 {m.group(3)}" + text[m.end():]


def handle(sid: str, text: str, lang_hint: str | None = None, reply_lang: str | None = None,
           button: bool = False) -> dict:
    """One turn. 'heard' is the sentence after fixing common speech-recognition slips ("सऊदी" -> "सौ दिए");
    the app shows it in place of the raw transcript."""
    heard = L.fix_stt((text or "").strip())
    if _OTHER_SCRIPT.search(heard) and not _shop_script(reply_lang).search(heard):
        # Chrome's English recogniser sometimes writes Odia / Gujarati / Punjabi / Malayalam: never a name from it
        sess = get_session(sid)
        lang = reply_lang if reply_lang in SUPPORTED_LANGS else (sess.lang or "en")
        out = _resp(sess, render("retry", lang))
        out["heard"] = heard
        return out
    heard = _give_name_goods(_two_not_to(heard))
    rest, named = L.strip_wake(heard)
    if named and not rest:                      # just the app's name: "जी, बोलिए" (never "आवाज़ साफ़ नहीं आई")
        sess = get_session(sid)
        if reply_lang in SUPPORTED_LANGS:
            lang = reply_lang
        elif reply_lang in SCREEN_ONLY:                  # Telugu / Kannada screen: English unless Hindi was spoken
            lang = sess.lang if sess.lang in ("en", "hi") and sess.spoke else "en"
        else:
            lang = sess.lang or "hi"
        out = _resp(sess, render("wake_yes", lang), parsed=None)
        out["state"], out["heard"] = sess.state, heard
        return out
    spoken = L.strip_wake((text or "").strip())[0]      # as Chrome wrote it, for the reply language (te / kn)
    said = rest if named else heard
    sess = get_session(sid)
    w = set(normalize(said).split())
    if sess.state in ("idle", "bill") and w & WA_WORDS and w & SEND_WORDS and w & BILLISH \
            and not w & L._n(["reminder", "remind", "yaad", "याद", "tagada", "तगादा"]):
        # "send this bill on WhatsApp": the app cannot send messages itself - say where the button is
        lang = reply_lang if reply_lang in SUPPORTED_LANGS else (sess.lang or "hi")
        out = _resp(sess, render("wa_self", lang))
        out["heard"] = said
        return out
    idle, fails0 = sess.state == "idle", sess.fails
    sess.not_understood = False
    # a button's own command ("mujhe whatsapp karo", "haan") is exact: the AI is never asked, so it never waits
    before = copy.deepcopy(sess) if llm.enabled() and not button and not sess.state.startswith("bill") else None
    out = _handle(sid, said, lang_hint, reply_lang, spoken=spoken, use_llm=False)
    # The AI's second look (app/understand.py): only where the rules are weak, never for "हाँ" / names
    asked = [False]
    if before is not None:
        try:
            better = _second_look(sid, before, said, out, lang_hint, reply_lang, spoken, asked)
        except Exception:
            better = None
        if better is not None:
            better["heard"] = said
            _remember_q(sid, better)
            return better
        sess = get_session(sid)
    # The LLM is the fallback, never the first step: "हाँ", "नहीं", names, "dukaan band" never wait for it.
    # Only a sentence of 3+ words that the rules could not understand (from idle) gets one try with it.
    if (sess.not_understood and idle and llm.enabled() and sess.state == "idle" and not asked[0] and not button
            and len(normalize(said).split()) >= 3):
        sess.fails, sess.not_understood = fails0, False
        out2 = _handle(sid, said, lang_hint, reply_lang, spoken=spoken, use_llm=True)
        if not sess.not_understood:
            out = out2
    out["heard"] = said
    _remember_q(sid, out)
    return out


def _remember_q(sid: str, out: dict) -> None:
    s = get_session(sid)
    s.last_q = (out.get("reply") or {}).get("text", "")[:400] if s.state != "idle" else ""


PROPOSAL_STATES = ("confirm", "ask_field", "choose_customer", "ask_nickname", "multi_choose", "multi_ask_type",
                   "multi_confirm", "vaada_confirm", "vaada_choose", "vaada_ask_date", "vaada_ask_customer")


def _weak_reply(out: dict, lang: str) -> bool:
    """A non-answer from the rules: "nothing is waiting for a yes", "no account found for <x>"."""
    t = (out.get("reply") or {}).get("text", "")
    for key in ("idle_yes", "not_found"):
        tpl = render(key, lang, name="\x00")["text"]
        # the longer fixed piece of the sentence: "No account found for {name}." -> "No account found for"
        piece = max((x.strip() for x in tpl.split("\x00")), key=len)
        if len(piece) >= 8 and piece[:25] in t:
            return True
    return False


def _risky(sess: Session, words: list[str], said: str, customers: list[dict]) -> bool:
    """A rule reading worth a second look: a pronoun, words the rules have no meaning for, a new customer,
    or 'which one?' - in a sentence of 5+ words. Short or fully understood sentences never wait for the AI."""
    if sess.state not in PROPOSAL_STATES or len(words) < 5:
        return False
    if any(w in understand.PRONOUNS for w in words):
        return True
    if sess.state in ("choose_customer", "multi_choose", "vaada_choose", "ask_nickname"):
        return True
    if sess.pending and sess.pending.get("new_customer"):
        return True
    if sess.multi and any(ln.get("new_name") and not ln.get("customer_id") for ln in sess.multi.get("lines", [])):
        return True
    return len(understand.unexplained(said, customers)) >= (1 if len(words) >= 7 else 2)


def _put_back(sid: str, snap: Session) -> None:
    with _lock:
        _sessions[sid] = copy.deepcopy(snap)


_HINGLISH = frozenset("hai hain aap aapko aapne mein main mujhe kya ko ke ki ka nahi nahin kar karo kijiye boliye bataiye "
                      "sakte sakta lagta thoda thodi gadbad diya liya paise jaise ya aur toh bhi kiske kisko hua".split())


def _not_english(text: str) -> bool:
    """A reply meant for an English shop that came back in Hindi, Hinglish or another script."""
    if re.search(r"[^\x00-\x7F₹–—’‘“”…•]", text.replace("₹", "")):
        return True
    words = re.findall(r"[a-z]+", text.lower())
    return bool(words) and sum(w in _HINGLISH for w in words) >= max(2, len(words) // 8)


def _names_something(said: str, out: dict, customers: list[dict]) -> bool:
    """The rules' answer is about a customer or an item the sentence named: a real answer, not talk."""
    words = set(normalize(said).split())
    reply = normalize((out.get("reply") or {}).get("text", ""))
    for c in customers:
        first = normalize(c["name"]).split()[:1]
        if first and first[0] in words and first[0] in reply:
            return True
    for pr in ledger.list_products():
        nm = normalize(pr.get("name") or "").split()[:1]
        if nm and nm[0] in reply and (nm[0] in words or normalize(pr.get("category") or "") in words):
            return True
    return False


def _second_look(sid: str, before: Session, said: str, out: dict, lang_hint, reply_lang, spoken,
                 asked: list | None = None) -> dict | None:
    """Ask the AI what was meant when the rules are weak; use its reading only if it passes every guard rail.
    None = keep the rules' answer (the session is then exactly as the rules left it)."""
    sess = get_session(sid)
    words = normalize(said).split()
    lang = (out.get("reply") or {}).get("lang") or sess.lang or "hi"
    was_idle = before.state == "idle"
    failed = sess.not_understood
    weak = was_idle and sess.state == "idle" and _weak_reply(out, lang)
    customers = ledger.list_customers()
    odd = len(words) >= 5 and len(understand.unexplained(said, customers)) >= 2
    if was_idle:
        answered = sess.state == "idle" and not (failed or weak)          # the rules gave an answer
        if len(words) < 3:
            return None
        if answered and not odd:
            return None
        if not answered and not (failed or weak or _risky(sess, words, said, customers)):
            return None
    else:
        answered = False
        if not (failed and words) and not odd:
            return None
    if asked is not None:
        asked[0] = True                            # one AI call per turn at most
    j = understand.ask(said, customers, lang, waiting_on=None if was_idle else (before.last_q or None))
    understand.LAST["used"] = "no reading"
    if not j:
        return None
    understand.LAST["used"] = f"{j.get('kind')}: not used"
    after = copy.deepcopy(sess)
    kind = j.get("kind")

    def run(canon: str, fresh: bool = False) -> dict | None:
        _put_back(sid, before)
        s = get_session(sid)
        if fresh:
            _clear(s)
        s.not_understood = False
        o = _handle(sid, canon, lang_hint, reply_lang, spoken=spoken, use_llm=False)
        s = get_session(sid)
        if s.not_understood or (s.state == "idle" and _weak_reply(o, lang)):
            _put_back(sid, after)
            return None
        return o

    if kind == "entries":
        r = understand.entries_to_sentence(j, said, customers)
        if not r:
            understand.LAST["used"] = "entries: failed a guard rail"
            return None
        canon, ids = r
        understand.LAST["used"] = f"entries -> {canon}"
        if was_idle and sess.multi and len(ids) < len(sess.multi.get("lines", [])):
            return None                            # the AI heard fewer things than the rules did
        o = run(canon, fresh=not was_idle)          # while a card waits: a new sentence starts fresh
        if o is None:
            return None
        s = get_session(sid)
        if len(ids) == 1 and isinstance(ids[0], int) and s.pending and s.state in ("confirm", "ask_field") \
                and s.pending.get("customer_id") not in (None, ids[0]):
            _put_back(sid, after)                  # the rules found someone else: keep the first reading
            return None
        if s.pending:
            s.pending["transcript"] = said
        if s.multi:
            s.multi["transcript"] = said
            for ln in s.multi.get("lines", []):
                ln["text"] = said
        o["state"], o["pending"] = s.state, _pending_view(s)
        return o
    if kind == "answer" and not was_idle:
        canon = understand.answer_to_sentence(j, len(before.candidates or []))
        understand.LAST["used"] = f"answer -> {canon}"
        return run(canon) if canon else None
    if kind == "question" and was_idle:
        canon = str(j.get("rewrite") or "").strip()
        if not canon or normalize(canon) == normalize(said):
            return None
        understand.LAST["used"] = f"question -> {canon}"
        return run(canon)
    # the rules can mistake talk for a question ("यह बताओ कि तुम काम क्या करते हो" got the day's totals):
    # when the sentence had words the rules do not know (odd) and the AI says it is talk, the AI wins
    if kind == "chat" and answered and odd and _names_something(said, out, customers):
        return None                                # "How what stock of Maggie is left": the rules' answer stands
    if kind == "chat" and (not answered or odd):
        reply = understand.chat_reply(j)
        if reply and lang == "en" and _not_english(reply):
            understand.LAST["used"] = "chat: not in English"
            return None                            # an English shop hears English only (the rules' reply stands)
        if not reply:
            understand.LAST["used"] = "chat: reply refused"
            return None
        understand.LAST["used"] = "chat reply"
        _put_back(sid, before)                     # talking changes nothing that was waiting
        s = get_session(sid)
        s.not_understood = False
        rep = {"text": reply, "speak": reply, "lang": lang}
        if not was_idle and before.last_q:          # still waiting on a question: ask it again after the answer
            q = re.sub(r"^.*?(?:दोबारा बोलिए|say it again|please repeat)[।.]?\s*", "", before.last_q)
            rep = {"text": reply + " " + q, "speak": reply + " " + q, "lang": lang}
        o = dict(out)
        o["reply"], o["state"], o["pending"] = rep, s.state, _pending_view(s)
        return o
    return None


EN_WORDS_IN_DEVANAGARI = frozenset(normalize(w) for w in ("यस", "येस", "एस", "नो", "ओके", "ओके।", "राइट", "करेक्ट", "कॉरेक्ट",
                                                          "कैंसल", "डन", "नॉट", "यप", "थैंक्यू"))
# On a Telugu / Kannada screen the mic is Chrome's Hindi recogniser, so English arrives in Hindi script:
# "Ramesh took 50 on credit" -> "रमेश तोक 50 ऑन क्रेडिट". These words say "English was spoken"; the Hindi words
# below say "Hindi was spoken". A sentence with English words and no Hindi word gets an English reply.
EN_SENTENCE_IN_DEVANAGARI = EN_WORDS_IN_DEVANAGARI | frozenset(normalize(w) for w in (
    "तोक", "टोक", "टुक", "टूक", "टेक", "टेकन", "ऑन", "ओन", "क्रेडिट", "केडिट", "क्रेडिड", "ग्रेड", "कैरेट", "पेड", "पैड",
    "गेव", "रिटर्न्ड", "रिसीव्ड", "रिसीव", "बॉरोड", "प्लीज़", "प्लीज", "एंड", "ऐंड", "फ्रॉम", "हाउ", "मच", "ओज़", "ओस",
    "ओव्स", "डज़", "सेंड", "रिमाइंडर", "लिमिट", "अराइव्ड", "डैमेज्ड", "सेल", "सोल्ड", "टुडे", "व्हाट", "हू"))
HINDI_IN_DEVANAGARI = frozenset(normalize(w) for w in (
    "को", "ने", "का", "की", "के", "से", "उधार", "उधर", "जमा", "दिए", "दिया", "दिये", "दी", "दे", "मिले", "मिला", "बाकी", "है",
    "हैं", "था", "लिखो", "लिख", "कितना", "कितने", "हाँ", "हां", "नहीं", "और", "अब", "पर", "में", "वाला", "आए", "आये", "हो",
    "गए", "बेचा", "खराब", "लाना", "क्या", "कौन", "करो", "कर", "दो", "रुपये", "रुपए", "सौ", "हज़ार", "हजार"))


def _handle(sid: str, text: str, lang_hint: str | None = None, reply_lang: str | None = None,
            spoken: str | None = None, use_llm: bool = True) -> dict:
    """reply_lang = the shop language picked in the app. When set, every reply is in that language,
    whatever language (or mix) the shopkeeper speaks. Without it, replies follow the detected language."""
    sess = get_session(sid)
    raw = (spoken if spoken is not None else text or "").strip()
    text = L.fix_stt((text or "").strip())
    customers = ledger.list_customers()
    p = parse(text, customers)
    if use_llm:
        p = llm.enhance(p, customers)
    short = len(normalize(text).split()) <= 2
    lang = sess.lang if (short or not p.language) else p.language
    if not p.language and lang_hint in SUPPORTED_LANGS and not short:
        lang = lang_hint
    if reply_lang in SUPPORTED_LANGS:
        lang = reply_lang
    elif reply_lang in SCREEN_ONLY:
        # Telugu / Kannada screen (beta): reply in what was spoken. Decided from the words themselves, not from
        # the parser's guess (the LLM can tag "Ramesh took 50 on credit" as Hindi): Devanagari or Hinglish
        # words -> Hindi, otherwise English; a short answer ("yes", "haan") keeps the language of the last turn
        toks = set(normalize(text).split())
        # a short Latin answer ("nahi", "haan", or a button's command) keeps the conversation's language
        # English yes / no / ok as Chrome's Hindi recogniser writes them ("यस", "नो") are not Hindi either
        english_in_deva = short and toks and toks <= EN_WORDS_IN_DEVANAGARI
        # judged on what Chrome wrote, before the slip fixes turn "251 ग्रेड" into "251 उधार"
        raw_toks = set(normalize(raw).split())
        english_sentence = bool(raw_toks & EN_SENTENCE_IN_DEVANAGARI) and not (raw_toks & HINDI_IN_DEVANAGARI)
        if re.search(r"[\u0B80-\u0BFF]", raw):          # Tamil typed or spoken: answer in Tamil
            lang = "ta"
        elif re.search(r"[\u0980-\u09FF]", raw):        # Bengali
            lang = "bn"
        elif (re.search(r"[\u0900-\u097F]", raw) and not english_in_deva and not english_sentence) \
                or (not short and len(toks & L.HINGLISH_MARKERS) >= 2):
            lang = "hi"
        elif short and sess.spoke and sess.lang in ("en", "hi"):
            lang = sess.lang
        else:
            lang = "en"
        if not short:
            sess.spoke = True
    sess.lang = lang

    if not text:
        # silence (the phone heard nothing) is not a failed try: the shopkeeper may be serving a customer. Two
        # silences used to drop the entry waiting for "सही है?" and open the form, and the "हाँ" that came a moment
        # later found nothing. Ask again and keep everything as it is.
        return _resp(sess, render("retry", lang), parsed=p)

    state = sess.state
    if state.startswith("multi"):
        return _multi_state(sess, p, text, lang, customers)
    if state.startswith("vaada"):
        return _vaada_state(sess, p, text, lang, customers)
    if state == "limit_confirm":
        return _on_limit_confirm(sess, p, lang)
    if state != "idle" and limits.said(text):
        # "Ramesh ki limit 1000" is never a correction to a half-done entry ("1000 received"): ask about
        # the entry first; after a receipt / reminder offer it simply starts the limit
        if state in ("confirm", "ask_field", "choose_customer") and sess.pending:
            return _advance(sess, lang, p, prefix=render("entry_first", lang))
        if state in ("offer_receipt", "offer_remind", "confirm_phone"):
            _clear(sess)
            return _limit_idle(sess, p, text, lang, customers)
    if state == "idle" and p.intent in ("promise", "promise_query", "promise_cancel"):
        return _vaada_idle(sess, p, text, lang, customers)
    if state != "idle" and closing.is_close_request(text) and p.amount is None:
        if state == "offer_remind":
            return _on_offer_remind(sess, p, text, lang, customers)
        if state in ("offer_receipt", "confirm_phone"):
            _clear(sess)                       # a question that needed no answer: just close the day
            return _day_close(sess, p, text, lang)
        if state in ("confirm", "ask_field", "choose_customer") and sess.pending:
            # an entry is half-done: never drop it silently at closing time, ask about it first
            return _advance(sess, lang, p, prefix=render("answer_first", lang))
        if state.startswith("bill") and sess.bill is not None:
            return _resp(sess, _r("bill_help", lang, total=Money(_bill_total(sess.bill))), parsed=p)
    if state.startswith("bill") or state.startswith("stock_") or state == "confirm_void":
        return _shop_state(sess, p, text, lang, customers)
    if state.startswith("sup_"):
        return _sup_state(sess, p, text, lang, customers)
    if state == "offer_remind":
        return _on_offer_remind(sess, p, text, lang, customers)
    if state == "idle" and closing.is_close_request(text) and p.amount is None \
            and not (p.customer and not p.new_name and p.customer_candidates):
        return _day_close(sess, p, text, lang)
    if state == "confirm_expense":
        return _on_confirm_expense(sess, p, text, lang, customers)
    if state == "confirm_undo_expense":
        return _on_undo_expense(sess, p, text, lang, customers)
    if state == "idle":
        return handle_parsed(sess, p, text, lang, customers)
    # a NEW sentence with several things in it while a card is open ("रमेश ने 200 दिए और बाकी 300 अगले हफ्ते
    # देगा"): it starts fresh. It was read as a correction of the open card ("₹300 received").
    if state in ("confirm", "ask_field", "vaada_confirm", "vaada_ask_date") and multi.SEP_RE.search(text):
        parts = multi.split(text, customers)
        if parts:
            _clear(sess)
            return _multi_start(sess, parts, text, lang, customers, p)
    if state == "offer_receipt":
        return _on_offer_receipt(sess, p, text, lang, customers)
    if state == "confirm_phone":
        return _on_confirm_phone(sess, p, text, lang, customers)
    if state == "confirm":
        return _on_confirm(sess, p, text, lang, customers)
    if state == "ask_field":
        return _on_ask_field(sess, p, text, lang, customers)
    if state == "choose_customer":
        return _on_choose(sess, p, lang)
    if state == "ask_phone":
        return _on_phone(sess, p, lang)
    if state == "ask_nickname":
        return _on_nickname(sess, p, text, lang)
    if state == "phone_dup":
        return _on_phone_dup(sess, p, lang)
    if state == "overpay":
        return _on_overpay(sess, p, lang)
    if state == "confirm_undo":
        return _on_undo(sess, p, text, lang)
    if state in ("confirm_fix", "fix_wait"):
        return _on_fix(sess, p, text, lang, customers)
    _clear(sess)
    return _idle(sess, p, text, lang, customers)


PHONE_WORDS = L._n(["number", "nambar", "mobile", "phone", "fone", "नंबर", "नम्बर", "फोन", "फ़ोन", "मोबाइल",
                     "எண்", "நம்பர்", "நம்பர", "मोबाईल", "নম্বর", "ফোন", "মোবাইল"])


def _phone_add(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict | None:
    """'Kavya ka number 98765 43210': add a phone to an existing khata, after a read-back."""
    digits = re.sub(r"\D", "", text)
    if not (set(normalize(text).split()) & PHONE_WORDS) or len(digits) < 6 or p.amount is not None or not p.customer:
        return None
    nl = _name_with_landmark(p, text, customers)
    if nl and nl[0] == "ok":
        kind, c = "ok", nl[1]
    else:
        kind, c = _resolve(p, customers)
    if kind == "new":
        return _resp(sess, render("not_found", lang, name=p.customer), parsed=p)
    if kind == "choose":
        ex = next((x["label"] for x in c if x.get("nickname")), c[0]["name"])
        return _resp(sess, render("phone_which", lang, n=len(c), example=ex), parsed=p)
    phone = p.phone or digits[-10:]
    if not valid_phone(phone):
        return _resp(sess, render("phone_invalid", lang, phone=" ".join(digits)), parsed=p)
    sess.state, sess.target = "confirm_phone", {"customer_id": c["id"], "label": c["label"], "phone": phone}
    return _resp(sess, render("phone_confirm", lang, name=c["label"], phone=f"{phone[:5]} {phone[5:]}"), parsed=p)


def _on_confirm_phone(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    t = sess.target
    if p.yes and not p.no:
        others = [x for x in ledger.find_by_phone(t["phone"]) if x["id"] != t["customer_id"]]
        c = ledger.update_customer_contact(t["customer_id"], phone=t["phone"])
        _clear(sess)
        r = render("phone_set", lang, name=c["label"], phone=f"{t['phone'][:5]} {t['phone'][5:]}")
        if others:   # families often share one phone: allowed, but say so
            r = join(r, render("phone_also_on", lang, other=others[0]["label"]))
        return _resp(sess, r, {"type": "saved"}, changed=True, parsed=p)
    _clear(sess)
    if p.no or p.cancel:
        return _resp(sess, render("cancelled", lang), parsed=p)
    return _idle(sess, p, text, lang, customers)


def _idle(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    ph = _phone_add(sess, p, text, lang, customers)
    if ph is not None:
        return ph
    _w = set(normalize(text).split())
    if p.customer and p.amount is None and (_w & LINK_WORDS or (_w & SEND_WORDS and _w & (closing.HISAAB_WORDS | ACCOUNT_WORDS))):
        return _hisaab_link(sess, p, lang, customers)      # "Ramesh ko hisaab (link) bhejo", "send Ramesh his account"
    if p.customer and p.amount is None and p.intent != "entry" and set(normalize(text).split()) & closing.HISAAB_WORDS:
        return _query(sess, p, lang, customers)            # "Anup ka hisaab"
    if p.intent == "entry":
        sess.fails = 0
        sess.pending = _new_pending(p, text)
        nl = _name_with_landmark(p, text, customers) if p.customer else None
        if nl and nl[0] == "ok":
            _set_customer(sess, nl[1])
        elif nl and nl[0] == "new":
            sess.pending["new_customer"] = None if p.type == "sale" else _new_account(nl[1], nl[2], p.phone)
        elif nl and nl[0] == "same":
            # "Kavya mandir gali" while a Kavya with another landmark exists: same person or a new one?
            sess.candidates = [ledger.customer_row(c) for c in nl[1]]
            sess.new_hint = {"name": nl[2], "nickname": nl[3]}
            sess.state = "choose_customer"
        elif p.customer:
            kind = _apply_customer(sess, p, customers)
            if kind == "choose":
                sess.state = "choose_customer"
            elif kind == "new" and p.type == "sale":
                sess.pending["new_customer"] = None   # cash sale: no account needed
        return _advance(sess, lang, p)
    if p.intent == "query":
        return _query(sess, p, lang, customers)
    if p.intent == "remind":
        return _remind(sess, p, lang, customers)
    if p.intent == "undo":
        e, x = ledger.last_reversible_entry(), galla.last_expense()
        if x and (not e or x["created_at"] >= e["created_at"]):
            sess.state, sess.target = "confirm_undo_expense", x
            return _resp(sess, _gt("exp_undo", lang, cat=galla.cat_name(x["category"], _gl(lang)),
                                   amt=money(x["amount"], lang)), parsed=p)
    if p.intent in ("undo", "fix"):
        e = ledger.last_reversible_entry()
        if e and e.get("bill_id"):
            return _ask_void(sess, e["bill_id"], lang, p)
    if p.intent == "undo":
        e = ledger.last_reversible_entry()
        if not e:
            return _resp(sess, render("nothing_to_undo", lang), parsed=p)
        sess.state, sess.target = "confirm_undo", e
        return _resp(sess, render("undo_confirm", lang, desc=describe_entry(e, lang)), parsed=p)
    if p.intent == "fix":
        e = ledger.last_reversible_entry()
        if not e:
            return _resp(sess, render("nothing_to_undo", lang), parsed=p)
        sess.target = e
        return _fix_from(sess, p, text, lang, customers)
    if p.intent == "settle":
        kind, c = _resolve(p, customers)
        if kind != "ok":
            return _query(sess, p, lang, customers) if kind == "choose" else \
                _resp(sess, render("not_found", lang, name=p.customer or "?"), parsed=p)
        bal = ledger.balance(c["id"])
        if bal <= 0:
            return _resp(sess, render("settle_zero", lang, name=c["label"]), parsed=p)
        sess.pending = _new_pending(p, text)
        sess.pending.update({"type": "credit_received", "amount": bal, "overpay_ok": True})
        _set_customer(sess, c)
        sess.state = "confirm"
        return _resp(sess, render("settle_confirm", lang, name=c["label"], bal=Money(bal)), parsed=p)
    if p.yes or p.no:
        return _resp(sess, render("idle_yes", lang), parsed=p)
    return _fail(sess, lang, p)


def _query(sess: Session, p: Parsed, lang: str, customers: list[dict]) -> dict:
    if p.customer and p.query_scope != "total":
        kind, val = _resolve(p, customers)
        if kind == "new":
            return _resp(sess, render("not_found", lang, name=p.customer), parsed=p)
        group = [val] if kind == "ok" else val
        parts = []
        for c in group:
            bal = ledger.balance(c["id"])
            key = "query_customer" if bal > 0 else ("query_customer_adv" if bal < 0 else "query_customer_zero")
            parts.append(render(key, lang, name=c["label"], bal=Money(bal), adv=Money(-bal)))
        reply = {"text": " ".join(x["text"] for x in parts), "speak": " ".join(x["speak"] for x in parts), "lang": lang}
        return _resp(sess, reply, {"type": "show_customer", "customer_id": group[0]["id"]}, parsed=p)
    s = ledger.summary()
    if s["customers_owing"] == 0:
        return _resp(sess, render("query_total_zero", lang), parsed=p)
    top = s["top"][0]
    return _resp(sess, render("query_total", lang, total=Money(s["total_outstanding"]), n=s["customers_owing"],
                              top=top["label"], topbal=Money(top["balance"]), g=Money(s["today_given"]),
                              r=Money(s["today_received"])), {"type": "show_tab", "tab": "khata"}, parsed=p)


# "hisaab link", "हिसाब लिंक", "हिशोब लिंक": the customer's own page, sent from their screen
LINK_WORDS = frozenset(normalize(w) for w in ["link", "links", "लिंक", "লিংক", "লিঙ্ক", "லிங்க்", "லிங்கு", "లింక్"])
SEND_WORDS = frozenset(normalize(w) for w in ["send", "share", "bhejo", "bhej", "भेजो", "भेज", "भेजिए", "भेजना", "पाठवा",
                                               "पाठव", "পাঠাও", "পাঠান", "அனுப்பு", "அனுப்புங்க"])
ACCOUNT_WORDS = frozenset(normalize(w) for w in ["account", "statement", "khata", "खाता"])


def _hisaab_link(sess: Session, p: Parsed, lang: str, customers: list[dict]) -> dict:
    """Opens the customer's page with the "send hisaab link" button ready: WhatsApp opens only from a tap."""
    kind, val = _resolve(p, customers)
    if kind == "new":
        return _resp(sess, render("not_found", lang, name=p.customer), parsed=p)
    c = val if kind == "ok" else val[0]
    return _resp(sess, render("hisaab_link_ready", lang, name=c["label"]),
                 {"type": "hisaab_link", "customer_id": c["id"]}, parsed=p)


def _remind(sess: Session, p: Parsed, lang: str, customers: list[dict]) -> dict:
    kind, val = _resolve(p, customers)
    if kind == "ok":
        bal = ledger.balance(val["id"])
        if bal <= 0:
            return _resp(sess, render("remind_nothing", lang, name=val["label"]), parsed=p)
        return _resp(sess, render("remind_ready", lang, name=val["label"], bal=Money(bal)),
                     {"type": "reminder", "customer_id": val["id"]}, parsed=p)
    if kind == "new":
        return _resp(sess, render("not_found", lang, name=p.customer), parsed=p)
    n = ledger.summary()["customers_owing"]
    return _resp(sess, render("remind_all", lang, n=n), {"type": "show_tab", "tab": "remind"}, parsed=p)


def _correct(sess: Session, p: Parsed, customers: list[dict]) -> str | None:
    """Change only the fields the shopkeeper named; keep everything else."""
    pend = sess.pending
    if p.amount is not None:
        pend["amount"], pend["amount_unverified"] = p.amount, p.amount_unverified
    if p.type and p.type_explicit:
        pend["type"] = p.type
    if p.quantity is not None:
        pend["quantity"], pend["unit"] = p.quantity, p.unit
    if p.item:
        pend["item"] = p.item
    if p.customer:
        kind = _apply_customer(sess, p, customers)
        if kind == "choose":
            sess.state = "choose_customer"
        return kind
    return None


_NEG = L.NEGATION_WORDS | L._n(["no", "nahi", "nahin", "नहीं", "नही", "na"])


def _negation_focus(text: str, customers: list[dict], current: str | None = None) -> Parsed | None:
    """'nahi Ramesh nahi Anup', 'udhaar nahi jama', '50 nahi 60': the part after the last 'nahi' is the fix.
    English 'paid not credit', 'it's Anup not Ramesh': the part before the 'not' is the fix."""
    toks = normalize(text).split()
    idx = [i for i, t in enumerate(toks) if t in _NEG]
    if not idx:
        return None
    last = idx[-1]
    before = [t for t in toks[:last] if t not in _NEG]
    after = toks[last + 1:]
    eng = all(t.isascii() for t in toks) and "not" in toks[last:last + 1] and before and after
    for part in ([before, after] if eng else [after, before]):
        if not part:
            continue
        q = parse(" ".join(part), customers)
        cur = normalize(current or "").split()[:1]
        if cur and q.customer and normalize(q.customer).split()[:1] == cur:
            # "it's not Ramesh, it's actually Anokh": Ramesh is the name being taken back; the rest is the fix
            rest = [t for t in part if t not in set(normalize(q.customer).split())]
            if not rest:
                continue
            q = parse(" ".join(rest), customers)
        if q.has_fields() and (q.customer_candidates or q.customer or q.amount is not None or q.type_explicit):
            return q
    return None


def _on_confirm(sess, p, text, lang, customers):
    if p.intent in ("promise", "promise_query", "promise_cancel"):
        return _resp(sess, join(render("pending_first", lang), _readback(sess, lang)), parsed=p)
    pend = sess.pending
    if p.intent == "undo" and p.amount is None and not p.customer_candidates:
        _clear(sess)                                   # "that was wrong, delete it": the entry being read back
        return _resp(sess, render("cancelled", lang), parsed=p)
    if set(normalize(text).split()) & _NEG and len(normalize(text).split()) >= 3:
        q = _negation_focus(text, customers, (pend or {}).get("customer_label") or (pend or {}).get("customer"))
        if q is not None:
            p = q
    if p.change_field == "amount" and p.amount is None:
        # "रकम बदलो": ask for the new amount
        pend["amount"], pend["guard"], pend["warned_amount"] = None, None, None
        sess.state = "idle"
        return _advance(sess, lang, p)
    if p.change_field == "customer" and not p.customer:
        # "नाम गलत है": ask for the name again
        pend.update(customer_id=None, customer_label=None, customer_name=None, new_customer=None, guard=None)
        sess.state = "idle"
        return _advance(sess, lang, p)
    if pend_over_limit(sess) and p.no and not p.has_fields() and not p.change_field:
        _clear(sess)                                   # over the limit: "nahi" means do not write it
        return _resp(sess, render("cancelled", lang), parsed=p)
    if p.cancel and p.amount is None and not p.customer_candidates:
        # "रद्द करें": cancelling, not a new customer called "करें"
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    if p.has_fields():
        _correct(sess, p, customers)
        pend = sess.pending
        pend["overpay_ok"] = pend.get("overpay_ok") and p.amount is None
        if sess.state != "choose_customer":
            sess.state = "idle"
        return _advance(sess, lang, p)
    if p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    if p.yes and not p.no and not p.change_field:
        return _commit(sess, lang, p)
    if p.no or p.change_field:
        return _resp(sess, render("what_to_change", lang), parsed=p)
    if p.intent in ("query", "undo", "remind", "fix", "settle"):
        return _resp(sess, join(render("pending_first", lang), _readback(sess, lang)), parsed=p)
    return _fail(sess, lang, p)


def _on_ask_field(sess, p, text, lang, customers):
    if p.cancel and not p.has_fields():
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    f = sess.asking
    progressed = False
    if f == "customer" and not p.customer:
        # the app asked "नाम बोलिए": the answer IS the name, even two unknown words with no को / ने
        # ("गुड्डू शर्मा" got "आवाज़ साफ़ नहीं आई"; "गुड्डू" alone worked)
        words = [w for w in normalize(text).split() if w not in L.STOPWORDS and not any(ch.isdigit() for ch in w)]
        if 1 <= len(words) <= 4:
            q = parse(text + " को", customers)
            if q.customer:
                p.customer, p.new_name, p.customer_candidates = q.customer, q.new_name, q.customer_candidates
    if f == "customer" and p.customer:
        kind = _apply_customer(sess, p, customers)
        if kind == "choose":
            sess.state = "choose_customer"
        progressed = True
    elif f == "amount":
        val = p.amount if p.amount is not None else (p.number_values[-1] if p.number_values else None)
        if val:
            sess.pending["amount"], sess.pending["amount_unverified"] = val, False
            progressed = True
    elif f == "type":
        if p.type:
            sess.pending["type"] = p.type
            progressed = True
    if progressed:
        # the same answer may also carry other fields ("Anup ko 200")
        if f != "amount" and p.amount is not None and sess.pending.get("amount") is None:
            sess.pending["amount"] = p.amount
        if f != "type" and p.type and not sess.pending.get("type"):
            sess.pending["type"] = p.type
        if sess.state != "choose_customer":
            sess.state = "idle"
        sess.fails = 0
        return _advance(sess, lang, p)
    return _fail(sess, lang, p)


def _on_choose(sess, p, lang):
    cands = sess.candidates
    pick = None
    if p.ordinal and 1 <= p.ordinal <= len(cands):
        pick = cands[p.ordinal - 1]
    elif p.customer_candidates:
        ids = {c["id"] for c in cands}
        scored = [(cid, s) for cid, s in p.customer_candidates if cid in ids]
        if scored and (len(scored) == 1 or scored[0][1] > scored[1][1] + 0.02):
            pick = next(c for c in cands if c["id"] == scored[0][0])
        else:   # nickname words ("tailor wale") — match against nicknames directly
            words = set(normalize(p.text).split())
            hits = [c for c in cands if c.get("nickname") and set(normalize(c["nickname"]).split()) & words]
            if len(hits) == 1:
                pick = hits[0]
    if not pick and not p.new_customer:
        pick = understand.pick_by_words(p.text, cands)
    if pick:
        _set_customer(sess, pick)
        sess.state, sess.candidates, sess.fails, sess.new_hint = "idle", [], 0, None
        return _advance(sess, lang, p)
    if p.new_customer:
        hint = sess.new_hint or {}
        name = hint.get("name") or (cands[0]["name"] if cands else (p.customer or "?"))
        sess.pending["new_customer"] = _new_account(name, hint.get("nickname"), None)
        sess.state, sess.candidates, sess.new_hint = "idle", [], None
        return _advance(sess, lang, p)
    if p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    if p.yes and not p.no:                # "हाँ" / "सब सही" is not a choice, and not a hearing problem: ask again
        return _advance(sess, lang, p)
    r = _fail(sess, lang, p)
    if sess.state == "choose_customer":   # still choosing: repeat the options
        r = _advance(sess, lang, p, prefix=r["reply"])
    return r


def _on_phone(sess, p, lang):
    nc = sess.pending["new_customer"]
    if p.phone or re.search(r"\d{6,}", p.text.replace(" ", "")):
        phone = p.phone or re.sub(r"\D", "", p.text)
        if valid_phone(phone):
            nc["phone"] = phone
            nc["stage"] = "done"
            dups = ledger.find_by_phone(phone)
            if dups:
                sess.dup, sess.state = dups[0], "phone_dup"
                return _resp(sess, render("phone_duplicate", lang, other=dups[0]["label"],
                                          bal=Money(dups[0]["balance"])), parsed=p)
            sess.state = "idle"
            return _advance(sess, lang, p)
        sess.phone_tries += 1
        if sess.phone_tries >= 2:
            nc["stage"] = "nickname"
            sess.state = "idle"
            return _advance(sess, lang, p)
        return _resp(sess, render("phone_invalid", lang, phone=" ".join(phone)), parsed=p)
    if p.skip or p.no or p.cancel:
        nc["stage"] = "nickname"
        sess.state = "idle"
        return _advance(sess, lang, p)
    return _fail(sess, lang, p)


def _on_nickname(sess, p, text, lang):
    nc = sess.pending["new_customer"]
    words = [w for w in normalize(text).split() if w not in L.HONORIFICS and w not in L.FILLER and w not in L.PARTICLES]
    if p.skip or p.no or p.cancel or not words:
        nc["nickname"] = None
    else:
        nc["nickname"] = " ".join(words)[:30]
    nc["stage"] = "done"
    sess.state = "idle"
    return _advance(sess, lang, p)


def _on_phone_dup(sess, p, lang):
    if p.yes and not p.no:
        _set_customer(sess, sess.dup)
        sess.dup, sess.state = None, "idle"
        return _advance(sess, lang, p)
    if p.no or p.cancel:
        sess.dup, sess.state = None, "idle"   # families share phones: keep a separate account
        return _advance(sess, lang, p)
    return _fail(sess, lang, p)


def _on_overpay(sess, p, lang):
    pend = sess.pending
    if p.yes and not p.no:
        pend["overpay_ok"] = True
        return _commit(sess, lang, p)
    if p.no:
        bal = max(ledger.balance(pend["customer_id"]), 0)
        if bal <= 0:
            _clear(sess)
            return _resp(sess, render("cancelled", lang), parsed=p)
        pend["amount"], pend["overpay_ok"] = bal, True
        sess.state = "idle"
        return _advance(sess, lang, p, prefix=render("overpay_declined", lang, bal=Money(bal)))
    if p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    return _fail(sess, lang, p)


def _on_undo(sess, p, text, lang):
    if p.yes and not p.no:
        e = sess.target
        ledger.reverse_entry(e["id"], transcript=text, language=lang)
        _clear(sess)
        if e.get("customer_id"):
            reply = render("undone", lang, name=e["customer_name"], bal=Money(ledger.balance(e["customer_id"])))
        else:
            reply = render("undone_sale", lang)
        return _resp(sess, reply, {"type": "saved"}, changed=True, parsed=p)
    if p.no or p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    return _fail(sess, lang, p)


def _fix_from(sess, p, text, lang, customers):
    e = sess.target
    new = {"type": e["type"], "amount": e["amount"], "item": e["item"], "quantity": e["quantity"], "unit": e["unit"],
           "customer_id": e["customer_id"], "customer_label": None, "new_customer": None, "transcript": text,
           "language": lang, "confidence": p.confidence, "source": "fix"}
    if e["customer_id"]:
        c = ledger.get_customer(e["customer_id"])
        new["customer_label"], new["customer_name"] = c["label"], c["name"]
    changed = False
    if p.amount is not None and abs(p.amount - e["amount"]) > 0.001:
        new["amount"], changed = p.amount, True
    if p.type and p.type_explicit and p.type != e["type"]:
        new["type"], changed = p.type, True
    if p.quantity is not None:
        new["quantity"], new["unit"], changed = p.quantity, p.unit, True
    if p.item and p.item != e["item"]:
        new["item"], changed = p.item, True
    if p.customer:
        kind, c = _resolve(p, customers)
        if kind == "ok" and c["id"] != e["customer_id"]:
            new["customer_id"], new["customer_label"], new["customer_name"], changed = c["id"], c["label"], c["name"], True
    if not changed:
        sess.state = "fix_wait"
        return _resp(sess, render("fix_need_field", lang, desc=describe_entry(e, lang)), parsed=p)
    sess.pending, sess.state = new, "confirm_fix"
    view = dict(new, customer_name=new.get("customer_name"), customer_nickname=None)
    view["customer_name"] = new.get("customer_label") or ""
    r = render("fix_confirm", lang, old=describe_entry(e, lang), new=describe_entry(view, lang))
    r["speak"] = render("fix_confirm", lang, old=describe_entry(e, lang, True), new=describe_entry(view, lang, True))["speak"]
    warn = _guard_reply(new, lang)
    return _resp(sess, join(warn, r) if warn else r, parsed=p)


def _on_fix(sess, p, text, lang, customers):
    if sess.state == "fix_wait":
        if p.cancel or (p.no and not p.has_fields()):
            _clear(sess)
            return _resp(sess, render("cancelled", lang), parsed=p)
        if p.has_fields():
            return _fix_from(sess, p, text, lang, customers)
        return _fail(sess, lang, p)
    if p.yes and not p.no and not p.has_fields():
        e, new = sess.target, sess.pending
        ledger.reverse_entry(e["id"], transcript=text, language=lang)
        ne = ledger.add_entry(new["type"], new["amount"], customer_id=new.get("customer_id"), item=new.get("item"),
                              quantity=new.get("quantity"), unit=new.get("unit"), language=lang,
                              transcript=new.get("transcript"), source="fix")
        _stock_hook(ne, e.get("transcript"), lang)
        cid = new.get("customer_id")
        name = new.get("customer_label") or ""
        _clear(sess)
        reply = render("fixed", lang, name=name, bal=Money(ledger.balance(cid))) if cid else render("saved_sale", lang)
        return _resp(sess, reply, {"type": "saved"}, changed=True, parsed=p)
    if p.has_fields():
        return _fix_from(sess, p, text, lang, customers)
    if p.no or p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    return _fail(sess, lang, p)


# ================================================================= shop counter: bills & stock
def _sl(lang: str) -> str:
    """Language for shop-counter replies: every reply is written in all five shop languages."""
    return lang if lang in SUPPORTED_LANGS else FALLBACK.get(lang, "hi")


def _r(key: str, lang: str, **ctx) -> dict:
    return render(key, _sl(lang), **ctx)


def _qty(q, unit, lang) -> str:
    return qty_text(q, unit, _sl(lang)) if q is not None else ""


def _line_text(l: dict, lang: str, speak: bool = False) -> str:
    q = _qty(l.get("qty"), l.get("unit"), lang)
    price = money(l["amount"], _sl(lang), speak) if l.get("amount") is not None else "?"
    return f"{l['name']}{' ' + q if q else ''} = {price}"


def _item_text(l: dict, lang: str) -> str:
    q = _qty(l.get("qty"), l.get("unit"), lang)
    amt = f" {money(l['amount'], _sl(lang))}" if l.get("amount") is not None else ""
    return f"{l['name']}{' ' + q if q else ''}{amt}"


def _join_r(*parts) -> dict:
    parts = [x for x in parts if x]
    out = dict(parts[0])
    out["text"] = out["text"].lstrip()
    for x in parts[1:]:
        sep = "" if out["text"].endswith(" ") or x["text"].startswith(" ") else " "
        out = {"text": out["text"] + sep + x["text"], "speak": out["speak"] + " " + x["speak"], "lang": x["lang"]}
    return out


def _bill_total(b: dict) -> float:
    return round(sum(l["amount"] or 0 for l in b["lines"]), 2)


def _choice_view(holder: dict | None) -> dict | None:
    if not holder or not holder.get("choices"):
        return None
    c = holder["choices"][0]
    opts = [ledger.get_product(pid) for pid in c["options"]]
    return {"category": c.get("category"), "options": [
        {"n": i + 1, "id": o["id"], "label": o["label"], "stock": o["stock"], "unit": o["unit"]}
        for i, o in enumerate(opts) if o]}


def _bill_view(sess: Session) -> dict:
    b = sess.bill
    pay = dict(b.get("pay") or {})
    if pay.get("customer_id"):
        pay["old_balance"] = ledger.balance(pay["customer_id"])
        pay["new_balance"] = pay["old_balance"] + _bill_total(b) - (pay.get("paid") or 0)
    lines = [dict(l, n=i + 1) for i, l in enumerate(b["lines"])]
    v = {"kind": "bill", "stage": sess.state, "lines": lines, "total": _bill_total(b), "pay": pay or None,
         "choice": _choice_view(b)}
    if sess.state == "bill_customer":
        v["options"] = [{"n": i + 1, "id": c["id"], "label": c["label"], "balance": c["balance"]}
                        for i, c in enumerate(sess.candidates)]
    return v


def _stock_hook(e: dict, transcript: str | None, lang: str) -> dict | None:
    """A khata entry that names a catalogue item ('Anup ko 3 kilo chawal udhaar') also takes it out of stock.
    Only when exactly one product fits and the quantity was spoken; otherwise stock is left alone."""
    if not e or e.get("type") not in ("credit_given", "sale") or e.get("quantity") is None:
        return None
    products = ledger.list_products()
    p = None
    for src in (transcript, e.get("item")):
        if not src:
            continue
        toks = normalize(src).split()
        cands = billing.narrow_by_size(billing.match(toks, products)[0], toks)
        if len(cands) == 1:
            p = cands[0]
            break
        if cands:
            return None
    if not p:
        return None
    q, unit = float(e["quantity"]), e.get("unit")
    if p["loose"]:
        conv = {"kg": 1, "g": 0.001, "l": 1, "ml": 0.001}
        if unit not in conv:
            return None
        qty = q * conv[unit]
    elif unit in billing.COUNT_UNITS:
        qty = q * billing.COUNT_UNITS[unit]
    elif unit in billing.BASE and p.get("size") and billing.BASE[unit][0] == billing.BASE[p["size_unit"]][0]:
        ratio = q * billing.BASE[unit][1] / (p["size"] * billing.BASE[p["size_unit"]][1])
        if ratio < 1 or abs(ratio - round(ratio)) > 0.01:
            return None
        qty = round(ratio)
    else:
        return None
    ledger.sell_for_entry(p["id"], qty, e["id"])
    left = ledger.stock_of(p["id"])
    return _r("stock_note", lang, name=p["label"], qty=_qty(left, p["unit"], lang))


# ----------------------------------------------------------------- idle: does this belong at the counter?
BILL_START = L._n(["banao", "bana", "banado", "banaao", "banaiye", "banaye", "banana", "bnao", "bna", "shuru", "suru",
                    "start", "make", "create", "new", "naya", "nayi", "open", "kholo", "khol", "chalu", "karo", "kar",
                    "बनाओ", "बना", "बनाइए", "बनाना", "शुरू", "नया", "नई", "खोलो", "चालू", "करो", "बनवा", "बनवाओ",
                    "सुरू", "बनवा", "কর", "বানাও", "শুরু"])


def _bill_start(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict | None:
    """'Ramesh ke naam pe bill banao', 'make a bill for Ramesh', 'naya bill': open an empty bill, with the
    customer already on it when one was named (their udhaar goes on their account at the end)."""
    toks = normalize(text).split()
    s = set(toks)
    if not s & billing.BILL_WORDS or p.amount is not None or any(ch.isdigit() for ch in text):
        return None
    if s & (L.QUERY_WORDS | L.TOTAL_WORDS | L._n(["dikhao", "dikha", "show", "list", "दिखाओ", "कितने", "kitne", "kaun",
                                                   "रद्द", "radd", "cancel", "band", "बंद", "hatao", "हटाओ"])):
        return None                                   # "bill dikhao", "aaj ke bill", "bill radd": not a new bill
    known_words = billing.BILL_WORDS | BILL_START | L.STOPWORDS | L.PARTICLES | L._n(
        ["naam", "नाम", "name", "liye", "लिए", "for", "a", "the", "please", "pe", "par", "पे", "पर"])
    rest = [t for t in toks if t not in known_words]
    if rest and billing.match(toks, ledger.list_products())[1]:
        return None             # "मैगी और टाटा सॉल्ट का बिल बनाओ": goods were named, not a customer called "टाटा सॉल्ट"
    name_toks = set(normalize(p.customer or "").split())
    if p.customer and name_toks <= billing.BILL_WORDS:
        p.customer, name_toks = None, set()           # "new bill": no customer called "Bill"
    if p.customer and p.new_name and 1 <= len(rest) <= 3 and set(rest) >= name_toks:
        idx = [toks.index(t) for t in rest]
        if idx == list(range(idx[0], idx[0] + len(idx))):
            from .nlu import _pretty
            p.customer = _pretty(" ".join(rest))      # "Suresh Yadav ka bill banao": the whole name
            name_toks = set(rest)
    if set(rest) - name_toks:
        return None                                   # other words: items, a question ... the usual path decides
    if not (s & BILL_START or p.customer):
        return None
    sess.fails = 0
    sess.bill = {"lines": [], "choices": [], "pay": None, "transcripts": []}
    sess.state = "bill"
    if p.customer:
        kind_c, val = _resolve(p, customers)
        if kind_c == "ok":
            sess.bill["pay"] = {"customer_id": val["id"], "customer_label": val["label"], "paid": None, "method": None}
            return _resp(sess, _r("bill_start_cust", lang, name=val["label"]), parsed=p)
        if kind_c == "new" and p.new_name:
            sess.bill["pay"] = {"customer_id": None, "customer_label": p.customer, "new_name": p.customer,
                                "paid": None, "method": None}
            return _resp(sess, _r("bill_start_cust", lang, name=p.customer), parsed=p)
    return _resp(sess, _r("bill_start", lang), parsed=p)


ON_ACCOUNT = L._n(["account", "khata", "khaate", "khate", "tab", "credit", "udhaar", "udhar", "खाते", "खाता", "उधार",
                   "खात्यात", "खात्यावर", "খাতায়", "கணக்கில்"])


def _goods_without_money(text: str, products: list[dict]) -> bool:
    """The sentence names the shop's goods and every number in it is a count or weight of them
    ('2 parle g aur 1 maggi', 'दो किलो चीनी'), none is money ('50 उधार', '28 रुपये')."""
    toks = normalize(text).split()
    cands, used, cat = billing.match(toks, products)
    if not cands and not (used and cat):
        return False
    for sp in parse_numbers(toks):
        if sp.kind == "amount":
            return False
        if sp.kind == "plain":
            nxt = toks[sp.end] if sp.end < len(toks) else ""
            if sp.end not in used and nxt not in L.UNITS and nxt not in billing.COUNT_UNITS:
                return False
    return True


def _shop_idle(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict | None:
    if p.intent in ("undo", "fix", "remind", "settle"):
        return None
    started = _bill_start(sess, p, text, lang, customers)
    if started:
        return started
    products = ledger.list_products()
    known = bool(p.customer) and not p.new_name
    if p.customer and p.new_name:
        # "Priya ne 3 kilo aata liya" is Priya's khata; but in "Tata salt 1 kg" the guessed name is the brand
        toks = normalize(text).split()
        _, used, _ = billing.match(toks, products)
        name_toks = set(normalize(p.customer).split())
        cue = set(toks) & (L.PARTICLES | L.GIVEN_WORDS | L.PURCHASE_VERBS | L.RECEIVED_VERBS
                           | {"to", "for", "from", "on", "account", "khata", "credit", "tab"})
        if cue and not name_toks & {toks[i] for i in used} and not name_toks & (billing.DONE_WORDS | billing.BILL_WORDS):
            known = True      # a real name with a case word ('ne', 'ko', 'liya'); a lone word like 'dhaniya' is an item
    if known and set(normalize(p.customer or "").split()) <= billing.DAMAGE_WORDS:
        known = False          # "chuhe ne Parle-G kaat diya": the rats did it, not a customer called "Chuhe"
    kind = billing.classify(text, known, p.amount is not None, products)
    if known and kind is None and p.type in (None, "credit_given") and _goods_without_money(text, products):
        kind = "bill"          # "रमेश को दो पारले जी उधार": the goods on Ramesh's khata, priced from the shop's rates
    if kind is None:
        if known and billing.classify(text, False, p.amount is not None, products) == "bill" \
                and set(normalize(text).split()) & billing.BILL_WORDS:
            kind = "bill"          # "Anup ka bill: ..." — a bill that will go on Anup's account
        else:
            return None
    sess.fails = 0
    if kind == "sales_today":
        t = ledger.sales_today()
        return _resp(sess, _r("sales_today", lang, n=t["bills"], total=Money(t["total"]), cash=Money(t["cash"]),
                              upi=Money(t["upi"]), udhaar=Money(t["udhaar"])), parsed=p)
    if kind == "low_stock":
        low = [x for x in products if x["low"]]
        if not low:
            return _resp(sess, _r("low_stock_none", lang), {"type": "show_tab", "tab": "stock"}, parsed=p)
        lines = ", ".join(f"{x['label']} {_qty(x['stock'], x['unit'], lang)}" for x in low)
        return _resp(sess, _r("low_stock", lang, lines=lines), {"type": "show_tab", "tab": "stock"}, parsed=p)
    if kind == "stock_query":
        toks = normalize(text).split()
        cands = billing.narrow_by_size(billing.match(toks, products)[0], toks)
        parts = [_r("stock_left", lang, name=x["label"], qty=_qty(x["stock"], x["unit"], lang),
                    low=_r("low_tag", lang)["text"] if x["low"] else "") for x in cands]
        return _resp(sess, _join_r(*parts), {"type": "show_tab", "tab": "stock"}, parsed=p)
    if kind == "stock_in":
        return _stock_in(sess, p, text, lang, products)
    if kind == "stock_damage":
        return _stock_damage(sess, p, text, lang, products)
    # a bill
    sess.bill = {"lines": [], "choices": [], "pay": None, "transcripts": []}
    if known and not p.new_name:
        kind_c, val = _resolve(p, customers)
        if kind_c == "ok":
            sess.bill["pay"] = {"customer_id": val["id"], "customer_label": val["label"], "paid": None, "method": None}
    elif not p.customer and set(normalize(text).split()) & ON_ACCOUNT:
        # "put two packets of milk on Ramesh account": a known customer's name said with 'account / khata / tab'
        toks = normalize(text).split()
        keys = {phonetic_key(t) for t in toks}
        hits = [c for c in customers if c.get("name") and phonetic_key(normalize(c["name"]).split()[0]) in keys]
        if len(hits) == 1:
            c = hits[0]
            sess.bill["pay"] = {"customer_id": c["id"], "customer_label": c["label"], "paid": None, "method": None}
    elif known and p.new_name and p.customer:
        # "सुरेश को दो पारले जी उधार" with no Suresh yet: the bill goes on a new khata for him
        sess.bill["pay"] = {"customer_id": None, "customer_label": p.customer, "new_name": p.customer,
                            "paid": None, "method": None}
    return _bill_items(sess, p, text, lang, products, fresh=True)


# ----------------------------------------------------------------- damaged / expired goods
_HAPPENED = frozenset(normalize(w) for w in ["got", "get", "gets", "became", "went", "is", "are", "was", "were", "have",
                                              "has", "been", "ho", "हो", "gaye", "gaya", "gayi", "gae", "गए", "गये", "गया",
                                              "गई", "गयी", "hai", "है", "हैं", "झाले", "झाली", "झाला", "गेले", "गेली",
                                              "गेला", "packet", "packets", "पैकेट", "पाकीट"])
def _stock_damage(sess, p, text, lang, products) -> dict:
    r = billing.parse_damage(text, products)
    if not r["lines"] and not r["choices"]:
        seg = r["unknown"][0] if r["unknown"] else text
        # "two packet got damaged": a count and no item at all -- ask which item, don't call "two packet got" a product
        toks = normalize(seg).split()
        nums = {i for sp in parse_numbers(toks) for i in range(sp.start, sp.end)}
        left = [x for i, x in enumerate(toks) if i not in nums and x not in L.UNITS and x not in L.FILLER
                and x not in _HAPPENED and x not in billing.DAMAGE_WORDS]
        if not left:
            return _resp(sess, _r("damage_which", lang), parsed=p)
        return _resp(sess, _r("stock_unknown", lang, seg=seg), {"type": "show_tab", "tab": "stock"}, parsed=p)
    sess.stock = {"lines": r["lines"], "choices": r["choices"], "transcript": text, "damage": True}
    return _stock_next(sess, p, lang)


def _damage_text(l: dict, lang: str) -> str:
    """'Amul Taaza 500 ml 2 पैकेट (खराब), स्टॉक 10 → 8' — never below zero for a counted item"""
    reason = _r("dmg_" + l.get("reason", "spoiled"), lang)["text"]
    after = l["stock_before"] - l["qty"]
    return f"{l['name']} {_qty(l['qty'], l['unit'], lang)} ({reason}), {_qty(max(l['stock_before'], 0), l['unit'], lang)} → " \
           f"{_qty(max(after, 0), l['unit'], lang)}" + (l.get("only") or "")


# ----------------------------------------------------------------- stock arriving
def _stock_in(sess, p, text, lang, products) -> dict:
    r = billing.parse_stock_in(text, products)
    if not r["lines"] and not r["choices"]:
        seg = r["unknown"][0] if r["unknown"] else text
        return _resp(sess, _r("stock_unknown", lang, seg=seg), {"type": "show_tab", "tab": "stock"}, parsed=p)
    sess.stock = {"lines": r["lines"], "choices": r["choices"], "transcript": text}
    return _stock_next(sess, p, lang)


def _stock_next(sess, p, lang) -> dict:
    st = sess.stock
    if st["choices"]:
        sess.state = "stock_choose"
        return _resp(sess, _choice_reply(st, lang), parsed=p)
    missing = [l for l in st["lines"] if not l.get("qty")]
    if missing:
        st["lines"] = [l for l in st["lines"] if l.get("qty")]
        if not st["lines"]:
            sess.stock, sess.state = None, "idle"
            return _resp(sess, _r("damage_need_qty" if st.get("damage") else "stock_need_qty", lang,
                                  name=missing[0]["name"]), parsed=p)
    sess.state = "stock_confirm"
    if st.get("damage"):
        for l in st["lines"]:
            prod = ledger.get_product(l["product_id"])
            if prod and prod.get("counted") and l["qty"] > max(prod["stock"], 0):
                # more lost than the book shows: only what is there can go (stock never below zero)
                l["only"] = _r("damage_only", lang, left=_qty(max(prod["stock"], 0), l["unit"], lang))["text"]
                l["qty"] = max(prod["stock"], 0)
        if not any(l["qty"] > 0 for l in st["lines"]):
            # the book already shows nothing left (sales were written beyond the stock): nothing to take out
            names = ", ".join(l["name"] for l in st["lines"])
            sess.stock, sess.state = None, "idle"
            return _resp(sess, _r("damage_none", lang, names=names, first=st["lines"][0]["name"]),
                         {"type": "show_tab", "tab": "stock"}, parsed=p)
        st["lines"] = [l for l in st["lines"] if l["qty"] > 0]
        txt = "; ".join(_damage_text(l, lang) for l in st["lines"])
        r = _r("damage_confirm", lang, lines=txt)
        to = {"hi": " से ", "mr": " वरून ", "en": " to ", "ta": " இருந்து ", "bn": " থেকে "}.get(_sl(lang), ", ")
        r["speak"] = _r("damage_confirm", lang, lines=txt.replace(" → ", to).replace(" (", ", ").replace(")", ""))["speak"]
        return _resp(sess, r, parsed=p)
    txt = "; ".join(f"{l['name']} +{_qty(l['qty'], l['unit'], lang)} → {_qty(l['stock_before'] + l['qty'], l['unit'], lang)}"
                    + (f" ({money(l['cost'], _sl(lang))})" if l.get("cost") else "") for l in st["lines"])
    # the screen shows "+10 पैकेट → 16 पैकेट"; a voice would read "+" as "jod" and skip the arrow
    say = STOCK_LINE_SAY.get(_sl(lang), STOCK_LINE_SAY["en"])
    spoken = "; ".join(say.format(name=l["name"], q=_qty(l["qty"], l["unit"], lang),
                                  t=_qty(l["stock_before"] + l["qty"], l["unit"], lang))
                       + (f" ({money(l['cost'], _sl(lang), True)})" if l.get("cost") else "") for l in st["lines"])
    r = _r("stock_confirm", lang, lines=txt)
    r["speak"] = _r("stock_confirm", lang, lines=spoken)["speak"]
    return _resp(sess, r, parsed=p)


STOCK_LINE_SAY = {"hi": "{name} {q}, अब कुल {t} हो जाएगा", "en": "{name}, {q} in, now {t} in all",
                  "mr": "{name} {q}, आता एकूण {t} होईल", "ta": "{name} {q} வந்தது, இப்போது மொத்தம் {t}",
                  "bn": "{name} {q} এল, এখন মোট {t}"}


def _choice_reply(holder: dict, lang: str) -> dict:
    v = _choice_view(holder)
    cat = billing.CATEGORY_NAME.get(_sl(lang), {}).get(v["category"], v["category"] or "") if v["category"] else ""
    opts = "; ".join(f"{o['n']}. {o['label']}" for o in v["options"])
    return _r("bill_choose", lang, cat=cat, options=opts)


def _pick_choice(holder: dict, p: Parsed, text: str) -> dict | None:
    """Answer to 'which one?': a number, or the brand / size."""
    c = holder["choices"][0]
    opts = [ledger.get_product(pid) for pid in c["options"]]
    if p.ordinal and 1 <= p.ordinal <= len(opts):
        return opts[p.ordinal - 1]
    toks = normalize(text).split()
    cands = billing.narrow_by_size(billing.match(toks, opts)[0], toks)
    if len(cands) == 1:
        return cands[0]
    # the size alone: "आधा किलो वाला", "500 ग्राम", "5 kg wala"
    by_size = billing.narrow_by_size(opts, toks)
    if len(by_size) == 1:
        return by_size[0]
    # "छोटा वाला" / "बड़ा वाला": the smallest / largest pack
    sized = [o for o in opts if o.get("size")]
    if len(sized) == len(opts) and len(opts) >= 2 and set(toks) & (SMALL_WORDS | BIG_WORDS):
        weight = lambda o: o["size"] * billing.BASE.get(o["size_unit"], ("", 1))[1]
        ordered = sorted(opts, key=weight)
        return ordered[0] if set(toks) & SMALL_WORDS else ordered[-1]
    return None


SMALL_WORDS = L._n(["chhota", "chota", "chhote", "chote", "chhoti", "choti", "small", "smaller", "छोटा", "छोटे", "छोटी",
                    "लहान", "ছোট", "சின்ன", "சிறிய", "chinna"])
BIG_WORDS = L._n(["bada", "bade", "badi", "big", "bigger", "large", "बड़ा", "बड़े", "बड़ी", "बडा", "बडे", "बडी", "मोठा",
                  "মোঠা", "বড়", "বড", "பெரிய", "periya"])


# ----------------------------------------------------------------- bill: adding items
# "add two MORE packets of Maggi", "aur do maggi", "एक और": adds to the line instead of replacing its count
MORE_WORDS = L._n(["more", "another", "extra", "additional", "add", "jodo", "जोड़ो", "जोड़", "daalo", "डालो", "aur", "और", "aani", "आणखी", "अजून", "aro", "আরও", "আর",
                   "innum", "இன்னும்", "bhi", "भी", "also", "plus"])


def _merge_line(b: dict, line: dict, more: bool = False) -> bool:
    """Same product said again corrects its line: what is said now replaces, what is not said is kept.
    With 'more' ('add two more', 'do aur') the count said is added to the line's count.
    Returns True if an existing line was changed."""
    for i, l in enumerate(b["lines"]):
        same = (line["product_id"] and l["product_id"] == line["product_id"]) or \
               (not line["product_id"] and not l["product_id"] and l["name"].lower() == line["name"].lower())
        if same:
            if more and l.get("qty") and line.get("qty"):
                each = (l["amount"] / l["qty"]) if l.get("amount") is not None else None
                line["qty"] = round(l["qty"] + line["qty"], 3)
                line["qty_said"] = True
                if line.get("price_said") and line.get("amount") is not None:
                    line["amount"] = round((l.get("amount") or 0) + line["amount"], 2)
                elif each is not None:
                    line["amount"], line["price_said"] = round(each * line["qty"], 2), l.get("price_said")
            new = dict(line)
            if not line.get("qty_said") and l.get("qty") is not None:
                new["qty"], new["qty_said"] = l["qty"], l.get("qty_said")
            if not line.get("price_said") and l.get("amount") is not None and not line.get("qty_said"):
                new["amount"], new["price_said"] = l["amount"], True
            elif not line.get("price_said") and l.get("price_said") and l.get("amount") and l.get("qty") \
                    and new.get("qty"):
                # a new count for a line whose price was said: keep the said price a unit, not the saved one
                new["amount"], new["price_said"] = round(l["amount"] / l["qty"] * new["qty"], 2), True
            new["need"] = "amount" if new.get("amount") is None else ("qty" if new.get("qty") is None and new.get("product_id") else None)
            line.clear()
            line.update(new)              # the caller's line now shows the merged values
            b["lines"][i] = line
            return True
    b["lines"].append(line)
    return False


def _missing(b: dict) -> dict | None:
    return next((l for l in b["lines"] if l.get("need")), None)


def _ask_missing(sess, lang) -> dict | None:
    l = _missing(sess.bill)
    if not l:
        return None
    sess.state = "bill_ask"
    if l["need"] == "amount":
        return _r("bill_ask_price", lang, item=_item_text(l, lang))
    return _r("bill_ask_qty", lang, item=_item_text(l, lang), unit=qty_text(1, l["unit"], _sl(lang)).split(" ", 1)[-1])


def _fill_missing(sess, text) -> bool:
    """Answer to 'how much?' / 'how many kilo?' for the first incomplete line."""
    l = _missing(sess.bill)
    toks = normalize(text).split()
    spans = billing.parse_numbers(toks)
    if not l or not spans:
        return False
    if l["need"] == "amount":
        money_sp = [x for x in spans if x.kind == "amount"] or [x for x in spans if x.kind == "plain" and x.value > 0]
        if not money_sp:
            return False
        v = money_sp[-1].value
        each = set(toks) & billing.EACH_WORDS and (l.get("qty") or 0) > 1
        l["amount"], l["price_said"] = round(v * l["qty"] if each else v, 2), True
        q = next((x for x in spans if x.kind == "qty"), None)
        if q is not None and l.get("qty") is None and q.unit in billing.BASE:
            l["qty"] = q.value * billing.BASE[q.unit][1] / 1000
    else:
        q = next((x for x in spans if x.kind == "qty" and x.unit in billing.BASE), None)
        money = next((x for x in spans if x.kind == "amount"), None)
        if q is None and money is not None and l.get("amount") is None:
            # "50 रुपये की": sold by money, not weight - the amount is the line
            l["amount"], l["price_said"], l["by_money"] = round(money.value, 2), True, True
            l["need"] = None
            return True
        v = q.value * billing.BASE[q.unit][1] / 1000 if q else next((x.value for x in spans if x.value > 0), None)
        if not v:
            return False
        l["qty"] = round(v, 3)
        if l.get("amount") is None and l.get("auto_each"):
            l["amount"] = round(l["auto_each"] * l["qty"], 2)       # weight said: the saved price does the rest
        if l.get("product_id"):
            p = ledger.get_product(l["product_id"])
            l["short"] = bool(p and p.get("counted", True) and p["stock"] < l["qty"])
    l["need"] = "amount" if l.get("amount") is None else (
        "qty" if l.get("qty") is None and l.get("product_id") and not l.get("by_money") else None)
    return True


def _price_note(l: dict, lang: str) -> dict | None:
    g = guard.check_line(l)
    l["guard"] = g
    if not g:
        return None
    unit = qty_text(1, l.get("unit"), _sl(lang)).split(" ", 1)[-1] or "1"
    return _r("guard_price", lang, name=l["name"], usual=Money(g["usual_each"]), each=Money(g["each"]), unit=unit)


def _line_notes(lines: list[dict], lang: str) -> list[dict]:
    notes = []
    for l in lines:
        if l.get("short"):
            notes.append(_r("bill_short_warn", lang, name=l["name"], left=_qty(max(l["stock_before"], 0), l["unit"], lang)))
        pn = _price_note(l, lang)
        if pn:
            notes.append(pn)
    return notes


# said at the very end of an items sentence, these close the list ("एक टाटा सॉल्ट और बस")
ENDS_BILL = L._n(["bas", "bus", "done", "itna", "itnaa", "बस", "इतना", "hogaya", "एवढेच", "झाले", "ব্যস", "এইটুকু",
                  "போதும்", "அவ்வளவுதான்", "podhum", "pothum"])


def _bill_items(sess, p, text, lang, products, fresh=False) -> dict:
    b = sess.bill
    r = billing.parse_items(text, products)
    b["transcripts"].append(text)
    added, updated = [], []
    more = bool(set(normalize(text).split()) & MORE_WORDS)
    for line in r["lines"]:
        (updated if _merge_line(b, line, more) else added).append(line)
    b["choices"] += r["choices"]
    notes = _line_notes(added + updated, lang)
    notes += [_r("bill_unknown", lang, seg=seg) for seg in r["unknown"][:2]]
    notes += [_r("bill_not_stocked", lang, seg=seg) for seg in r.get("missing", [])[:2]]
    sess.state = "bill"
    pay = billing.payment(text)
    paying = pay["cash"] or pay["upi"] or (pay["udhaar"] and b.get("pay"))
    last = normalize(text).split()[-1:]
    done = not paying and bool(last) and last[0] in ENDS_BILL
    key = "bill_added_short" if paying or done else "bill_added"
    head = []
    if added:
        head.append(_r(key, lang, lines="; ".join(_line_text(l, lang) for l in added), total=Money(_bill_total(b))))
        head[-1]["speak"] = _r(key, lang, lines="; ".join(_line_text(l, lang, True) for l in added),
                               total=Money(_bill_total(b)))["speak"]
    if updated:
        head.append(_r("bill_updated", lang, lines="; ".join(_line_text(l, lang) for l in updated), total=Money(_bill_total(b))))
    if b["choices"]:
        sess.state = "bill_choose"
        return _resp(sess, _join_r(*head, *notes, _choice_reply(b, lang)), parsed=p)
    ask = _ask_missing(sess, lang)
    if ask:
        priced = [l for l in added + updated if l.get("amount") is not None]
        first = _r("bill_added_short", lang, lines="; ".join(_line_text(l, lang) for l in priced)) if priced else None
        return _resp(sess, _join_r(first, *notes, ask), parsed=p)
    if not head:
        if not b["lines"]:
            if fresh and not r["unknown"] and not r.get("missing"):
                return _resp(sess, _r("bill_empty", lang), parsed=p)
            if fresh:
                sess.bill, sess.state = None, "idle"
                return _resp(sess, _join_r(*notes) if notes else _r("bill_empty", lang), parsed=p)
        return _resp(sess, _join_r(*notes, _r("bill_help", lang, total=Money(_bill_total(b)))), parsed=p)
    # items and "that's all" in one breath: "एक टाटा सॉल्ट और बस" - straight on to the payment
    if done:
        return _bill_ask_pay(sess, p, lang, prefix=_join_r(*head, *notes))
    # items and payment in one breath: "maggi 2 packet, nakad"
    if paying:   # the numbers in this sentence were prices, not money paid now
        pay_text = " ".join(t for t in normalize(text).split()
                            if not t.isdigit() and t not in L.NUMBER_WORDS and t not in L.MULTIPLIERS)
        return _bill_payment(sess, p, pay_text, lang, None, prefix=_join_r(*head, *notes))
    return _resp(sess, _join_r(*head, *notes), parsed=p)


# ----------------------------------------------------------------- bill: payment
def _bill_ask_pay(sess, p, lang, prefix=None) -> dict:
    b = sess.bill
    if not b["lines"]:
        sess.state = "bill"
        return _resp(sess, _r("bill_empty", lang), parsed=p)
    ask = _ask_missing(sess, lang)
    if ask:
        return _resp(sess, _join_r(prefix, ask), parsed=p)
    sess.state = "bill_pay"
    cust = (b.get("pay") or {}).get("customer_label")
    if cust:
        r = _r("bill_ask_pay_cust", lang, total=Money(_bill_total(b)), n=len(b["lines"]), name=cust)
    else:
        r = _r("bill_ask_pay", lang, total=Money(_bill_total(b)), n=len(b["lines"]))
    return _resp(sess, _join_r(prefix, r), parsed=p)


def _bill_payment(sess, p, text, lang, customers, prefix=None) -> dict:
    """Work out cash / UPI / udhaar / part payment from what was said."""
    b = sess.bill
    customers = customers if customers is not None else ledger.list_customers()
    if not b["lines"] or _missing(b):
        return _bill_ask_pay(sess, p, lang, prefix)
    total = _bill_total(b)
    pay = billing.payment(text)
    cur = b.get("pay") or {}
    method = "upi" if pay["upi"] else ("cash" if pay["cash"] else cur.get("method"))
    # who, if anyone, gets udhaar
    if p.customer:
        kind, val = _resolve(p, customers)
        if kind == "ok":
            cur.update(customer_id=val["id"], customer_label=val["label"], new_name=None)
        elif kind == "choose":
            b["pay"] = dict(cur, method=method, paid=cur.get("paid"),
                            amount_said=pay["amount"] if (pay["cash"] or pay["upi"]) else None)
            sess.candidates = [ledger.customer_row(c) for c in val]
            sess.state = "bill_customer"
            opts = "; ".join(f"{i + 1}. {c['label']}, {money(c['balance'], lang)}" for i, c in enumerate(sess.candidates))
            r = render("choose_customer", lang, n=len(sess.candidates), options=opts)
            return _resp(sess, _join_r(prefix, r), parsed=p)
        elif kind == "new":
            cur.update(customer_id=None, customer_label=p.customer, new_name=p.customer)
    paid = cur.get("paid")
    if pay["cash"] or pay["upi"]:
        amt = pay["amount"]
        paid = min(amt, total) if amt else (total if not pay["udhaar"] else 0)
        if pay["udhaar"] and not amt:
            paid = 0
    elif pay["udhaar"] or p.customer:
        paid = 0 if paid is None else paid
    elif cur.get("amount_said") is not None:
        paid = min(cur["amount_said"], total)
    if paid is None:
        return _bill_ask_pay(sess, p, lang, prefix)
    cur.update(paid=round(paid, 2), method=method if paid else None)
    if paid and not cur["method"]:
        cur["method"] = "cash"
    b["pay"] = cur
    due = round(total - paid, 2)
    has_cust = cur.get("customer_id") or cur.get("new_name")
    if due > 0 and not has_cust:
        sess.state = "bill_pay"
        r = _r("bill_ask_due_customer", lang, paid=Money(paid), due=Money(due)) if paid else _r("bill_ask_customer", lang)
        return _resp(sess, _join_r(prefix, r), parsed=p)
    return _bill_readback(sess, p, lang, prefix)


def _bill_readback(sess, p, lang, prefix=None) -> dict:
    b = sess.bill
    pay = b["pay"]
    total = _bill_total(b)
    due = round(total - pay["paid"], 2)
    name = pay.get("customer_label") or ""
    old = ledger.balance(pay["customer_id"]) if pay.get("customer_id") else 0.0
    if due <= 0:
        pay_r = _r("pay_upi" if pay["method"] == "upi" else "pay_cash", lang)
    elif not pay["paid"]:
        pay_r = _r("pay_udhaar", lang, name=name, old=Money(old), new=Money(old + due))
    else:
        pay_r = _r("pay_part", lang, paid=Money(pay["paid"]), method=_r(f"method_{pay['method']}", lang)["text"],
                   due=Money(due), name=name, old=Money(old), new=Money(old + due))
    sess.state = "bill_confirm"
    r = _r("bill_confirm", lang, total=Money(total), pay=pay_r["text"])
    r["speak"] = _r("bill_confirm", lang, total=Money(total), pay=pay_r["speak"])["speak"]
    for l in b["lines"]:
        l["guard"] = guard.check_line(l)
    odd = [l for l in b["lines"] if l["guard"]]
    warn = None
    if odd:
        warn = _r("guard_bill", lang, lines=", ".join(_line_text(l, lang) for l in odd))
        warn["speak"] = _r("guard_bill", lang, lines=", ".join(_line_text(l, lang, True) for l in odd))["speak"]
    # a bill put on a khata goes past that customer's credit limit: say so before the "हाँ", like an udhaar entry
    lim = limits.check("credit_given", due, pay.get("customer_id")) if due > 0 else None
    if lim:
        lw = render("limit_warn", lang, name=name, limit=Money(lim["limit"]), new=Money(lim["new"]))
        lw["text"] += " "
        warn = _join_r(warn, lw) if warn else lw
    return _resp(sess, _join_r(prefix, warn, r), parsed=p)


def _bill_save(sess, p, lang) -> dict:
    b = sess.bill
    pay = b["pay"]
    cid = pay.get("customer_id")
    total = _bill_total(b)
    if not cid and pay.get("new_name") and total - pay["paid"] > 0:
        cid = ledger.create_customer(pay["new_name"], lang=lang, verified=False)["id"]
    bill = ledger.save_bill(b["lines"], pay["paid"], pay.get("method"), customer_id=cid, language=lang,
                           transcript=" | ".join(b["transcripts"])[:500], source="voice")
    parts = [_r("bill_saved", lang, id=bill["no"], total=Money(total))]
    if bill["due"] > 0:
        c = ledger.get_customer(cid)
        parts.append(_r("bill_saved_due", lang, name=c["label"], bal=Money(c["balance"])))
    low = [ledger.get_product(l["product_id"]) for l in b["lines"] if l.get("product_id")]
    low = [x for x in low if x and x["low"]]
    if low:
        parts.append(_r("low_after", lang, names=", ".join(f"{x['label']} ({_qty(max(x['stock'], 0), x['unit'], lang)})" for x in low)))
    _clear(sess)
    reply = _join_r(*parts)
    if bill["due"] > 0:
        e = next((x for x in ledger.list_entries(cid, 5) if x.get("bill_id") == bill["id"]
                  and x["type"] == "credit_given"), None)
        if e:
            reply = _offer_receipt(sess, e, cid, ledger.get_customer(cid)["label"], lang, reply)
    from . import invoice, reminders
    bill = dict(bill, invoice_url=reminders.base_url().rstrip("/") + invoice.path_for(bill["id"]))
    return _resp(sess, reply, {"type": "bill_saved", "bill": bill}, changed=True, parsed=p)


def _remove_lines(b: dict, text: str) -> list[dict]:
    toks = normalize(text).split()
    pids = [l["product_id"] for l in b["lines"] if l.get("product_id")]
    prods = [ledger.get_product(x) for x in pids]
    cands = billing.match(toks, [x for x in prods if x])[0]
    ids = {c["id"] for c in cands}
    keys = {k for k in (billing.phonetic_key(t) for t in toks) if len(k) >= 3}
    gone = [l for l in b["lines"] if (l.get("product_id") in ids) or
            (not l.get("product_id") and billing._keys(l["name"]) & keys)]
    b["lines"] = [l for l in b["lines"] if l not in gone]
    return gone


# ----------------------------------------------------------------- bill / stock states
def _ask_void(sess, bill_id, lang, p) -> dict:
    bill = ledger.get_bill(bill_id)
    sess.state, sess.target = "confirm_void", bill
    return _resp(sess, _r("void_confirm", lang, id=bill["no"], total=Money(bill["total"]), n=len(bill["lines"])), parsed=p)


BILL_QUESTION = L._n(["how", "much", "many", "what", "who", "whose", "kitna", "kitne", "kitni", "kya", "kaun", "kiska",
                       "left", "bacha", "bache", "bachi", "tell", "batao", "bataiye", "कितना", "कितने", "कितनी", "क्या",
                       "कौन", "किसका", "बचा", "बचे", "बची", "बताओ", "बताइए", "किती", "कोण", "শুধু", "কত", "எவ்வளவு"])
STOCK_Q_WORDS = L._n(["left", "bacha", "bache", "bachi", "stock", "बचा", "बचे", "बची", "स्टॉक", "शिल्लक", "বাকি", "மீதி"])


def _shop_state(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    st = sess.state
    toks = normalize(text).split()
    s = set(toks)
    if st == "confirm_void":
        if p.yes and not p.no:
            bill = ledger.void_bill(sess.target["id"], transcript=text, language=lang)
            _clear(sess)
            return _resp(sess, _r("bill_voided", lang, id=bill["no"]), {"type": "saved"}, changed=True, parsed=p)
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)

    if st == "stock_choose":
        if p.cancel:
            _clear(sess)
            return _resp(sess, render("cancelled", lang), parsed=p)
        prod = _pick_choice(sess.stock, p, text)
        if not prod:
            return _resp(sess, _choice_reply(sess.stock, lang), parsed=p)
        c = sess.stock["choices"].pop(0)
        line = billing.stock_line(prod, c["toks"])
        if sess.stock.get("damage"):
            line["reason"], line["cost"] = c.get("reason", "spoiled"), None
        sess.stock["lines"].append(line)
        return _stock_next(sess, p, lang)
    if st == "stock_confirm":
        if p.yes and not p.no:
            done = []
            if sess.stock.get("damage"):
                for l in sess.stock["lines"]:
                    if l["qty"] <= 0:
                        continue
                    pr = ledger.record_damage(l["product_id"], l["qty"], l.get("reason", "spoiled"),
                                              sess.stock["transcript"][:180])["product"]
                    done.append(f"{pr['label']}: {_qty(max(pr['stock'], 0), pr['unit'], lang)}")
                _clear(sess)
                return _resp(sess, _r("damage_saved", lang, lines="; ".join(done)), {"type": "stock_saved"},
                             changed=True, parsed=p)
            for l in sess.stock["lines"]:
                res = ledger.add_stock(l["product_id"], l["qty"], cost=l.get("cost"), note=sess.stock["transcript"][:200])
                pr = res["product"]
                done.append(f"{pr['label']}: {_qty(pr['stock'], pr['unit'], lang)}")
            _clear(sess)
            return _resp(sess, _r("stock_saved", lang, lines="; ".join(done)), {"type": "stock_saved"}, changed=True, parsed=p)
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)

    # ---- an open bill
    b = sess.bill
    products = ledger.list_products()
    named = billing.match(toks, products)[0]
    if st == "bill_choose":
        prod = _pick_choice(b, p, text)
        if prod:
            c = b["choices"].pop(0)
            line = billing.line_for(prod, c["toks"], set(c["used"]))
            _merge_line(b, line)
            r = _r("bill_added", lang, lines=_line_text(line, lang), total=Money(_bill_total(b)))
            notes = _line_notes([line], lang)
            if b["choices"]:
                return _resp(sess, _join_r(r, *notes, _choice_reply(b, lang)), parsed=p)
            sess.state = "bill"
            ask = _ask_missing(sess, lang)
            if ask:
                return _resp(sess, _join_r(*notes, ask), parsed=p)
            return _resp(sess, _join_r(r, *notes), parsed=p)
        if p.cancel or (s & L.REMOVE_WORDS):
            b["choices"].pop(0)
            sess.state = "bill_choose" if b["choices"] else "bill"
            return _resp(sess, _choice_reply(b, lang) if b["choices"] else
                         _r("bill_help", lang, total=Money(_bill_total(b))), parsed=p)
        return _resp(sess, _choice_reply(b, lang), parsed=p)

    if st == "bill_customer":
        if p.ordinal and 1 <= p.ordinal <= len(sess.candidates):
            c = sess.candidates[p.ordinal - 1]
            pay = b["pay"] or {}
            pay.update(customer_id=c["id"], customer_label=c["label"], new_name=None)
            b["pay"], sess.candidates = pay, []
            sess.state = "bill_pay"
            amount_said = pay.pop("amount_said", None)
            if pay.get("paid") is None:
                pay["paid"] = min(amount_said, _bill_total(b)) if amount_said else 0
            return _bill_payment(sess, p, "", lang, customers)
        if p.cancel:
            _clear(sess)
            return _resp(sess, _r("bill_cancelled", lang), parsed=p)
        return _resp(sess, render("retry", lang), parsed=p)

    # a question in the middle of a bill ("how much does Ramesh owe?", "Maggi kitna bacha?"): answer it, keep the bill
    asking = s & BILL_QUESTION or (s & L.TOTAL_WORDS and s & L.GIVEN_WORDS)
    stock_q = s & STOCK_Q_WORDS
    if st in ("bill", "bill_ask", "bill_pay") and asking and p.amount is None and not any(t.isdigit() for t in toks) \
            and (not named or stock_q) and (p.intent == "query" or stock_q or poochho.is_question(text)
                                             or s & L.TOTAL_WORDS):
        keep_state, keep_bill, keep_pend = sess.state, sess.bill, sess.pending
        q_text = text
        if not (p.intent == "query" or stock_q or poochho.is_question(text)):
            q_text = "total kitna udhaar baaki hai"            # "about the total credit": the shop's total dues
            p = parse(q_text, customers)
        sess.state = "idle"
        try:
            o = handle_parsed(sess, p, q_text, lang, customers)
        finally:
            sess.state, sess.bill, sess.pending = keep_state, keep_bill, keep_pend
        h = _r("bill_help", lang, total=Money(_bill_total(b)))
        o["reply"] = dict(o["reply"], text=o["reply"]["text"].rstrip() + " " + h["text"],
                          speak=(o["reply"].get("speak") or o["reply"]["text"]).rstrip() + " " + h.get("speak", h["text"]))
        o["state"], o["pending"] = sess.state, _pending_view(sess)
        return o

    # bill / bill_pay / bill_confirm
    pay = billing.payment(text)
    if p.customer and p.new_name and not pay["udhaar"]:
        p.customer, p.new_name = None, False      # "bas", "bill", "UPI" are not people
    if p.cancel and _only_command_words(normalize(text).split()):
        _clear(sess)                                 # "रद्द करें": the bill, not an item called "Red Label"
        return _resp(sess, _r("bill_cancelled", lang), parsed=p)
    if s & L.REMOVE_WORDS and named:
        gone = _remove_lines(b, text)
        sess.state = "bill"
        if gone:
            return _resp(sess, _r("bill_removed", lang, name=", ".join(l["name"] for l in gone),
                                  total=Money(_bill_total(b))), parsed=p)
        return _resp(sess, _r("bill_help", lang, total=Money(_bill_total(b))), parsed=p)
    if p.cancel or (s & {"cancel", "रद्द", "radd"}):
        _clear(sess)
        return _resp(sess, _r("bill_cancelled", lang), parsed=p)
    paying_words = pay["cash"] or pay["upi"] or pay["udhaar"] or p.customer
    if st == "bill_ask" and (paying_words or pay["done"]) and not named:
        return _bill_ask_pay(sess, p, lang)          # a price is still missing: ask for it first
    if st == "bill_ask" and not named and _fill_missing(sess, text):
        ask = _ask_missing(sess, lang)
        if ask:
            return _resp(sess, ask, parsed=p)
        sess.state = "bill"
        if pay["cash"] or pay["upi"] or pay["udhaar"]:
            return _bill_payment(sess, p, text, lang, customers)
        return _resp(sess, _r("bill_total_now", lang, total=Money(_bill_total(b))), parsed=p)
    if st == "bill_confirm" and p.yes and not p.no and not named:
        return _bill_save(sess, p, lang)
    if named or (billing.parse_items(text, products)["lines"] and not (pay["cash"] or pay["upi"] or pay["udhaar"] or p.customer)):
        if st == "bill_confirm":
            b["pay"] = b.get("pay") and {k: v for k, v in b["pay"].items() if k in ("customer_id", "customer_label", "new_name")}
        return _bill_items(sess, p, text, lang, products)
    if pay["cash"] or pay["upi"] or pay["udhaar"] or p.customer or (st == "bill_pay" and pay["amount"]):
        return _bill_payment(sess, p, text, lang, customers)
    if st == "bill_pay" and p.yes and not p.no and (b.get("pay") or {}).get("customer_label"):
        b["pay"]["paid"] = 0
        return _bill_payment(sess, p, "", lang, customers)
    if st == "bill_confirm" and (p.no or p.change_field):
        sess.state = "bill"
        return _resp(sess, _r("bill_change", lang), parsed=p)
    if pay["done"] or (p.yes and not p.no):
        return _bill_ask_pay(sess, p, lang)
    if st == "bill_pay":
        return _bill_ask_pay(sess, p, lang)
    return _resp(sess, _r("bill_help", lang, total=Money(_bill_total(b))), parsed=p)


# ================================================================= vaada: promises to pay
def _vaada_view(sess: Session) -> dict:
    v = sess.vaada
    out = {"kind": "vaada", "stage": sess.state, "customer_id": v.get("customer_id"), "customer_label": v.get("label"),
           "amount": v.get("amount"), "due": v.get("due"), "balance": None, "old": None, "record": None}
    if v.get("customer_id"):
        out["balance"] = ledger.balance(v["customer_id"])
        old = vaada.active(v["customer_id"])
        if old:
            out["old"] = {"id": old["id"], "amount": old["amount"], "due": old["due_date"], "status": old["status"]}
        out["record"] = vaada.record(v["customer_id"])
    if sess.state == "vaada_cancel" and sess.target:
        out["cancel"] = sess.target
    return out


def _vaada_customer(v: dict, c: dict) -> None:
    v.update(customer_id=c["id"], label=c["label"], name=c["name"])


def _record_text(cid: int, lang: str) -> dict | None:
    r = vaada.record(cid)
    return render("vaada_record", lang, kept=r["kept"], total=r["total"]) if r["total"] else None


def _vaada_next(sess: Session, lang: str, p: Parsed | None, prefix: dict | None = None) -> dict:
    """Ask for what is missing (name, date), or read the promise back."""
    v = sess.vaada

    def out(r: dict) -> dict:
        return _resp(sess, join(prefix, r) if prefix else r, parsed=p)

    if not v.get("customer_id"):
        sess.state = "vaada_ask_customer"
        return out(render("vaada_ask_customer", lang))
    bal = ledger.balance(v["customer_id"])
    if bal <= 0:
        name = v["label"]
        _clear(sess)
        return out(render("vaada_no_due", lang, name=name))
    extra = []
    if v.get("amount") is None:
        v["amount"] = bal
    elif v["amount"] > bal + 0.001:
        v["amount"] = bal
        extra.append(render("vaada_capped", lang, bal=Money(bal)))
    if not v.get("due"):
        sess.state = "vaada_ask_date"
        return out(render("vaada_ask_date", lang, name=v["label"]))
    sess.state = "vaada_confirm"
    old = vaada.active(v["customer_id"])
    if old:
        extra.append(render("vaada_replaces", lang, date=dates.show(old["due_date"], lang), amount=Money(old["amount"])))
    rec = _record_text(v["customer_id"], lang)
    if rec:
        extra.append(rec)
    ex_text = "".join(x["text"] for x in extra)
    ex_speak = " ".join(x["speak"] for x in extra)
    r = render("vaada_confirm", lang, name=v["label"], date=dates.show(v["due"], lang), amount=Money(v["amount"]), extra=ex_text)
    r["speak"] = render("vaada_confirm", lang, name=v["label"], date=dates.show(v["due"], lang), amount=Money(v["amount"]),
                        extra=ex_speak + (" " if ex_speak else ""))["speak"]
    return out(r)


def _vaada_pick(sess: Session, p: Parsed, customers: list[dict], lang: str) -> dict | None:
    """Fill in the customer from what was said. Returns a reply when the turn ends here."""
    v = sess.vaada
    kind, val = _resolve(p, customers)
    if kind == "ok":
        _vaada_customer(v, val)
        return None
    if kind == "choose":
        sess.candidates = [ledger.customer_row(c) for c in val]
        sess.state = "vaada_choose"
        opts = "; ".join(f"{i + 1}. {c['label']}, {money(c['balance'], lang)}" for i, c in enumerate(sess.candidates))
        return _resp(sess, render("choose_customer", lang, n=len(sess.candidates), options=opts), parsed=p)
    if kind == "new":
        name = p.customer
        _clear(sess)
        return _resp(sess, render("not_found", lang, name=name), parsed=p)
    return None


def _vaada_board_reply(lang: str) -> dict:
    b = vaada.board()
    parts = []
    if b["today"]:
        parts.append(render("vaada_today_list", lang, list=", ".join(f"{x['label']} {money(x['amount'], lang)}" for x in b["today"])))
    if b["missed"]:
        parts.append(render("vaada_missed_list", lang, list=", ".join(
            f"{x['label']} {money(x['amount'], lang)} ({dates.show(x['due_date'], lang)})" for x in b["missed"])))
    if not parts:
        return render("vaada_board_none", lang)
    r = parts[0]
    for x in parts[1:]:
        r = join(r, x)
    return r


def _vaada_customer_reply(c: dict, lang: str) -> dict:
    r = _vaada_customer_reply_(c, lang)
    return dict(r, text=r["text"].strip(), speak=r["speak"].strip())


def _vaada_customer_reply_(c: dict, lang: str) -> dict:
    rec = _record_text(c["id"], lang)
    rec_t, rec_s = (rec["text"], rec["speak"]) if rec else ("", "")
    a = vaada.active(c["id"])
    if not a:
        r = render("vaada_cust_none", lang, name=c["label"], record=rec_t, first=c["name"])
        r["speak"] = render("vaada_cust_none", lang, name=c["label"], record=rec_s + (" " if rec_s else ""), first=c["name"])["speak"]
        return r
    key = {"open": "vaada_cust_open", "due_today": "vaada_cust_today"}.get(a["status"], "vaada_cust_missed")
    paid = render("vaada_paid_part", lang, paid=Money(a["paid_total"])) if a["paid_total"] > 0 else {"text": "", "speak": ""}
    ctx = dict(name=c["label"], date=dates.show(a["due_date"], lang), amount=Money(a["amount"]))
    r = render(key, lang, paid=paid["text"], record=rec_t, **ctx)
    r["speak"] = render(key, lang, paid=paid["speak"], record=rec_s, **ctx)["speak"]
    return r


def _vaada_idle(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    sess.fails = 0
    if p.intent == "promise_query":
        if not p.customer:
            return _resp(sess, _vaada_board_reply(lang), {"type": "show_tab", "tab": "remind"}, parsed=p)
        kind, val = _resolve(p, customers)
        if kind == "ok":
            return _resp(sess, _vaada_customer_reply(val, lang), parsed=p)
        if kind == "choose":
            r = None
            for c in val:
                x = _vaada_customer_reply(c, lang)
                r = x if r is None else join(r, x)
            return _resp(sess, r, parsed=p)
        return _resp(sess, render("not_found", lang, name=p.customer), parsed=p)
    if p.intent == "promise_cancel":
        kind, val = _resolve(p, customers)
        if kind != "ok":
            if kind == "none":
                return _resp(sess, render("vaada_ask_customer", lang), parsed=p)
            return _resp(sess, render("not_found", lang, name=p.customer) if kind == "new"
                         else _vaada_customer_reply(ledger.customer_row(val[0]), lang), parsed=p)
        a = vaada.active(val["id"])
        if not a:
            return _resp(sess, _vaada_customer_reply(val, lang), parsed=p)
        sess.vaada = {"customer_id": val["id"], "label": val["label"], "name": val["name"]}
        sess.target = {"id": a["id"], "amount": a["amount"], "due": a["due_date"]}
        sess.state = "vaada_cancel"
        return _resp(sess, render("vaada_cancel_confirm", lang, name=val["label"], date=dates.show(a["due_date"], lang),
                                  amount=Money(a["amount"])), parsed=p)
    # a new promise
    sess.vaada = {"customer_id": None, "amount": p.amount, "due": p.due, "transcript": text}
    if p.customer:
        r = _vaada_pick(sess, p, customers, lang)
        if r:
            return r
    elif sess.last_customer and time.time() - sess.last_customer["at"] < RECENT_SECONDS:
        # "Anup ne 100 diye" ... then "baaki 20 tareekh ko dega": the same customer
        c = ledger.get_customer(sess.last_customer["id"])
        if c:
            _vaada_customer(sess.vaada, c)
    return _vaada_next(sess, lang, p)


def _date_in(text: str) -> tuple[str | None, str]:
    """A date in an answer, and the rest of the words (which may hold an amount or a yes / no)."""
    toks = normalize(dates.rewrite_numeric(text)).split()
    found = dates.find_due(toks)
    if not found:
        return None, text
    return found[0].isoformat(), " ".join(t for i, t in enumerate(toks) if i not in found[1])


_MONEY_WORD = re.compile(r"₹|\brs\b|rupa|rupe|रुपय|रुपए|रुपये|रूपये|रुपया|টাকা|ரூபா|ரூ\b", re.I)


def _new_amount(q: Parsed, rest: str, known: float | None) -> bool:
    """An amount in an answer about the date replaces the one already known only when it is clearly money:
    '3:30 महीना बाद' left a stray '3' that turned a ₹500 promise into ₹3."""
    if q.amount is None:
        return False
    if known is None:
        return True
    return bool(_MONEY_WORD.search(rest)) or q.amount >= 10


def _vaada_fail(sess: Session, lang: str, p: Parsed, again: dict) -> dict:
    sess.fails += 1
    if sess.fails >= MAX_FAILS:
        _clear(sess)
        sess.fails = 0
        return _resp(sess, render("vaada_give_up", lang), parsed=p)
    return _resp(sess, join(render("retry", lang), again), parsed=p)


def _vaada_state(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    v = sess.vaada
    state = sess.state
    if state == "vaada_cancel":
        if p.yes and not p.no:
            vaada.cancel(sess.target["id"])
            _clear(sess)
            return _resp(sess, render("vaada_cancelled", lang), {"type": "saved"}, changed=True, parsed=p)
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    due, rest = _date_in(text)
    q = parse(rest, customers) if due else p
    if q.cancel and not due and not q.has_fields():
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    if state == "vaada_choose":
        cands = sess.candidates
        pick = cands[p.ordinal - 1] if p.ordinal and 1 <= p.ordinal <= len(cands) else None
        if not pick and p.customer_candidates:
            ids = {c["id"]: c for c in cands}
            hits = [ids[cid] for cid, _ in p.customer_candidates if cid in ids]
            pick = hits[0] if len(hits) == 1 else None
        if not pick:
            pick = understand.pick_by_words(text, cands)
        if not pick:
            return _vaada_fail(sess, lang, p, render("choose_customer", lang, n=len(cands), options="; ".join(
                f"{i + 1}. {c['label']}" for i, c in enumerate(cands))))
        _vaada_customer(v, pick)
        sess.candidates, sess.fails = [], 0
        return _vaada_next(sess, lang, p)
    if state == "vaada_ask_customer":
        if due:
            v["due"] = due
        if q.amount is not None and v.get("amount") is None:
            v["amount"] = q.amount
        if not q.customer:
            return _vaada_fail(sess, lang, p, render("vaada_ask_customer", lang))
        r = _vaada_pick(sess, q, customers, lang)
        if r:
            return r
        sess.fails = 0
        return _vaada_next(sess, lang, p)
    if state == "vaada_ask_date":
        if not due:
            return _vaada_fail(sess, lang, p, render("vaada_ask_date", lang, name=v["label"]))
        v["due"] = due
        if _new_amount(q, rest, v.get("amount")):
            v["amount"] = q.amount
        sess.fails = 0
        return _vaada_next(sess, lang, p)
    # vaada_confirm
    changed = False
    if due and due != v.get("due"):
        v["due"], changed = due, True
    if _new_amount(q, rest, v.get("amount")) and abs(q.amount - (v.get("amount") or 0)) > 0.001:
        v["amount"], changed = q.amount, True
    if changed:
        sess.fails = 0
        return _vaada_next(sess, lang, p)
    if q.yes and not q.no:
        try:
            pr = vaada.add(v["customer_id"], v["amount"], v["due"], transcript=v.get("transcript"), language=lang)
        except ValueError:
            _clear(sess)
            return _resp(sess, render("vaada_give_up", lang), parsed=p)
        _clear(sess)
        sess.fails = 0
        return _resp(sess, render("vaada_saved", lang, name=pr["label"], date=dates.show(pr["due_date"], lang),
                                  amount=Money(pr["amount"])), {"type": "promise_saved", "promise": pr}, changed=True, parsed=p)
    if q.no or q.change_field:
        return _resp(sess, render("vaada_what_change", lang), parsed=p)
    return _vaada_fail(sess, lang, p, _vaada_next(sess, lang, p)["reply"])


# ================================================================= several entries in one sentence
def _multi_view(sess: Session) -> dict:
    m = sess.multi
    lines = [{"label": ln.get("label") or ln.get("new_name") or f"{ln.get('spoken') or ''} ?", "amount": ln["amount"], "type": ln.get("type"),
              "new": ln.get("customer_id") is None and bool(ln.get("new_name")), "guard": ln.get("guard"),
              "limit": ln.get("limit"),
              "choosing": bool(ln.get("cands"))} for ln in m["lines"]]
    given = sum(ln["amount"] for ln in m["lines"] if ln.get("type") == "credit_given")
    got = sum(ln["amount"] for ln in m["lines"] if ln.get("type") == "credit_received")
    out = {"kind": "multi", "stage": sess.state, "lines": lines, "given": given, "received": got}
    if sess.state == "multi_choose":
        out["choosing"] = m.get("choosing")
        out["options"] = [{"label": c["label"], "balance": c["balance"]} for c in sess.candidates]
    return out


def nlu_pretty(name: str | None) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in (name or "").split())


def _multi_start(sess: Session, parts: list[dict], text: str, lang: str, customers: list[dict], p: Parsed) -> dict:
    sess.fails = 0
    lines = []
    for part in parts:
        q = part["parsed"]
        promise = part.get("promise_due")
        ln = {"text": part["text"], "amount": q.amount,
              "type": "promise" if promise else (q.type if q.type in ("credit_given", "credit_received") else None),
              "due": promise.isoformat() if promise else None,
              "item": q.item, "quantity": q.quantity, "unit": q.unit, "customer_id": None, "label": None,
              "name": None, "new_name": None, "cands": None, "guard": None, "spoken": nlu_pretty(q.customer)}
        # a full name or a place after the name ("अनु शर्मा", "अनु गुप्ता", "Kavya mandir gali"): the same rules as
        # for one entry - an existing 'अनु' is offered, but 'अनु शर्मा' can also be a new account of her own
        nl = _name_with_landmark(q, part["text"], customers) if q.customer else None
        if nl and nl[0] == "ok":
            ln.update(customer_id=nl[1]["id"], label=nl[1]["label"], name=nl[1]["name"])
        elif nl and nl[0] == "new":
            ln.update(new_name=nl[1], new_nick=nl[2], name=nl[1], label=f"{nl[1]} ({nl[2]})" if nl[2] else nl[1])
        elif nl and nl[0] == "same":
            ln["cands"] = [ledger.customer_row(c) for c in nl[1]]
            ln["hint"] = {"name": nl[2], "nickname": nl[3]}
            ln["spoken"] = f"{nl[2]} {nl[3] or ''}".strip()
        else:
            kind, val = _resolve(q, customers)
            if kind == "ok":
                ln.update(customer_id=val["id"], label=val["label"], name=val["name"])
            elif kind == "choose":
                ln["cands"] = [ledger.customer_row(c) for c in val]
            else:
                ln["new_name"] = ln["label"] = ln["name"] = q.customer
        lines.append(ln)
    sess.multi = {"lines": lines, "transcript": text}
    return _multi_next(sess, lang, p)


def _multi_line_text(ln: dict, lang: str, spoken: bool) -> str:
    part = "speak" if spoken else "text"
    name = ln.get("label") or ln.get("new_name") or "?"
    key = {"credit_given": "multi_given", "credit_received": "multi_received",
           "promise": "multi_promise"}.get(ln.get("type"), "multi_untyped")
    out = render(key, lang, name=name, amount=Money(ln["amount"]),
                 date=dates.show(ln["due"], lang) if ln.get("due") else "")[part]
    if ln.get("customer_id") is None and ln.get("new_name"):
        out += render("multi_new_tag", lang)[part]
    g = ln.get("guard")
    if g:
        out += (render("multi_guard_big", lang) if g["scope"] == "default"
                else render("multi_guard_tag", lang, lo=Money(g["lo"]), hi=Money(g["hi"])))[part]
    if ln.get("limit"):
        out += render("multi_limit_tag", lang)[part]
    return out


def _multi_next(sess: Session, lang: str, p: Parsed | None, prefix: dict | None = None) -> dict:
    """Ask which customer (same name twice), then udhaar or jama for lines without it, then read back."""
    m = sess.multi
    lines = m["lines"]

    def out(r: dict) -> dict:
        return _resp(sess, join(prefix, r) if prefix else r, parsed=p)

    if not lines:
        _clear(sess)
        return out(render("cancelled", lang))
    for i, ln in enumerate(lines):
        if ln.get("cands"):
            sess.state, m["choosing"], sess.candidates = "multi_choose", i, ln["cands"]
            opts = "; ".join(f"{k + 1}. {c['label']}, {money(c['balance'], lang)}" for k, c in enumerate(ln["cands"]))
            if ln.get("hint"):          # "अनु शर्मा" while only "अनु" exists: one of these, or a new account?
                h = ln["hint"]
                new = f"{h['name']} ({h['nickname']})" if h.get("nickname") else h["name"]
                return out(render("multi_same_or_new", lang, amount=Money(ln["amount"]), new=new, options=opts))
            return out(render("multi_choose", lang, amount=Money(ln["amount"]), options=opts))
    untyped = [ln for ln in lines if not ln.get("type")]
    if untyped:
        sess.state = "multi_ask_type"
        names = ", ".join(f"{ln.get('label') or ln.get('new_name')} {money(ln['amount'], lang)}" for ln in untyped)
        return out(render("multi_ask_type", lang, names=names))
    extra: dict[int, float] = {}                       # two udhaar lines for one customer add up
    for ln in lines:
        if ln["type"] == "promise":
            ln["guard"] = ln["limit"] = None
            continue
        ln["guard"] = guard.check(ln["type"], ln["amount"], ln.get("customer_id"))
        cid = ln.get("customer_id")
        ln["limit"] = limits.check(ln["type"], ln["amount"] + extra.get(cid, 0), cid) if cid else None
        if cid and ln["type"] == "credit_given":
            extra[cid] = extra.get(cid, 0) + ln["amount"]
    sess.state = "multi_confirm"
    ex = (lines[0].get("name") or lines[0].get("label") or "").split(" (")[0]
    warn = render("multi_warn", lang) if any(ln.get("guard") for ln in lines) else {"text": "", "speak": ""}
    if any(ln.get("limit") for ln in lines):
        lw = render("multi_limit_warn", lang)
        warn = {"text": warn["text"] + lw["text"], "speak": warn["speak"] + lw["speak"], "lang": lang}
    sep = "; "
    t_lines = sep.join(f"{i + 1}. {_multi_line_text(ln, lang, False)}" for i, ln in enumerate(lines))
    s_lines = sep.join(f"{i + 1}. {_multi_line_text(ln, lang, True)}" for i, ln in enumerate(lines))
    r = render("multi_readback", lang, n=len(lines), lines=t_lines, warn=warn["text"], ex=ex)
    r["speak"] = render("multi_readback", lang, n=len(lines), lines=s_lines, warn=warn["speak"], ex=ex)["speak"]
    return out(r)


def _multi_targets(text: str, lines: list[dict]) -> tuple[int | None, Parsed]:
    """Which line a correction names ('Ramesh 150', 'Ramesh hatao'): matched among the lines only."""
    pseudo = []
    for i, ln in enumerate(lines):
        if ln.get("customer_id"):
            c = ledger.get_customer(ln["customer_id"])
            pseudo.append({"id": i + 1, "name": c["name"], "nickname": c.get("nickname")})
        else:
            pseudo.append({"id": i + 1, "name": ln.get("new_name") or "", "nickname": None})
    q = parse(text, pseudo)
    if q.customer_candidates and q.customer_candidates[0][1] >= 0.85:
        top = q.customer_candidates[0]
        tied = [c for c in q.customer_candidates if c[1] >= top[1] - 0.01]
        if len(tied) == 1:
            return top[0] - 1, q
    return None, q


def _multi_state(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    m = sess.multi
    lines = m["lines"]
    state = sess.state
    if state == "multi_choose":
        cands = sess.candidates
        pick = None
        if p.ordinal and 1 <= p.ordinal <= len(cands):
            pick = cands[p.ordinal - 1]
        elif len(p.number_values) == 1 and float(p.number_values[0]).is_integer() and 1 <= p.number_values[0] <= len(cands):
            pick = cands[int(p.number_values[0]) - 1]
        elif p.customer_candidates:
            ids = {c["id"]: c for c in cands}
            hits = [ids[cid] for cid, _ in p.customer_candidates if cid in ids]
            pick = hits[0] if len(hits) == 1 else None
        cur = lines[m["choosing"]]
        if not pick and cur.get("hint") and (p.new_customer or set(normalize(text).split()) & L.NEW_CUSTOMER_WORDS):
            h = cur.pop("hint")                    # "नया": a new account under the full name said
            m.pop("choosing")
            cur.update(cands=None, new_name=h["name"], new_nick=h.get("nickname"), name=h["name"],
                       label=f"{h['name']} ({h['nickname']})" if h.get("nickname") else h["name"])
            sess.candidates, sess.fails = [], 0
            return _multi_next(sess, lang, p)
        if not pick:            # "Anu Taylor" / "टेलर वाली": the describing word picks one
            pick = understand.pick_by_words(text, cands)
        if p.cancel and not pick:
            _clear(sess)
            return _resp(sess, render("cancelled", lang), parsed=p)
        if not pick:
            return _multi_fail(sess, lang, p)
        ln = lines[m.pop("choosing")]
        ln.update(customer_id=pick["id"], label=pick["label"], name=pick["name"], cands=None, hint=None)
        # the same name said again in the sentence ("अनु को 300 ... उसने 500") is the same person: ask once
        for other in lines:
            if (other.get("cands") and other.get("spoken") == ln.get("spoken")
                    and any(c["id"] == pick["id"] for c in other["cands"])):
                other.update(customer_id=pick["id"], label=pick["label"], name=pick["name"], cands=None, hint=None)
        sess.candidates, sess.fails = [], 0
        return _multi_next(sess, lang, p)
    if state in ("multi_ask_type", "multi_confirm"):
        # a correction by name works at any point: "Ramesh 150", "Ramesh jama", "Anu hatao"
        idx, q = _multi_targets(text, lines)
        words = set(normalize(text).split())
        if idx is not None and words & multi.REMOVE:
            gone = lines.pop(idx)
            sess.fails = 0
            return _multi_next(sess, lang, p, prefix=render("multi_removed", lang, name=gone.get("label") or gone.get("new_name")))
        if idx is not None and (q.amount is not None or q.type in ("credit_given", "credit_received")):
            ln = lines[idx]
            if q.amount is not None:
                ln["amount"] = q.amount
            if q.type in ("credit_given", "credit_received"):
                ln["type"] = q.type
            sess.fails = 0
            return _multi_next(sess, lang, p)
    if state == "multi_ask_type":
        if p.type in ("credit_given", "credit_received"):
            for ln in lines:
                if not ln.get("type"):
                    ln["type"] = p.type
            sess.fails = 0
            return _multi_next(sess, lang, p)
        if p.cancel:
            _clear(sess)
            return _resp(sess, render("cancelled", lang), parsed=p)
        return _multi_fail(sess, lang, p)
    # multi_confirm
    if p.yes and not p.no and not p.change_field:
        return _multi_save(sess, lang, p)
    if p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    if p.no or p.change_field:
        ex = (lines[0].get("name") or lines[0].get("label") or "").split(" (")[0]
        return _resp(sess, render("multi_what_change", lang, ex=ex), parsed=p)
    return _multi_fail(sess, lang, p)


def _multi_fail(sess: Session, lang: str, p: Parsed) -> dict:
    sess.fails += 1
    if sess.fails >= MAX_FAILS:
        _clear(sess)
        sess.fails = 0
        return _resp(sess, render("give_up", lang), parsed=p)
    return _multi_next(sess, lang, p, prefix=render("retry", lang))


def _multi_save(sess: Session, lang: str, p: Parsed) -> dict:
    m = sess.multi
    lines = m["lines"]
    money_lines = [ln for ln in lines if ln["type"] != "promise"]
    saved = ledger.add_batch([{"type": ln["type"], "amount": ln["amount"], "customer_id": ln.get("customer_id"),
                               "new_name": ln.get("new_name"), "new_nick": ln.get("new_nick"), "item": ln.get("item"), "quantity": ln.get("quantity"),
                               "unit": ln.get("unit")} for ln in money_lines], language=lang, transcript=m["transcript"])
    # a promise in the same sentence ("…बाकी 300 अगले हफ्ते देगा"): saved after the money, for the same person
    by_name = {}
    for ln, e in zip(money_lines, saved):
        by_name[(ln.get("name") or ln.get("new_name") or "").lower()] = e["customer_id"]
    promised = []
    for ln in lines:
        if ln["type"] != "promise":
            continue
        cid = ln.get("customer_id") or by_name.get((ln.get("name") or ln.get("new_name") or "").lower())
        if cid:
            pr = vaada.add(cid, ln["amount"], ln["due"], transcript=m["transcript"], language=lang)
            promised.append(render("multi_promise_saved", lang, date=dates.show(pr["due_date"], lang), amount=Money(ln["amount"])))
    seen, bals = [], []
    for e in saved:
        if e["customer_id"] in seen:
            continue
        seen.append(e["customer_id"])
        c = ledger.get_customer(e["customer_id"])
        bals.append(render("multi_bal", lang, name=c["label"], bal=Money(c["balance"])))
    n = len(saved)
    _clear(sess)
    sess.fails = 0
    sess.last_customer = {"id": saved[-1]["customer_id"], "at": time.time()}
    r = render("multi_saved", lang, n=n, bals=", ".join(b["text"] for b in bals))
    r["speak"] = render("multi_saved", lang, n=n, bals=", ".join(b["speak"] for b in bals))["speak"]
    for pm in promised:
        r = join(r, pm)
    return _resp(sess, r, {"type": "saved", "entry_ids": [e["id"] for e in saved]}, changed=True, parsed=p)
# ================================================================= closing time: "dukaan band"
def _day_close(sess: Session, p: Parsed, text: str, lang: str) -> dict:
    d = closing.day_summary()
    if closing.wants_self_whatsapp(text):
        return _resp(sess, render("self_ready", lang), {"type": "whatsapp_self", **closing.self_whatsapp(d, lang)}, parsed=p)
    shown, spoken = closing.render_summary(d, lang), closing.render_summary(d, lang, speak=True)
    ask = closing.ask_line(d, lang)
    sess.state, sess.target = "offer_remind", {"ids": [o["id"] for o in d["overdue"]], "summary": d}
    reply = {"text": (closing.headline(d, lang) + " " + ask).strip(), "speak": (spoken + " " + ask).strip(), "lang": lang}
    return _resp(sess, reply, {"type": "day_close", "summary": d, "text": shown}, parsed=p)


OK_WORDS = L._n(["ok", "okay", "okk", "okey", "theek", "thik", "thick", "sahi", "done", "haan", "ha", "han", "yes",
                  "band", "bandh", "close", "ओके", "ठीक", "सही", "हाँ", "हां", "बंद", "ஓகே", "சரி", "மூடு", "ठीक", "हो",
                  "ওকে", "ঠিক", "বন্ধ", "হ্যাঁ"])
REMIND_WORDS = L._n(["yaad", "remind", "reminder", "reminders", "teeno", "tino", "sabko", "teenon", "याद", "तीनों",
                     "सबको", "आठवण", "நினைவூட்டு", "நினைவூட்டல்", "মনে", "রিমাইন্ডার"])


def _on_offer_remind(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    """After the closing summary: 'okay' closes the shop (the app locks), 'yaad dilao' prepares tomorrow's
    reminders, 'mujhe WhatsApp karo' sends the summary to the shop's own number."""
    ids = sess.target["ids"]
    s = set(normalize(text).split())
    if closing.wants_self_whatsapp(text):
        d = closing.day_summary()          # stay here: the shopkeeper can still say "okay"
        return _resp(sess, render("self_ready", lang), {"type": "whatsapp_self", **closing.self_whatsapp(d, lang)}, parsed=p)
    if s & REMIND_WORDS and p.amount is None and not p.no:
        _clear(sess)
        if not ids:
            return _resp(sess, render("receipt_skip", lang), parsed=p)
        return _resp(sess, join(render("remind_prepared", lang, n=len(ids)), render("remind_then_close", lang)),
                     {"type": "remind_list", "customer_ids": ids}, parsed=p)
    if (p.yes or s & OK_WORDS) and not p.no and p.amount is None and not (p.customer and not p.new_name):
        _clear(sess)
        return _resp(sess, render("shop_closed", lang), {"type": "shop_close"}, parsed=p)
    _clear(sess)
    if p.no or p.cancel:
        return _resp(sess, render("shop_open", lang), parsed=p)
    return handle_parsed(sess, p, text, lang, customers)


def _navigate(sess: Session, nav: tuple, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    """"स्टॉक दिखाओ", "open suppliers", "Ramesh ka khata kholo", "what can you do"."""
    kind, tab = nav
    if kind == "help":
        return _resp(sess, render("help_list", lang), parsed=p)
    if kind == "customer":
        if not p.customer:
            return _resp(sess, render("nav_which", lang), {"type": "show_tab", "tab": "khata", "nav": True}, parsed=p)
        k, val = _resolve(p, customers)
        if k == "new":
            return _resp(sess, render("not_found", lang, name=p.customer), parsed=p)
        c = val if k == "ok" else val[0]
        return _resp(sess, render("nav_customer", lang, name=c["label"]),
                     {"type": "open_customer", "customer_id": c["id"]}, parsed=p)
    if tab == "settings":
        return _resp(sess, render("nav_settings", lang), {"type": "open_settings"}, parsed=p)
    return _resp(sess, render("nav_tab_" + tab, lang), {"type": "show_tab", "tab": tab, "nav": True}, parsed=p)


SMALL_HELLO = L._n(["hello", "hi", "hey", "hii", "namaste", "namaskar", "good", "morning", "evening", "afternoon",
                    "नमस्ते", "नमस्कार", "हेलो", "हाय", "নমস্কার", "வணக்கம்"])
SMALL_THANKS = L._n(["thanks", "thank", "thankyou", "dhanyavad", "dhanyawad", "shukriya", "धन्यवाद", "शुक्रिया", "थैंक्यू",
                     "থ্যাংক", "ধন্যবাদ", "நன்றி"])
SMALL_FILL = L._n(["you", "so", "much", "very", "ji", "bhai", "bhaiya", "sir", "there", "khata", "vaani", "जी", "आपका",
                   "बहुत", "a", "lot"])


WA_WORDS = L._n(["whatsapp", "watsapp", "whatsap", "watsap", "whatsup", "व्हाट्सएप", "व्हाट्सऐप", "वॉट्सऐप", "वाट्सएप",
                 "व्हॉट्सॲप", "হোয়াটসঅ্যাপ", "வாட்ஸ்அப்"])
SEND_WORDS = L._n(["send", "share", "forward", "bhejo", "bhej", "bhejna", "bhejdo", "भेजो", "भेज", "भेजना", "भेजिए",
                   "पाठवा", "पाठव", "পাঠাও", "পাঠান", "அனுப்பு", "அனுப்புங்க"])
BILLISH = L._n(["bill", "bills", "receipt", "invoice", "pdf", "this", "it", "बिल", "रसीद", "पावती", "বিল", "রসিদ", "பில்",
                "ye", "yeh", "ise", "isko", "इसे", "इसको", "यह", "ये"])


def handle_parsed(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    """Route an already-parsed sentence from idle (also used after an offer was answered by saying
    something new): a promise, the counter (bill / stock), several entries, or one entry."""
    goods = _count_of_goods(text, p, customers)
    if goods and p.customer:
        p.amount, p.item = None, goods      # "2 peanut": a count of goods - the rupees are asked, never ₹2
    w = set(normalize(text).split())
    if w & WA_WORDS and w & SEND_WORDS and w & BILLISH and p.intent not in ("remind",):
        # "send this bill on WhatsApp": the app cannot send messages itself - say where the button is
        return _resp(sess, render("wa_self", lang), parsed=p)
    nav = navigate.understand(text)
    if nav is not None:
        return _navigate(sess, nav, p, text, lang, customers)
    small = set(normalize(text).split())
    if small and len(small) <= 4 and p.amount is None and not p.customer_candidates:
        if small & SMALL_HELLO and small <= SMALL_HELLO | SMALL_FILL:
            return _resp(sess, render("small_hello", lang), parsed=p)
        if small & SMALL_THANKS and small <= SMALL_THANKS | SMALL_FILL:
            return _resp(sess, render("small_thanks", lang), parsed=p)
    out_sms = upi_sms.parse_out(text)
    if out_sms:
        # a pasted DEBIT SMS ("A/c debited by Rs. 2.00 via UPI ... Total Bal Rs. 29.11"): money that left, not a
        # customer's payment -- never guess a name for it, and never take the balance as the amount
        L2 = _sl(lang)
        n = f"{out_sms['amount']:g}"
        msg = upi_sms.OUT_NOTE.get(L2, upi_sms.OUT_NOTE["hi"]).format(amt=money(out_sms["amount"], L2), n=n)
        return _resp(sess, {"text": msg, "speak": msg.split("।")[0].split(". ")[0].replace("📩 ", ""), "lang": L2}, parsed=p)
    sms = upi_sms.parse(text)
    if sms:
        # a pasted bank / UPI credit SMS: said as "<name> ne 200 UPI se diye" and handled like any entry
        sentence = upi_sms.as_sentence(sms, customers)
        out = handle_parsed(sess, parse(sentence, customers), sentence, lang, customers)
        L2 = _sl(lang)
        note = upi_sms.NOTE.get(L2, upi_sms.NOTE["hi"]).format(
            amt=money(sms["amount"], L2), who=sms["name"] or upi_sms.UNKNOWN.get(L2, ""),
            ref=f" · Ref {sms['ref'][-6:]}" if sms.get("ref") else "")
        out["reply"] = dict(out["reply"], text=note + " " + out["reply"]["text"])
        return out
    if p.intent in ("promise", "promise_query", "promise_cancel"):
        return _vaada_idle(sess, p, text, lang, customers)
    if limits.said(text):
        return _limit_idle(sess, p, text, lang, customers)
    kept = limits.strip_limit_tail(text)
    if kept and kept != text:                   # an entry that also says "limit 500": keep the entry
        text, p = kept, parse(kept, customers)
    sup = _sup_idle(sess, p, text, lang, customers)   # supplier khata: "Sharma se 12 Maggi aaye, 1680 baaki"
    if sup is not None:
        return sup
    # khata se poochho: "is hafte kitna udhaar gaya?", "aaj kitna kharcha hua?" -- a question is answered
    # before the galla (which would take "kharcha" as a new expense) and before billing ("kitni cheeni biki?")
    asked = poochho.ask(text, customers, lang)
    if asked is not None:
        reply, table = asked
        return _resp(sess, reply, {"type": "answer", **table}, parsed=p)
    g = _galla_idle(sess, p, text, lang)        # cash drawer and shop expenses
    if g is not None:
        return g
    shop = _shop_idle(sess, p, text, lang, customers)
    if shop is not None:
        return shop
    if p.intent in ("entry", "unknown", "promise"):
        parts = multi.split(text, customers) or multi.split_llm(text, customers)   # rules first, then the LLM
        if parts:
            return _multi_start(sess, parts, text, lang, customers, p)
    return _idle(sess, p, text, lang, customers)


# ================================================================= galla: the cash drawer, and shop expenses
def _gl(lang: str) -> str:
    return lang if lang in galla.TEXT else "hi"


def _gt(key: str, lang: str, **kw) -> dict:
    """Galla replies: display text, a spoken version with rupees in words, in the shop's language."""
    L2 = _gl(lang)
    text = galla.TEXT[L2][key].format(**kw)
    return {"text": text, "speak": text, "lang": L2}


def _galla_line(lang: str) -> dict | None:
    g = galla.today()
    if g["counted"] is None:
        return None
    m = lambda v: money(v, lang)  # noqa: E731
    if g["expected"] is None:
        return _gt("need_open", lang)
    parts = galla.TEXT[_gl(lang)]["parts"].format(o=m(g["opening"]), s=m(g["cash_sales"]), r=m(g["cash_received"]),
                                                 x=m(g["expenses_cash"]))
    if abs(g["diff"]) < 0.01:
        r = _gt("match", lang, amt=m(g["expected"]))
    elif g["diff"] < 0:
        r = _gt("short", lang, exp=m(g["expected"]), cnt=m(g["counted"]), d=m(-g["diff"]))
        r = _join_r(r, {"text": parts, "speak": "", "lang": r["lang"]}, _gt("hint", lang))
    else:
        r = _gt("extra", lang, exp=m(g["expected"]), cnt=m(g["counted"]), d=m(g["diff"]))
        r = _join_r(r, {"text": parts, "speak": "", "lang": r["lang"]})
    return r


def _galla_idle(sess: Session, p: Parsed, text: str, lang: str) -> dict | None:
    if p.customer and not p.new_name:
        return None                                    # "Ramesh chai stall ne 100 diye" is Ramesh's khata
    g = galla.parse(text)
    if not g:
        return None
    guessed_is_word = p.new_name and set(normalize(p.customer or "").split()) <= set(galla._CAT) | {"bill", "बिल"}
    if g["kind"] == "expense" and p.customer and not g["strong"] and not guessed_is_word:
        return None                                    # "Raju chai wale ne 100 diye": a person, not an expense
    sess.fails = 0
    if g["kind"] == "ask":
        t = galla.today()
        if t["expected"] is None:
            return _resp(sess, _gt("need_open", lang), {"type": "galla", "galla": t}, parsed=p)
        m = lambda v: money(v, lang)  # noqa: E731
        ms = lambda v: money(v, lang, True)  # noqa: E731
        T = galla.TEXT[_gl(lang)]
        r = {"text": T["expect"].format(exp=m(t["expected"])) + " " + T["parts"].format(
                 o=m(t["opening"]), s=m(t["cash_sales"]), r=m(t["cash_received"]), x=m(t["expenses_cash"])),
             "speak": T["expect"].format(exp=ms(t["expected"])), "lang": _gl(lang)}
        return _resp(sess, r, {"type": "galla", "galla": t}, parsed=p)
    if g["kind"] in ("open", "count"):
        if g["amount"] is None:
            return _resp(sess, _gt("need_amount", lang), parsed=p)
        galla.record_count("open" if g["kind"] == "open" else "close", g["amount"], text)
        if g["kind"] == "open":
            return _resp(sess, _gt("open_saved", lang, amt=money(g["amount"], lang)),
                         {"type": "galla", "galla": galla.today()}, changed=True, parsed=p)
        return _resp(sess, _galla_line(lang), {"type": "galla", "galla": galla.today()}, changed=True, parsed=p)
    if g["amount"] is None:
        return _resp(sess, _gt("exp_need", lang), parsed=p)
    sess.state, sess.target = "confirm_expense", dict(g, transcript=text)
    L2 = _gl(lang)
    note = f" ({g['note']})" if g.get("note") else ""
    return _resp(sess, _gt("exp_confirm", lang, cat=galla.cat_name(g["category"], L2), note=note,
                           amt=money(g["amount"], lang), method=galla.TEXT[L2][g["method"]]), parsed=p)


def _on_confirm_expense(sess, p, text, lang, customers):
    g = sess.target
    if p.yes and not p.no:
        _clear(sess)
        galla.add_expense(g["amount"], g["category"], g["method"], g.get("note"), g.get("transcript"))
        total = galla.today()["expenses_total"]
        r = _gt("exp_saved", lang, cat=galla.cat_name(g["category"], _gl(lang)), amt=money(g["amount"], lang),
                total=money(total, lang))
        line = _galla_line(lang)
        if line:                                       # the drawer was counted today: check it again
            r = _join_r(r, _gt("rematch", lang), line)
        return _resp(sess, r, {"type": "galla", "galla": galla.today()}, changed=True, parsed=p)
    _clear(sess)
    if p.no or p.cancel:
        return _resp(sess, render("cancelled", lang), parsed=p)
    return handle_parsed(sess, p, text, lang, customers)


def _on_undo_expense(sess, p, text, lang, customers):
    x = sess.target
    _clear(sess)
    if p.yes and not p.no:
        galla.reverse_expense(x["id"])
        return _resp(sess, _gt("exp_undone", lang, cat=galla.cat_name(x["category"], _gl(lang)),
                               amt=money(x["amount"], lang)), {"type": "galla", "galla": galla.today()},
                     changed=True, parsed=p)
    return _resp(sess, render("cancelled", lang), parsed=p)


# ------------------------------------------------------------------ credit limits (Step 6)
def _limit_idle(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    """"Ramesh ki limit 1000" / "Ramesh ki limit hatao" / "Ramesh ki limit kitni hai?" """
    cands = [c for c in (p.customer_candidates or []) if c[1] >= 0.85]
    if not cands:
        spoken = [w for w in (p.customer or "").split() if limits._n([w]).isdisjoint(limits.LIMIT_WORDS | limits.REMOVE)]
        if spoken:
            return _resp(sess, render("limit_no_such", lang, name=" ".join(spoken)), parsed=p)
        return _resp(sess, render("limit_which", lang), parsed=p)
    if len(cands) > 1 and cands[1][1] >= cands[0][1] - 0.001:
        same = [ledger.get_customer(cid) for cid, sc in cands if sc >= cands[0][1] - 0.001]
        ex = same[0]["label"].replace("(", "").replace(")", "")
        return _resp(sess, render("limit_which_of", lang, n=len(same), options=", ".join(c["label"] for c in same),
                                  ex=ex), parsed=p)
    c = ledger.get_customer(cands[0][0])
    bal = ledger.balance(c["id"])
    now = limits.get(c["id"])
    s = set(normalize(text).split())
    if p.amount and p.amount > 0:
        sess.state, sess.limit = "limit_confirm", {"cid": c["id"], "label": c["label"], "limit": p.amount}
        return _resp(sess, render("limit_ask_set", lang, name=c["label"], limit=Money(p.amount)), parsed=p)
    if s & limits.REMOVE and now:
        sess.state, sess.limit = "limit_confirm", {"cid": c["id"], "label": c["label"], "limit": None, "was": now}
        return _resp(sess, render("limit_ask_remove", lang, name=c["label"], limit=Money(now)), parsed=p)
    if now:
        return _resp(sess, render("limit_is", lang, name=c["label"], limit=Money(now), bal=Money(bal)), parsed=p)
    return _resp(sess, render("limit_none", lang, name=c["label"]), parsed=p)


def _on_limit_confirm(sess: Session, p: Parsed, lang: str) -> dict:
    lim = sess.limit or {}
    if p.yes and not p.no:
        limits.set_limit(lim["cid"], lim.get("limit"))
        _clear(sess)
        if lim.get("limit") is None:
            return _resp(sess, render("limit_removed", lang, name=lim["label"]), parsed=p, changed=True)
        r = render("limit_saved", lang, name=lim["label"], limit=Money(lim["limit"]))
        bal = ledger.balance(lim["cid"])
        if bal > lim["limit"]:
            r = join(r, render("limit_over_now", lang, bal=Money(bal)))
        return _resp(sess, r, parsed=p, changed=True)
    if p.amount:                                       # "nahi, 1500": a new amount, before "nahi" cancels
        lim["limit"] = p.amount
        return _resp(sess, render("limit_ask_set", lang, name=lim["label"], limit=Money(p.amount)), parsed=p)
    if p.no or p.cancel:
        _clear(sess)
        return _resp(sess, render("limit_not_saved", lang), parsed=p)
    return _resp(sess, render("retry", lang), parsed=p)


# ================================================================= supplier khata (what the shop owes wholesalers)
def _sup_money(v, lang: str) -> str:
    return money(v, _sl(lang))


def _sup_items(lines: list[dict], lang: str) -> str:
    return ", ".join(f"{l['name']} +{_qty(l['qty'], l['unit'], lang)}" for l in lines)


def _sup_tx(key: str, lang: str, **kw) -> dict:
    t = supplier.tx(key, _sl(lang), **kw)
    return {"text": t, "speak": t, "lang": _sl(lang)}


def _sup_balance(s: dict, lang: str, when: bool = False) -> dict:
    if s["balance"] <= 0:
        if s.get("advance"):
            return _sup_tx("advance", lang, name=s["name"], adv=_sup_money(s["advance"], lang))
        return _sup_tx("bal_zero", lang, name=s["name"])
    due = ""
    if s.get("due_date"):
        due = supplier.tx("bal_due", _sl(lang), d=dates.show(s["due_date"], _sl(lang)))
        if s.get("overdue"):
            due += supplier.tx("overdue", _sl(lang))
    elif when:                                  # "कब तक?" and no date was ever said
        due = supplier.tx("no_due", _sl(lang))
    return _sup_tx("bal", lang, name=s["name"], bal=_sup_money(s["balance"], lang), due=due)


def _sup_idle(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict | None:
    u = supplier.understand(text, customers)
    tab = {"type": "show_tab", "tab": "supplier"}
    if not u:
        # "कब तक?" / "kab tak dena hai?" right after talking about a supplier: that supplier's due date
        last = sess.last_sup or {}
        newer_customer = (sess.last_customer or {}).get("at", 0) > last.get("at", 0)
        if last and not newer_customer and time.time() - last["at"] < 300 and supplier.is_when_question(text) \
                and len(normalize(text).split()) <= 5:
            s = supplier.get(last["id"])
            if s:
                return _resp(sess, _sup_balance(s, lang, when=True), tab, parsed=p)
        return None
    sess.fails = 0
    if u.get("supplier"):
        sess.last_sup = {"id": u["supplier"]["id"], "at": time.time()}
    if u["kind"] == "ask":
        if u["supplier"]:
            return _resp(sess, _sup_balance(u["supplier"], lang, when=supplier.is_when_question(text)), tab, parsed=p)
        sups = [x for x in supplier.list_suppliers() if x["balance"] > 0]
        if not sups:
            return _resp(sess, _sup_tx("all_zero", lang), tab, parsed=p)
        lines = ", ".join(f"{x['name']} {_sup_money(x['balance'], lang)}" for x in sups)
        total = sum(x["balance"] for x in sups)
        return _resp(sess, _sup_tx("all", lang, total=_sup_money(total, lang), lines=lines), tab, parsed=p)
    if u["kind"] == "add":
        made = supplier.create(u["name"], u.get("phone"))
        return _resp(sess, _sup_tx("added", lang, name=made["name"]), tab, changed=True, parsed=p)
    if u["kind"] == "pay":
        s = u["supplier"]
        if not u.get("amount"):
            return _resp(sess, _sup_tx("pay_amt", lang, name=s["name"]), tab, parsed=p)
        before = s["balance"] - s.get("advance", 0)
        sess.sup = {"kind": "pay", "sid": s["id"], "name": s["name"], "amount": u["amount"], "transcript": text,
                    "before": before, "after": round(before - u["amount"], 2)}
        sess.state = "sup_confirm"
        return _resp(sess, _sup_tx("pay", lang, name=s["name"], amt=_sup_money(u["amount"], lang),
                                   b=_sup_money(max(before, 0), lang), a=_sup_money(max(before - u["amount"], 0), lang)),
                     parsed=p)
    # goods from a supplier, with or without a bill amount
    products = ledger.list_products()
    lines = billing.parse_stock_in(u["rest"], products)["lines"] if u["rest"] else []
    lines = [l for l in lines if l.get("qty")]
    if not lines and not u.get("bill"):
        return None
    if len(lines) == 1 and u.get("bill"):
        lines[0]["cost"] = u["bill"]           # one item on the bill: its purchase price is remembered
    s = u.get("supplier")
    sess.sup = {"kind": "goods", "sid": s["id"] if s else None, "name": u["name"], "lines": lines,
                "bill": u.get("bill"), "paid": u.get("paid") or 0, "owe": u.get("owe") or 0, "due": u.get("due"),
                "transcript": text, "before": (s["balance"] if s else 0)}
    sess.state = "sup_confirm"
    if not u.get("bill"):
        # goods but no amount heard (the phone often drops "सोळाशे"): ask for the bill, don't save half of it
        sess.sup["ask_bill"] = True
        return _resp(sess, _sup_tx("ask_bill", lang, name=u["name"], items=_sup_items(lines, lang)), parsed=p)
    return _resp(sess, _sup_goods_text(sess.sup, lang), parsed=p)


def _sup_goods_text(u: dict, lang: str) -> dict:
    L2 = _sl(lang)
    parts = []
    if u.get("bill"):
        parts.append(supplier.tx("bill", L2, v=_sup_money(u["bill"], lang)))
        if u.get("paid"):
            parts.append(supplier.tx("paid", L2, v=_sup_money(u["paid"], lang)))
        if u.get("owe"):
            parts.append(supplier.tx("owe", L2, v=_sup_money(u["owe"], lang)))
        if u.get("due") and u.get("owe"):
            parts.append(supplier.tx("due", L2, d=dates.show(u["due"], L2)))
    new = supplier.tx("new", L2) if not u.get("sid") else ""
    money_txt = ", ".join(parts)
    if u["lines"]:
        return _sup_tx("goods", lang, name=u["name"], new=new, items=_sup_items(u["lines"], lang), money=money_txt or "—")
    return _sup_tx("goods_noitems", lang, name=u["name"], new=new, money=money_txt)


def _sup_state(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    u = sess.sup
    if not u or sess.state != "sup_confirm":
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
    names_someone = bool(p.customer and not p.new_name) or supplier.understand(text, customers) is not None
    if u["kind"] == "goods" and not p.cancel and not names_someone and not (p.yes and not p.no and p.amount is None):
        # an amount said on an open goods card: the answer to "बिल कितने का?", or a correction of the bill
        # the phone half-heard ("ऐशी बाकी" when "सोळाशे ऐंशी बाकी" was said)
        heard = supplier.understand(f"{u['name']} se maal aaya {text}", customers)
        amt = (heard or {}).get("bill") or (p.amount if p.amount and not p.yes else None)
        if amt:
            u["bill"] = amt
            u["paid"] = (heard or {}).get("paid") or 0
            u["owe"] = round(max(amt - u["paid"], 0), 2)
            u["due"] = u.get("due") or (heard or {}).get("due")
            u["ask_bill"] = False
            return _resp(sess, _sup_goods_text(u, lang), parsed=p)
        if u.get("ask_bill") and p.yes and not p.no:     # "हाँ" / "बस माल": only the stock, no bill
            u["ask_bill"] = False
        elif u.get("ask_bill") and p.no:
            return _resp(sess, _sup_tx("ask_bill", lang, name=u["name"], items=_sup_items(u["lines"], lang)), parsed=p)
    if u["kind"] == "pay" and p.amount and not p.yes and not p.cancel and not names_someone \
            and not (set(normalize(text).split()) & L.GIVEN_WORDS):
        s0 = supplier.get(u["sid"])                      # "नहीं, 700": the payment amount corrected
        if s0 and not supplier.understand(text, customers):
            u["amount"], u["after"] = p.amount, round(u["before"] - p.amount, 2)
            return _resp(sess, _sup_tx("pay", lang, name=u["name"], amt=_sup_money(p.amount, lang),
                                       b=_sup_money(max(u["before"], 0), lang),
                                       a=_sup_money(max(u["before"] - p.amount, 0), lang)), parsed=p)
    if not (p.yes and not p.no):
        _clear(sess)
        if p.no or p.cancel or _only_command_words(text):
            return _resp(sess, render("cancelled", lang), parsed=p)
        return handle_parsed(sess, p, text, lang, customers)     # something new was said: do that instead
    sid = u.get("sid") or supplier.create(u["name"])["id"]
    sess.last_sup = {"id": sid, "at": time.time()}
    if u["kind"] == "pay":
        supplier.add_entry(sid, "paid", u["amount"], transcript=u["transcript"], lang=_sl(lang))
    else:
        for l in u["lines"]:
            ledger.add_stock(l["product_id"], l["qty"], cost=l.get("cost"),
                             note=f"{u['name']}: {u['transcript'][:180]}")
        items = [{"name": l["name"], "qty": l["qty"], "unit": l["unit"], "cost": l.get("cost")} for l in u["lines"]]
        if u.get("bill"):
            supplier.add_entry(sid, "goods", u["bill"], due=u.get("due"), items=items, transcript=u["transcript"],
                               lang=_sl(lang))
        if u.get("paid"):
            supplier.add_entry(sid, "paid", u["paid"], transcript=u["transcript"], lang=_sl(lang))
    s = supplier.get(sid)
    _clear(sess)
    r = _sup_tx("saved", lang, name=s["name"], bal=_sup_money(s["balance"], lang)) if s["balance"] > 0 \
        else _sup_tx("saved_zero", lang, name=s["name"])
    return _resp(sess, r, {"type": "show_tab", "tab": "supplier"}, changed=True, parsed=p)
