"""Open a shop on another device with a code from a logged-in device (demo-OTP mode, like WhatsApp Web)."""
import time

import pytest

from app import accounts, ledger
from tests.test_accounts import _allow_resend, _wipe_real_shops, client, sign_up  # noqa: E402

MOBILE = "9876543101"


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    from app import main
    main._ip_sends.clear()
    yield
    _wipe_real_shops()


def two_devices():
    first = client()
    assert sign_up(first, MOBILE).status_code == 200
    return first, client()                      # a second browser: its own device cookie


def test_new_device_is_refused_then_let_in_with_the_code():
    first, second = two_devices()
    assert second.post("/api/auth/otp/send", json={"mobile": MOBILE}).json()["error"] == "other_device"
    code = first.post("/api/link/start").json()["code"]
    r = second.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": code})
    assert r.status_code == 200 and r.json()["status"] == "logged_in"
    assert second.get("/api/me").status_code == 200
    # the device is remembered: a later OTP login on it is allowed
    second.post("/api/auth/logout")
    _allow_resend(MOBILE)
    sent = second.post("/api/auth/otp/send", json={"mobile": MOBILE})
    assert sent.status_code == 200
    r = second.post("/api/auth/otp/verify", json={"mobile": MOBILE, "otp": sent.json()["demo_otp"]})
    assert r.status_code == 200 and r.json()["status"] == "logged_in"
    assert second.get("/api/me").json()["mobile"] == MOBILE


def test_a_code_works_once_and_only_for_its_shop():
    first, second = two_devices()
    code = first.post("/api/link/start").json()["code"]
    assert second.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": code}).status_code == 200
    third = client()
    assert third.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": code}).json()["error"] == "link_expired"
    other = client()
    assert sign_up(other, "9876543102").status_code == 200
    code2 = first.post("/api/link/start").json()["code"]
    assert client().post("/api/auth/link/verify", json={"mobile": "9876543102", "code": code2}).status_code == 410


def test_wrong_codes_run_out():
    first, second = two_devices()
    code = first.post("/api/link/start").json()["code"]
    wrong = "000000" if code != "000000" else "111111"
    for left in (4, 3, 2, 1):
        r = second.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": wrong})
        assert r.status_code == 401 and r.json()["attempts_left"] == left
    assert second.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": wrong}).status_code == 429
    assert second.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": code}).status_code == 429


def test_code_expires():
    first, second = two_devices()
    code = first.post("/api/link/start").json()["code"]
    with ledger._lock:
        ledger.db().execute("UPDATE device_links SET expires_at = ?", (time.time() - 1,))
        ledger.db().commit()
    assert second.post("/api/auth/link/verify", json={"mobile": MOBILE, "code": code}).json()["error"] == "link_expired"


def test_only_a_logged_in_unlocked_device_can_make_a_code():
    assert client().post("/api/link/start").status_code == 401
    first, _ = two_devices()
    first.post("/api/pin/set", json={"new_pin": "4826"})
    first.post("/api/pin/lock")
    assert first.post("/api/link/start").status_code == 423


def test_demo_shop_needs_no_code():
    c = client()
    c.post("/api/auth/demo")
    assert c.post("/api/link/start").json()["error"] == "demo_shop"


def test_unknown_number_reveals_nothing():
    r = client().post("/api/auth/link/verify", json={"mobile": "9876543199", "code": "123456"})
    assert r.status_code == 410 and r.json()["error"] == "link_expired"
    assert accounts.LINK_TTL == 300
