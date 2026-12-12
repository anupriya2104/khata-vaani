"""Shop accounts: validation, demo OTP, sign-up, sessions, shop isolation, UPI QR and pay links."""
import os
import tempfile
import time

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""
os.environ["OTP_MODE"] = "demo"
os.environ["DEMO_MODE"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import accounts, db, dialog, ledger, main  # noqa: E402


def _wipe_real_shops():
    """Remove every shop except the demo one, so other test files see the usual demo data and ids."""
    with ledger._lock:
        for t in ("pay_links", "sessions", "otps", "device_links", "shop_devices"):
            ledger.db().execute(f"DELETE FROM {t}")
        ledger.db().commit()
    ledger.force_delete([
        "DELETE FROM supplier_entries WHERE shop_id != 1", "DELETE FROM suppliers WHERE shop_id != 1",
        "DELETE FROM credit_limits WHERE shop_id != 1",
        "DELETE FROM expenses WHERE shop_id != 1", "DELETE FROM galla_counts WHERE shop_id != 1",
        "DELETE FROM day_closings WHERE shop_id != 1",
        "DELETE FROM feedback_resolutions WHERE shop_id != 1", "DELETE FROM entry_feedback WHERE shop_id != 1",
        "DELETE FROM hisaab_links WHERE shop_id != 1",
        "DELETE FROM promise_cancels WHERE promise_id IN (SELECT id FROM promises WHERE shop_id != 1)",
        "DELETE FROM promises WHERE shop_id != 1",
        "DELETE FROM stock_moves WHERE shop_id != 1",
        "DELETE FROM bill_voids WHERE bill_id IN (SELECT id FROM bills WHERE shop_id != 1)",
        "DELETE FROM bill_lines WHERE bill_id IN (SELECT id FROM bills WHERE shop_id != 1)",
        "DELETE FROM entries WHERE shop_id != 1", "DELETE FROM bills WHERE shop_id != 1",
        "DELETE FROM products WHERE shop_id != 1", "DELETE FROM customers WHERE shop_id != 1",
        "DELETE FROM shops WHERE id != 1",
    ])
    ledger.reset_demo()


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    dialog.reset_sessions()
    main._ip_sends.clear()
    yield
    _wipe_real_shops()


def _allow_resend(mobile: str) -> None:
    with ledger._lock:
        ledger.db().execute("UPDATE otps SET sends = '[]' WHERE mobile = ?", (mobile,))
        ledger.db().commit()


def client() -> TestClient:
    return TestClient(main.app)


GOOD = {"owner_name": "Sunil Paswan", "shop_name": "Sunil General Store", "lang": "hi", "email": "",
        "upi_id": "sunil.store@okicici", "city": "Kankarbagh, Patna", "upi_confirmed": True, "accept_terms": True}


def sign_up(c: TestClient, mobile: str, **over) -> dict:
    sent = c.post("/api/auth/otp/send", json={"mobile": mobile})
    assert sent.status_code == 200, sent.text
    v = c.post("/api/auth/otp/verify", json={"mobile": mobile, "otp": sent.json()["demo_otp"]})
    assert v.status_code == 200 and v.json()["status"] == "new", v.text
    r = c.post("/api/auth/signup", json={"signup_token": v.json()["signup_token"], **GOOD, **over})
    return r


# ------------------------------------------------------------------ validation
@pytest.mark.parametrize("raw,ok", [
    ("9876543210", "9876543210"), ("+91 98765 43210", "9876543210"), ("09876543210", "9876543210"),
    ("919876543210", "9876543210"), ("98765-43210", "9876543210"),
    ("5876543210", None), ("987654321", None), ("98765432101", None), ("9999999999", None), ("", None), ("abc", None),
])
def test_mobile_rules(raw, ok):
    assert accounts.normalize_mobile(raw) == ok


@pytest.mark.parametrize("field,value,code", [
    ("owner_name", "", "required"), ("owner_name", "A", "invalid_name"), ("owner_name", "Sunil123", "invalid_name"),
    ("shop_name", "", "required"), ("shop_name", "@@", "invalid_shop"),
    ("lang", "", "required"), ("lang", "fr", "invalid_lang"),
    ("email", "not-an-email", "invalid_email"), ("email", "a@b", "invalid_email"), ("email", "a..b@x.com", "invalid_email"),
    ("upi_id", "", "required"), ("upi_id", "sunil", "invalid_upi"), ("upi_id", "sunil@", "invalid_upi"),
    ("upi_id", "@okicici", "invalid_upi"), ("upi_id", "sun il@okicici", "invalid_upi"),
    ("city", "12345", "invalid_city"),
])
def test_profile_validation_errors(field, value, code):
    with pytest.raises(accounts.ValidationError) as e:
        accounts.validate_profile({**GOOD, field: value})
    assert e.value.errors.get(field) == code


def test_profile_accepts_indian_scripts_and_optional_email():
    out = accounts.validate_profile({**GOOD, "owner_name": "सुनील पासवान", "shop_name": "सुनील जनरल स्टोर",
                                     "email": "", "city": ""})
    assert out["owner_name"] == "सुनील पासवान" and out["email"] is None and out["city"] is None
    out = accounts.validate_profile({**GOOD, "owner_name": "லட்சுமி", "email": "Shop@Example.IN",
                                     "upi_id": "9876543210@YBL"})
    assert out["email"] == "shop@example.in" and out["upi_id"] == "9876543210@ybl"


def test_consents_are_required():
    with pytest.raises(accounts.ValidationError) as e:
        accounts.validate_profile({**GOOD, "upi_confirmed": False, "accept_terms": False})
    assert set(e.value.errors) == {"upi_confirmed", "accept_terms"}


# ------------------------------------------------------------------ OTP
def test_protected_api_needs_login_and_home_redirects():
    c = client()
    assert c.get("/api/customers").status_code == 401
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login"
    assert c.get("/api/health").status_code == 200


def test_wrong_otp_counts_down_then_locks():
    c = client()
    c.post("/api/auth/otp/send", json={"mobile": "9876500001"})
    for left in (4, 3, 2, 1):
        r = c.post("/api/auth/otp/verify", json={"mobile": "9876500001", "otp": "000000"})
        if r.status_code == 200:   # one in a million: the random code really was 000000
            return
        assert r.json()["attempts_left"] == left
    r = c.post("/api/auth/otp/verify", json={"mobile": "9876500001", "otp": "000000"})
    assert r.status_code == 429 and r.json()["error"] == "too_many_attempts"


def test_otp_resend_waits_and_expired_otp_fails():
    c = client()
    assert c.post("/api/auth/otp/send", json={"mobile": "9876500002"}).status_code == 200
    r = c.post("/api/auth/otp/send", json={"mobile": "9876500002"})
    assert r.status_code == 429 and r.json()["error"] == "too_soon" and r.json()["retry_after"] > 0
    with ledger._lock:
        ledger.db().execute("UPDATE otps SET expires_at = ? WHERE mobile = ?", (time.time() - 1, "9876500002"))
        ledger.db().commit()
    r = c.post("/api/auth/otp/verify", json={"mobile": "9876500002", "otp": "123456"})
    assert r.status_code == 410


def test_bad_inputs_on_otp_endpoints():
    c = client()
    assert c.post("/api/auth/otp/send", json={"mobile": "12345"}).json()["error"] == "invalid_mobile"
    assert c.post("/api/auth/otp/send", json={"mobile": "9000000000"}).json()["error"] == "demo_number"
    assert c.post("/api/auth/otp/verify", json={"mobile": "9876500003", "otp": "12ab"}).json()["error"] == \
        "invalid_otp_format"


# ------------------------------------------------------------------ sign-up, login, isolation
def test_signup_then_login_again_with_otp():
    c = client()
    r = sign_up(c, "9876500010")
    assert r.status_code == 200 and r.json()["status"] == "logged_in", r.text
    assert "kv_session" in r.cookies or "kv_session" in c.cookies
    me = c.get("/api/me").json()
    assert me["shop_name"] == "Sunil General Store" and me["mobile"] == "9876500010" and not me["is_demo"]
    assert c.get("/api/customers").json() == []          # a new shop starts with an empty khata
    c.post("/api/auth/logout")
    assert c.get("/api/me").status_code == 401
    _allow_resend("9876500010")
    sent = c.post("/api/auth/otp/send", json={"mobile": "9876500010"}).json()
    v = c.post("/api/auth/otp/verify", json={"mobile": "9876500010", "otp": sent["demo_otp"]})
    assert v.json()["status"] == "logged_in" and c.get("/api/me").json()["shop_name"] == "Sunil General Store"


def test_signup_rejects_invalid_fields_and_reused_ticket():
    c = client()
    sent = c.post("/api/auth/otp/send", json={"mobile": "9876500011"}).json()
    ticket = c.post("/api/auth/otp/verify", json={"mobile": "9876500011", "otp": sent["demo_otp"]}).json()["signup_token"]
    bad = c.post("/api/auth/signup", json={"signup_token": ticket, **GOOD, "upi_id": "nope", "owner_name": ""})
    assert bad.status_code == 422 and set(bad.json()["errors"]) == {"upi_id", "owner_name"}
    assert c.post("/api/auth/signup", json={"signup_token": ticket, **GOOD}).status_code == 200
    again = c.post("/api/auth/signup", json={"signup_token": ticket, **GOOD})
    assert again.status_code == 401 and again.json()["error"] == "signup_expired"
    forged = c.post("/api/auth/signup", json={"signup_token": "9876500012.forged", **GOOD})
    assert forged.status_code == 401


def test_two_shops_never_see_each_other():
    a, b = client(), client()
    assert sign_up(a, "9876500020").status_code == 200
    assert sign_up(b, "9876500021", shop_name="Ravi Kirana").status_code == 200
    a.post("/api/entries", json={"type": "credit_given", "amount": 150, "new_name": "Munna", "lang": "hi"})
    assert [x["name"] for x in a.get("/api/customers").json()] == ["Munna"]
    assert b.get("/api/customers").json() == []
    assert b.get("/api/entries").json() == []
    munna = a.get("/api/customers").json()[0]["id"]
    assert b.get(f"/api/customers/{munna}").status_code == 404          # cannot open by id either
    assert b.post("/api/entries", json={"type": "credit_given", "amount": 10, "customer_id": munna}).status_code == 404
    # voice entries are also kept apart
    r = b.post("/api/utterance", json={"session_id": "s1", "text": "Munna ko 200 ka udhaar", "lang": "hi"}).json()
    assert r["pending"]["entry"]["new_customer"]["name"] == "Munna"     # in shop B, Munna is a new customer
    assert b.get("/api/summary").json()["total_outstanding"] == 0
    assert a.get("/api/summary").json()["total_outstanding"] == 150


def test_two_shops_keep_their_own_stock_and_bills():
    a, b = client(), client()
    assert sign_up(a, "9876500022", starter_items=False).status_code == 200
    assert sign_up(b, "9876500023", shop_name="Ravi Kirana", starter_items=False).status_code == 200
    assert a.get("/api/products").json() == []               # a new shop starts with an empty shelf
    p = a.post("/api/products", json={"category": "salt", "brand": "Tata", "name": "Tata Salt", "size": 1,
                                      "size_unit": "kg", "unit": "packet", "opening_stock": 10}).json()
    assert b.get("/api/products").json() == []
    assert b.post(f"/api/products/{p['id']}/stock", json={"qty": 5}).status_code == 404
    assert b.patch(f"/api/products/{p['id']}", json={"low_stock": 1}).status_code == 404
    assert b.get(f"/api/products/{p['id']}/moves").json() == []
    # a voice bill in shop A takes stock only from shop A
    for line in ("tata namak 2 packet 56", "bas", "nakad", "haan"):
        r = a.post("/api/utterance", json={"session_id": "s1", "text": line, "lang": "hi"}).json()
    assert r["action"]["type"] == "bill_saved"
    bill = r["action"].get("bill", {}).get("id") or a.get("/api/bills").json()[0]["id"]
    assert a.get("/api/products").json()[0]["stock"] == 8
    assert b.get("/api/bills").json() == []
    assert b.get(f"/api/bills/{bill}").status_code == 404
    assert b.post(f"/api/bills/{bill}/void").status_code == 404
    assert b.get("/api/summary").json()["sales"]["total"] == 0
    assert a.get("/api/summary").json()["sales"]["total"] == 56
    # the demo shop's shelf is untouched
    d = client()
    d.post("/api/auth/demo")
    assert len(d.get("/api/products").json()) == len(ledger.CATALOGUE)


def test_demo_login_and_reset_only_for_demo_shop():
    d = client()
    assert d.post("/api/auth/demo").json()["shop"]["is_demo"] is True
    assert len(d.get("/api/customers").json()) == 5
    assert d.post("/api/demo/reset").status_code == 200
    real = client()
    sign_up(real, "9876500030")
    assert real.post("/api/demo/reset").status_code == 403


def test_profile_update_validates():
    c = client()
    sign_up(c, "9876500040")
    assert c.patch("/api/me", json={"upi_id": "bad"}).status_code == 422
    r = c.patch("/api/me", json={"shop_name": "Sunil Kirana", "lang": "en", "email": "sunil@example.com"})
    assert r.status_code == 200 and r.json()["shop_name"] == "Sunil Kirana" and r.json()["lang"] == "en"


# ------------------------------------------------------------------ UPI QR and pay links
def test_upi_uri_format():
    uri = accounts.upi_uri("sunil.store@okicici", "Sunil General Store", 250, "Khata Munna")
    assert uri == "upi://pay?pa=sunil.store@okicici&pn=Sunil%20General%20Store&cu=INR&am=250.00&tn=Khata%20Munna"


def test_reminder_has_upi_and_working_pay_link():
    c = client()
    sign_up(c, "9876500050")
    c.post("/api/entries", json={"type": "credit_given", "amount": 320, "new_name": "Guddu", "phone": "9123456780"})
    rem = c.get("/api/reminders").json()[0]
    assert "sunil.store@okicici" in rem["message"] and rem["pay_url"] in rem["message"]
    path = rem["pay_url"].split("://", 1)[1].split("/", 1)[1]
    page = client().get("/" + path)                                  # the customer is not logged in
    assert page.status_code == 200 and "₹320" in page.text and "upi://pay?pa=sunil.store@okicici" in page.text
    assert "am=320.00" in page.text
    qr = client().get("/" + path + "/qr.png")
    assert qr.status_code == 200 and qr.content[:8] == b"\x89PNG\r\n\x1a\n"
    own = c.get(f"/api/customers/{rem['customer_id']}/qr.png")
    assert own.status_code == 200 and own.headers["content-type"] == "image/png"
    assert client().get("/pay/doesnotexist123").status_code == 404


def test_qr_preview_needs_valid_upi():
    c = client()
    assert c.get("/api/auth/upi-qr.png", params={"upi": "bad"}).status_code == 422
    ok = c.get("/api/auth/upi-qr.png", params={"upi": "sunil@ybl", "name": "Sunil Store"})
    assert ok.status_code == 200 and ok.content[:4] == b"\x89PNG"


# ------------------------------------------------------------------ Firebase token check (offline, with a test key)
def test_firebase_token_verification(monkeypatch):
    import datetime as dt

    import jwt
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    monkeypatch.setenv("FIREBASE_PROJECT_ID", "khata-test")
    monkeypatch.setenv("FIREBASE_API_KEY", "test-key")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now).not_valid_after(now + dt.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    certs = {"k1": cert.public_bytes(serialization.Encoding.PEM).decode()}

    def token(**over):
        claims = {"iss": "https://securetoken.google.com/khata-test", "aud": "khata-test", "sub": "uid1",
                  "iat": int(time.time()), "exp": int(time.time()) + 3600, "auth_time": int(time.time()),
                  "phone_number": "+919876500060", **over}
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})

    assert accounts.verify_firebase_token(token(), certs) == "9876500060"
    for bad in (token(aud="other-project"), token(iss="https://evil.example"), token(exp=int(time.time()) - 600),
                token(phone_number="+15551234567")):
        with pytest.raises(accounts.AuthError):
            accounts.verify_firebase_token(bad, certs)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode({"iss": "https://securetoken.google.com/khata-test", "aud": "khata-test", "sub": "x",
                         "iat": int(time.time()), "exp": int(time.time()) + 3600, "phone_number": "+919876500060"},
                        other, algorithm="RS256", headers={"kid": "k1"})
    with pytest.raises(accounts.AuthError):
        accounts.verify_firebase_token(forged, certs)


# ------------------------------------------------------------------ review fixes
def test_demo_otp_cannot_open_someone_elses_shop():
    owner, stranger = client(), client()
    assert sign_up(owner, "9876500070").status_code == 200
    _allow_resend("9876500070")
    r = stranger.post("/api/auth/otp/send", json={"mobile": "9876500070"})
    assert r.status_code == 403 and r.json()["error"] == "other_device" and "demo_otp" not in r.json()
    # the owner's own browser can still log back in
    owner.post("/api/auth/logout")
    _allow_resend("9876500070")
    sent = owner.post("/api/auth/otp/send", json={"mobile": "9876500070"})
    assert sent.status_code == 200
    v = owner.post("/api/auth/otp/verify", json={"mobile": "9876500070", "otp": sent.json()["demo_otp"]})
    assert v.json()["status"] == "logged_in"


def test_old_pay_link_asks_only_for_current_due():
    c = client()
    sign_up(c, "9876500080")
    c.post("/api/entries", json={"type": "credit_given", "amount": 500, "new_name": "Guddu"})
    url = c.get("/api/reminders").json()[0]["pay_url"]
    path = "/" + url.split("://", 1)[1].split("/", 1)[1]
    cid = c.get("/api/customers").json()[0]["id"]
    c.post("/api/entries", json={"type": "credit_received", "amount": 200, "customer_id": cid})
    page = client().get(path).text
    assert "₹300" in page and "am=300.00" in page and "₹500" not in page
    c.post("/api/entries", json={"type": "credit_received", "amount": 300, "customer_id": cid})
    page = client().get(path)
    assert page.status_code == 200 and "upi://" not in page.text
    assert client().get(path + "/qr.png").status_code == 404


@pytest.mark.skipif(db.is_postgres(), reason="upgrading an old SQLite file")
def test_database_from_before_accounts_is_upgraded(tmp_path):
    import sqlite3
    old = tmp_path / "old.db"
    conn = sqlite3.connect(old)
    conn.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, nickname TEXT, phone TEXT,
            lang TEXT NOT NULL DEFAULT 'hi', verified INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
        CREATE TABLE entries (id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER REFERENCES customers(id),
            type TEXT NOT NULL, amount_paise INTEGER NOT NULL, effect_paise INTEGER NOT NULL, item TEXT, quantity REAL,
            unit TEXT, language TEXT, transcript TEXT, source TEXT, reverses_id INTEGER UNIQUE, created_at TEXT NOT NULL);
        INSERT INTO customers(name, created_at) VALUES ('Old Customer', '2026-11-01T10:00:00');
        INSERT INTO entries(customer_id, type, amount_paise, effect_paise, created_at)
            VALUES (1, 'credit_given', 9900, 9900, '2026-11-01T10:00:00');""")
    conn.commit()
    conn.close()
    saved_path, saved_conn = ledger.DB_PATH, ledger._conn
    try:
        ledger.DB_PATH, ledger._conn = str(old), None
        ledger.db()
        assert [c["name"] for c in ledger.list_customers()] == ["Old Customer"]   # old data kept, in the demo shop
        assert ledger.balance(1) == 99
    finally:
        if ledger._conn:
            ledger._conn.close()
        ledger.DB_PATH, ledger._conn = saved_path, saved_conn


def test_each_demo_visitor_gets_own_shop():
    """At the finale many mentors open the demo at once: each gets a private copy with the same data."""
    a = accounts.demo_login(fresh=True)
    b = accounts.demo_login(fresh=True)
    sa, sb = a["shop"], b["shop"]
    assert sa["id"] != sb["id"] and sa["id"] != ledger.DEMO_SHOP_ID and sa["is_demo"] and sb["is_demo"]
    tok = ledger.CURRENT_SHOP.set(sa["id"])
    try:
        names = sorted(c["name"] for c in ledger.list_customers())
        assert "Ramesh" in names and "Lakshmi" in names
        dialog.handle("v1", "रमेश को 50 उधार")
        dialog.handle("v1", "हाँ")
        ra = [c for c in ledger.list_customers() if c["name"] == "Ramesh"][0]["balance"]
    finally:
        ledger.CURRENT_SHOP.reset(tok)
    tok = ledger.CURRENT_SHOP.set(sb["id"])
    try:
        rb = [c for c in ledger.list_customers() if c["name"] == "Ramesh"][0]["balance"]
    finally:
        ledger.CURRENT_SHOP.reset(tok)
    assert ra == rb + 50          # the other visitor's shop is untouched
