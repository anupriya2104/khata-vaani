"""PIN lock (checked on the server), and the installable app (manifest, service worker)."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""
os.environ["OTP_MODE"] = "demo"
os.environ["DEMO_MODE"] = "true"

import pytest  # noqa: E402

from app import accounts, dialog, ledger, pinlock  # noqa: E402
from tests.test_accounts import _allow_resend, _wipe_real_shops, client, sign_up  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    with ledger._lock:
        ledger.db().execute("DELETE FROM pin_locks")
        ledger.db().commit()
    pinlock._active.clear()
    dialog.reset_sessions()
    yield
    _wipe_real_shops()


def demo():
    c = client()
    assert c.post("/api/auth/demo").status_code == 200
    return c


def sess_hash(c):
    return accounts._hash("session:" + c.cookies.get(accounts.COOKIE))


def make_old(c):
    """Pretend this login happened an hour ago (outside the forgot-PIN window)."""
    with ledger._lock:
        ledger.db().execute("UPDATE sessions SET created_at = '2020-01-01T00:00:00' WHERE token_hash = ?", (sess_hash(c),))
        ledger.db().commit()


@pytest.mark.parametrize("pin,code", [("1111", "pin_weak"), ("1234", "pin_weak"), ("9876", "pin_weak"),
                                      ("12a4", "pin_format"), ("123", "pin_format"), ("", "pin_format")])
def test_easy_or_bad_pins_are_refused(pin, code):
    r = demo().post("/api/pin/set", json={"new_pin": pin})
    assert r.status_code == 400 and r.json()["error"] == code


def test_lock_blocks_the_api_until_the_right_pin():
    c = demo()
    assert c.post("/api/pin/set", json={"new_pin": "4826"}).json()["has_pin"] is True
    assert c.get("/api/customers").status_code == 200           # just set: unlocked
    c.post("/api/pin/lock")
    assert c.get("/api/customers").status_code == 423           # the khata is closed...
    assert c.post("/api/utterance", json={"session_id": "x", "text": "Anup ko 100 udhaar"}).status_code == 423
    assert c.get("/api/me").status_code == 200                  # ...but the lock screen can show the shop name
    r = c.post("/api/pin/unlock", json={"pin": "1111"})
    assert r.status_code == 403 and r.json()["tries_left"] == 4
    assert c.post("/api/pin/unlock", json={"pin": "4826"}).status_code == 200
    assert c.get("/api/customers").status_code == 200


def test_no_lock_while_working_by_default():
    c = demo()
    c.post("/api/pin/set", json={"new_pin": "4826"})
    pinlock._active[sess_hash(c)] = 0                            # hours without use: a quiet afternoon
    assert c.get("/api/summary").status_code == 200              # the counter is never interrupted
    pinlock._active.clear()                                      # server restarted / redeployed
    assert c.get("/api/summary").status_code == 200
    assert c.get("/api/pin/status").json()["idle_minutes"] == 0


def test_optional_idle_lock():
    c = demo()
    c.post("/api/pin/set", json={"new_pin": "4826"})
    assert c.post("/api/pin/idle", json={"minutes": 7}).status_code == 400   # only off / 5 / 15 / 30
    assert c.post("/api/pin/idle", json={"minutes": 15}).json()["idle_minutes"] == 15
    pinlock._active[sess_hash(c)] -= 15 * 60 + 1
    assert c.get("/api/summary").status_code == 423
    c.post("/api/pin/unlock", json={"pin": "4826"})
    assert c.get("/api/summary").status_code == 200


def test_lock_survives_a_restart():
    c = demo()
    c.post("/api/pin/set", json={"new_pin": "4826"})
    c.post("/api/pin/lock")
    pinlock._active.clear()                                      # a deploy does not open a locked phone
    assert c.get("/api/summary").status_code == 423


def test_dukaan_band_okay_locks_with_pin_or_logs_out_without():
    c = demo()
    c.post("/api/pin/set", json={"new_pin": "4826"})
    def say(t):
        return c.post("/api/utterance", json={"session_id": "z", "text": t, "lang": "hi"}).json()
    r = say("dukaan band")
    assert r["state"] == "offer_remind" and "ओके" in r["reply"]["text"]
    assert say("okay")["action"]["type"] == "shop_close"
    assert c.post("/api/shop/close").json()["result"] == "locked"
    assert c.get("/api/customers").status_code == 423
    assert c.post("/api/pin/unlock", json={"pin": "4826"}).status_code == 200
    d = demo()                                                   # demo shop, no PIN: closes on screen, stays logged in
    assert d.post("/api/shop/close").json()["result"] == "closed_demo"
    assert d.get("/api/customers").status_code == 200
    real = client()                                              # a real shop with no PIN: this phone is logged out
    assert sign_up(real, "9876500088").status_code == 200
    assert real.post("/api/shop/close").json()["result"] == "logged_out"
    assert real.get("/api/customers").status_code == 401


def test_wrong_pins_wait_then_logout():
    c = demo()
    c.post("/api/pin/set", json={"new_pin": "4826"})
    c.post("/api/pin/lock")
    for i in range(4):
        assert c.post("/api/pin/unlock", json={"pin": "0000"}).status_code == 403
    r = c.post("/api/pin/unlock", json={"pin": "0000"})
    assert r.status_code == 429 and r.json()["wait_seconds"] > 0
    assert c.post("/api/pin/unlock", json={"pin": "4826"}).status_code == 429   # even the right PIN must wait
    for _ in range(5):
        with ledger._lock:
            ledger.db().execute("UPDATE pin_locks SET wait_until = 0")
            ledger.db().commit()
        r = c.post("/api/pin/unlock", json={"pin": "0000"})
    assert r.status_code == 401 and r.json()["error"] == "pin_logout"
    assert c.get("/api/customers").status_code == 401           # this phone needs the OTP again


def test_demo_pin_belongs_to_one_visitor():
    a, b = demo(), demo()
    a.post("/api/pin/set", json={"new_pin": "4826"})
    a.post("/api/pin/lock")
    assert a.get("/api/customers").status_code == 423
    assert b.get("/api/customers").status_code == 200            # another judge is not locked out
    assert b.get("/api/pin/status").json()["has_pin"] is False


def test_real_shop_pin_change_remove_and_forgot():
    c = client()
    assert sign_up(c, "9876500066").status_code == 200
    c.post("/api/pin/set", json={"new_pin": "4826"})
    make_old(c)
    assert c.get("/api/pin/status").json()["can_reset"] is False
    r = c.post("/api/pin/set", json={"new_pin": "5937", "pin": "0000"})          # changing needs the old PIN
    assert r.status_code == 403
    assert c.post("/api/pin/set", json={"new_pin": "5937", "pin": "4826"}).status_code == 200
    # forgot PIN: log in again with OTP; a fresh login may set a new PIN without the old one
    d = client()                                   # same phone (device), a new login
    d.cookies.set(accounts.DEVICE_COOKIE, c.cookies.get(accounts.DEVICE_COOKIE))
    _allow_resend("9876500066")
    sent = d.post("/api/auth/otp/send", json={"mobile": "9876500066"}).json()
    assert d.post("/api/auth/otp/verify", json={"mobile": "9876500066", "otp": sent["demo_otp"]}).status_code == 200
    assert d.get("/api/pin/status").json()["can_reset"] is True
    assert d.post("/api/pin/set", json={"new_pin": "7351"}).status_code == 200
    assert d.post("/api/pin/remove", json={"pin": "5937"}).status_code == 403
    assert d.post("/api/pin/remove", json={"pin": "7351"}).json()["has_pin"] is False


def test_pins_are_stored_hashed():
    # Exact, not by chance: the stored value IS the salted PBKDF2 of the PIN (hex can contain "4826" by luck,
    # which made the old "4826 not in hash+salt" check fail about once in a few hundred runs).
    import hashlib
    c = demo()
    c.post("/api/pin/set", json={"new_pin": "4826"})
    rows = ledger.db().execute("SELECT * FROM pin_locks").fetchall()
    assert rows and all(len(r["pin_hash"]) == 64 and len(bytes.fromhex(r["salt"])) == 16 for r in rows)
    assert all(r["pin_hash"] != "4826" for r in rows)                    # never the PIN itself
    assert any(r["pin_hash"] == hashlib.pbkdf2_hmac("sha256", b"4826", bytes.fromhex(r["salt"]),
                                                    pinlock.ITERATIONS).hex() for r in rows)


def test_installable_app_files_need_no_login():
    c = client()
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.headers["content-type"].startswith("application/manifest+json")
    data = m.json()
    assert data["display"] == "standalone" and any(i["purpose"] == "maskable" for i in data["icons"])
    assert any(s["url"] == "/?mic=1" for s in data["shortcuts"])          # long-press the icon: straight to the mic
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and sw.headers["service-worker-allowed"] == "/" and '"/api/"' in sw.text
    for i in data["icons"]:
        assert c.get(i["src"]).status_code == 200


def test_pages_link_fingerprinted_code_so_updates_reach_phones():
    from app import main
    c = client()
    page = c.get("/login")
    assert f"/static/login.js?v={main.ASSET_V}" in page.text and "__V__" not in page.text
    assert page.headers["cache-control"] == "no-cache"
    c.post("/api/auth/demo")
    home = c.get("/").text
    assert f"/static/app.js?v={main.ASSET_V}" in home and f"/static/style.css?v={main.ASSET_V}" in home
