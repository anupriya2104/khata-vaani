"""Vaada: promises to pay. "Ramesh bola 15 tareekh ko dega."

A promise is one append-only row: who, how much, by which day. Whether it was kept is never typed in
by anyone: it is worked out from the payments in the ledger, so it cannot drift from the money.

    open       due date not reached yet, not fully paid
    due_today  due today, not fully paid
    kept       paid in full between the promise and the end of the due date
    missed     due date passed without full payment (paid_late: paid in full after the due date)
    replaced   a newer promise for the same customer took its place
    cancelled  the shopkeeper removed it

The record ("5 mein se 4 vaade nibhaye") counts only kept and missed promises. It is for the
shopkeeper alone and never appears on the customer's pay or hisaab pages.
"""
from __future__ import annotations

from datetime import date

from . import ledger
from .dates import today_ist

OPEN_STATES = ("open", "due_today")


def _row(r) -> dict:
    d = dict(r)
    d["amount"] = d.pop("amount_paise") / 100
    d["balance_then"] = d.pop("balance_paise") / 100
    return d


def _paid_between(customer_id: int, since: str, until: str | None) -> float:
    """Money received from this customer (not later reversed) after `since`, up to the end of `until`."""
    sql = """SELECT COALESCE(SUM(e.amount_paise), 0) FROM entries e
             WHERE e.shop_id = ? AND e.customer_id = ? AND e.type = 'credit_received' AND e.created_at >= ?
               AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)"""
    args: list = [ledger.shop_id(), customer_id, since]
    if until:
        sql += " AND substr(e.created_at, 1, 10) <= ?"
        args.append(until)
    return ledger._one(sql, tuple(args))[0] / 100


def status(p: dict, today: date | None = None) -> dict:
    """Adds status, paid (by the due date), paid_total (so far) and days_late to a promise."""
    today = today or today_ist()
    p = dict(p)
    replaced = ledger._one("SELECT 1 FROM promises WHERE supersedes_id = ?", (p["id"],))
    cancelled = ledger._one("SELECT 1 FROM promise_cancels WHERE promise_id = ?", (p["id"],))
    p["paid"] = _paid_between(p["customer_id"], p["created_at"], p["due_date"])
    p["paid_total"] = _paid_between(p["customer_id"], p["created_at"], None)
    due = date.fromisoformat(p["due_date"])
    p["days_late"] = max(0, (today - due).days)
    if cancelled:
        p["status"] = "cancelled"
    elif replaced:
        p["status"] = "replaced"
    elif p["paid"] >= p["amount"] - 0.005:
        p["status"] = "kept"
    elif today < due:
        p["status"] = "open"
    elif today == due:
        p["status"] = "due_today"
    else:
        p["status"] = "missed"
    p["paid_late"] = p["status"] == "missed" and p["paid_total"] >= p["amount"] - 0.005
    return p


def _rows(where: str, args: tuple) -> list[dict]:
    rows = ledger._all(f"""SELECT p.*, c.name AS customer_name, c.nickname AS customer_nickname, c.verified
                           FROM promises p JOIN customers c ON c.id = p.customer_id
                           WHERE p.shop_id = ? {where} ORDER BY p.due_date, p.id""", (ledger.shop_id(),) + args)
    out = []
    for r in rows:
        d = _row(r)
        d["label"] = ledger.label({"name": d["customer_name"], "nickname": d.pop("customer_nickname"),
                                   "verified": d.pop("verified")})
        out.append(d)
    return out


def get(pid: int) -> dict | None:
    rows = _rows("AND p.id = ?", (pid,))
    return status(rows[0]) if rows else None


def for_customer(customer_id: int) -> list[dict]:
    return [status(p) for p in _rows("AND p.customer_id = ?", (customer_id,))]


def active(customer_id: int) -> dict | None:
    """The customer's current promise (open, due today, or missed and not yet replaced or paid)."""
    live = [p for p in for_customer(customer_id) if p["status"] in OPEN_STATES + ("missed",) and not p["paid_late"]]
    return live[-1] if live else None


def active_map(today: date | None = None) -> dict[int, dict]:
    """customer_id -> their current promise, for the customer list (one pass over recent promises)."""
    today = today or today_ist()
    cutoff = date.fromordinal(today.toordinal() - 60).isoformat()
    out: dict[int, dict] = {}
    for p in _rows("AND p.due_date >= ?", (cutoff,)):
        s = status(p, today)
        if s["status"] in OPEN_STATES + ("missed",) and not s["paid_late"]:
            out[s["customer_id"]] = s
    return out


def record(customer_id: int) -> dict:
    """'kept' out of 'total' finished promises (kept + missed)."""
    done = [p for p in for_customer(customer_id) if p["status"] in ("kept", "missed")]
    return {"kept": sum(p["status"] == "kept" for p in done), "total": len(done)}


def board(today: date | None = None) -> dict:
    """For the Reminders tab and the closing-time summary: promises due today, missed ones still
    unpaid, and the next week's."""
    today = today or today_ist()
    out = {"today": [], "missed": [], "upcoming": []}
    cutoff = date.fromordinal(today.toordinal() - 60).isoformat()     # older misses are history, not tasks
    for p in _rows("AND p.due_date >= ?", (cutoff,)):
        s = status(p, today)
        if s["status"] == "due_today":
            out["today"].append(s)
        elif s["status"] == "missed" and not s["paid_late"] and ledger.balance(s["customer_id"]) > 0:
            out["missed"].append(s)
        elif s["status"] == "open" and (date.fromisoformat(s["due_date"]) - today).days <= 7:
            out["upcoming"].append(s)
    # a customer with a newer missed promise shows once
    seen, missed = set(), []
    for p in sorted(out["missed"], key=lambda x: x["due_date"], reverse=True):
        if p["customer_id"] not in seen:
            seen.add(p["customer_id"])
            missed.append(p)
    out["missed"] = missed
    return out


def add(customer_id: int, amount: float, due: date | str, transcript: str | None = None,
        language: str | None = None, source: str = "voice") -> dict:
    """Write a promise. An open or missed promise of the same customer is replaced by this one."""
    c = ledger.get_customer(customer_id)
    if not c:
        raise ValueError("no such customer in this shop")
    due_s = due.isoformat() if isinstance(due, date) else date.fromisoformat(due).isoformat()
    if due_s < today_ist().isoformat():
        raise ValueError("the due date is in the past")
    paise = int(round(float(amount) * 100))
    if paise <= 0:
        raise ValueError("amount must be positive")
    old = active(customer_id)
    with ledger._lock:
        conn = ledger.db()
        cur = conn.execute("""INSERT INTO promises(shop_id, customer_id, amount_paise, due_date, balance_paise,
                              supersedes_id, language, transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                           (ledger.shop_id(), customer_id, paise, due_s, int(round(c["balance"] * 100)),
                            old["id"] if old else None, language, transcript, source, ledger._now()))
        conn.commit()
        pid = cur.lastrowid
    return get(pid)


def cancel(pid: int) -> dict:
    p = get(pid)
    if not p:
        raise ValueError("no such promise in this shop")
    if p["status"] in ("cancelled", "replaced", "kept"):
        raise ValueError(f"promise is already {p['status']}")
    with ledger._lock:
        conn = ledger.db()
        conn.execute("INSERT INTO promise_cancels(promise_id, created_at) VALUES (?,?)", (pid, ledger._now()))
        conn.commit()
    return get(pid)
