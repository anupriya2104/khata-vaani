"""Shop accounts: sign-up with mobile OTP, sessions, shop profile, UPI QR codes and pay links.

OTP delivery is switchable (OTP_MODE):
  demo      the code is generated and checked on our server and shown on screen, clearly labelled.
            Always works, needs no SMS provider. The default when Firebase is not configured.
  firebase  Firebase Authentication sends the SMS and checks the code in the browser; the browser then
            sends us Firebase's signed ID token, which we verify against Google's public keys.
Every field is validated here, on the server, whatever the browser already checked.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.request
from datetime import datetime
from urllib.parse import quote

from . import ledger

# te / kn: screen text only for now (beta); replies come in English, or Hindi when Hindi is spoken
LANGS = ("hi", "en", "ta", "mr", "bn", "te", "kn")
OTP_TTL = 5 * 60            # an OTP is valid for 5 minutes
OTP_RESEND_AFTER = 30       # seconds before "resend" is allowed
OTP_MAX_SENDS_PER_HOUR = 5
OTP_MAX_ATTEMPTS = 5        # wrong codes before a new OTP is needed
SIGNUP_TTL = 15 * 60        # after the OTP, the shop details must be filled in within 15 minutes
SESSION_DAYS = 30
COOKIE = "kv_session"
DEVICE_COOKIE = "kv_device"   # long-lived random id of the browser that created / last used a shop
DEMO_MOBILE = "9000000000"


class AuthError(Exception):
    def __init__(self, code: str, status: int = 400, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


class ValidationError(Exception):
    def __init__(self, errors: dict[str, str]):
        super().__init__("invalid")
        self.errors = errors


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _secret() -> bytes:
    """APP_SECRET if set; otherwise a random secret created once and kept in the database."""
    env = os.environ.get("APP_SECRET", "").strip()
    if env:
        return env.encode()
    with ledger._lock:
        row = ledger.db().execute("SELECT value FROM app_settings WHERE key = 'secret'").fetchone()
        if row:
            return row[0].encode()
        val = secrets.token_hex(32)
        ledger.db().execute("INSERT INTO app_settings(key, value) VALUES ('secret', ?)", (val,))
        ledger.db().commit()
        return val.encode()


def _hash(value: str) -> str:
    return hmac.new(_secret(), value.encode(), hashlib.sha256).hexdigest()


# ------------------------------------------------------------------ validation
def normalize_mobile(raw: str | None) -> str | None:
    """Indian mobile: 10 digits starting 6-9. Accepts +91, 91 or 0 in front and spaces or dashes."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        return None
    if len(set(digits)) == 1:     # 9999999999 and the like are not real numbers
        return None
    return digits


def _clean_text(raw: str | None) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", raw or "")).strip()


def _name_like(value: str, min_len: int, max_len: int, extra: str, digits: bool) -> bool:
    """Letters in any Indian script (with their vowel signs), spaces and a few marks; at least 2 letters."""
    if not (min_len <= len(value) <= max_len):
        return False
    letters = 0
    for ch in value:
        cat = unicodedata.category(ch)
        if cat[0] == "L":
            letters += 1
        elif cat[0] == "M" or ch in extra or (digits and cat == "Nd"):
            continue
        else:
            return False
    return letters >= 2


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
UPI_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-]{1,255}@[A-Za-z][A-Za-z0-9]{1,63}")


GSTIN_RE = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gst_verify_url() -> str:
    """Where 'Verify GST' goes: the GST portal's public 'Search Taxpayer' page by default (the number is pasted
    there; the portal shows the legal name and whether it is active). GST_VERIFY_URL can point to our own page."""
    return os.environ.get("GST_VERIFY_URL", "https://services.gst.gov.in/services/searchtp")


def gstin_shape_ok(v: str) -> bool:
    """15 characters in the GSTIN pattern with a real state code; the check character is not tested here."""
    return bool(GSTIN_RE.fullmatch(v or "")) and (1 <= int(v[:2]) <= 38 or v[:2] in ("97", "99"))


def gstin_ok(v: str) -> bool:
    """A GST number: 15 characters (state code, PAN, entity number, 'Z', check character) whose last character
    matches the official check-digit rule, so a typo in any one character is caught without the GST portal."""
    if not GSTIN_RE.fullmatch(v or "") or not (1 <= int(v[:2]) <= 38 or v[:2] in ("97", "99")):
        return False
    total = 0
    for i, ch in enumerate(v[:14]):
        prod = _GST_CHARS.index(ch) * (2 if i % 2 else 1)
        total += prod // 36 + prod % 36
    return _GST_CHARS[(36 - total % 36) % 36] == v[14]


def validate_profile(data: dict, partial: bool = False) -> dict:
    """Returns cleaned values or raises ValidationError({field: code}). Email and city are optional."""
    out, errors = {}, {}

    def want(field: str) -> bool:
        return not partial or field in data

    if want("owner_name"):
        v = _clean_text(data.get("owner_name"))
        if not v:
            errors["owner_name"] = "required"
        elif not _name_like(v, 2, 50, " .'-", digits=False):
            errors["owner_name"] = "invalid_name"
        out["owner_name"] = v
    if want("shop_name"):
        v = _clean_text(data.get("shop_name"))
        if not v:
            errors["shop_name"] = "required"
        elif not _name_like(v, 2, 60, " .'-&/(),#", digits=True):
            errors["shop_name"] = "invalid_shop"
        out["shop_name"] = v
    if want("lang"):
        v = (data.get("lang") or "").strip()
        if v not in LANGS:
            errors["lang"] = "required" if not v else "invalid_lang"
        out["lang"] = v
    if want("email"):
        v = (data.get("email") or "").strip().lower()
        if v and (len(v) > 254 or ".." in v or not EMAIL_RE.fullmatch(v)):
            errors["email"] = "invalid_email"
        out["email"] = v or None
    if want("upi_id"):
        v = (data.get("upi_id") or "").strip()
        if not v:
            errors["upi_id"] = "required"
        elif not UPI_RE.fullmatch(v):
            errors["upi_id"] = "invalid_upi"
        out["upi_id"] = v.lower()
    if want("gstin"):                     # optional: only shops registered under GST have one
        v = re.sub(r"[\s-]", "", str(data.get("gstin") or "")).upper()
        if v and not gstin_ok(v):
            errors["gstin"] = "invalid_gstin"
        out["gstin"] = v or None
    if want("city"):
        v = _clean_text(data.get("city"))
        if v and not _name_like(v, 2, 60, " .,'-", digits=False):
            errors["city"] = "invalid_city"
        out["city"] = v or None
    if not partial:
        if not data.get("upi_confirmed"):
            errors["upi_confirmed"] = "required"
        if not data.get("accept_terms"):
            errors["accept_terms"] = "required"
    if errors:
        raise ValidationError(errors)
    return out


# ------------------------------------------------------------------ OTP mode
def otp_mode() -> str:
    mode = os.environ.get("OTP_MODE", "").strip().lower()
    if mode in ("demo", "firebase"):
        return mode
    return "firebase" if firebase_config() else "demo"


def firebase_config() -> dict | None:
    """Public web config (not secret): the browser needs it to start Firebase phone sign-in."""
    pid = os.environ.get("FIREBASE_PROJECT_ID", "").strip()
    key = os.environ.get("FIREBASE_API_KEY", "").strip()
    if not (pid and key):
        return None
    return {"apiKey": key, "projectId": pid,
            "authDomain": os.environ.get("FIREBASE_AUTH_DOMAIN", "").strip() or f"{pid}.firebaseapp.com"}


def public_config() -> dict:
    return {"otp_mode": otp_mode(), "firebase": firebase_config() if otp_mode() == "firebase" else None,
            "demo_mode": os.environ.get("DEMO_MODE", "true").lower() == "true",
            "otp_length": 6, "resend_after": OTP_RESEND_AFTER, "langs": list(LANGS)}


# ------------------------------------------------------------------ OTP (demo mode, checked on our server)
def _otp_row(mobile: str) -> dict:
    r = ledger._one("SELECT * FROM otps WHERE mobile = ?", (mobile,))
    if r:
        d = dict(r)
        d["sends"] = json.loads(d["sends"] or "[]")
        return d
    return {"mobile": mobile, "code_hash": None, "expires_at": 0, "attempts": 0, "sends": [],
            "signup_hash": None, "signup_until": 0}


def _save_otp(d: dict) -> None:
    with ledger._lock:
        ledger.db().execute(
            """INSERT INTO otps(mobile, code_hash, expires_at, attempts, sends, signup_hash, signup_until)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(mobile) DO UPDATE SET code_hash=excluded.code_hash,
               expires_at=excluded.expires_at, attempts=excluded.attempts, sends=excluded.sends,
               signup_hash=excluded.signup_hash, signup_until=excluded.signup_until""",
            (d["mobile"], d["code_hash"], d["expires_at"], d["attempts"], json.dumps(d["sends"]),
             d["signup_hash"], d["signup_until"]))
        ledger.db().commit()


def device_hash(device: str | None) -> str | None:
    return _hash(f"device:{device}") if device and len(device) <= 200 else None


def send_otp(raw_mobile: str, device: str | None = None) -> dict:
    if otp_mode() != "demo":
        raise AuthError("use_firebase", 409)
    mobile = normalize_mobile(raw_mobile)
    if not mobile:
        raise AuthError("invalid_mobile", 422)
    if mobile == DEMO_MOBILE:
        raise AuthError("demo_number", 422)
    # Demo mode shows the OTP on screen, so it proves nothing about who owns the number. A shop that
    # already exists may therefore only be opened in demo mode from the browser that created it.
    # Real SMS (Firebase) has no such limit.
    shop = get_shop_by_mobile(mobile)
    if shop and not shop["is_demo"] and not device_allowed(shop, device):
        raise AuthError("other_device", 403)
    now = time.time()
    d = _otp_row(mobile)
    d["sends"] = [t for t in d["sends"] if now - t < 3600]
    if d["sends"] and now - d["sends"][-1] < OTP_RESEND_AFTER:
        raise AuthError("too_soon", 429, retry_after=int(OTP_RESEND_AFTER - (now - d["sends"][-1])) + 1)
    if len(d["sends"]) >= OTP_MAX_SENDS_PER_HOUR:
        raise AuthError("too_many", 429, retry_after=int(3600 - (now - d["sends"][0])) + 1)
    code = f"{secrets.randbelow(10**6):06d}"
    d.update(code_hash=_hash(f"{mobile}:{code}"), expires_at=now + OTP_TTL, attempts=0)
    d["sends"].append(now)
    _save_otp(d)
    return {"ok": True, "mobile": mobile, "expires_in": OTP_TTL, "resend_after": OTP_RESEND_AFTER,
            "demo_otp": code}   # demo mode only: there is no SMS, so the code is shown on screen


def verify_otp(raw_mobile: str, code: str, device: str | None = None) -> dict:
    if otp_mode() != "demo":
        raise AuthError("use_firebase", 409)
    mobile = normalize_mobile(raw_mobile)
    if not mobile:
        raise AuthError("invalid_mobile", 422)
    if not re.fullmatch(r"\d{6}", (code or "").strip()):
        raise AuthError("invalid_otp_format", 422)
    d = _otp_row(mobile)
    now = time.time()
    if not d["code_hash"] or now > d["expires_at"]:
        raise AuthError("otp_expired", 410)
    if d["attempts"] >= OTP_MAX_ATTEMPTS:
        raise AuthError("too_many_attempts", 429)
    if not hmac.compare_digest(d["code_hash"], _hash(f"{mobile}:{code.strip()}")):
        d["attempts"] += 1
        _save_otp(d)
        left = OTP_MAX_ATTEMPTS - d["attempts"]
        raise AuthError("wrong_otp" if left else "too_many_attempts", 401 if left else 429, attempts_left=left)
    d.update(code_hash=None, expires_at=0, attempts=0)   # a code works once
    _save_otp(d)
    return phone_verified(mobile, device)


# ------------------------------------------------------------------ OTP (Firebase mode, checked by Google)
_certs: dict = {"keys": {}, "until": 0.0}
_certs_lock = threading.Lock()
FIREBASE_CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"


def _firebase_certs() -> dict:
    with _certs_lock:
        if time.time() < _certs["until"] and _certs["keys"]:
            return _certs["keys"]
        with urllib.request.urlopen(FIREBASE_CERTS_URL, timeout=10) as r:
            keys = json.loads(r.read().decode())
            m = re.search(r"max-age=(\d+)", r.headers.get("Cache-Control", ""))
        _certs.update(keys=keys, until=time.time() + (int(m.group(1)) if m else 3600))
        return keys


def verify_firebase_token(id_token: str, certs: dict | None = None) -> str:
    """Checks a Firebase ID token the way Firebase documents it and returns the verified 10-digit mobile."""
    import jwt
    from cryptography.x509 import load_pem_x509_certificate

    cfg = firebase_config()
    if not cfg:
        raise AuthError("firebase_not_configured", 503)
    try:
        header = jwt.get_unverified_header(id_token)
        pem = (certs or _firebase_certs()).get(header.get("kid", ""))
        if not pem or header.get("alg") != "RS256":
            raise AuthError("bad_token", 401)
        key = load_pem_x509_certificate(pem.encode()).public_key()
        claims = jwt.decode(id_token, key, algorithms=["RS256"], audience=cfg["projectId"],
                            issuer=f"https://securetoken.google.com/{cfg['projectId']}",
                            options={"require": ["exp", "iat", "aud", "iss", "sub"]}, leeway=60)
    except AuthError:
        raise
    except Exception:
        raise AuthError("bad_token", 401)
    if not claims.get("sub") or claims.get("auth_time", 0) > time.time() + 60:
        raise AuthError("bad_token", 401)
    mobile = normalize_mobile(claims.get("phone_number"))
    if not mobile or not str(claims.get("phone_number", "")).startswith("+91"):
        raise AuthError("invalid_mobile", 422)
    return mobile


def firebase_login(id_token: str, device: str | None = None) -> dict:
    return phone_verified(verify_firebase_token(id_token), device)


# ------------------------------------------------------------------ after the phone is verified
def get_shop_by_mobile(mobile: str) -> dict | None:
    r = ledger._one("SELECT * FROM shops WHERE mobile = ?", (mobile,))
    return dict(r) if r else None


def get_shop(sid: int) -> dict | None:
    r = ledger._one("SELECT * FROM shops WHERE id = ?", (sid,))
    return dict(r) if r else None


def phone_verified(mobile: str, device: str | None = None) -> dict:
    """Existing shop: log in. New number: hand back a short-lived ticket for the shop-details form."""
    shop = get_shop_by_mobile(mobile)
    if shop:
        if not shop.get("device_hash") and device_hash(device):      # shops from before device binding
            with ledger._lock:
                ledger.db().execute("UPDATE shops SET device_hash = ? WHERE id = ?", (device_hash(device), shop["id"]))
                ledger.db().commit()
        return {"status": "logged_in", "token": create_session(shop["id"]), "shop": public_shop(shop)}
    ticket = secrets.token_urlsafe(24)
    d = _otp_row(mobile)
    d.update(signup_hash=_hash(f"signup:{ticket}"), signup_until=time.time() + SIGNUP_TTL)
    _save_otp(d)
    return {"status": "new", "mobile": mobile, "signup_token": f"{mobile}.{ticket}", "expires_in": SIGNUP_TTL}


def signup(signup_token: str, data: dict, device: str | None = None) -> dict:
    mobile, _, ticket = (signup_token or "").partition(".")
    mobile = normalize_mobile(mobile)
    if not mobile or not ticket:
        raise AuthError("signup_expired", 401)
    d = _otp_row(mobile)
    if not d["signup_hash"] or time.time() > d["signup_until"] or \
            not hmac.compare_digest(d["signup_hash"], _hash(f"signup:{ticket}")):
        raise AuthError("signup_expired", 401)
    clean = validate_profile(data)
    if get_shop_by_mobile(mobile):
        raise AuthError("already_registered", 409)
    now = _now()
    with ledger._lock:
        cur = ledger.db().execute(
            """INSERT INTO shops(owner_name, mobile, shop_name, lang, email, upi_id, city, gstin, is_demo, device_hash,
               created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,0,?,?,?)""",
            (clean["owner_name"], mobile, clean["shop_name"], clean["lang"], clean["email"], clean["upi_id"],
             clean["city"], clean.get("gstin"), device_hash(device), now, now))
        ledger.db().commit()
        sid = cur.lastrowid
    d.update(signup_hash=None, signup_until=0)
    _save_otp(d)
    return {"status": "logged_in", "token": create_session(sid), "shop": public_shop(get_shop(sid))}


def update_profile(sid: int, data: dict) -> dict:
    allowed = {k: v for k, v in data.items() if k in ("owner_name", "shop_name", "lang", "email", "upi_id", "city", "gstin")}
    if not allowed:
        raise ValidationError({"_": "nothing_to_change"})
    clean = validate_profile(allowed, partial=True)
    cols = ", ".join(f"{k} = ?" for k in clean)
    with ledger._lock:
        ledger.db().execute(f"UPDATE shops SET {cols}, updated_at = ? WHERE id = ?",
                            (*clean.values(), _now(), sid))
        ledger.db().commit()
    return public_shop(get_shop(sid))


def public_shop(shop: dict | None) -> dict | None:
    if not shop:
        return None
    m = shop["mobile"]
    return {"id": shop["id"], "owner_name": shop["owner_name"], "shop_name": shop["shop_name"],
            "mobile": m, "mobile_masked": f"{m[:2]}xxxxxx{m[-2:]}", "lang": shop["lang"], "email": shop["email"],
            "upi_id": shop["upi_id"], "city": shop["city"], "gstin": shop.get("gstin"), "is_demo": bool(shop["is_demo"]),
            "gst_verify_url": gst_verify_url()}


# ------------------------------------------------------------------ open on another device
# In demo-OTP mode a shop opens only on the browser that created it. To add a phone or laptop, the shopkeeper
# opens Profile -> "open on another device" on a logged-in device: it shows a 6-digit code for 5 minutes.
# Typing it on the new device (with the shop's number) logs in there, and that device is remembered.
LINK_TTL = 300
LINK_MAX_ATTEMPTS = 5


def device_allowed(shop: dict, device: str | None) -> bool:
    if not shop.get("device_hash"):
        return True
    dh = device_hash(device) or ""
    if hmac.compare_digest(shop["device_hash"], dh):
        return True
    return bool(dh) and bool(ledger._one("SELECT 1 FROM shop_devices WHERE shop_id = ? AND device_hash = ?",
                                         (shop["id"], dh)))


def start_link(shop_id: int) -> dict:
    code = f"{secrets.randbelow(10**6):06d}"
    with ledger._lock:
        ledger.db().execute(
            """INSERT INTO device_links(shop_id, code_hash, expires_at, attempts) VALUES (?,?,?,0)
               ON CONFLICT(shop_id) DO UPDATE SET code_hash=excluded.code_hash, expires_at=excluded.expires_at,
               attempts=0""", (shop_id, _hash(f"link:{shop_id}:{code}"), time.time() + LINK_TTL))
        ledger.db().commit()
    return {"code": code, "expires_in": LINK_TTL}


def verify_link(raw_mobile: str, code: str, device: str) -> dict:
    mobile = normalize_mobile(raw_mobile)
    if not mobile:
        raise AuthError("invalid_mobile", 422)
    if not re.fullmatch(r"\d{6}", (code or "").strip()):
        raise AuthError("invalid_otp_format", 422)
    shop = get_shop_by_mobile(mobile)
    row = ledger._one("SELECT * FROM device_links WHERE shop_id = ?", (shop["id"],)) if shop and not shop["is_demo"] else None
    if not row or time.time() > row["expires_at"]:
        raise AuthError("link_expired", 410)
    if row["attempts"] >= LINK_MAX_ATTEMPTS:
        raise AuthError("too_many_attempts", 429)
    if not hmac.compare_digest(row["code_hash"], _hash(f"link:{shop['id']}:{code.strip()}")):
        with ledger._lock:
            ledger.db().execute("UPDATE device_links SET attempts = attempts + 1 WHERE shop_id = ?", (shop["id"],))
            ledger.db().commit()
        left = LINK_MAX_ATTEMPTS - row["attempts"] - 1
        raise AuthError("wrong_otp" if left else "too_many_attempts", 401 if left else 429, attempts_left=left)
    with ledger._lock:
        ledger.db().execute("DELETE FROM device_links WHERE shop_id = ?", (shop["id"],))     # a code works once
        dh = device_hash(device)
        if dh and not ledger._one("SELECT 1 FROM shop_devices WHERE shop_id = ? AND device_hash = ?", (shop["id"], dh)):
            ledger.db().execute("INSERT INTO shop_devices(shop_id, device_hash, created_at) VALUES (?,?,?)",
                                (shop["id"], dh, _now()))
        ledger.db().commit()
    return {"status": "logged_in", "token": create_session(shop["id"]), "shop": public_shop(shop)}


# ------------------------------------------------------------------ sessions
def create_session(sid: int) -> str:
    token = secrets.token_urlsafe(32)
    with ledger._lock:
        ledger.db().execute("INSERT INTO sessions(token_hash, shop_id, created_at, expires_at) VALUES (?,?,?,?)",
                            (_hash(f"session:{token}"), sid, _now(), time.time() + SESSION_DAYS * 86400))
        ledger.db().commit()
    from . import pinlock
    pinlock.mark_active(_hash(f"session:{token}"))       # a fresh login is an unlocked phone
    return token


def session_info(token: str | None) -> dict | None:
    """Hash and age (seconds) of a live session, for the PIN lock."""
    if not token or len(token) > 200:
        return None
    h = _hash(f"session:{token}")
    r = ledger._one("SELECT created_at FROM sessions WHERE token_hash = ? AND expires_at > ?", (h, time.time()))
    if not r:
        return None
    from datetime import datetime
    age = (datetime.now() - datetime.fromisoformat(r[0])).total_seconds()
    return {"hash": h, "age": age}


def shop_for_session(token: str | None) -> dict | None:
    if not token or len(token) > 200:
        return None
    r = ledger._one("""SELECT s.* FROM sessions x JOIN shops s ON s.id = x.shop_id
                       WHERE x.token_hash = ? AND x.expires_at > ?""", (_hash(f"session:{token}"), time.time()))
    return dict(r) if r else None


def end_session(token: str | None) -> None:
    if token:
        from . import pinlock
        pinlock.drop_session(_hash(f"session:{token}"))
        with ledger._lock:
            ledger.db().execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(f"session:{token}"),))
            ledger.db().commit()


def demo_login(fresh: bool | None = None) -> dict:
    """Open the demo shop without an OTP.

    At the finale many mentors try the demo on their own phones at once. With one shared demo shop their
    entries would mix and one "reset" would wipe everyone's. So each demo login gets its OWN copy of the
    demo shop, with the same starting data (DEMO_PER_VISITOR=false keeps the old single shared shop)."""
    if os.environ.get("DEMO_MODE", "true").lower() != "true":
        raise AuthError("demo_off", 403)
    ledger.db()
    if fresh is None:
        fresh = os.environ.get("DEMO_PER_VISITOR", "true").lower() == "true"
    shop_id = ledger.new_demo_shop() if fresh else ledger.DEMO_SHOP_ID
    return {"status": "logged_in", "token": create_session(shop_id), "shop": public_shop(get_shop(shop_id))}


# ------------------------------------------------------------------ UPI QR and pay links
def upi_uri(upi_id: str, payee: str, amount: float | None = None, note: str | None = None) -> str:
    """Standard UPI deep link (NPCI format) that every UPI app understands."""
    parts = [f"pa={quote(upi_id, safe='@.-_')}", f"pn={quote(payee[:50])}", "cu=INR"]
    if amount and amount > 0:
        parts.append(f"am={amount:.2f}")
    if note:
        parts.append(f"tn={quote(note[:50])}")
    return "upi://pay?" + "&".join(parts)


def qr_png(data: str, scale: int = 8) -> bytes:
    import segno
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="png", scale=scale, border=2, dark="#1B1210", light="#FFFFFF")
    return buf.getvalue()


def pay_link(customer: dict, shop: dict, base_url: str) -> str:
    """One unguessable link per customer and amount, reused while the balance stays the same."""
    paise = int(round(customer["balance"] * 100))
    r = ledger._one("SELECT token FROM pay_links WHERE shop_id = ? AND customer_id = ? AND amount_paise = ?",
                    (shop["id"], customer["id"], paise))
    token = r[0] if r else None
    if not token:
        token = secrets.token_urlsafe(12)
        with ledger._lock:
            ledger.db().execute("INSERT INTO pay_links(token, shop_id, customer_id, amount_paise, created_at) "
                                "VALUES (?,?,?,?,?)", (token, shop["id"], customer["id"], paise, _now()))
            ledger.db().commit()
    return f"{base_url.rstrip('/')}/pay/{token}"


def get_pay_link(token: str) -> dict | None:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,40}", token or ""):
        return None
    r = ledger._one("""SELECT p.*, s.shop_name, s.upi_id, s.is_demo, s.lang AS shop_lang, c.name AS customer_name,
                       c.lang AS customer_lang FROM pay_links p JOIN shops s ON s.id = p.shop_id
                       JOIN customers c ON c.id = p.customer_id WHERE p.token = ?""", (token,))
    if not r:
        return None
    d = dict(r)
    # always ask for what is due NOW: an old link must not ask again for money already paid
    now_due = ledger._one("SELECT COALESCE(SUM(effect_paise), 0) FROM entries WHERE customer_id = ? AND shop_id = ?",
                          (d["customer_id"], d["shop_id"]))[0]
    d["amount"] = max(now_due, 0) / 100
    d["settled"] = now_due <= 0
    d["uri"] = upi_uri(d["upi_id"], d["shop_name"], d["amount"] or None, f"Khata {d['customer_name']}")
    return d
