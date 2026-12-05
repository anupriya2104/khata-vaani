"""A 4-digit PIN that keeps the khata closed when the shop is closed.

The login (OTP) proves who owns the shop; the PIN stops the next person who picks up the same phone,
a helper or a child, from opening the khata. It is checked on the server, so the lock cannot be skipped
by calling the API directly.

When it locks (a busy counter must never be interrupted, so nothing happens behind the shopkeeper's back):
* At closing time: "dukaan band" -> the day's hisaab -> "okay" -> locked. Opened again with the PIN.
* On "Lock now" in Settings.
* Optionally after some minutes without use, if the shopkeeper turns that on (Settings: off / 5 / 15 / 30).
  It is off by default.
A lock is stored in the database, so a server restart or a new deploy does not open a locked phone.

* 5 wrong PINs: wait 5 minutes. 10 wrong PINs: this phone is logged out and needs the OTP again.
* Forgot the PIN: log out and log in with OTP. For the first 10 minutes after an OTP login a new PIN
  can be set without the old one. That is the same proof of ownership as signing up.
* PINs are stored as salted PBKDF2 hashes. Easy PINs (1111, 1234, 0000 ...) are refused.
* The demo shop is shared by everyone who taps "Try demo", so there the PIN and its settings belong to one
  browser session only: one visitor can never lock the others out.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import threading
import time

from . import ledger

DEFAULT_IDLE_MINUTES = max(0, int(os.environ.get("PIN_LOCK_MINUTES", "0")))   # 0 = never lock on its own
IDLE_CHOICES = (0, 5, 15, 30)
FAILS_WAIT, FAILS_LOGOUT, WAIT_SECONDS = 5, 10, 300
RESET_WINDOW = 600           # seconds after an OTP login when a forgotten PIN may be replaced
ITERATIONS = 200_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS pin_locks (
    scope        TEXT PRIMARY KEY,            -- 'shop:<id>', or 'demo:<session hash>' for the shared demo shop
    pin_hash     TEXT NOT NULL,
    salt         TEXT NOT NULL,
    fails        INTEGER NOT NULL DEFAULT 0,
    wait_until   REAL NOT NULL DEFAULT 0,
    updated_at   TEXT NOT NULL
);
"""

_active: dict[str, float] = {}      # session hash -> last use (for the optional idle lock)
_mem_lock = threading.Lock()


class PinError(Exception):
    def __init__(self, code: str, status: int = 400, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


def _scope(shop: dict, sess_hash: str) -> str:
    return f"demo:{sess_hash}" if shop.get("is_demo") else f"shop:{shop['id']}"


def _row(scope: str):
    return ledger._one("SELECT * FROM pin_locks WHERE scope = ?", (scope,))


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, ITERATIONS).hex()


def weak(pin: str) -> bool:
    """Same digit four times, or a straight run up or down (1234, 9876, 0123)."""
    if len(set(pin)) == 1:
        return True
    d = [int(c) for c in pin]
    steps = {d[i + 1] - d[i] for i in range(len(d) - 1)}
    return steps in ({1}, {-1})


def _check_new(pin: str) -> None:
    if not re.fullmatch(r"\d{4}", pin or ""):
        raise PinError("pin_format")
    if weak(pin):
        raise PinError("pin_weak")


# ------------------------------------------------------------------ session activity
def mark_active(sess_hash: str) -> None:
    with _mem_lock:
        _active[sess_hash] = time.time()


def forget(sess_hash: str) -> None:
    with _mem_lock:
        _active.pop(sess_hash, None)


def drop_session(sess_hash: str) -> None:
    """A session ended (logout): forget its lock and its demo-only settings."""
    forget(sess_hash)
    _put(f"locked:{sess_hash}", None)
    _put(f"lockidle:demo:{sess_hash}", None)


def has_pin(shop: dict, sess_hash: str) -> bool:
    return _row(_scope(shop, sess_hash)) is not None


def _setting(key: str) -> str | None:
    r = ledger._one("SELECT value FROM app_settings WHERE key = ?", (key,))
    return r[0] if r else None


def _put(key: str, value: str | None) -> None:
    with ledger._lock:
        if value is None:
            ledger.db().execute("DELETE FROM app_settings WHERE key = ?", (key,))
        else:
            ledger.db().execute("INSERT INTO app_settings(key, value) VALUES (?, ?) "
                                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        ledger.db().commit()


def idle_minutes(shop: dict, sess_hash: str) -> int:
    v = _setting(f"lockidle:{_scope(shop, sess_hash)}")
    return int(v) if v is not None and v.isdigit() else DEFAULT_IDLE_MINUTES


def set_idle_minutes(shop: dict, sess_hash: str, minutes: int) -> dict:
    if minutes not in IDLE_CHOICES:
        raise PinError("idle_choice")
    _put(f"lockidle:{_scope(shop, sess_hash)}", str(minutes))
    mark_active(sess_hash)
    return {"ok": True, "idle_minutes": minutes}


def is_locked(shop: dict, sess_hash: str) -> bool:
    if not has_pin(shop, sess_hash):
        return False
    if _setting(f"locked:{sess_hash}"):
        return True                                   # locked at closing time or with "Lock now"
    idle = idle_minutes(shop, sess_hash)
    if not idle:
        return False
    with _mem_lock:
        last = _active.setdefault(sess_hash, time.time())   # after a restart the clock starts again
    return time.time() - last > idle * 60


def status(shop: dict, sess_hash: str, session_age: float) -> dict:
    r = _row(_scope(shop, sess_hash))
    wait = max(0, int((r["wait_until"] if r else 0) - time.time()))
    return {"has_pin": bool(r), "locked": is_locked(shop, sess_hash), "wait_seconds": wait,
            "idle_minutes": idle_minutes(shop, sess_hash), "idle_choices": list(IDLE_CHOICES),
            "can_reset": session_age < RESET_WINDOW and not shop.get("is_demo"),
            "per_session": bool(shop.get("is_demo"))}


def unlock(shop: dict, sess_hash: str, pin: str) -> dict:
    scope = _scope(shop, sess_hash)
    r = _row(scope)
    if not r:
        _put(f"locked:{sess_hash}", None)
        mark_active(sess_hash)
        return {"ok": True}
    now = time.time()
    if r["wait_until"] > now:
        raise PinError("pin_wait", 429, wait_seconds=int(r["wait_until"] - now))
    if hmac.compare_digest(_hash(pin or "", bytes.fromhex(r["salt"])), r["pin_hash"]):
        with ledger._lock:
            ledger.db().execute("UPDATE pin_locks SET fails = 0, wait_until = 0 WHERE scope = ?", (scope,))
            ledger.db().commit()
        _put(f"locked:{sess_hash}", None)
        mark_active(sess_hash)
        return {"ok": True}
    fails = r["fails"] + 1
    wait_until = now + WAIT_SECONDS if fails % FAILS_WAIT == 0 else 0
    with ledger._lock:
        ledger.db().execute("UPDATE pin_locks SET fails = ?, wait_until = ? WHERE scope = ?", (fails, wait_until, scope))
        ledger.db().commit()
    if fails >= FAILS_LOGOUT:
        raise PinError("pin_logout", 401)
    if wait_until:
        raise PinError("pin_wait", 429, wait_seconds=WAIT_SECONDS)
    raise PinError("pin_wrong", 403, tries_left=FAILS_WAIT - fails % FAILS_WAIT)


def set_pin(shop: dict, sess_hash: str, new_pin: str, current_pin: str | None, session_age: float) -> dict:
    """New PIN, or change it. Changing needs the current PIN, except just after an OTP login (forgot PIN)."""
    _check_new(new_pin)
    scope = _scope(shop, sess_hash)
    r = _row(scope)
    if r and not (session_age < RESET_WINDOW and not shop.get("is_demo")):
        unlock(shop, sess_hash, current_pin or "")          # raises on a wrong PIN, counts the try
    salt = secrets.token_bytes(16)
    with ledger._lock:
        # ON CONFLICT ... DO UPDATE works on SQLite and PostgreSQL (INSERT OR REPLACE is SQLite-only)
        ledger.db().execute("""INSERT INTO pin_locks(scope, pin_hash, salt, fails, wait_until, updated_at)
                               VALUES (?,?,?,0,0,?)
                               ON CONFLICT(scope) DO UPDATE SET pin_hash = excluded.pin_hash, salt = excluded.salt,
                               fails = 0, wait_until = 0, updated_at = excluded.updated_at""",
                            (scope, _hash(new_pin, salt), salt.hex(), ledger._now()))
        ledger.db().commit()
    mark_active(sess_hash)
    return {"ok": True, "has_pin": True}


def remove_pin(shop: dict, sess_hash: str, current_pin: str) -> dict:
    scope = _scope(shop, sess_hash)
    if not _row(scope):
        return {"ok": True, "has_pin": False}
    unlock(shop, sess_hash, current_pin)
    with ledger._lock:
        ledger.db().execute("DELETE FROM pin_locks WHERE scope = ?", (scope,))
        ledger.db().commit()
    return {"ok": True, "has_pin": False}


def lock_now(sess_hash: str) -> dict:
    _put(f"locked:{sess_hash}", "1")
    forget(sess_hash)
    return {"ok": True, "locked": True}
