"""Append-only udhaar ledger on SQLite, or PostgreSQL when DATABASE_URL is set (see app/db.py).

Rules (enforced in code AND by database triggers):
  * Confirmed entries are never updated or deleted.
  * Balances are computed from entries, never stored on the customer.
  * credit_given adds, credit_received subtracts, sale changes nothing.
  * Undo / post-save corrections write a `reversal` entry linked to the original.
Money is stored in paise (integers) to avoid float errors.
"""
from __future__ import annotations

import contextvars
import os
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from . import db as dbmod
from .textnorm import phonetic_key

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "..", "data", "khatavaani.db"))
_lock = threading.RLock()

# Every customer and entry belongs to one shop. The web layer sets the signed-in shop for each
# request; every query below reads it, so one shop can never see another shop's khata.
# Shop 1 is the demo shop (and the default for scripts and tests).
DEMO_SHOP_ID = 1
CURRENT_SHOP: contextvars.ContextVar[int] = contextvars.ContextVar("current_shop", default=DEMO_SHOP_ID)


def shop_id() -> int:
    return CURRENT_SHOP.get()

ACCOUNTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS shops (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_name  TEXT NOT NULL,
    mobile      TEXT NOT NULL UNIQUE,
    shop_name   TEXT NOT NULL,
    lang        TEXT NOT NULL DEFAULT 'hi',
    email       TEXT,
    upi_id      TEXT NOT NULL,
    city        TEXT,
    is_demo     INTEGER NOT NULL DEFAULT 0,
    device_hash TEXT,
    gstin       TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,
    shop_id     INTEGER NOT NULL REFERENCES shops(id),
    created_at  TEXT NOT NULL,
    expires_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS otps (
    mobile       TEXT PRIMARY KEY,
    code_hash    TEXT,
    expires_at   REAL NOT NULL DEFAULT 0,
    attempts     INTEGER NOT NULL DEFAULT 0,
    sends        TEXT NOT NULL DEFAULT '[]',
    signup_hash  TEXT,
    signup_until REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pay_links (
    token        TEXT PRIMARY KEY,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    amount_paise INTEGER NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- "open on another device": a logged-in device shows a short code, the new device types it (like WhatsApp Web)
CREATE TABLE IF NOT EXISTS device_links (
    shop_id      INTEGER PRIMARY KEY REFERENCES shops(id),
    code_hash    TEXT NOT NULL,
    expires_at   REAL NOT NULL,
    attempts     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS shop_devices (
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    device_hash  TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    PRIMARY KEY (shop_id, device_hash)
);
CREATE TABLE IF NOT EXISTS pin_locks (
    scope        TEXT PRIMARY KEY,
    pin_hash     TEXT NOT NULL,
    salt         TEXT NOT NULL,
    fails        INTEGER NOT NULL DEFAULT 0,
    wait_until   REAL NOT NULL DEFAULT 0,
    updated_at   TEXT NOT NULL
);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id     INTEGER NOT NULL DEFAULT 1 REFERENCES shops(id),
    name        TEXT NOT NULL,
    nickname    TEXT,
    phone       TEXT,
    lang        TEXT NOT NULL DEFAULT 'hi',
    verified    INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id       INTEGER NOT NULL DEFAULT 1 REFERENCES shops(id),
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
    created_at    TEXT NOT NULL,
    bill_id       INTEGER
);
CREATE INDEX IF NOT EXISTS idx_entries_customer ON entries(customer_id);
CREATE TRIGGER IF NOT EXISTS entries_no_update BEFORE UPDATE ON entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: entries cannot be updated'); END;
CREATE TRIGGER IF NOT EXISTS entries_no_delete BEFORE DELETE ON entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: entries cannot be deleted'); END;
"""

STOCK_SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL DEFAULT 1 REFERENCES shops(id),
    category     TEXT NOT NULL,             -- salt, sugar, atta ... (what customers ask for)
    brand        TEXT,                      -- Tata, Aashirvaad ... (NULL for loose goods)
    name         TEXT NOT NULL,             -- display name, e.g. "Tata Salt"
    size         REAL,                      -- pack size, e.g. 1 (kg), 500 (ml); NULL for loose
    size_unit    TEXT,
    unit         TEXT NOT NULL,             -- stock & selling unit: packet/piece/bottle, or kg/l when loose
                                            -- no price: the shopkeeper says the price while billing
    low_stock    REAL NOT NULL DEFAULT 5,
    aliases      TEXT,                      -- extra spoken names, space separated
    active       INTEGER NOT NULL DEFAULT 1,
    sell_paise   INTEGER,                   -- selling price a unit: set in the form, then the last price billed
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bills (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL DEFAULT 1 REFERENCES shops(id),
    customer_id  INTEGER REFERENCES customers(id),
    total_paise  INTEGER NOT NULL CHECK (total_paise > 0),
    paid_paise   INTEGER NOT NULL CHECK (paid_paise >= 0),
    method       TEXT CHECK (method IN ('cash','upi')),   -- how the paid part came in
    mode         TEXT NOT NULL CHECK (mode IN ('cash','upi','udhaar','part')),
    language     TEXT,
    transcript   TEXT,
    source       TEXT,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bill_lines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id      INTEGER NOT NULL REFERENCES bills(id),
    product_id   INTEGER REFERENCES products(id),
    name         TEXT NOT NULL,
    qty          REAL,
    unit         TEXT,
    line_paise   INTEGER NOT NULL CHECK (line_paise > 0)     -- the price the shopkeeper said
);
CREATE TABLE IF NOT EXISTS bill_voids (
    bill_id      INTEGER PRIMARY KEY REFERENCES bills(id),
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stock_moves (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL DEFAULT 1 REFERENCES shops(id),
    product_id   INTEGER NOT NULL REFERENCES products(id),
    qty          REAL NOT NULL,             -- + stock in, - sold
    kind         TEXT NOT NULL CHECK (kind IN ('purchase','sale','adjust','reversal')),
    bill_id      INTEGER REFERENCES bills(id),
    entry_id     INTEGER REFERENCES entries(id),
    cost_paise   INTEGER,
    note         TEXT,
    reverses_id  INTEGER UNIQUE REFERENCES stock_moves(id),
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_moves_product ON stock_moves(product_id);
CREATE TRIGGER IF NOT EXISTS moves_no_update BEFORE UPDATE ON stock_moves
BEGIN SELECT RAISE(ABORT, 'stock book is append-only'); END;
CREATE TRIGGER IF NOT EXISTS moves_no_delete BEFORE DELETE ON stock_moves
BEGIN SELECT RAISE(ABORT, 'stock book is append-only'); END;
CREATE TRIGGER IF NOT EXISTS bills_no_update BEFORE UPDATE ON bills
BEGIN SELECT RAISE(ABORT, 'bills are append-only'); END;
CREATE TRIGGER IF NOT EXISTS bills_no_delete BEFORE DELETE ON bills
BEGIN SELECT RAISE(ABORT, 'bills are append-only'); END;
CREATE TRIGGER IF NOT EXISTS lines_no_update BEFORE UPDATE ON bill_lines
BEGIN SELECT RAISE(ABORT, 'bills are append-only'); END;
CREATE TRIGGER IF NOT EXISTS lines_no_delete BEFORE DELETE ON bill_lines
BEGIN SELECT RAISE(ABORT, 'bills are append-only'); END;
CREATE TRIGGER IF NOT EXISTS voids_no_delete BEFORE DELETE ON bill_voids
BEGIN SELECT RAISE(ABORT, 'bills are append-only'); END;
"""
# Promises (vaade): "Ramesh 15 tareekh ko dega". Append-only like the ledger. Whether a promise was
# kept is never written down: it is worked out from the payments in the ledger (app/vaada.py).
PROMISE_SCHEMA = """
CREATE TABLE IF NOT EXISTS promises (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id        INTEGER NOT NULL DEFAULT 1 REFERENCES shops(id),
    customer_id    INTEGER NOT NULL REFERENCES customers(id),
    amount_paise   INTEGER NOT NULL CHECK (amount_paise > 0),
    due_date       TEXT NOT NULL,             -- YYYY-MM-DD, India time
    balance_paise  INTEGER NOT NULL,          -- what the customer owed when promising
    supersedes_id  INTEGER UNIQUE REFERENCES promises(id),   -- a new promise replaces the open one
    language       TEXT,
    transcript     TEXT,
    source         TEXT,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_promises_customer ON promises(shop_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_promises_due ON promises(shop_id, due_date);
CREATE TABLE IF NOT EXISTS promise_cancels (
    promise_id     INTEGER PRIMARY KEY REFERENCES promises(id),
    created_at     TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS promises_no_update BEFORE UPDATE ON promises
BEGIN SELECT RAISE(ABORT, 'promises are append-only'); END;
CREATE TRIGGER IF NOT EXISTS promises_no_delete BEFORE DELETE ON promises
BEGIN SELECT RAISE(ABORT, 'promises are append-only'); END;
CREATE TRIGGER IF NOT EXISTS pcancels_no_update BEFORE UPDATE ON promise_cancels
BEGIN SELECT RAISE(ABORT, 'promises are append-only'); END;
CREATE TRIGGER IF NOT EXISTS pcancels_no_delete BEFORE DELETE ON promise_cancels
BEGIN SELECT RAISE(ABORT, 'promises are append-only'); END;
"""


HISAAB_SCHEMA = """
CREATE TABLE IF NOT EXISTS hisaab_links (
    token        TEXT PRIMARY KEY,           -- unguessable; the customer's only key to their page
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    created_at   TEXT NOT NULL,
    revoked_at   TEXT                        -- the shopkeeper turned this link off
);
CREATE INDEX IF NOT EXISTS idx_hisaab_customer ON hisaab_links(shop_id, customer_id);
CREATE TABLE IF NOT EXISTS entry_feedback (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    entry_id     INTEGER NOT NULL REFERENCES entries(id),
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    verdict      TEXT NOT NULL CHECK (verdict IN ('ok','wrong')),   -- "sahi hai" / "galat hai"
    note         TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_entry ON entry_feedback(shop_id, entry_id);
CREATE TABLE IF NOT EXISTS feedback_resolutions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    feedback_id  INTEGER NOT NULL UNIQUE REFERENCES entry_feedback(id),
    action       TEXT NOT NULL CHECK (action IN ('kept','reversed','corrected')),
    new_entry_id INTEGER REFERENCES entries(id),
    created_at   TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS feedback_no_update BEFORE UPDATE ON entry_feedback
BEGIN SELECT RAISE(ABORT, 'customer feedback is append-only'); END;
CREATE TRIGGER IF NOT EXISTS feedback_no_delete BEFORE DELETE ON entry_feedback
BEGIN SELECT RAISE(ABORT, 'customer feedback is append-only'); END;
CREATE TRIGGER IF NOT EXISTS resolutions_no_update BEFORE UPDATE ON feedback_resolutions
BEGIN SELECT RAISE(ABORT, 'customer feedback is append-only'); END;
CREATE TRIGGER IF NOT EXISTS resolutions_no_delete BEFORE DELETE ON feedback_resolutions
BEGIN SELECT RAISE(ABORT, 'customer feedback is append-only'); END;
"""
GALLA_SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    category     TEXT NOT NULL,                  -- bijli, kiraya, chai-nashta ...
    method       TEXT NOT NULL CHECK (method IN ('cash','upi')),
    note         TEXT,
    transcript   TEXT,
    reverses_id  INTEGER UNIQUE REFERENCES expenses(id),
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_expenses_shop ON expenses(shop_id, created_at);
CREATE TABLE IF NOT EXISTS galla_counts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    kind         TEXT NOT NULL CHECK (kind IN ('open','close')),   -- morning cash / evening count
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    transcript   TEXT,
    created_at   TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS expenses_no_update BEFORE UPDATE ON expenses
BEGIN SELECT RAISE(ABORT, 'expenses are append-only'); END;
CREATE TRIGGER IF NOT EXISTS expenses_no_delete BEFORE DELETE ON expenses
BEGIN SELECT RAISE(ABORT, 'expenses are append-only'); END;
CREATE TRIGGER IF NOT EXISTS counts_no_update BEFORE UPDATE ON galla_counts
BEGIN SELECT RAISE(ABORT, 'galla counts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS counts_no_delete BEFORE DELETE ON galla_counts
BEGIN SELECT RAISE(ABORT, 'galla counts are append-only'); END;
"""
# Day closings: one row each time the shopkeeper says "okay" to "dukaan band". The figures are a snapshot of
# that moment (for the history list); the entries themselves stay in the ledger and are never touched.
CLOSING_SCHEMA = """
CREATE TABLE IF NOT EXISTS day_closings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    day          TEXT NOT NULL,
    figures      TEXT NOT NULL,                  -- JSON snapshot of the closing card totals
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_closings_shop ON day_closings(shop_id, day);
CREATE TRIGGER IF NOT EXISTS closings_no_update BEFORE UPDATE ON day_closings
BEGIN SELECT RAISE(ABORT, 'day closings are append-only'); END;
CREATE TRIGGER IF NOT EXISTS closings_no_delete BEFORE DELETE ON day_closings
BEGIN SELECT RAISE(ABORT, 'day closings are append-only'); END;
"""
# Credit limits ("Ramesh ki limit 1000"): append-only, the newest row for a customer is the limit;
# a row with no amount means the limit was removed.
LIMIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS credit_limits (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    limit_paise  INTEGER CHECK (limit_paise IS NULL OR limit_paise > 0),
    source       TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_limits_customer ON credit_limits(shop_id, customer_id);
CREATE TRIGGER IF NOT EXISTS limits_no_update BEFORE UPDATE ON credit_limits
BEGIN SELECT RAISE(ABORT, 'credit limits are append-only'); END;
CREATE TRIGGER IF NOT EXISTS limits_no_delete BEFORE DELETE ON credit_limits
BEGIN SELECT RAISE(ABORT, 'credit limits are append-only'); END;
"""
# Supplier khata (supplier.py): what the shop owes its wholesalers. Suppliers can be edited; entries are append-only.
SUPPLIER_SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id      INTEGER NOT NULL REFERENCES shops(id),
    name         TEXT NOT NULL,
    phone        TEXT,
    upi          TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_suppliers_shop ON suppliers(shop_id);
CREATE TABLE IF NOT EXISTS supplier_entries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id       INTEGER NOT NULL REFERENCES shops(id),
    supplier_id   INTEGER NOT NULL REFERENCES suppliers(id),
    type          TEXT NOT NULL CHECK (type IN ('goods', 'paid', 'reversal')),
    amount_paise  INTEGER NOT NULL CHECK (amount_paise >= 0),
    effect_paise  INTEGER NOT NULL,               -- + the shop owes more, - the shop paid
    due_date      TEXT,
    items         TEXT,                           -- JSON [{name, qty, unit}] for goods that came with the bill
    transcript    TEXT,
    language      TEXT,
    reverses_id   INTEGER REFERENCES supplier_entries(id),
    invoice_no    TEXT,                           -- the supplier's bill number, from the purchase form
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_supentries_supplier ON supplier_entries(shop_id, supplier_id);
CREATE TRIGGER IF NOT EXISTS supentries_no_update BEFORE UPDATE ON supplier_entries
BEGIN SELECT RAISE(ABORT, 'supplier entries are append-only'); END;
CREATE TRIGGER IF NOT EXISTS supentries_no_delete BEFORE DELETE ON supplier_entries
BEGIN SELECT RAISE(ABORT, 'supplier entries are append-only'); END;
"""
SCHEMA = SCHEMA + STOCK_SCHEMA + HISAAB_SCHEMA + PROMISE_SCHEMA + GALLA_SCHEMA + CLOSING_SCHEMA + LIMIT_SCHEMA \
    + SUPPLIER_SCHEMA

EFFECT_SIGN = {"credit_given": 1, "credit_received": -1, "sale": 0}


IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    """Shop time is India time, also on a server that runs on UTC (Render): 'today' must
    turn over at midnight in the shop, not at 5:30 am."""
    return datetime.now(IST).replace(tzinfo=None)


def _now() -> str:
    return now_ist().isoformat(timespec="seconds")


def connect():
    return dbmod.connect(DB_PATH)


_conn = None
IntegrityError = dbmod.integrity_errors()      # what an append-only violation raises, on either database


def _pg_schema() -> str:
    # pay_links points at customers, so in PostgreSQL it is created after them
    accounts = re.sub(r"CREATE TABLE IF NOT EXISTS pay_links \(.*?\);", "", ACCOUNTS_SCHEMA, flags=re.S)
    pay_links = re.search(r"CREATE TABLE IF NOT EXISTS pay_links \(.*?\);", ACCOUNTS_SCHEMA, flags=re.S).group(0)
    return dbmod.pg_schema(accounts, SCHEMA, pay_links)


def _sync_ids(conn) -> None:
    """PostgreSQL: after rows written with an explicit id (demo shop 1) or a demo reset, the id
    counters continue after the highest id in each table."""
    if not dbmod.is_postgres():
        return
    for t in sorted(dbmod.SERIAL_TABLES):
        conn.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), COALESCE(MAX(id), 0) + 1, false) FROM {t}")
    conn.commit()


def columns(table: str) -> list[str]:
    """Column names of a table, on either database."""
    if dbmod.is_postgres():
        rows = _all("SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
                    (table,))
        return [r[0] for r in rows]
    return [r[1] for r in _all(f"PRAGMA table_info({table})")]


def force_delete(statements: list[str]) -> None:
    """Delete rows from append-only tables, all in one transaction. Only the demo reset (and tests)
    use this; the no-delete rules are lifted for these statements alone and are back right after."""
    with _lock:
        conn = db()
        if dbmod.is_postgres():
            try:
                conn.execute("SET LOCAL kv.allow_delete = 'on'")
                for st in statements:
                    conn.execute(st)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            return
        drops = "".join(f"DROP TRIGGER IF EXISTS {name};\n" for name, op, _t, _m in dbmod._TRIGGER_RE.findall(SCHEMA)
                        if op.upper() == "DELETE")
        conn.executescript("BEGIN;\n" + drops + ";\n".join(statements) + ";\nCOMMIT;\n" + SCHEMA)


def _migrate(conn) -> None:
    """Older SQLite databases: rows from before shop accounts belong to the demo shop,
    and entries from before billing get an empty bill_id. (A PostgreSQL database starts with the full schema.)"""
    if dbmod.is_postgres():
        return
    cols = [r[1] for r in conn.execute("PRAGMA table_info(entries)")]
    if cols and "bill_id" not in cols:
        conn.execute("ALTER TABLE entries ADD COLUMN bill_id INTEGER")
    for table in ("customers", "entries", "products", "bills", "stock_moves"):
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        if cols and "shop_id" not in cols:
            # SQLite refuses ADD COLUMN ... REFERENCES with a non-NULL default while foreign keys are on,
            # so old databases get the column without the REFERENCES clause; every query filters by shop_id.
            conn.execute(f"ALTER TABLE {table} ADD COLUMN shop_id INTEGER NOT NULL DEFAULT 1")
    shop_cols = [r[1] for r in conn.execute("PRAGMA table_info(shops)")]
    if shop_cols and "device_hash" not in shop_cols:
        conn.execute("ALTER TABLE shops ADD COLUMN device_hash TEXT")
    for table in ("customers", "entries", "products", "bills", "stock_moves"):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
            conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_shop ON {table}(shop_id)")
    conn.commit()


# columns added after a database was first made: (table, column, type)
NEW_COLUMNS = (("shops", "gstin", "TEXT"), ("products", "sell_paise", "INTEGER"),
               ("supplier_entries", "invoice_no", "TEXT"), ("suppliers", "gstin", "TEXT"))


def _add_new_columns(conn) -> None:
    """Existing databases (Neon included) get the columns added since they were made."""
    for table, col, typ in NEW_COLUMNS:
        if dbmod.is_postgres():
            conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {'BIGINT' if typ == 'INTEGER' else typ}")
        elif col not in [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    conn.commit()


def ensure_demo_shop(conn) -> None:
    """Shop 1 is the demo shop that judges can open without an OTP. Its UPI ID is a clearly fake one."""
    if conn.execute("SELECT 1 FROM shops WHERE id = ?", (DEMO_SHOP_ID,)).fetchone():
        return
    now = _now()
    conn.execute("""INSERT INTO shops(id, owner_name, mobile, shop_name, lang, email, upi_id, city, is_demo,
                    created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?)""",
                 (DEMO_SHOP_ID, "Demo Owner", "9000000000",
                  os.environ.get("SHOP_NAME", "").strip() or "Apna Kirana Store", "hi", None,
                  "demo.kirana@khatavaani", "Patna", now, now))
    conn.commit()
    _sync_ids(conn)


def new_demo_shop() -> int:
    """A fresh copy of the demo shop for one visitor: same name, owner, fake UPI ID and starting data as shop 1."""
    import secrets
    with _lock:
        conn = db()
        now = _now()
        for _ in range(20):
            mobile = "90" + "".join(secrets.choice("0123456789") for _ in range(8))
            if not conn.execute("SELECT 1 FROM shops WHERE mobile = ?", (mobile,)).fetchone():
                break
        cur = conn.execute("""INSERT INTO shops(owner_name, mobile, shop_name, lang, email, upi_id, city, is_demo,
                        created_at, updated_at) VALUES (?,?,?,?,?,?,?,1,?,?)""",
                           ("Demo Owner", mobile, os.environ.get("SHOP_NAME", "").strip() or "Apna Kirana Store", "hi",
                            None, "demo.kirana@khatavaani", "Patna", now, now))
        conn.commit()
        sid = getattr(cur, "lastrowid", None)
        if not sid:                       # Postgres drivers without lastrowid
            sid = conn.execute("SELECT id FROM shops WHERE mobile = ?", (mobile,)).fetchone()[0]
    reset_demo(int(sid))
    return int(sid)


_db_error: str | None = "not connected yet"


def db_state() -> tuple[bool, str | None]:
    """(connected, last error) without trying to connect - for /api/health."""
    return (_conn is not None, None if _conn is not None else _db_error)


def db():
    global _conn, _db_error
    with _lock:
        if _conn is None:
            try:
                _conn = connect()
            except Exception as e:                   # noqa: BLE001
                _db_error = str(e).splitlines()[0][:300]
                raise
            _db_error = None
            if dbmod.is_postgres():
                _conn.executescript(_pg_schema())
            else:
                _conn.executescript(ACCOUNTS_SCHEMA)
                _conn.executescript(SCHEMA)
            _migrate(_conn)
            _add_new_columns(_conn)
            ensure_demo_shop(_conn)
            if _conn.execute("SELECT COUNT(*) FROM customers WHERE shop_id = ?", (DEMO_SHOP_ID,)).fetchone()[0] == 0:
                seed_demo(_conn, DEMO_SHOP_ID)
            if _conn.execute("SELECT COUNT(*) FROM products WHERE shop_id = ?", (DEMO_SHOP_ID,)).fetchone()[0] == 0:
                seed_catalogue(_conn, DEMO_SHOP_ID)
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


def reset_demo(target_shop: int = DEMO_SHOP_ID) -> None:
    """Start the demo shop's data again. Other shops are never touched.

    Entries are append-only, so the no-delete trigger is lifted only for this one statement on the
    demo shop's rows, inside one transaction, and put straight back."""
    with _lock:
        conn = db()
        row = conn.execute("SELECT is_demo FROM shops WHERE id = ?", (target_shop,)).fetchone()
        if not row or not row[0]:
            raise PermissionError("only the demo shop can be reset")
        s = int(target_shop)
        conn.execute("DELETE FROM pay_links WHERE shop_id = ?", (s,))
        conn.execute("DELETE FROM hisaab_links WHERE shop_id = ?", (s,))
        conn.execute("DELETE FROM app_settings WHERE key LIKE ?", (f"shop:{s}:%",))
        conn.commit()
        # Ledger, bills, stock, promises, customer feedback and galla are append-only: only the demo shop's own
        # rows are deleted, in one transaction, with the no-delete rule lifted for these statements alone.
        force_delete([
            f"DELETE FROM supplier_entries WHERE shop_id = {s}",
            f"DELETE FROM suppliers WHERE shop_id = {s}",
            f"DELETE FROM credit_limits WHERE shop_id = {s}",
            f"DELETE FROM expenses WHERE shop_id = {s}",
            f"DELETE FROM galla_counts WHERE shop_id = {s}",
            f"DELETE FROM day_closings WHERE shop_id = {s}",
            f"DELETE FROM feedback_resolutions WHERE shop_id = {s}",
            f"DELETE FROM entry_feedback WHERE shop_id = {s}",
            f"DELETE FROM promise_cancels WHERE promise_id IN (SELECT id FROM promises WHERE shop_id = {s})",
            f"DELETE FROM promises WHERE shop_id = {s}",
            f"DELETE FROM stock_moves WHERE shop_id = {s}",
            f"DELETE FROM bill_voids WHERE bill_id IN (SELECT id FROM bills WHERE shop_id = {s})",
            f"DELETE FROM bill_lines WHERE bill_id IN (SELECT id FROM bills WHERE shop_id = {s})",
            f"DELETE FROM entries WHERE shop_id = {s}",
            f"DELETE FROM bills WHERE shop_id = {s}",
            f"DELETE FROM products WHERE shop_id = {s}",
            f"DELETE FROM customers WHERE shop_id = {s}",
        ])
        # with no other shop's data left, restart the id counters so demo ids stay 1..n
        tables = ("customers", "entries", "products", "bills", "bill_lines", "stock_moves", "promises",
                  "entry_feedback", "feedback_resolutions")
        if all(not conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in tables):
            if dbmod.is_postgres():
                _sync_ids(conn)
            else:
                conn.execute(f"DELETE FROM sqlite_sequence WHERE name IN ({','.join('?' * len(tables))})", tables)
                conn.commit()
        seed_demo(conn, s)
        seed_catalogue(conn, s)


# ----------------------------------------------------------------- customers
def customer_row(c) -> dict:
    d = dict(c)
    d["balance"] = balance(d["id"])
    d["label"] = label(d)
    return d


def label(c: dict) -> str:
    # no language-specific word here: labels are spoken in every shop language.
    # A customer added without phone or nickname is marked "new" by the screens, in the shop's language.
    return c["name"] + (f" ({c['nickname']})" if c.get("nickname") else "")


def list_customers() -> list[dict]:
    rows = _all("""
        SELECT c.*, COALESCE(SUM(e.effect_paise), 0) AS bal, MAX(e.created_at) AS last_at
        FROM customers c LEFT JOIN entries e ON e.customer_id = c.id
        WHERE c.shop_id = ?
        GROUP BY c.id ORDER BY bal DESC, c.name""", (shop_id(),))
    out = []
    for r in rows:
        d = dict(r)
        d["balance"] = d.pop("bal") / 100
        d["label"] = label(d)
        out.append(d)
    return out


def get_customer(cid: int) -> dict | None:
    r = _one("SELECT * FROM customers WHERE id = ? AND shop_id = ?", (cid, shop_id()))
    return customer_row(r) if r else None


def find_by_phone(phone: str) -> list[dict]:
    return [customer_row(r) for r in _all("SELECT * FROM customers WHERE phone = ? AND shop_id = ?", (phone, shop_id()))]


def create_customer(name: str, nickname: str | None = None, phone: str | None = None,
                    lang: str = "hi", verified: bool = True) -> dict:
    with _lock:
        cur = db().execute(
            "INSERT INTO customers(shop_id, name, nickname, phone, lang, verified, created_at) VALUES (?,?,?,?,?,?,?)",
            (shop_id(), name.strip(), (nickname or "").strip() or None, phone, lang, 1 if verified else 0, _now()))
        db().commit()
        return get_customer(cur.lastrowid)


def update_customer_contact(cid: int, phone: str | None = None, nickname: str | None = None,
                            lang: str | None = None) -> dict | None:
    """Contact details are not ledger data, so they may be edited."""
    c = get_customer(cid)
    if not c:
        return None
    with _lock:
        db().execute("UPDATE customers SET phone = ?, nickname = ?, lang = ?, verified = ? WHERE id = ? AND shop_id = ?",
                     (phone if phone is not None else c["phone"],
                      nickname if nickname is not None else c["nickname"],
                      lang or c["lang"], 1 if (phone or nickname) else c["verified"], cid, shop_id()))
        db().commit()
    return get_customer(cid)


def match_keys(c: dict) -> list[str]:
    keys = [phonetic_key(c["name"])]
    if c.get("nickname"):
        keys.append(phonetic_key(f"{c['name']} {c['nickname']}"))
    return keys


# ----------------------------------------------------------------- balances
def balance(cid: int) -> float:
    r = _one("SELECT COALESCE(SUM(effect_paise),0) FROM entries WHERE customer_id = ? AND shop_id = ?",
             (cid, shop_id()))
    return r[0] / 100


def summary() -> dict:
    custs = list_customers()
    owing = [c for c in custs if c["balance"] > 0]
    today = now_ist().date().isoformat()
    rows = _all("""SELECT type, COALESCE(SUM(amount_paise),0) AS s, COUNT(*) AS n FROM entries
                           WHERE shop_id = ? AND substr(created_at,1,10) = ? AND id NOT IN
                             (SELECT reverses_id FROM entries WHERE reverses_id IS NOT NULL)
                           AND type != 'reversal' GROUP BY type""", (shop_id(), today))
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
    if customer_id is not None and not get_customer(customer_id):
        raise ValueError("no such customer in this shop")
    with _lock:
        cur = db().execute(
            """INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item, quantity, unit,
               language, transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (shop_id(), customer_id, type_, paise, EFFECT_SIGN[type_] * paise, item, quantity, unit, language,
             transcript, source, _now()))
        db().commit()
        return get_entry(cur.lastrowid)


def add_batch(lines: list[dict], language: str | None = None, transcript: str | None = None,
              source: str = "voice") -> list[dict]:
    """Several entries said in one sentence, saved together: all of them or none.
    Each line: {type, amount, customer_id | new_name}. A new name becomes an unverified customer
    (the shopkeeper can add the phone later), exactly as a bill on a new name does."""
    for ln in lines:
        if ln["type"] not in EFFECT_SIGN or ln["type"] == "sale":
            raise ValueError("batch lines are udhaar or jama")
        if int(round(float(ln["amount"]) * 100)) <= 0:
            raise ValueError("amount must be positive")
        if ln.get("customer_id") is None and not (ln.get("new_name") or "").strip():
            raise ValueError("every line needs a customer")
        if ln.get("customer_id") is not None and not get_customer(ln["customer_id"]):
            raise ValueError("no such customer in this shop")
    ids = []
    with _lock:
        conn = db()
        try:
            new_ids: dict[str, int] = {}
            for ln in lines:
                cid = ln.get("customer_id")
                if cid is None:
                    nick = (ln.get("new_nick") or "").strip() or None
                    key = (ln["new_name"].strip() + " " + (nick or "")).strip().lower()
                    if key not in new_ids:      # the same new name twice in one sentence is one customer
                        cur = conn.execute("INSERT INTO customers(shop_id, name, nickname, phone, lang, verified, created_at) "
                                           "VALUES (?,?,?,?,?,?,?)", (shop_id(), ln["new_name"].strip(), nick, None,
                                                                      language or "hi", 0, _now()))
                        new_ids[key] = cur.lastrowid
                    cid = new_ids[key]
                paise = int(round(float(ln["amount"]) * 100))
                cur = conn.execute(
                    """INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item, quantity, unit,
                       language, transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (shop_id(), cid, ln["type"], paise, EFFECT_SIGN[ln["type"]] * paise, ln.get("item"),
                     ln.get("quantity"), ln.get("unit"), language, transcript, source, _now()))
                ids.append(cur.lastrowid)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return [get_entry(i) for i in ids]


def get_entry(eid: int) -> dict | None:
    r = _one("""SELECT e.*, c.name AS customer_name, c.nickname AS customer_nickname,
                (SELECT r.id FROM entries r WHERE r.reverses_id = e.id) AS reversed_by
                FROM entries e LEFT JOIN customers c ON c.id = e.customer_id WHERE e.id = ? AND e.shop_id = ?""",
             (eid, shop_id()))
    return _entry_dict(r) if r else None


def _entry_dict(r) -> dict:
    d = dict(r)
    d["amount"] = d["amount_paise"] / 100
    d["effect"] = d["effect_paise"] / 100
    return d


def list_entries(customer_id: int | None = None, limit: int = 100) -> list[dict]:
    q = """SELECT e.*, c.name AS customer_name, c.nickname AS customer_nickname,
           (SELECT r.id FROM entries r WHERE r.reverses_id = e.id) AS reversed_by
           FROM entries e LEFT JOIN customers c ON c.id = e.customer_id WHERE e.shop_id = ?"""
    args: tuple = (shop_id(),)
    if customer_id is not None:
        q += " AND e.customer_id = ?"
        args += (customer_id,)
    q += " ORDER BY e.id DESC LIMIT ?"
    return [_entry_dict(r) for r in _all(q, args + (limit,))]


def last_reversible_entry() -> dict | None:
    """Latest confirmed entry that is not itself a reversal and not already reversed."""
    r = _one("""SELECT id FROM entries e WHERE shop_id = ? AND type != 'reversal'
                AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)
                ORDER BY id DESC LIMIT 1""", (shop_id(),))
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
            """INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item, quantity, unit,
               language, transcript, source, reverses_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (shop_id(), orig["customer_id"], "reversal", orig["amount_paise"], -orig["effect_paise"], orig["item"],
             orig["quantity"], orig["unit"], language, transcript, "undo", eid, _now()))
        _reverse_moves("entry_id", eid)
        db().commit()
        return get_entry(cur.lastrowid)


# ----------------------------------------------------------------- catalogue & stock
PACK_UNITS = ("packet", "piece", "bottle")
LOOSE_UNITS = ("kg", "l")


def _product_dict(r) -> dict:
    d = dict(r)
    d["stock"] = round(d.pop("stock_qty", 0) or 0, 3)
    # a product from the starter list that was never counted has no known stock: no low-stock alarms for it
    d["counted"] = bool(d.pop("move_count", 1))
    d["loose"] = d["unit"] in LOOSE_UNITS
    d["label"] = product_label(d)
    d["low"] = d["counted"] and d["stock"] <= d["low_stock"]
    # selling price a unit: the one saved for the item, else what it was last billed at; None if never priced
    last = d.pop("last_each_paise", None)
    sp = d.get("sell_paise")
    d["price"] = round(sp / 100, 2) if sp else (round(last / 100, 2) if last else None)
    lc = d.pop("last_cost_paise", None)
    d["last_cost"] = round(lc / 100, 2) if lc else None      # what one cost when it was last bought
    # stock valuation, weighted average cost: everything bought with a cost ÷ how much of it was bought
    bp, bq = d.pop("bought_paise", None), d.pop("bought_qty", None)
    d["avg_cost"] = round(bp / bq / 100, 2) if bp and bq else None
    d["value"] = round(max(d["stock"], 0) * bp / bq / 100, 2) if bp and bq and d["counted"] else None
    return d


def product_label(p: dict) -> str:
    """'Tata Salt 1 kg', 'Cheeni (loose)'."""
    if p.get("size"):
        return f"{p['name']} {p['size']:g} {'L' if p['size_unit'] == 'l' else p['size_unit']}"
    return p["name"] + (" (loose)" if p["unit"] in LOOSE_UNITS else "")


_PRODUCT_Q = """SELECT p.*, COALESCE((SELECT SUM(m.qty) FROM stock_moves m WHERE m.product_id = p.id), 0) AS stock_qty,
                (SELECT COUNT(*) FROM stock_moves m WHERE m.product_id = p.id AND m.kind IN ('purchase', 'adjust')) AS move_count,
                (SELECT l.line_paise / l.qty FROM bill_lines l JOIN bills b ON b.id = l.bill_id
                  WHERE l.product_id = p.id AND l.qty > 0
                    AND NOT EXISTS (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id)
                  ORDER BY l.id DESC LIMIT 1) AS last_each_paise,
                (SELECT m.cost_paise / m.qty FROM stock_moves m WHERE m.product_id = p.id AND m.kind = 'purchase'
                  AND m.cost_paise > 0 AND m.qty > 0 ORDER BY m.id DESC LIMIT 1) AS last_cost_paise,
                (SELECT SUM(m.cost_paise) FROM stock_moves m WHERE m.product_id = p.id AND m.kind = 'purchase'
                  AND m.cost_paise > 0 AND m.qty > 0
                  AND NOT EXISTS (SELECT 1 FROM stock_moves r WHERE r.reverses_id = m.id)) AS bought_paise,
                (SELECT SUM(m.qty) FROM stock_moves m WHERE m.product_id = p.id AND m.kind = 'purchase'
                  AND m.cost_paise > 0 AND m.qty > 0
                  AND NOT EXISTS (SELECT 1 FROM stock_moves r WHERE r.reverses_id = m.id)) AS bought_qty
                FROM products p WHERE p.shop_id = ?"""


def list_products(include_inactive: bool = False) -> list[dict]:
    q = _PRODUCT_Q + ("" if include_inactive else " AND p.active = 1") + " ORDER BY p.category, p.name, p.size"
    return [_product_dict(r) for r in _all(q, (shop_id(),))]


def get_product(pid: int) -> dict | None:
    r = _one(_PRODUCT_Q + " AND p.id = ?", (shop_id(), pid))
    return _product_dict(r) if r else None


def stock_of(pid: int) -> float:
    r = _one("SELECT COALESCE(SUM(qty),0) FROM stock_moves WHERE product_id = ? AND shop_id = ?", (pid, shop_id()))
    return round(r[0], 3)


def _check_product(category: str, name: str, unit: str) -> None:
    if not (category or "").strip() or not (name or "").strip():
        raise ValueError("product needs a name and a category")
    if unit not in PACK_UNITS + LOOSE_UNITS:
        raise ValueError("unit must be packet, piece, bottle, kg or l")


def create_product(category: str, name: str, unit: str, brand: str | None = None,
                   size: float | None = None, size_unit: str | None = None, low_stock: float = 5,
                   aliases: str | None = None, opening_stock: float = 0, cost: float | None = None,
                   price: float | None = None) -> dict:
    _check_product(category, name, unit)
    with _lock:
        cur = db().execute(
            """INSERT INTO products(shop_id, category, brand, name, size, size_unit, unit, low_stock, aliases,
               active, sell_paise, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,1,?,?,?)""",
            (shop_id(), category.strip().lower(), (brand or "").strip() or None, name.strip(), size or None,
             size_unit if size else None, unit, low_stock, (aliases or "").strip() or None,
             _paise(price), _now(), _now()))
        pid = cur.lastrowid
        if opening_stock:
            _insert_move(pid, opening_stock, "purchase", cost_paise=_paise(cost), note="opening stock")
        db().commit()
    return get_product(pid)


def update_product(pid: int, **fields) -> dict | None:
    """Price, name, alert level and spoken names are shop settings, not history, so they may change.
    Stock itself only changes through stock moves."""
    p = get_product(pid)
    if not p:
        return None
    allowed = {"category", "brand", "name", "size", "size_unit", "unit", "low_stock", "aliases", "active"}
    sets, args = [], []
    for k, v in fields.items():
        if v is None:
            continue
        if k in allowed:
            sets.append(f"{k} = ?"); args.append(v)
        elif k == "price":                                  # 0 clears it: the last billed price is used again
            sets.append("sell_paise = ?"); args.append(_paise(v))
    if fields.get("unit") in LOOSE_UNITS:
        sets.append("size = NULL, size_unit = NULL")     # loose goods have no pack size
    if sets:
        merged = dict(p, **{k: v for k, v in fields.items() if v is not None and k != "price"})
        _check_product(merged["category"], merged["name"], merged["unit"])
        with _lock:
            db().execute(f"UPDATE products SET {', '.join(sets)}, updated_at = ? WHERE id = ? AND shop_id = ?",
                         (*args, _now(), pid, shop_id()))
            db().commit()
    return get_product(pid)


def _paise(v: float | None) -> int | None:
    return int(round(float(v) * 100)) if v else None


def _insert_move(pid: int, qty: float, kind: str, bill_id: int | None = None, entry_id: int | None = None,
                 cost_paise: int | None = None, note: str | None = None, reverses_id: int | None = None) -> int:
    cur = db().execute(
        """INSERT INTO stock_moves(shop_id, product_id, qty, kind, bill_id, entry_id, cost_paise, note, reverses_id,
           created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""", (shop_id(), pid, qty, kind, bill_id, entry_id, cost_paise, note, reverses_id, _now()))
    return cur.lastrowid


def _reverse_moves(col: str, val: int) -> None:
    """Write opposite stock moves for every unreversed move of a bill / entry (caller holds the lock)."""
    rows = db().execute(f"""SELECT * FROM stock_moves m WHERE m.{col} = ? AND m.shop_id = ? AND m.kind != 'reversal'
                            AND NOT EXISTS (SELECT 1 FROM stock_moves r WHERE r.reverses_id = m.id)""",
                        (val, shop_id())).fetchall()
    for m in rows:
        _insert_move(m["product_id"], -m["qty"], "reversal", bill_id=m["bill_id"], entry_id=m["entry_id"],
                     note="undo", reverses_id=m["id"])


def add_stock(pid: int, qty: float, cost: float | None = None, note: str | None = None, kind: str = "purchase") -> dict:
    """Goods arrived (qty > 0) or a count correction (kind='adjust', qty may be negative)."""
    if not get_product(pid):
        raise ValueError("no such product")
    if not qty or (kind == "purchase" and qty <= 0):
        raise ValueError("quantity must be positive")
    with _lock:
        mid = _insert_move(pid, float(qty), kind, cost_paise=_paise(cost), note=note)
        db().commit()
    if kind == "purchase":
        from . import kharid
        kharid.arrived(pid)                 # goods came in: ticked on the shopping list
    return {"move_id": mid, "product": get_product(pid)}


def stock_value() -> dict:
    """What the stock on the shelf is worth at cost (weighted average method), and which items have no
    purchase cost yet, so they cannot be valued."""
    ps = list_products()
    valued = [p for p in ps if p["value"] is not None]
    return {"method": "weighted_average", "value": round(sum(p["value"] for p in valued), 2),
            "items_valued": len(valued),
            "items_without_cost": [p["label"] for p in ps if p["avg_cost"] is None and p["counted"] and p["stock"] > 0]}


def undo_stock_move(mid: int) -> dict:
    """A wrong stock entry ('20 came', it was 12) is taken back with an opposite move; the record stays.
    Only goods-in and count corrections: a sale is undone by cancelling its bill or entry."""
    r = _one("SELECT * FROM stock_moves WHERE id = ? AND shop_id = ?", (mid, shop_id()))
    if not r:
        raise KeyError("no such stock entry")
    if r["kind"] not in ("purchase", "adjust") or r["bill_id"] or r["entry_id"]:
        raise ValueError("only goods-in and corrections can be undone here")
    if _one("SELECT 1 FROM stock_moves WHERE reverses_id = ?", (mid,)):
        raise ValueError("already undone")
    with _lock:
        _insert_move(r["product_id"], -r["qty"], "reversal", note="undo", reverses_id=mid)
        db().commit()
    return get_product(r["product_id"])


DAMAGE_REASONS = ("spoiled", "expired", "broken", "rats")


def record_damage(pid: int, qty: float, reason: str = "spoiled", said: str | None = None) -> dict:
    """Goods lost (spoiled, expired, broken, eaten by rats): a stock correction with the reason kept in the note
    as 'damage:<reason>|<what was said>'. It is not a sale and not an expense."""
    if reason not in DAMAGE_REASONS:
        reason = "spoiled"
    if not qty or qty <= 0:
        raise ValueError("quantity must be positive")
    return add_stock(pid, -abs(float(qty)), kind="adjust", note=f"damage:{reason}|{(said or '')[:180]}")


def move_reason(note: str | None) -> str | None:
    """'damage:expired|...' -> 'expired'; 'count' -> 'count'; anything else -> None"""
    if not note:
        return None
    if note.startswith("damage:"):
        r = note[7:].split("|", 1)[0]
        return r if r in DAMAGE_REASONS else "spoiled"
    return "count" if note == "count" else None


def sell_for_entry(pid: int, qty: float, entry_id: int) -> None:
    """A khata entry for a catalogue item also takes the goods out of stock."""
    if not get_product(pid):
        raise ValueError("no such product")
    with _lock:
        _insert_move(pid, -abs(qty), "sale", entry_id=entry_id)
        db().commit()


def stock_moves(pid: int | None = None, limit: int = 100) -> list[dict]:
    """Newest first. For one product each move also carries 'after' (stock right after it), 'reason' (for a
    correction: spoiled / expired / broken / rats / count) and 'undone' (a later move reversed it)."""
    q = ("SELECT m.*, p.name AS product_name, (SELECT r.id FROM stock_moves r WHERE r.reverses_id = m.id) AS undone_by"
         " FROM stock_moves m JOIN products p ON p.id = m.product_id WHERE m.shop_id = ?")
    args: tuple = (shop_id(),)
    if pid is not None:
        q += " AND m.product_id = ?"
        args += (pid,)
    rows = [dict(r) for r in _all(q + " ORDER BY m.id DESC LIMIT ?", args + (limit,))]
    if pid is not None:
        running = stock_of(pid)
        for r in rows:                      # walk back from today's stock
            r["after"] = round(running, 3)
            running -= r["qty"]
    for r in rows:
        r["reason"] = move_reason(r.get("note"))
        r["cost"] = r["cost_paise"] / 100 if r.get("cost_paise") else None
        r["undone"] = bool(r.pop("undone_by", None))
    return rows


# ----------------------------------------------------------------- bills
def save_bill(lines: list[dict], paid: float, method: str | None, customer_id: int | None = None,
              language: str | None = None, transcript: str | None = None, source: str = "voice") -> dict:
    """One sale with many items, saved together.

    lines: [{product_id|None, name, qty, unit, amount}]   amount = the price the shopkeeper said
    paid:  what the customer paid now (cash or UPI). The rest goes to the customer's khata as udhaar.
    Writes the bill, its lines, a stock move per catalogue line, a `sale` entry for the money received
    and a `credit_given` entry for the unpaid part, all in one transaction."""
    if not lines:
        raise ValueError("bill has no items")
    if any(l.get("amount") is None for l in lines):
        raise ValueError("every line needs a price")
    total = sum(int(round(float(l["amount"]) * 100)) for l in lines)
    paid_p = int(round(float(paid or 0) * 100))
    if total <= 0 or any(float(l["amount"]) <= 0 for l in lines):
        raise ValueError("every line needs a positive amount")
    if paid_p < 0 or paid_p > total:
        raise ValueError("paid must be between 0 and the bill total")
    due = total - paid_p
    if due and customer_id is None:
        raise ValueError("udhaar needs a customer")
    if paid_p and method not in ("cash", "upi"):
        raise ValueError("method must be cash or upi")
    mode = (method if not due else ("udhaar" if not paid_p else "part"))
    if customer_id is not None and not get_customer(customer_id):
        raise ValueError("no such customer in this shop")
    if any(l.get("product_id") and not get_product(l["product_id"]) for l in lines):
        raise ValueError("no such product in this shop")
    sid = shop_id()
    with _lock:
        conn = db()
        try:
            cur = conn.execute("""INSERT INTO bills(shop_id, customer_id, total_paise, paid_paise, method, mode,
                                  language, transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                               (sid, customer_id, total, paid_p, method if paid_p else None, mode, language, transcript,
                                source, _now()))
            bid = cur.lastrowid
            for l in lines:
                lp = int(round(float(l["amount"]) * 100))
                conn.execute("""INSERT INTO bill_lines(bill_id, product_id, name, qty, unit, line_paise)
                                VALUES (?,?,?,?,?,?)""", (bid, l.get("product_id"), l["name"], l.get("qty"), l.get("unit"), lp))
                if l.get("product_id") and l.get("qty"):
                    _insert_move(l["product_id"], -float(l["qty"]), "sale", bill_id=bid)
                    # the price just billed is the item's price from now on: nothing to update by hand
                    conn.execute("UPDATE products SET sell_paise = ? WHERE id = ? AND shop_id = ?",
                                 (int(round(lp / float(l["qty"]))), l["product_id"], sid))
            label = f"Bill #{bill_no(bid, conn)}"
            n_items = len(lines)
            item = f"{label} · {n_items} item" + ("s" if n_items > 1 else "")
            if paid_p:
                conn.execute("""INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item,
                                language, transcript, source, created_at, bill_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                             (sid, customer_id, "sale", paid_p, 0, item + (" · UPI" if method == "upi" else ""), language,
                              transcript, "bill", _now(), bid))
            if due:
                conn.execute("""INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item,
                                language, transcript, source, created_at, bill_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                             (sid, customer_id, "credit_given", due, due, item, language, transcript, "bill", _now(), bid))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_bill(bid)


def bill_no(bid: int, conn=None) -> int:
    """The shop's own bill number: 1 for its first bill, 2 for the next ... (bill ids count across all shops)."""
    q = "SELECT COUNT(*) FROM bills WHERE shop_id = ? AND id <= ?"
    if conn is not None:
        return conn.execute(q, (shop_id(), bid)).fetchone()[0]
    return _one(q, (shop_id(), bid))[0]


def get_bill(bid: int) -> dict | None:
    r = _one("""SELECT b.*, c.name AS customer_name, c.nickname AS customer_nickname, c.phone AS customer_phone,
                (SELECT v.created_at FROM bill_voids v WHERE v.bill_id = b.id) AS voided_at
                FROM bills b LEFT JOIN customers c ON c.id = b.customer_id WHERE b.id = ? AND b.shop_id = ?""",
             (bid, shop_id()))
    if not r:
        return None
    d = dict(r)
    d["no"] = bill_no(bid)
    d["total"], d["paid"] = d.pop("total_paise") / 100, d.pop("paid_paise") / 100
    d["due"] = round(d["total"] - d["paid"], 2)
    d["lines"] = []
    for l in _all("SELECT * FROM bill_lines WHERE bill_id = ? ORDER BY id", (bid,)):
        x = dict(l)
        x["amount"] = x.pop("line_paise") / 100
        d["lines"].append(x)
    if d.get("customer_id"):
        d["customer_label"] = label({"name": d["customer_name"], "nickname": d["customer_nickname"], "verified": 1})
    return d


def list_bills(limit: int = 50, today_only: bool = False) -> list[dict]:
    q = "SELECT id FROM bills WHERE shop_id = ?"
    args: tuple = (shop_id(),)
    if today_only:
        q += " AND substr(created_at,1,10) = ?"
        args += (now_ist().date().isoformat(),)
    return [get_bill(r[0]) for r in _all(q + " ORDER BY id DESC LIMIT ?", args + (limit,))]


def void_bill(bid: int, transcript: str | None = None, language: str | None = None) -> dict:
    """Cancel a whole bill: reversal entries for its money, stock goes back on the shelf. Nothing is deleted."""
    b = get_bill(bid)
    if not b:
        raise ValueError("no such bill")
    if b["voided_at"]:
        raise ValueError("bill already cancelled")
    with _lock:
        conn = db()
        try:
            conn.execute("INSERT INTO bill_voids(bill_id, created_at) VALUES (?,?)", (bid, _now()))
            for e in conn.execute("""SELECT * FROM entries e WHERE bill_id = ? AND shop_id = ? AND type != 'reversal'
                                     AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)""",
                                  (bid, shop_id())).fetchall():
                conn.execute("""INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item,
                                quantity, unit, language, transcript, source, reverses_id, created_at, bill_id)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                             (shop_id(), e["customer_id"], "reversal", e["amount_paise"], -e["effect_paise"], e["item"],
                              e["quantity"], e["unit"], language, transcript, "undo", e["id"], _now(), bid))
            _reverse_moves("bill_id", bid)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_bill(bid)


def sales_today() -> dict:
    """Today's takings split by how the money came: cash, UPI, udhaar (bills + plain cash sales)."""
    today = now_ist().date().isoformat()
    rows = _all("""SELECT b.* FROM bills b WHERE b.shop_id = ? AND substr(b.created_at,1,10) = ?
                   AND NOT EXISTS (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id)""", (shop_id(), today))
    out = {"bills": len(rows), "cash": 0.0, "upi": 0.0, "udhaar": 0.0, "total": 0.0}
    for b in rows:
        paid, due = b["paid_paise"] / 100, (b["total_paise"] - b["paid_paise"]) / 100
        out["total"] += b["total_paise"] / 100
        out[b["method"] or "cash"] += paid
        out["udhaar"] += due
    loose = _one("""SELECT COALESCE(SUM(amount_paise),0) FROM entries e WHERE shop_id = ? AND type = 'sale'
                    AND bill_id IS NULL AND substr(created_at,1,10) = ?
                    AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)""", (shop_id(), today))[0] / 100
    out["cash"] += loose
    out["total"] += loose
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in out.items()}


# ----------------------------------------------------------------- demo data
def seed_demo(conn, target_shop: int = DEMO_SHOP_ID) -> None:
    """Five customers incl. two people both called Anu and a similar name (Anup)."""
    now = now_ist()
    people = [
        ("Anu", "tailor", "9000000001", "hi"),
        ("Anu", "mandir gali", None, "hi"),
        ("Anup", None, "9000000003", "hi"),
        ("Ramesh", "chai stall", "9000000004", "hi"),
        ("Lakshmi", None, "9000000005", "ta"),
    ]
    ids = []
    for i, (name, nick, phone, lang) in enumerate(people):
        cur = conn.execute("INSERT INTO customers(shop_id,name,nickname,phone,lang,verified,created_at) VALUES (?,?,?,?,?,1,?)",
                           (target_shop, name, nick, phone, lang, (now - timedelta(days=60 - i)).isoformat(timespec="seconds")))
        ids.append(cur.lastrowid)
    history = [  # (customer index, type, rupees, item, qty, unit, days ago)
        # older, fully paid udhaar: gives Ramesh a usual range for the unusual-amount guard
        (3, "credit_given", 150, "doodh", 3, "l", 45),
        (3, "credit_received", 150, None, None, None, 41),
        (3, "credit_given", 250, "saaman", None, None, 36),
        (3, "credit_received", 250, None, None, None, 31),
        (3, "credit_given", 120, "biscuit", 4, "packet", 24),
        (3, "credit_received", 120, None, None, None, 20),
        (0, "credit_given", 180, "chawal", 2, "kg", 9),
        (0, "credit_given", 50, "doodh", 1, "l", 4),
        (1, "credit_given", 120, "aata", 3, "kg", 6),
        (2, "credit_given", 600, "saaman", None, None, 12),
        (2, "credit_received", 150, None, None, None, 5),
        (3, "credit_given", 700, "cheeni", 10, "kg", 15),
        (3, "credit_given", 200, "chai patti", 1, "packet", 3),
        (4, "credit_given", 410, "arisi", 5, "kg", 34),   # 30+ days unpaid: the firmest reminder
        (4, "credit_received", 100, None, None, None, 2),
        (None, "sale", 90, "sabun", 3, "piece", 1),
    ]
    for ci, t, rs, item, qty, unit, ago in history:
        paise = rs * 100
        conn.execute("""INSERT INTO entries(shop_id,customer_id,type,amount_paise,effect_paise,item,quantity,unit,
                        language,transcript,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (target_shop, ids[ci] if ci is not None else None, t, paise, EFFECT_SIGN[t] * paise, item, qty, unit, "hi",
                      None, "seed", (now - timedelta(days=ago)).isoformat(timespec="seconds")))
    # promises (vaade): Ramesh kept two earlier ones and promised to clear his ₹900 today;
    # Anup promised ₹450 by two days ago and has not paid
    promises = [  # (customer index, rupees, due days from today, made days ago, balance then)
        (3, 250, -31, 35, 250),
        (3, 120, -20, 23, 120),
        (2, 450, -2, 4, 450),
        (3, 900, 0, 2, 900),
    ]
    for ci, rs, due, ago, bal in promises:
        conn.execute("""INSERT INTO promises(shop_id, customer_id, amount_paise, due_date, balance_paise, language,
                        transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                     (target_shop, ids[ci], rs * 100, (now + timedelta(days=due)).date().isoformat(), bal * 100, "hi",
                      None, "seed", (now - timedelta(days=ago)).isoformat(timespec="seconds")))
    conn.commit()


CATALOGUE = [
    # category, brand, name, size, size_unit, unit, stock, low alert, aliases  (no prices: they are spoken)
    ("salt", "Tata", "Tata Salt", 1, "kg", "packet", 24, 6, "tata namak टाटा"),
    ("salt", "Annapurna", "Annapurna Salt", 1, "kg", "packet", 12, 6, "annapurna namak"),
    ("atta", "Aashirvaad", "Aashirvaad Atta", 5, "kg", "packet", 8, 3, "ashirwad ashirvad aashirwad आशीर्वाद"),
    ("oil", "Fortune", "Fortune Sunflower Oil", 1, "l", "packet", 10, 4, "fortune tel sunflower फॉर्च्यून"),
    ("milk", "Amul", "Amul Taaza", 500, "ml", "packet", 20, 8, "amul doodh taaza अमूल"),
    ("biscuit", "Parle", "Parle-G", None, None, "packet", 40, 10, "parle parleg पारले"),
    ("noodles", "Maggi", "Maggi Noodles", 70, "g", "packet", 4, 10, "maggi मैगी"),
    ("detergent", "Surf Excel", "Surf Excel", 1, "kg", "packet", 6, 3, "surf sarf excel सर्फ"),
    ("soap", "Lux", "Lux Soap", 100, "g", "piece", 15, 5, "lux लक्स"),
    ("tea", "Red Label", "Red Label Tea", 250, "g", "packet", 6, 3, "red label redlabel brooke bond रेड लेबल"),
    ("sugar", None, "Cheeni", None, None, "kg", 50, 10, ""),
    ("rice", None, "Chawal", None, None, "kg", 40, 10, ""),
    ("dal", None, "Toor Dal", None, None, "kg", 15, 5, "arhar tuvar toor"),
]


def seed_starter(target_shop: int) -> int:
    """A new shop starts with the common items of the demo list, so billing by voice works on day one.
    No stock is recorded: the first 'aaya' or count sets it, and no low-stock alarms come before that."""
    now = _now()
    with _lock:
        conn = db()
        if conn.execute("SELECT 1 FROM products WHERE shop_id = ? LIMIT 1", (target_shop,)).fetchone():
            return 0
        for cat, brand, name, size, su, unit, _stock, low, aliases in CATALOGUE:
            conn.execute("""INSERT INTO products(shop_id, category, brand, name, size, size_unit, unit, low_stock,
                            aliases, active, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,1,?,?)""",
                         (target_shop, cat, brand, name, size, su, unit, low, aliases or None, now, now))
        conn.commit()
    return len(CATALOGUE)


def seed_catalogue(conn, target_shop: int = DEMO_SHOP_ID) -> None:
    """A small demo shop: branded packs (two brands of salt) and loose goods sold by the kilo."""
    now = (now_ist() - timedelta(days=20)).isoformat(timespec="seconds")
    pids = {}
    for cat, brand, name, size, su, unit, stock, low, aliases in CATALOGUE:
        cur = conn.execute("""INSERT INTO products(shop_id, category, brand, name, size, size_unit, unit, low_stock,
                              aliases, active, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,1,?,?)""",
                           (target_shop, cat, brand, name, size, su, unit, low, aliases or None, now, now))
        pids[name] = cur.lastrowid
        # opening stock 20 days ago covers last week's sales, so today's stock is the CATALOGUE figure;
        # bought at a cost, so every item shows its cost and the shop's stock value is complete
        week = sum(DEMO_WEEK.get(name, (0, ()))[1])
        cost, sell = DEMO_PRICES.get(name, (None, None))
        conn.execute("""INSERT INTO stock_moves(shop_id, product_id, qty, kind, cost_paise, note, created_at)
                        VALUES (?,?,?,?,?,?,?)""", (target_shop, cur.lastrowid, stock + week, "purchase",
                                                    int(cost * 100 * (stock + week)) if cost else None,
                                                    "opening stock", now))
        if sell:
            conn.execute("UPDATE products SET sell_paise = ? WHERE id = ?", (int(sell * 100), cur.lastrowid))
    # last week's cash sales, one bill a day: they feed "kal kya lana hai?" and "is hafte kya bika?"
    for ago in range(7, 0, -1):
        when = (now_ist() - timedelta(days=ago)).replace(hour=18, minute=30, second=0).isoformat(timespec="seconds")
        lines = [(name, price, qtys[7 - ago]) for name, (price, qtys) in DEMO_WEEK.items() if qtys[7 - ago]]
        total = sum(price * q for _n, price, q in lines) * 100
        bid = conn.execute("""INSERT INTO bills(shop_id, customer_id, total_paise, paid_paise, method, mode, language,
                              transcript, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                           (target_shop, None, total, total, "cash", "cash", "hi", None, "seed", when)).lastrowid
        for name, price, q in lines:
            unit = next(c[5] for c in CATALOGUE if c[2] == name)
            conn.execute("""INSERT INTO bill_lines(bill_id, product_id, name, qty, unit, line_paise)
                            VALUES (?,?,?,?,?,?)""", (bid, pids[name], name, q, unit, price * q * 100))
            conn.execute("""INSERT INTO stock_moves(shop_id, product_id, qty, kind, bill_id, note, created_at)
                            VALUES (?,?,?,?,?,?,?)""", (target_shop, pids[name], -q, "sale", bid, None, when))
        conn.execute("""INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, item, language,
                        transcript, source, created_at, bill_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                     (target_shop, None, "sale", total, 0, f"Bill #{bid} · {len(lines)} items", "hi", None, "bill", when, bid))
    conn.commit()
    from . import supplier                  # two wholesalers with open bills
    supplier.seed_demo(conn, target_shop)


# the demo shop's last 7 days of sales: price a unit, and how many each day (oldest first)
# demo shop: (cost a unit, selling price a unit) in rupees
DEMO_PRICES = {
    "Tata Salt": (24, 28), "Annapurna Salt": (22, 26), "Aashirvaad Atta": (230, 260), "Fortune Sunflower Oil": (145, 165),
    "Amul Taaza": (24, 27), "Parle-G": (8, 10), "Maggi Noodles": (12, 14), "Surf Excel": (110, 125), "Lux Soap": (32, 38),
    "Red Label Tea": (120, 140), "Cheeni": (40, 45), "Chawal": (45, 55), "Toor Dal": (140, 160),
}

DEMO_WEEK = {
    "Maggi Noodles": (14, (2, 3, 2, 3, 2, 3, 3)),
    "Amul Taaza": (27, (4, 4, 4, 4, 4, 4, 4)),
    "Fortune Sunflower Oil": (165, (2, 2, 2, 2, 2, 2, 2)),
    "Toor Dal": (160, (3, 3, 3, 3, 3, 3, 3)),
    "Parle-G": (10, (3, 3, 3, 3, 3, 3, 3)),
    "Tata Salt": (28, (1, 1, 1, 1, 1, 1, 1)),
    "Cheeni": (45, (3, 3, 3, 3, 3, 3, 3)),
}
