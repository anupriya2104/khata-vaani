"""Append-only udhaar ledger on SQLite.

Rules (enforced in code AND by database triggers):
  * Confirmed entries are never updated or deleted.
  * Balances are computed from entries, never stored on the customer.
  * credit_given adds, credit_received subtracts, sale changes nothing.
  * Undo / post-save corrections write a `reversal` entry linked to the original.
Money is stored in paise (integers) to avoid float errors.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timedelta

from .textnorm import phonetic_key

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "..", "data", "khatavaani.db"))
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    nickname    TEXT,
    phone       TEXT,
    lang        TEXT NOT NULL DEFAULT 'hi',
    verified    INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id   INTEGER REFERENCES customers(id),
    type          TEXT NOT NULL CHECK (type IN ('sale','credit_given','credit_received','reversal')),
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    effect_paise  INTEGER NOT NULL,
    item          TEXT,
    quantity      REAL,
    unit          TEXT,
    language      TEXT,
    transcript    TEXT,
    source        TEXT,
    reverses_id   INTEGER UNIQUE REFERENCES entries(id),
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_customer ON entries(customer_id);
CREATE TRIGGER IF NOT EXISTS entries_no_update BEFORE UPDATE ON entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: entries cannot be updated'); END;
CREATE TRIGGER IF NOT EXISTS entries_no_delete BEFORE DELETE ON entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: entries cannot be deleted'); END;
"""

EFFECT_SIGN = {"credit_given": 1, "credit_received": -1, "sale": 0}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


_conn: sqlite3.Connection | None = None


def db() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            _conn = connect()
            _conn.executescript(SCHEMA)
            if _conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
                seed_demo(_conn)
        return _conn


def _all(sql: str, args: tuple = ()) -> list:
    """Run a read and fetch every row while holding the lock.

    All requests share one SQLite connection, and the web app loads four lists at once.
    Unlocked reads from parallel threads could return mixed-up rows (an Internal Server Error)."""
    with _lock:
        return db().execute(sql, args).fetchall()


def _one(sql: str, args: tuple = ()):
    with _lock:
        return db().execute(sql, args).fetchone()


def reset_demo() -> None:
    """Start the demo data again.

    The triggers forbid deleting rows (by design), so the tables are dropped and rebuilt on the
    same connection. Deleting the database file instead fails on Windows while it is still open."""
    with _lock:
        conn = db()
        # DROP TABLE does not fire the no-delete trigger; entries first (it references customers)
        conn.executescript("DROP TABLE IF EXISTS entries; DROP TABLE IF EXISTS customers;" + SCHEMA)
        seed_demo(conn)
        conn.commit()


# ----------------------------------------------------------------- customers
def customer_row(c: sqlite3.Row | dict) -> dict:
    d = dict(c)
    d["balance"] = balance(d["id"])
    d["label"] = label(d)
    return d


def label(c: dict) -> str:
    base = c["name"] + (f" ({c['nickname']})" if c.get("nickname") else "")
    return base if c.get("verified", 1) else base + " (naya)"


def list_customers() -> list[dict]:
    rows = _all("""
        SELECT c.*, COALESCE(SUM(e.effect_paise), 0) AS bal, MAX(e.created_at) AS last_at
        FROM customers c LEFT JOIN entries e ON e.customer_id = c.id
        GROUP BY c.id ORDER BY bal DESC, c.name""")
    out = []
    for r in rows:
        d = dict(r)
        d["balance"] = d.pop("bal") / 100
        d["label"] = label(d)
        out.append(d)
    return out


def get_customer(cid: int) -> dict | None:
    r = _one("SELECT * FROM customers WHERE id = ?", (cid,))
    return customer_row(r) if r else None


def find_by_phone(phone: str) -> list[dict]:
    return [customer_row(r) for r in _all("SELECT * FROM customers WHERE phone = ?", (phone,))]


def create_customer(name: str, nickname: str | None = None, phone: str | None = None,
                    lang: str = "hi", verified: bool = True) -> dict:
    with _lock:
        cur = db().execute(
            "INSERT INTO customers(name, nickname, phone, lang, verified, created_at) VALUES (?,?,?,?,?,?)",
            (name.strip(), (nickname or "").strip() or None, phone, lang, 1 if verified else 0, _now()))
        db().commit()
        return get_customer(cur.lastrowid)


def update_customer_contact(cid: int, phone: str | None = None, nickname: str | None = None,
                            lang: str | None = None) -> dict | None:
    """Contact details are not ledger data, so they may be edited."""
    c = get_customer(cid)
    if not c:
        return None
    with _lock:
        db().execute("UPDATE customers SET phone = ?, nickname = ?, lang = ? WHERE id = ?",
                     (phone if phone is not None else c["phone"],
                      nickname if nickname is not None else c["nickname"],
                      lang or c["lang"], cid))
        db().commit()
    return get_customer(cid)


def match_keys(c: dict) -> list[str]:
    keys = [phonetic_key(c["name"])]
    if c.get("nickname"):
        keys.append(phonetic_key(f"{c['name']} {c['nickname']}"))
    return keys


# ----------------------------------------------------------------- balances
def balance(cid: int) -> float:
    r = _one("SELECT COALESCE(SUM(effect_paise),0) FROM entries WHERE customer_id = ?", (cid,))
    return r[0] / 100


def summary() -> dict:
    custs = list_customers()
    owing = [c for c in custs if c["balance"] > 0]
    today = datetime.now().date().isoformat()
    rows = _all("""SELECT type, COALESCE(SUM(amount_paise),0) AS s, COUNT(*) AS n FROM entries
                           WHERE substr(created_at,1,10) = ? AND id NOT IN
                             (SELECT reverses_id FROM entries WHERE reverses_id IS NOT NULL)
                           AND type != 'reversal' GROUP BY type""", (today,))
    t = {r["type"]: (r["s"] / 100, r["n"]) for r in rows}
    return {
        "total_outstanding": round(sum(c["balance"] for c in owing), 2),
        "customers_owing": len(owing),
        "advances": round(-sum(c["balance"] for c in custs if c["balance"] < 0), 2),
        "today_given": t.get("credit_given", (0, 0))[0],
        "today_received": t.get("credit_received", (0, 0))[0],
        "today_sales": t.get("sale", (0, 0))[0],
        "today_entries": sum(v[1] for v in t.values()),
        "top": [{"id": c["id"], "label": c["label"], "name": c["name"], "balance": c["balance"]} for c in owing[:3]],
    }


# ----------------------------------------------------------------- entries
def add_entry(type_: str, amount: float, customer_id: int | None = None, item: str | None = None,
              quantity: float | None = None, unit: str | None = None, language: str | None = None,
              transcript: str | None = None, source: str = "voice") -> dict:
    if type_ not in EFFECT_SIGN:
        raise ValueError(f"bad entry type {type_}")
    paise = int(round(float(amount) * 100))
    if paise <= 0:
        raise ValueError("amount must be positive")
    if type_ != "sale" and customer_id is None:
        raise ValueError("credit entries need a customer")
    with _lock:
        cur = db().execute(
            """INSERT INTO entries(customer_id, type, amount_paise, effect_paise, item, quantity, unit,
               language, transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (customer_id, type_, paise, EFFECT_SIGN[type_] * paise, item, quantity, unit, language,
             transcript, source, _now()))
        db().commit()
        return get_entry(cur.lastrowid)


def get_entry(eid: int) -> dict | None:
    r = _one("""SELECT e.*, c.name AS customer_name, c.nickname AS customer_nickname,
                (SELECT r.id FROM entries r WHERE r.reverses_id = e.id) AS reversed_by
                FROM entries e LEFT JOIN customers c ON c.id = e.customer_id WHERE e.id = ?""", (eid,))
    return _entry_dict(r) if r else None


def _entry_dict(r) -> dict:
    d = dict(r)
    d["amount"] = d["amount_paise"] / 100
    d["effect"] = d["effect_paise"] / 100
    return d


def list_entries(customer_id: int | None = None, limit: int = 100) -> list[dict]:
    q = """SELECT e.*, c.name AS customer_name, c.nickname AS customer_nickname,
           (SELECT r.id FROM entries r WHERE r.reverses_id = e.id) AS reversed_by
           FROM entries e LEFT JOIN customers c ON c.id = e.customer_id"""
    args: tuple = ()
    if customer_id is not None:
        q += " WHERE e.customer_id = ?"
        args = (customer_id,)
    q += " ORDER BY e.id DESC LIMIT ?"
    return [_entry_dict(r) for r in _all(q, args + (limit,))]


def last_reversible_entry() -> dict | None:
    """Latest confirmed entry that is not itself a reversal and not already reversed."""
    r = _one("""SELECT id FROM entries e WHERE type != 'reversal'
                AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)
                ORDER BY id DESC LIMIT 1""")
    return get_entry(r[0]) if r else None


def reverse_entry(eid: int, transcript: str | None = None, language: str | None = None) -> dict:
    orig = get_entry(eid)
    if not orig:
        raise ValueError("no such entry")
    if orig["type"] == "reversal":
        raise ValueError("cannot reverse a reversal")
    if orig["reversed_by"]:
        raise ValueError("already reversed")
    with _lock:
        cur = db().execute(
            """INSERT INTO entries(customer_id, type, amount_paise, effect_paise, item, quantity, unit, language,
               transcript, source, reverses_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (orig["customer_id"], "reversal", orig["amount_paise"], -orig["effect_paise"], orig["item"],
             orig["quantity"], orig["unit"], language, transcript, "undo", eid, _now()))
        db().commit()
        return get_entry(cur.lastrowid)


# ----------------------------------------------------------------- demo data
def seed_demo(conn: sqlite3.Connection) -> None:
    """Five customers incl. two people both called Anu and a similar name (Anup)."""
    now = datetime.now()
    people = [
        ("Anu", "tailor", "9000000001", "hi"),
        ("Anu", "mandir gali", None, "hi"),
        ("Anup", None, "9000000003", "hi"),
        ("Ramesh", "chai stall", "9000000004", "hi"),
        ("Lakshmi", None, "9000000005", "ta"),
    ]
    ids = []
    for i, (name, nick, phone, lang) in enumerate(people):
        cur = conn.execute("INSERT INTO customers(name,nickname,phone,lang,verified,created_at) VALUES (?,?,?,?,1,?)",
                           (name, nick, phone, lang, (now - timedelta(days=30 - i)).isoformat(timespec="seconds")))
        ids.append(cur.lastrowid)
    history = [  # (customer index, type, rupees, item, qty, unit, days ago)
        (0, "credit_given", 180, "chawal", 2, "kg", 9),
        (0, "credit_given", 50, "doodh", 1, "l", 4),
        (1, "credit_given", 120, "aata", 3, "kg", 6),
        (2, "credit_given", 600, "saaman", None, None, 12),
        (2, "credit_received", 150, None, None, None, 5),
        (3, "credit_given", 700, "cheeni", 10, "kg", 15),
        (3, "credit_given", 200, "chai patti", 1, "packet", 3),
        (4, "credit_given", 410, "arisi", 5, "kg", 8),
        (4, "credit_received", 100, None, None, None, 2),
        (None, "sale", 90, "sabun", 3, "piece", 1),
    ]
    for ci, t, rs, item, qty, unit, ago in history:
        paise = rs * 100
        conn.execute("""INSERT INTO entries(customer_id,type,amount_paise,effect_paise,item,quantity,unit,language,
                        transcript,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                     (ids[ci] if ci is not None else None, t, paise, EFFECT_SIGN[t] * paise, item, qty, unit, "hi",
                      None, "seed", (now - timedelta(days=ago)).isoformat(timespec="seconds")))
    conn.commit()
