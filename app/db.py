"""Database connection: SQLite (default) or PostgreSQL (when DATABASE_URL is set).

The app talks to one connection object with the sqlite3 interface (execute / commit / rollback,
rows readable by column name or position, cursor.lastrowid). For PostgreSQL this module wraps
psycopg so the same SQL runs unchanged:

  * '?' placeholders become '%s'; INSERTs into tables with an id return it as lastrowid.
  * Transactions behave like Python's sqlite3: one opens at the first write and ends at commit().
    Reads outside a write run on their own, so the connection is never left idle in a transaction.
  * A statement that fails rolls its transaction back, like SQLite, so the next one can run.
  * A dropped connection (Neon and Render close idle ones) is reopened once, outside a transaction.
  * SUM() results come back as int / float, not Decimal.

The schema is the SQLite schema translated (types, autoincrement), and the append-only rules are
PostgreSQL triggers. Deleting from an append-only table is possible only inside force_delete(),
which the demo reset uses for the demo shop's rows.
"""
from __future__ import annotations

import os
import re
import sqlite3
from decimal import Decimal

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()


def is_postgres() -> bool:
    return DATABASE_URL.startswith(("postgres://", "postgresql://"))


# ----------------------------------------------------------------- rows
class Row(tuple):
    """A row like sqlite3.Row: r[0], r["name"], dict(r), r.keys()."""

    def __new__(cls, values, names):
        obj = super().__new__(cls, values)
        obj._names = names
        obj._index = {n: i for i, n in enumerate(names)}
        return obj

    def __getitem__(self, k):
        if isinstance(k, str):
            return tuple.__getitem__(self, self._index[k])
        return tuple.__getitem__(self, k)

    def keys(self):
        return list(self._names)


def _plain(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


# ----------------------------------------------------------------- PostgreSQL
_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+(\w+)", re.I)
SERIAL_TABLES = {"shops", "customers", "entries", "products", "bills", "bill_lines", "stock_moves", "promises",
                 "entry_feedback", "feedback_resolutions", "expenses", "galla_counts", "day_closings",
                 "credit_limits", "suppliers", "supplier_entries"}


def _pg_sql(sql: str) -> str:
    return sql.replace("%", "%%").replace("?", "%s")


class PgCursor:
    def __init__(self, cur, lastrowid=None):
        self._cur, self.lastrowid = cur, lastrowid

    def _rows(self, rows):
        names = [d.name for d in self._cur.description] if self._cur.description else []
        return [Row(tuple(_plain(v) for v in r), names) for r in rows]

    def fetchone(self):
        r = self._cur.fetchone() if self._cur.description else None
        return self._rows([r])[0] if r is not None else None

    def fetchall(self):
        return self._rows(self._cur.fetchall()) if self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())

    @property
    def rowcount(self):
        return self._cur.rowcount


def ipv4_of(url: str) -> str | None:
    """The IPv4 address of the database host in a postgres:// URL, or None (no IPv4, or not resolvable).
    PGFORCE_IPV4=0 turns this off."""
    if os.environ.get("PGFORCE_IPV4", "1") == "0":
        return None
    import socket
    from urllib.parse import urlsplit
    try:
        host = urlsplit(url).hostname
        if not host or host.replace(".", "").isdigit():
            return None
        infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
        return infos[0][4][0] if infos else None
    except (OSError, ValueError):
        return None


class PgConnection:
    def __init__(self, url: str):
        self.url = url
        self.in_tx = False
        self._open()

    def _open(self):
        import psycopg
        self._psycopg = psycopg
        # prepare_threshold=None: no server-side prepared statements, so a pooled URL (Neon "-pooler",
        # PgBouncer in transaction mode) works too
        extra = {}
        ip4 = ipv4_of(self.url)
        if ip4:
            # Render's free servers have no IPv6 route: when the database's name also resolves to IPv6, the
            # connection died with "Network is unreachable". hostaddr makes it use the IPv4 address, while the
            # name is still sent for TLS / SNI (which Neon needs to find the database).
            extra["hostaddr"] = ip4
        self.raw = psycopg.connect(self.url, autocommit=True, connect_timeout=15, prepare_threshold=None,
                                   keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3,
                                   **extra)
        self.in_tx = False

    def execute(self, sql: str, args: tuple | list = ()):
        q = _pg_sql(sql)
        table = None
        m = _INSERT_RE.match(sql)
        if m and m.group(1).lower() in SERIAL_TABLES and "returning" not in sql.lower():
            table = m.group(1).lower()
            q = q.rstrip().rstrip(";") + " RETURNING id"
        write = not re.match(r"^\s*(SELECT|WITH|SHOW)\b", sql, re.I)
        for attempt in (1, 2):
            try:
                if write and not self.in_tx:
                    self.raw.execute("BEGIN")
                    self.in_tx = True
                cur = self.raw.cursor()
                cur.execute(q, tuple(args))
                lastrowid = cur.fetchone()[0] if table else None
                return PgCursor(cur, lastrowid)
            except (self._psycopg.OperationalError, self._psycopg.InterfaceError):
                if self.in_tx or attempt == 2:      # a lost transaction cannot be replayed safely
                    self._reset_after_error()
                    raise
                self._open()                        # the server closed an idle connection: reopen once
            except Exception:
                self._reset_after_error()
                raise

    def _reset_after_error(self):
        try:
            if self.in_tx and not self.raw.closed:
                self.raw.execute("ROLLBACK")
        except Exception:
            pass
        self.in_tx = False

    def commit(self):
        if self.in_tx:
            self.raw.execute("COMMIT")
            self.in_tx = False

    def rollback(self):
        if self.in_tx:
            self.raw.execute("ROLLBACK")
            self.in_tx = False

    def executescript(self, script: str):
        """PostgreSQL DDL only (several statements in one go)."""
        self.commit()
        self.raw.execute(script)

    def close(self):
        self.raw.close()


# ----------------------------------------------------------------- schema translation
_TRIGGER_RE = re.compile(
    r"CREATE TRIGGER IF NOT EXISTS (\w+) BEFORE (UPDATE|DELETE) ON (\w+)\s*BEGIN SELECT RAISE\(ABORT, '([^']+)'\); END;",
    re.I)

PG_FUNCTION = """
CREATE OR REPLACE FUNCTION kv_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    -- deletes are allowed only inside force_delete() (the demo reset); updates never
    IF TG_OP = 'DELETE' AND current_setting('kv.allow_delete', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION '%', TG_ARGV[0] USING ERRCODE = 'integrity_constraint_violation';
END $$;
"""


def pg_schema(*sqlite_scripts: str) -> str:
    """The SQLite schema, translated: types, autoincrement ids, and the append-only triggers."""
    tables, triggers = [], []
    for script in sqlite_scripts:
        for name, op, table, msg in _TRIGGER_RE.findall(script):
            triggers.append(f"DROP TRIGGER IF EXISTS {name} ON {table};\n"
                            f"CREATE TRIGGER {name} BEFORE {op} ON {table} FOR EACH ROW "
                            f"EXECUTE FUNCTION kv_append_only('{msg}');")
        ddl = _TRIGGER_RE.sub("", script)
        ddl = re.sub(r"INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY", ddl, flags=re.I)
        ddl = re.sub(r"\bINTEGER\b", "BIGINT", ddl)
        ddl = re.sub(r"\bREAL\b", "DOUBLE PRECISION", ddl)
        tables.append(ddl)
    return "\n".join(tables) + PG_FUNCTION + "\n".join(triggers)


# ----------------------------------------------------------------- opening
def connect_sqlite(path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def connect(sqlite_path: str):
    return PgConnection(DATABASE_URL) if is_postgres() else connect_sqlite(sqlite_path)


def integrity_errors() -> tuple:
    errs: list = [sqlite3.IntegrityError]
    if is_postgres():
        import psycopg
        errs.append(psycopg.IntegrityError)
    return tuple(errs)
