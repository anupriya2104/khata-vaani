"""Conversation engine: one utterance in, one reply out.

States
  idle -> (missing info) ask_field / choose_customer / ask_phone / ask_nickname / phone_dup
       -> overpay -> confirm -> saved
  idle -> confirm_undo | confirm_fix | fix_wait
Nothing is written to the ledger until the shopkeeper confirms a full read-back.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

from . import ledger, llm
from . import lexicon as L
from .nlu import Parsed, parse
from .numbers import valid_phone
from .replies import Money, describe_entry, item_part, join, money, render
from .textnorm import normalize

LOW_CONFIDENCE = 0.7
MAX_FAILS = 2


@dataclass
class Session:
    id: str
    lang: str = "hi"
    state: str = "idle"
    pending: dict | None = None
    asking: str | None = None
    candidates: list = field(default_factory=list)
    fails: int = 0
    phone_tries: int = 0
    target: dict | None = None      # entry being undone / fixed
    dup: dict | None = None         # customer sharing a phone number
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
    if sess.state == "choose_customer":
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
    }


def _fail(sess: Session, lang: str, parsed: Parsed | None = None) -> dict:
    sess.fails += 1
    if sess.fails >= MAX_FAILS:
        prefill = _entry_view(sess.pending) if sess.pending else None
        sess.fails, sess.state, sess.pending, sess.asking = 0, "idle", None, None
        return _resp(sess, render("give_up", lang), {"type": "open_form", "prefill": prefill}, parsed=parsed)
    return _resp(sess, render("retry", lang), parsed=parsed)


def _clear(sess: Session) -> None:
    sess.state, sess.pending, sess.asking, sess.candidates = "idle", None, None, []
    sess.target, sess.dup, sess.phone_tries = None, None, 0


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
        sess.pending["new_customer"] = {"name": val, "phone": None, "nickname": None, "stage": "phone"}
    return kind


def _who(pend: dict, lang: str) -> str:
    nc = pend.get("new_customer")
    if nc:
        phone = f", {nc['phone'][:5]} {nc['phone'][5:]}" if nc.get("phone") else ""
        nick = f" ({nc['nickname']})" if nc.get("nickname") else ""
        return nc["name"] + nick + render("new_account_note", lang, phone=phone)["text"]
    return pend.get("customer_label") or ""


def _readback(sess: Session, lang: str) -> dict:
    pend = sess.pending
    sess.state, sess.asking = "confirm", None
    it = item_part(pend.get("item"), pend.get("quantity"), pend.get("unit"), lang)
    if pend["type"] == "sale":
        return render("confirm_sale", lang, amount=Money(pend["amount"]), item=it)
    old = ledger.balance(pend["customer_id"]) if pend.get("customer_id") else 0.0
    new = old + ledger.EFFECT_SIGN[pend["type"]] * pend["amount"]
    return render(f"confirm_{pend['type']}", lang, who=_who(pend, lang), amount=Money(pend["amount"]),
                  item=it, old=Money(old), new=Money(new))


def _advance(sess: Session, lang: str, parsed: Parsed | None = None, prefix: dict | None = None) -> dict:
    """Ask for the next missing piece, or read the full entry back for confirmation."""
    pend = sess.pending

    def out(reply: dict) -> dict:
        return _resp(sess, join(prefix, reply) if prefix else reply, parsed=parsed)

    if sess.state == "choose_customer":
        opts = "; ".join(f"{i + 1}. {c['label']}, {money(c['balance'], lang)}" for i, c in enumerate(sess.candidates))
        opts_s = "; ".join(f"{i + 1}. {c['label']}, {money(c['balance'], lang, True)}" for i, c in enumerate(sess.candidates))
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
    _clear(sess)
    sess.fails = 0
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
    return _resp(sess, reply, {"type": "saved", "entry_id": e["id"]}, changed=True, parsed=parsed)


def _new_pending(p: Parsed, text: str) -> dict:
    return {"type": p.type, "amount": p.amount, "amount_unverified": p.amount_unverified, "item": p.item,
            "quantity": p.quantity, "unit": p.unit, "transcript": text, "language": p.language,
            "confidence": p.confidence, "customer_id": None, "customer_label": None, "new_customer": None,
            "source": p.source}


# ----------------------------------------------------------------- main entry point
SUPPORTED_LANGS = ("hi", "en", "ta", "mr", "bn")


def handle(sid: str, text: str, lang_hint: str | None = None, reply_lang: str | None = None) -> dict:
    """reply_lang = the shop language picked in the app. When set, every reply is in that language,
    whatever language (or mix) the shopkeeper speaks. Without it, replies follow the detected language."""
    sess = get_session(sid)
    text = (text or "").strip()
    customers = ledger.list_customers()
    p = llm.enhance(parse(text, customers), customers)
    short = len(normalize(text).split()) <= 2
    lang = sess.lang if (short or not p.language) else p.language
    if not p.language and lang_hint in SUPPORTED_LANGS and not short:
        lang = lang_hint
    if reply_lang in SUPPORTED_LANGS:
        lang = reply_lang
    sess.lang = lang

    if not text:
        return _fail(sess, lang, p)

    state = sess.state
    if state == "idle":
        return _idle(sess, p, text, lang, customers)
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


def _idle(sess: Session, p: Parsed, text: str, lang: str, customers: list[dict]) -> dict:
    if p.intent == "entry":
        sess.fails = 0
        sess.pending = _new_pending(p, text)
        if p.customer:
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


def _on_confirm(sess, p, text, lang, customers):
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
    if p.yes and not p.no:
        return _commit(sess, lang, p)
    if p.no:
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
    if pick:
        _set_customer(sess, pick)
        sess.state, sess.candidates, sess.fails = "idle", [], 0
        return _advance(sess, lang, p)
    if p.new_customer:
        name = cands[0]["name"] if cands else (p.customer or "?")
        sess.pending["new_customer"] = {"name": name, "phone": None, "nickname": None, "stage": "phone"}
        sess.state, sess.candidates = "idle", []
        return _advance(sess, lang, p)
    if p.cancel:
        _clear(sess)
        return _resp(sess, render("cancelled", lang), parsed=p)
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
    return _resp(sess, r, parsed=p)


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
        ledger.add_entry(new["type"], new["amount"], customer_id=new.get("customer_id"), item=new.get("item"),
                         quantity=new.get("quantity"), unit=new.get("unit"), language=lang,
                         transcript=new.get("transcript"), source="fix")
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
