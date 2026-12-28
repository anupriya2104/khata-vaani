"""Khata Vaani HTTP API + static web app (FastAPI)."""
from __future__ import annotations

import hashlib
import html
import os
import secrets
import time
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import accounts, db, dialog, guard, hisaab, invoice, kharid, ledger, limits, llm, pinlock, reminders, speech, supplier, vaada
from .numbers import valid_phone
from .replies import money

STATIC = Path(__file__).resolve().parent.parent / "static"
app = FastAPI(title="Khata Vaani", version="2.0")

# API paths anyone may call without logging in; everything else under /api/ needs a shop session.
PUBLIC_API = ("/api/health", "/api/auth/", "/api/welcome")
# signed-in calls that still work while the PIN lock is on: the lock screen itself and the shop's name
PIN_FREE = ("/api/pin/", "/api/me")


def _base_url(request: Request) -> str:
    """The address the browser used, https when the host (e.g. Render) says the original request was."""
    base = str(request.base_url)
    if request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https" and base.startswith("http://"):
        base = "https://" + base[len("http://"):]
    return base


class ShopSession:
    """Finds the signed-in shop from the session cookie and makes every ledger query use that shop."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        req = Request(scope)
        path = scope["path"]
        if path == "/api/health":       # answers without the database (Render's health check)
            return await self.inner(scope, receive, send)
        shop = accounts.shop_for_session(req.cookies.get(accounts.COOKIE))
        scope.setdefault("state", {})["shop"] = shop
        if path.startswith("/api/") and not path.startswith(PUBLIC_API) and not shop:
            return await JSONResponse({"error": "login_required"}, status_code=401)(scope, receive, send)
        if path == "/" and not shop:
            return await RedirectResponse("/login", status_code=302)(scope, receive, send)
        if shop and path.startswith("/api/") and not path.startswith(PUBLIC_API + PIN_FREE):
            info = accounts.session_info(req.cookies.get(accounts.COOKIE))
            if info and pinlock.is_locked(shop, info["hash"]):
                return await JSONResponse({"error": "pin_locked"}, status_code=423)(scope, receive, send)
            if info:
                pinlock.mark_active(info["hash"])
        t_shop = ledger.CURRENT_SHOP.set(shop["id"] if shop else ledger.DEMO_SHOP_ID)
        t_base = reminders.BASE_URL.set(_base_url(req))
        t_lang = reminders.APP_LANG.set((req.headers.get("x-kv-lang") or "").strip()[:5])
        try:
            await self.inner(scope, receive, send)
        finally:
            ledger.CURRENT_SHOP.reset(t_shop)
            reminders.BASE_URL.reset(t_base)
            reminders.APP_LANG.reset(t_lang)


app.add_middleware(ShopSession)


@app.exception_handler(accounts.AuthError)
def _auth_error(_req: Request, e: accounts.AuthError):
    return JSONResponse({"error": e.code, **e.extra}, status_code=e.status)


@app.exception_handler(accounts.ValidationError)
def _validation_error(_req: Request, e: accounts.ValidationError):
    return JSONResponse({"error": "invalid", "errors": e.errors}, status_code=422)


def _shop(request: Request) -> dict:
    shop = request.scope.get("state", {}).get("shop")
    if not shop:
        raise HTTPException(401, "login required")
    return shop


def _device(request: Request) -> str:
    """This browser's long-lived device id (created on first use, sent back as a cookie)."""
    dev = request.cookies.get(accounts.DEVICE_COOKIE) or ""
    if not (16 <= len(dev) <= 200):
        dev = request.scope.setdefault("state", {}).get("new_device") or secrets.token_urlsafe(24)
        request.scope["state"]["new_device"] = dev
    return dev


def _login_response(request: Request, result: dict) -> JSONResponse:
    """Puts the session in an HttpOnly cookie; the token never reaches page scripts."""
    token = result.pop("token", None)
    resp = JSONResponse(result)
    secure = _base_url(request).startswith("https://")
    if token:
        resp.set_cookie(accounts.COOKIE, token, max_age=accounts.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")
    new_dev = request.scope.get("state", {}).get("new_device")
    if new_dev:
        resp.set_cookie(accounts.DEVICE_COOKIE, new_dev, max_age=365 * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")
    return resp


_ip_sends: dict[str, list[float]] = defaultdict(list)


def _limit_ip(request: Request, per_hour: int = 20) -> None:
    ip = request.client.host if request.client else "?"
    now = time.time()
    _ip_sends[ip] = [t for t in _ip_sends[ip] if now - t < 3600]
    if len(_ip_sends[ip]) >= per_hour:
        raise accounts.AuthError("too_many", 429, retry_after=int(3600 - (now - _ip_sends[ip][0])) + 1)
    _ip_sends[ip].append(now)


class Utterance(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    text: str = Field(default="", max_length=500)
    lang_hint: str | None = None
    lang: str | None = None   # shop language chosen in the app: replies always use it
    button: bool = False      # a tapped button's fixed command: never sent to the AI (no waiting)


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    lang: str = "hi"


class ManualEntry(BaseModel):
    type: str
    amount: float = Field(gt=0, lt=10_000_000)
    customer_id: int | None = None
    new_name: str | None = Field(default=None, max_length=60)
    phone: str | None = None
    nickname: str | None = Field(default=None, max_length=30)
    item: str | None = Field(default=None, max_length=60)
    quantity: float | None = None
    unit: str | None = None
    lang: str = "hi"
    confirm_unusual: bool = False     # the shopkeeper saw the unusual-amount warning and pressed Save again


class ContactIn(BaseModel):
    phone: str | None = None
    nickname: str | None = Field(default=None, max_length=30)
    lang: str | None = None


class ProductIn(BaseModel):
    category: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=60)
    brand: str | None = Field(default=None, max_length=40)
    size: float | None = Field(default=None, gt=0, lt=100000)
    size_unit: str | None = None
    unit: str = "packet"
    low_stock: float = Field(default=5, ge=0, lt=100000)
    aliases: str | None = Field(default=None, max_length=200)
    opening_stock: float = Field(default=0, ge=0, lt=1_000_000)
    cost: float | None = Field(default=None, ge=0, lt=10_000_000)
    price: float | None = Field(default=None, ge=0, lt=10_000_000)     # selling price a unit


class ProductPatch(BaseModel):
    category: str | None = Field(default=None, max_length=30)
    name: str | None = Field(default=None, max_length=60)
    brand: str | None = Field(default=None, max_length=40)
    size: float | None = Field(default=None, gt=0, lt=100000)
    size_unit: str | None = None
    unit: str | None = None
    low_stock: float | None = Field(default=None, ge=0, lt=100000)
    aliases: str | None = Field(default=None, max_length=200)
    active: int | None = Field(default=None, ge=0, le=1)
    price: float | None = Field(default=None, ge=0, lt=10_000_000)     # 0 clears it


class StockIn(BaseModel):
    qty: float = Field(gt=-1_000_000, lt=1_000_000)
    kind: str = "purchase"      # purchase = goods arrived; adjust = count correction (may be negative)
    cost: float | None = Field(default=None, ge=0, lt=10_000_000)
    note: str | None = Field(default=None, max_length=200)


@app.on_event("startup")
def _startup() -> None:
    # A database that is waking up (Neon suspends idle ones) or briefly unreachable must not crash the app into
    # Render's "502 Bad Gateway": try a few times, then start anyway - every request tries again, and
    # /api/health says what is wrong.
    import logging
    import time
    for attempt in range(1, 4):
        try:
            ledger.db()
            logging.getLogger("khata").warning("database connected")
            return
        except Exception as e:                       # noqa: BLE001
            logging.getLogger("khata").error("database not reachable (try %s of 3): %s", attempt, e)
            time.sleep(2)
    logging.getLogger("khata").error("starting without the database; it will be retried on every request")


class MobileIn(BaseModel):
    mobile: str = Field(max_length=20)


class OtpIn(BaseModel):
    mobile: str = Field(max_length=20)
    otp: str = Field(max_length=10)


class FirebaseIn(BaseModel):
    id_token: str = Field(min_length=20, max_length=5000)


class SignupIn(BaseModel):
    signup_token: str = Field(max_length=200)
    owner_name: str = Field(default="", max_length=200)
    shop_name: str = Field(default="", max_length=200)
    lang: str = Field(default="", max_length=10)
    email: str | None = Field(default=None, max_length=300)
    upi_id: str = Field(default="", max_length=300)
    city: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)
    upi_confirmed: bool = False
    accept_terms: bool = False
    starter_items: bool = True       # start with the common product list (billing by voice works on day one)


class ProfileIn(BaseModel):
    owner_name: str | None = Field(default=None, max_length=200)
    shop_name: str | None = Field(default=None, max_length=200)
    lang: str | None = Field(default=None, max_length=10)
    email: str | None = Field(default=None, max_length=300)
    upi_id: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)   # "" removes it


# ---------------------------------------------------------------- sign-up and login
@app.get("/api/auth/config")
def auth_config() -> dict:
    return accounts.public_config()


@app.post("/api/auth/otp/send")
def otp_send(body: MobileIn, request: Request) -> dict:
    _limit_ip(request)
    return accounts.send_otp(body.mobile, request.cookies.get(accounts.DEVICE_COOKIE))


@app.post("/api/auth/otp/verify")
def otp_verify(body: OtpIn, request: Request):
    return _login_response(request, accounts.verify_otp(body.mobile, body.otp, _device(request)))


@app.post("/api/auth/firebase")
def firebase_verify(body: FirebaseIn, request: Request):
    return _login_response(request, accounts.firebase_login(body.id_token, _device(request)))


@app.post("/api/auth/signup")
def signup(body: SignupIn, request: Request):
    data = body.model_dump()
    starter = data.pop("starter_items", True)
    out = accounts.signup(data.pop("signup_token"), data, _device(request))
    if starter and out.get("shop"):
        ledger.seed_starter(out["shop"]["id"])
    return _login_response(request, out)


class LinkIn(BaseModel):
    mobile: str = Field(max_length=20)
    code: str = Field(max_length=10)


@app.post("/api/link/start")
def link_start(request: Request) -> dict:
    """A logged-in (and unlocked) device asks for a code to open this shop on another device."""
    shop = request.scope["state"]["shop"]
    if shop.get("is_demo"):
        raise accounts.AuthError("demo_shop", 409)       # the demo shop opens anywhere already
    return accounts.start_link(shop["id"])


@app.post("/api/auth/link/verify")
def link_verify(body: LinkIn, request: Request):
    _limit_ip(request)
    return _login_response(request, accounts.verify_link(body.mobile, body.code, _device(request)))


@app.post("/api/auth/demo")
def demo_login(request: Request):
    return _login_response(request, accounts.demo_login())


@app.post("/api/auth/logout")
def logout(request: Request):
    accounts.end_session(request.cookies.get(accounts.COOKIE))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(accounts.COOKIE, path="/")
    return resp


# ---------------------------------------------------------------- PIN lock
class PinIn(BaseModel):
    pin: str = Field(default="", max_length=8)
    new_pin: str | None = Field(default=None, max_length=8)


def _pin_ctx(request: Request) -> tuple[dict, dict]:
    shop = _shop(request)
    info = accounts.session_info(request.cookies.get(accounts.COOKIE))
    if not shop or not info:
        raise HTTPException(401, "login_required")
    return shop, info


def _pin_call(fn, request: Request):
    try:
        return fn()
    except pinlock.PinError as e:
        if e.code == "pin_logout":          # 10 wrong PINs: this phone must log in with OTP again
            accounts.end_session(request.cookies.get(accounts.COOKIE))
            resp = JSONResponse({"error": "pin_logout"}, status_code=401)
            resp.delete_cookie(accounts.COOKIE, path="/")
            return resp
        return JSONResponse({"error": e.code, **e.extra}, status_code=e.status)


@app.get("/api/pin/status")
def pin_status(request: Request) -> dict:
    shop, info = _pin_ctx(request)
    return pinlock.status(shop, info["hash"], info["age"])


@app.post("/api/pin/unlock")
def pin_unlock(body: PinIn, request: Request):
    shop, info = _pin_ctx(request)
    return _pin_call(lambda: pinlock.unlock(shop, info["hash"], body.pin), request)


@app.post("/api/pin/set")
def pin_set(body: PinIn, request: Request):
    shop, info = _pin_ctx(request)
    return _pin_call(lambda: pinlock.set_pin(shop, info["hash"], body.new_pin or "", body.pin or None, info["age"]), request)


@app.post("/api/pin/remove")
def pin_remove(body: PinIn, request: Request):
    shop, info = _pin_ctx(request)
    return _pin_call(lambda: pinlock.remove_pin(shop, info["hash"], body.pin), request)


class IdleIn(BaseModel):
    minutes: int = Field(ge=0, le=60)


@app.post("/api/pin/idle")
def pin_idle(body: IdleIn, request: Request):
    """Optional: also lock after some minutes without use (off by default)."""
    shop, info = _pin_ctx(request)
    return _pin_call(lambda: pinlock.set_idle_minutes(shop, info["hash"], body.minutes), request)


@app.post("/api/shop/close")
def shop_close(request: Request):
    """'Dukaan band' -> okay: with a PIN the app locks (opened again with the PIN); without one, this
    phone is logged out (opened again with the OTP)."""
    from . import closing
    shop, info = _pin_ctx(request)
    rec = closing.record_closing()   # once: a double tap returns the same closing
    if pinlock.has_pin(shop, info["hash"]):
        pinlock.lock_now(info["hash"])
        return {"result": "locked", "closing": rec}
    if shop.get("is_demo"):
        # the shared demo shop is shown on stage: a logout here would end the demo. It closes for the day on screen
        # and opens again with one tap; a real shop without a PIN is logged out (opened again with the OTP).
        return {"result": "closed_demo", "closing": rec}
    accounts.end_session(request.cookies.get(accounts.COOKIE))
    resp = JSONResponse({"result": "logged_out", "closing": rec})
    resp.delete_cookie(accounts.COOKIE, path="/")
    return resp


@app.post("/api/pin/lock")
def pin_lock(request: Request) -> dict:
    _, info = _pin_ctx(request)
    return pinlock.lock_now(info["hash"])


@app.get("/api/auth/upi-qr.png")
def upi_qr_preview(upi: str, name: str = "") -> Response:
    """Live QR preview while the shopkeeper types their UPI ID on the sign-up form."""
    if not accounts.UPI_RE.fullmatch((upi or "").strip()) or len(name) > 120:
        raise HTTPException(422, "invalid UPI ID")
    payee = accounts._clean_text(name) or "Shop"
    return Response(accounts.qr_png(accounts.upi_uri(upi.strip().lower(), payee), scale=6), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@app.get("/api/me")
def me(request: Request) -> dict:
    return accounts.public_shop(_shop(request))


@app.patch("/api/me")
def update_me(body: ProfileIn, request: Request) -> dict:
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    return accounts.update_profile(_shop(request)["id"], data)


@app.get("/api/me/qr.png")
def my_qr(request: Request) -> Response:
    s = _shop(request)
    return Response(accounts.qr_png(accounts.upi_uri(s["upi_id"], s["shop_name"])), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@app.get("/api/customers/{cid}/qr.png")
def customer_qr(cid: int, request: Request) -> Response:
    """UPI QR with this customer's due amount filled in, for sharing with the reminder."""
    s = _shop(request)
    c = ledger.get_customer(cid)
    if not c:
        raise HTTPException(404, "customer not found")
    amount = c["balance"] if c["balance"] > 0 else None
    return Response(accounts.qr_png(accounts.upi_uri(s["upi_id"], s["shop_name"], amount, f"Khata {c['name']}")),
                    media_type="image/png", headers={"Cache-Control": "no-store"})


@app.exception_handler(Exception)
async def _db_down(request: Request, exc: Exception):
    import psycopg
    if isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError)):
        return JSONResponse({"detail": "The shop's database is not reachable right now. Please try again in a minute."},
                            status_code=503)
    return JSONResponse({"detail": "Internal Server Error"}, status_code=500)


@app.get("/api/health")
def health(request: Request) -> dict:
    cfg = llm.config()
    # never touches the database itself: Render's health check must answer at once even while the database is
    # unreachable (a 15 s connection attempt here kept the deploy "In progress" forever)
    db_ok, db_err = ledger.db_state()
    return {
        "ok": True,
        "database_ok": db_ok,
        "database_error": db_err,
        "features": {
            "server_stt": speech.stt_enabled(),
            "stt_available": speech.stt_available(),
            "server_tts": speech.tts_enabled(),
            "llm": llm.enabled(),
            "llm_model": cfg["model"] if llm.enabled() else None,
            "database": "postgresql" if db.is_postgres() else "sqlite",
        },
        "messages": {
            "server_stt": None if speech.stt_enabled() else "key not set (SARVAM_API_KEY) — using browser speech",
            "llm": None if llm.enabled() else "key not set (LLM_API_KEY) — using built-in Hinglish parser",
        },
        "shop": (request.scope.get("state", {}).get("shop") or {}).get("shop_name") or (reminders.shop_name() if db_ok else None),
        "logged_in": bool(request.scope.get("state", {}).get("shop")),
        "demo_mode": os.environ.get("DEMO_MODE", "true").lower() == "true",
    }


@app.post("/api/utterance")
def utterance(u: Utterance) -> dict:
    # conversation state is kept per shop, so two shops can never continue each other's entry
    # a Telugu / Kannada screen is passed through as it is: the dialog then replies in what was spoken (English or
    # Hindi). Swapping it for the shop's saved language forced every reply into Hindi on the demo shop.
    lang = u.lang if (u.lang in dialog.SUPPORTED_LANGS or u.lang in dialog.SCREEN_ONLY) \
        else (reminders.current_shop().get("lang") or "hi")
    return dialog.handle(f"{ledger.shop_id()}:{u.session_id}", u.text, u.lang_hint, lang, button=u.button)


@app.post("/api/stt")
async def stt(audio: UploadFile = File(...), lang: str | None = Form(default=None)):
    if not speech.stt_available():
        return JSONResponse({"error": "key not set", "detail": "SARVAM_API_KEY is not configured"}, status_code=503)
    data = await audio.read()
    if not data:
        raise HTTPException(400, "empty audio")
    if len(data) > 5_000_000:
        raise HTTPException(413, "audio too long (max ~30 s)")
    try:
        return speech.transcribe(data, audio.filename or "speech.webm", audio.content_type or "audio/webm", lang)
    except Exception as e:  # network / provider error -> client falls back to browser speech
        return JSONResponse({"error": "stt_failed", "detail": str(e)[:300]}, status_code=502)


@app.post("/api/tts")
def tts(t: TTSIn):
    if not speech.tts_enabled():
        return JSONResponse({"error": "key not set"}, status_code=503)
    try:
        audio = speech.synthesize(t.text, t.lang)
    except Exception as e:
        return JSONResponse({"error": "tts_failed", "detail": str(e)[:300]}, status_code=502)
    return Response(audio, media_type="audio/wav")


@app.get("/api/summary")
def summary() -> dict:
    s = ledger.summary()
    s["sales"] = ledger.sales_today()
    s["low_stock"] = sum(1 for p in ledger.list_products() if p["low"])
    s["questions"] = len(hisaab.open_questions())
    return s


# ----------------------------------------------------------------- catalogue, stock, bills
@app.get("/api/products")
def products(all: bool = False) -> list[dict]:
    return ledger.list_products(include_inactive=all)


@app.get("/api/stock/value")
def stock_value() -> dict:
    return ledger.stock_value()


@app.post("/api/products")
def new_product(body: ProductIn) -> dict:
    try:
        return ledger.create_product(**body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/products/{pid}")
def edit_product(pid: int, body: ProductPatch) -> dict:
    try:
        p = ledger.update_product(pid, **body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not p:
        raise HTTPException(404, "product not found")
    return p


@app.post("/api/products/{pid}/stock")
def product_stock(pid: int, body: StockIn) -> dict:
    if body.kind not in ("purchase", "adjust"):
        raise HTTPException(422, "kind must be purchase or adjust")
    try:
        return ledger.add_stock(pid, body.qty, cost=body.cost, note=body.note, kind=body.kind)
    except ValueError as e:
        raise HTTPException(404 if "no such" in str(e) else 422, str(e))


class DamageIn(BaseModel):
    qty: float = Field(gt=0, lt=1_000_000)
    reason: str = Field(default="spoiled", max_length=20)


@app.post("/api/stock-moves/{mid}/undo")
def stock_undo(mid: int) -> dict:
    """Take back a wrong goods-in or count entry (an opposite entry is written; nothing is deleted)."""
    try:
        return {"product": ledger.undo_stock_move(mid)}
    except KeyError:
        raise HTTPException(404, "stock entry not found")
    except ValueError as e:
        raise HTTPException(409, str(e))


class PurchaseLine(BaseModel):
    product_id: int | None = None
    name: str | None = Field(default=None, max_length=60)          # a new item, when product_id is empty
    unit: str = "packet"
    qty: float = Field(gt=0, lt=1_000_000)
    amount: float = Field(ge=0, lt=10_000_000)                    # cost of this line (qty × rate)


class PurchaseIn(BaseModel):
    supplier: str = Field(min_length=1, max_length=60)
    invoice_no: str | None = Field(default=None, max_length=40)
    lines: list[PurchaseLine] = Field(min_length=1, max_length=100)
    paid: float = Field(default=0, ge=0, lt=10_000_000)
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@app.post("/api/purchases")
def purchase(body: PurchaseIn) -> dict:
    """A supplier's purchase invoice: every item goes into stock with its cost, and the bill goes on the
    supplier's khata (less anything paid now)."""
    try:
        return supplier.purchase(body.supplier, [l.model_dump() for l in body.lines], body.invoice_no,
                                 body.paid, body.due_date)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/products/{pid}/damage")
def product_damage(pid: int, body: DamageIn) -> dict:
    """Spoiled / expired / broken / eaten by rats: out of stock, reason kept (not a sale, not an expense)."""
    prod = ledger.get_product(pid)
    if not prod:
        raise HTTPException(404, "product not found")
    qty = min(body.qty, max(prod["stock"], 0)) if prod.get("counted") else body.qty
    if qty <= 0:
        raise HTTPException(422, "nothing in stock")
    return ledger.record_damage(pid, qty, body.reason, "form")


@app.get("/api/products/{pid}/moves")
def product_moves(pid: int) -> list[dict]:
    return ledger.stock_moves(pid, 100)


# ----------------------------------------------------------------- supplier khata: what the shop owes wholesalers
class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: str | None = Field(default=None, max_length=20)
    upi: str | None = Field(default=None, max_length=60)
    gstin: str | None = Field(default=None, max_length=20)


class SupplierEdit(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    phone: str | None = Field(default=None, max_length=20)
    upi: str | None = Field(default=None, max_length=60)
    gstin: str | None = Field(default=None, max_length=20)      # "" removes it


class SupplierEntryIn(BaseModel):
    type: str = Field(pattern="^(goods|paid)$")
    amount: float = Field(gt=0, lt=10_000_000)
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@app.get("/api/suppliers")
def suppliers_list() -> dict:
    sups = supplier.list_suppliers()
    return {"suppliers": sups, "total": round(sum(x["balance"] for x in sups), 2),
            "due": [x for x in sups if x["balance"] > 0 and x["due_days"] is not None and x["due_days"] <= 2]}


@app.post("/api/suppliers")
def suppliers_add(body: SupplierIn) -> dict:
    try:
        return supplier.create(body.name, body.phone, body.upi, body.gstin)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/suppliers/{sid}")
def supplier_one(sid: int) -> dict:
    s = supplier.get(sid)
    if not s:
        raise HTTPException(404, "supplier not found")
    return {"supplier": s, "entries": supplier.entries(sid)}


@app.patch("/api/suppliers/{sid}")
def supplier_edit(sid: int, body: SupplierEdit) -> dict:
    try:
        return supplier.update(sid, body.phone, body.upi, body.name, body.gstin)
    except KeyError:
        raise HTTPException(404, "supplier not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/suppliers/{sid}/entries")
def supplier_entry(sid: int, body: SupplierEntryIn) -> dict:
    try:
        return supplier.add_entry(sid, body.type, body.amount, due=body.due_date, lang="hi")
    except KeyError:
        raise HTTPException(404, "supplier not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/suppliers/entries/{eid}/undo")
def supplier_undo(eid: int) -> dict:
    try:
        return supplier.undo(eid)
    except KeyError:
        raise HTTPException(404, "entry not found")
    except ValueError as e:
        raise HTTPException(409, str(e))


# ----------------------------------------------------------------- kal kya lana hai: the shopping list
class BuyAdd(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    qty: float | None = Field(default=None, gt=0, lt=100_000)
    unit: str | None = Field(default=None, max_length=10)


class BuyPatch(BaseModel):
    qty: float | None = Field(default=None, ge=0, lt=100_000)
    bought: bool | None = None


@app.get("/api/buylist")
def buy_list() -> dict:
    return {"items": kharid.get_list(), "days": kharid.DAYS}


@app.post("/api/buylist/items")
def buy_add(body: BuyAdd) -> dict:
    try:
        return {"items": kharid.add(body.name, body.qty, body.unit), "days": kharid.DAYS}
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/buylist/items/{iid}")
def buy_edit(iid: int, body: BuyPatch) -> dict:
    try:
        items = None
        if body.qty is not None:
            items = kharid.set_qty(iid, body.qty)
        if body.bought is not None:
            items = kharid.mark_bought(iid, body.bought)
        return {"items": items if items is not None else kharid.get_list(), "days": kharid.DAYS}
    except KeyError:
        raise HTTPException(404, "item not on the list")


@app.delete("/api/buylist/items/{iid}")
def buy_remove(iid: int) -> dict:
    try:
        return {"items": kharid.remove(iid), "days": kharid.DAYS}
    except KeyError:
        raise HTTPException(404, "item not on the list")


@app.get("/api/bills")
def bills(today: bool = False, limit: int = 50) -> list[dict]:
    return ledger.list_bills(min(max(limit, 1), 200), today_only=today)


@app.get("/api/bills/{bid}")
def bill(bid: int) -> dict:
    b = ledger.get_bill(bid)
    if not b:
        raise HTTPException(404, "bill not found")
    return dict(b, invoice_url=reminders.base_url().rstrip("/") + invoice.path_for(bid))


def _pdf_response(data: bytes, no: int) -> Response:
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="invoice-{no}.pdf"', "Cache-Control": "no-store"})


@app.get("/api/bills/{bid}/invoice.pdf")
def bill_pdf(bid: int) -> Response:
    data = invoice.pdf(bid)
    if not data:
        raise HTTPException(404, "bill not found")
    return _pdf_response(data, ledger.bill_no(bid))


@app.get("/invoice/{token}.pdf")
def public_invoice(token: str) -> Response:
    """The customer's copy, from the link in the WhatsApp message: no login, the signed link is the key."""
    ids = invoice.open_link(token)
    if not ids:
        raise HTTPException(404, "invoice not found")
    t_shop = ledger.CURRENT_SHOP.set(ids[0])
    try:
        data = invoice.pdf(ids[1])
        if not data:
            raise HTTPException(404, "invoice not found")
        return _pdf_response(data, ledger.bill_no(ids[1]))
    finally:
        ledger.CURRENT_SHOP.reset(t_shop)


@app.post("/api/bills/{bid}/void")
def void(bid: int) -> dict:
    try:
        return ledger.void_bill(bid, transcript="(button)")
    except ValueError as e:
        raise HTTPException(404 if "no such" in str(e) else 409, str(e))


@app.get("/api/customers")
def customers() -> list[dict]:
    out = ledger.list_customers()
    live = vaada.active_map()
    lims = limits.all_map()
    for c in out:
        p = live.get(c["id"]) if c["balance"] > 0 else None
        c["promise"] = {"status": p["status"], "due": p["due_date"], "amount": p["amount"]} if p else None
        c["limit"] = lims.get(c["id"])
    return out


@app.get("/api/customers/{cid}")
def customer(cid: int) -> dict:
    c = ledger.get_customer(cid)
    if not c:
        raise HTTPException(404, "customer not found")
    a = vaada.active(cid)
    c["balance"] = ledger.balance(cid)
    c["limit"] = limits.get(cid)
    return {"customer": c, "entries": _marked(ledger.list_entries(cid, 200)), "reminder": reminders.draft(c),
            "hisaab": hisaab.status(cid, reminders.base_url()),
            "promise": a, "promise_record": vaada.record(cid),
            "promises": [p for p in vaada.for_customer(cid) if p["status"] not in ("replaced",)][-10:]}


class LimitIn(BaseModel):
    limit: float | None = Field(default=None, ge=0, le=10_000_000)


@app.post("/api/customers/{cid}/limit")
def set_limit(cid: int, body: LimitIn) -> dict:
    """Credit limit from the customer's page; 0 or empty removes it (a new row: limits are append-only)."""
    if not ledger.get_customer(cid):
        raise HTTPException(404, "customer not found")
    return {"limit": limits.set_limit(cid, body.limit or None, source="form")}


class PromiseIn(BaseModel):
    customer_id: int
    due: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount: float | None = Field(default=None, gt=0, lt=10_000_000)


@app.get("/api/promises")
def promises() -> dict:
    """Due today, missed and still unpaid, and due in the next 7 days."""
    return vaada.board()


@app.post("/api/promises")
def add_promise(m: PromiseIn) -> dict:
    """Typed promise from the customer sheet. Without an amount, the whole balance is promised."""
    c = ledger.get_customer(m.customer_id)
    if not c:
        raise HTTPException(404, "customer not found")
    if c["balance"] <= 0:
        raise HTTPException(409, "nothing is due from this customer")
    amount = min(m.amount or c["balance"], c["balance"])
    try:
        return vaada.add(m.customer_id, amount, m.due, transcript=None, language=c.get("lang"), source="form")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/promises/{pid}/cancel")
def cancel_promise(pid: int) -> dict:
    try:
        return vaada.cancel(pid)
    except ValueError as e:
        raise HTTPException(409, str(e))


def _marked(rows: list[dict]) -> list[dict]:
    """Add what the customer said about each entry: ok / wrong / resolved."""
    marks = hisaab.entry_marks([r["id"] for r in rows])
    for r in rows:
        r["customer_mark"] = marks.get(r["id"])
    return rows


class HisaabToggle(BaseModel):
    active: bool


@app.get("/api/customers/{cid}/hisaab")
def hisaab_link(cid: int) -> dict:
    if not ledger.get_customer(cid):
        raise HTTPException(404, "customer not found")
    return {"active": True, "url": hisaab.link_for(cid, reminders.base_url())}


# The hisaab QR card: a small printed card for the customer to keep. Scanning it opens their own hisaab page
# (every entry, the balance, "सही / गलत" buttons); a second code pays the shop by UPI. Only while the link is on.
CARD_TEXT = {
    "hi": {"title": "{name} जी का खाता", "scan": "QR स्कैन करें, अपना पूरा हिसाब देखें", "what": "हर एंट्री, कितना बाकी, और 'सही / गलत' बताने का बटन",
           "pay": "UPI से भुगतान", "print": "🖨 छापें", "off": "इस ग्राहक का हिसाब-लिंक बंद है। पहले लिंक चालू करें।"},
    "en": {"title": "{name}'s account", "scan": "Scan to see your full account", "what": "Every entry, what is due, and buttons to say right / wrong",
           "pay": "Pay by UPI", "print": "🖨 Print", "off": "This customer's account link is off. Turn it on first."},
    "mr": {"title": "{name} यांचे खाते", "scan": "QR स्कॅन करा, आपला पूर्ण हिशोब पहा", "what": "प्रत्येक नोंद, किती बाकी, आणि 'बरोबर / चूक' सांगण्याचे बटण",
           "pay": "UPI ने पैसे द्या", "print": "🖨 छापा", "off": "या ग्राहकाचा हिशोब-लिंक बंद आहे. आधी लिंक चालू करा."},
    "ta": {"title": "{name} கணக்கு", "scan": "QR ஸ்கேன் செய்து உங்கள் கணக்கைப் பாருங்கள்", "what": "ஒவ்வொரு பதிவு, மீதி, சரி / தவறு சொல்லும் பொத்தான்",
           "pay": "UPI மூலம் செலுத்த", "print": "🖨 அச்சிடு", "off": "இந்த வாடிக்கையாளரின் கணக்கு இணைப்பு அணைக்கப்பட்டுள்ளது."},
    "bn": {"title": "{name}-এর খাতা", "scan": "QR স্ক্যান করে পুরো হিসাব দেখুন", "what": "প্রতিটি এন্ট্রি, কত বাকি, আর 'ঠিক / ভুল' বলার বোতাম",
           "pay": "UPI-তে টাকা দিন", "print": "🖨 প্রিন্ট", "off": "এই খদ্দেরের হিসাব-লিংক বন্ধ আছে। আগে লিংক চালু করুন।"},
}


@app.get("/api/customers/{cid}/card", response_class=HTMLResponse)
def hisaab_card(cid: int, request: Request) -> HTMLResponse:
    import html as _h

    import segno
    s = _shop(request)
    c = ledger.get_customer(cid)
    if not c:
        raise HTTPException(404, "customer not found")
    T = CARD_TEXT.get(c.get("lang") or "", CARD_TEXT["hi"])
    st = hisaab.status(cid, reminders.base_url())
    if not st["active"] and not st["ever"]:
        st = hisaab.turn_on(cid, reminders.base_url())      # the first card makes the link; a link turned off stays off
    if not st["active"]:
        return HTMLResponse(f"<!doctype html><meta charset=utf-8><p style='font:18px sans-serif;padding:24px'>{_h.escape(T['off'])}</p>",
                            status_code=409)
    qr = segno.make(st["url"], error="m").svg_data_uri(scale=6, border=2, dark="#1B1210")
    pay = ""
    if s.get("upi_id"):
        pq = segno.make(accounts.upi_uri(s["upi_id"], s["shop_name"], None, f"Khata {c['name']}"), error="m") \
            .svg_data_uri(scale=4, border=2, dark="#1B1210")
        pay = f"<div class='pay'><img src='{pq}' alt='UPI QR'><span>{_h.escape(T['pay'])}<br><b>{_h.escape(s['upi_id'])}</b></span></div>"
    first = c["name"].split()[0]
    page = f"""<!doctype html><html lang="{_h.escape(c.get('lang') or 'hi')}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{_h.escape(T['title'].format(name=first))}</title>
<style>
body {{ margin:0; background:#f4ead8; font-family:"Noto Sans Devanagari","Noto Sans",system-ui,sans-serif; color:#1b1210; }}
.card {{ width:88mm; margin:16px auto; background:#fffdf7; border:2px solid #7a1f12; border-radius:14px; padding:14px 16px; box-sizing:border-box; }}
.shop {{ font-size:13px; color:#7a1f12; font-weight:700; letter-spacing:.3px; }}
h1 {{ font-size:22px; margin:4px 0 8px; }}
.qr {{ display:block; width:58mm; height:58mm; margin:6px auto; }}
.scan {{ text-align:center; font-weight:700; font-size:15px; margin:4px 0 2px; }}
.what {{ text-align:center; font-size:12px; color:#5a4a42; margin:0 0 8px; }}
.pay {{ display:flex; gap:10px; align-items:center; border-top:1px dashed #c9b79c; padding-top:8px; font-size:12px; }}
.pay img {{ width:24mm; height:24mm; }}
.foot {{ text-align:right; font-size:10px; color:#9a8a80; margin-top:6px; }}
button {{ display:block; margin:12px auto; font-size:16px; padding:10px 18px; border-radius:10px; border:1px solid #7a1f12; background:#fff; }}
@media print {{ body {{ background:#fff; }} button {{ display:none; }} .card {{ margin:0; }} }}
</style></head><body>
<div class="card"><div class="shop">{_h.escape(s['shop_name'])}</div>
<h1>{_h.escape(T['title'].format(name=c['label']))}</h1>
<img class="qr" src="{qr}" alt="QR">
<div class="scan">{_h.escape(T['scan'])}</div><div class="what">{_h.escape(T['what'])}</div>
{pay}<div class="foot">Khata Vaani</div></div>
<button onclick="window.print()">{_h.escape(T['print'])}</button>
</body></html>"""
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@app.post("/api/customers/{cid}/hisaab")
def hisaab_toggle(cid: int, body: HisaabToggle) -> dict:
    """Turn the customer's link off, or on again with a fresh address."""
    try:
        return hisaab.turn_on(cid, reminders.base_url()) if body.active else hisaab.turn_off(cid)
    except ValueError:
        raise HTTPException(404, "customer not found")


class ShopPrefs(BaseModel):
    ask_receipt: bool


@app.get("/api/prefs")
def get_prefs() -> dict:
    return {"ask_receipt": dialog.ask_receipt_on()}


@app.post("/api/prefs")
def set_prefs(body: ShopPrefs) -> dict:
    dialog.set_ask_receipt(body.ask_receipt)
    return {"ask_receipt": dialog.ask_receipt_on()}


@app.get("/api/day-close")
def day_close(lang: str = "hi") -> dict:
    """The closing summary for the button (the same numbers 'dukaan band' speaks)."""
    from . import closing
    lang = lang if lang in closing.TEXT else ("en" if lang in ("te", "kn") else "hi")
    d = closing.day_summary()
    return {"summary": d, "text": closing.render_summary(d, lang), "self": closing.self_whatsapp(d, lang)}


@app.get("/api/closings")
def closings_list(limit: int = 30) -> dict:
    """Past day closings, newest first (figures as they were when the shop closed)."""
    from . import closing
    return {"closings": closing.list_closings(max(1, min(limit, 365)))}


class ExpenseIn(BaseModel):
    amount: float = Field(gt=0, lt=10_000_000)
    category: str = Field(default="kharcha", max_length=30)
    method: str = Field(default="cash", pattern="^(cash|upi)$")
    note: str | None = Field(default=None, max_length=80)


class CountIn(BaseModel):
    kind: str = Field(pattern="^(open|close)$")
    amount: float = Field(ge=0, lt=100_000_000)


@app.get("/api/galla")
def galla_today() -> dict:
    from . import galla
    return galla.today()


@app.post("/api/galla")
def galla_count(body: CountIn) -> dict:
    from . import galla
    galla.record_count(body.kind, body.amount, "(form)")
    return galla.today()


@app.post("/api/expenses")
def expense_add(body: ExpenseIn) -> dict:
    from . import galla
    try:
        return galla.add_expense(body.amount, body.category, body.method, body.note, "(form)")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/expenses/{xid}/reverse")
def expense_reverse(xid: int) -> dict:
    from . import galla
    try:
        return galla.reverse_expense(xid)
    except ValueError as e:
        raise HTTPException(404 if "no such" in str(e) else 409, str(e))


@app.get("/api/entries/{eid}/receipt")
def entry_receipt(eid: int) -> dict:
    try:
        return hisaab.receipt(eid, reminders.base_url())
    except ValueError as e:
        raise HTTPException(404, str(e))


class Resolve(BaseModel):
    action: str = Field(pattern="^(kept|reversed|corrected)$")
    amount: float | None = Field(default=None, gt=0, lt=10_000_000)


@app.get("/api/questions")
def questions() -> list[dict]:
    """Entries a customer marked 'galat hai' that the shopkeeper has not handled yet."""
    return hisaab.open_questions()


@app.post("/api/questions/{fid}")
def resolve_question(fid: int, body: Resolve) -> dict:
    try:
        return hisaab.resolve(fid, body.action, body.amount)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.patch("/api/customers/{cid}")
def update_contact(cid: int, body: ContactIn) -> dict:
    if body.phone and not valid_phone(body.phone):
        raise HTTPException(422, "phone must be 10 digits starting with 6-9")
    c = ledger.update_customer_contact(cid, body.phone, body.nickname, body.lang)
    if not c:
        raise HTTPException(404, "customer not found")
    return c


@app.get("/api/entries")
def entries(limit: int = 100) -> list[dict]:
    return _marked(ledger.list_entries(limit=min(max(limit, 1), 500)))


@app.post("/api/entries")
def manual_entry(m: ManualEntry):
    """Fallback form. Pressing Save on the form is the shopkeeper's confirmation.
    An amount far outside this customer's usual range is refused once (409) with the range, so the
    form can ask "are you sure?"; the second Save sends confirm_unusual and goes through."""
    if m.type not in ledger.EFFECT_SIGN:
        raise HTTPException(422, "type must be sale, credit_given or credit_received")
    cid = m.customer_id
    if cid is not None and not ledger.get_customer(cid):
        raise HTTPException(404, "customer not found")
    if cid is None and m.new_name and m.phone and not valid_phone(m.phone):
        raise HTTPException(422, "phone must be 10 digits starting with 6-9")
    if m.type != "sale" and cid is None and not m.new_name:
        raise HTTPException(422, "credit entries need a customer")
    if not m.confirm_unusual:
        g = guard.check(m.type, m.amount, cid)
        if g:   # checked before a new customer is created, so the second Save does not make a duplicate
            return JSONResponse({"error": "unusual_amount", "guard": g}, status_code=409)
    if cid is None and m.new_name:
        cid = ledger.create_customer(m.new_name, m.nickname, m.phone, m.lang,
                                     verified=bool(m.phone or m.nickname))["id"]
    e = ledger.add_entry(m.type, m.amount, cid, m.item, m.quantity, m.unit, m.lang, None, source="form")
    bal = ledger.balance(cid) if cid else None
    return {"entry": e, "balance": bal}


@app.post("/api/entries/{eid}/reverse")
def reverse(eid: int) -> dict:
    e = ledger.get_entry(eid)
    try:
        if e and e.get("bill_id"):   # money from a bill: cancel the whole bill so stock comes back too
            ledger.void_bill(e["bill_id"], transcript="(button)")
            return ledger.get_entry(eid)
        return ledger.reverse_entry(eid, transcript="(button)", language=None)
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/api/reminders")
def reminder_list() -> list[dict]:
    return reminders.all_drafts()


@app.post("/api/demo/reset")
def demo_reset(request: Request) -> dict:
    if os.environ.get("DEMO_MODE", "true").lower() != "true":
        raise HTTPException(403, "demo mode is off")
    try:
        ledger.reset_demo(_shop(request)["id"])
    except PermissionError:
        raise HTTPException(403, "only the demo shop can be reset; real shops keep their khata")
    dialog.reset_sessions()
    return {"ok": True}


@app.get("/api/welcome")
def welcome(lang: str = "hi") -> dict:
    msg = {"hi": "नमस्ते! माइक दबाकर बोलिए, जैसे: 'अनूप को 200 का उधार' या 'रमेश ने 500 दिए'।",
           "en": "Hello! Tap the mic and speak, for example: 'Anup took 200 on credit' or 'Ramesh paid 500'.",
           "ta": "வணக்கம்! மைக்கை அழுத்தி பேசுங்க, உதா: 'லட்சுமி 200 கடன்' அல்லது 'ரமேஷ் 500 கொடுத்தார்'.",
           "mr": "नमस्कार! माइक दाबून बोला, जसे: 'अनुपला दोनशे रुपये उधार' किंवा 'रमेशने पाचशे दिले'.",
           "bn": "নমস্কার! মাইক টিপে বলুন, যেমন: 'অনুপকে দুশো টাকা ধার' বা 'রমেশ পাঁচশো টাকা দিল'।",
           # Telugu / Kannada (beta): the screen is in the language, the voice is English or Hindi for now
           # (Hindi / Hinglish: the mic uses Chrome's Hindi recogniser, which mangles whole English sentences)
           "te": "నమస్కారం! మైక్ నొక్కి హిందీ / హింగ్లిష్‌లో చెప్పండి, ఉదా: 'Anup ko 200 udhaar' లేదా 'Ramesh ne 500 diye'.",
           "kn": "ನಮಸ್ಕಾರ! ಮೈಕ್ ಒತ್ತಿ ಹಿಂದಿ / ಹಿಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಹೇಳಿ, ಉದಾ: 'Anup ko 200 udhaar' ಅಥವಾ 'Ramesh ne 500 diye'."}
    text = msg.get(lang, msg["hi"])
    return {"text": text, "speak": text, "lang": lang if lang in msg else "hi"}


# ---------------------------------------------------------------- public pay page (link in the reminder)
PAY_TEXT = {
    "hi": ("बाकी रकम", "UPI ऐप से भुगतान करें", "UPI ID कॉपी करें", "कॉपी हो गया",
           "इस QR को किसी भी UPI ऐप (PhonePe, Google Pay, Paytm, BHIM) से स्कैन करें।",
           "भुगतान के बाद दुकानदार को बता दें। खाता तभी अपडेट होगा जब दुकानदार इसे लिखेंगे।",
           "डेमो दुकान: यह UPI ID असली नहीं है, भुगतान न करें।", "लिंक नहीं मिला या पुराना हो गया है।",
           "इस खाते में अभी कुछ बाकी नहीं है। धन्यवाद!"),
    "en": ("Amount due", "Pay with a UPI app", "Copy UPI ID", "Copied",
           "Scan this QR with any UPI app (PhonePe, Google Pay, Paytm, BHIM).",
           "After paying, tell the shopkeeper. Your account updates when they record it.",
           "Demo shop: this UPI ID is not real. Do not pay.", "This link was not found or has expired.",
           "Nothing is due on this account right now. Thank you!"),
    "ta": ("செலுத்த வேண்டிய தொகை", "UPI செயலியில் செலுத்துங்கள்", "UPI ID நகலெடு", "நகலெடுக்கப்பட்டது",
           "இந்த QR ஐ எந்த UPI செயலியிலும் (PhonePe, Google Pay, Paytm, BHIM) ஸ்கேன் செய்யுங்கள்.",
           "செலுத்திய பின் கடைக்காரரிடம் சொல்லுங்கள். அவர் பதிவு செய்ததும் உங்கள் கணக்கு மாறும்.",
           "டெமோ கடை: இந்த UPI ID உண்மையானது அல்ல. பணம் செலுத்த வேண்டாம்.", "இந்த இணைப்பு கிடைக்கவில்லை அல்லது காலாவதியானது.",
           "இந்த கணக்கில் இப்போது எதுவும் பாக்கி இல்லை. நன்றி!"),
    "mr": ("बाकी रक्कम", "UPI ॲपने पैसे भरा", "UPI ID कॉपी करा", "कॉपी झाले",
           "हा QR कोणत्याही UPI ॲपने (PhonePe, Google Pay, Paytm, BHIM) स्कॅन करा.",
           "पैसे भरल्यावर दुकानदारांना सांगा. त्यांनी नोंद केल्यावर तुमचे खाते अपडेट होईल.",
           "डेमो दुकान: हा UPI ID खरा नाही, पैसे भरू नका.", "ही लिंक सापडली नाही किंवा जुनी झाली आहे.",
           "या खात्यावर आत्ता काहीही बाकी नाही. धन्यवाद!"),
    "bn": ("বাকি টাকা", "UPI অ্যাপে টাকা দিন", "UPI ID কপি করুন", "কপি হয়েছে",
           "এই QR যেকোনো UPI অ্যাপ (PhonePe, Google Pay, Paytm, BHIM) দিয়ে স্ক্যান করুন।",
           "টাকা দেওয়ার পর দোকানদারকে জানান। উনি লিখলে তবেই আপনার খাতা আপডেট হবে।",
           "ডেমো দোকান: এই UPI ID আসল নয়, টাকা দেবেন না।", "এই লিংক পাওয়া যায়নি বা পুরনো হয়ে গেছে।",
           "এই খাতায় এখন কিছু বাকি নেই। ধন্যবাদ!"),
}


def _pay_page(body: str, title: str, status: int = 200, lang: str = "hi") -> HTMLResponse:
    page = f"""<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)}</title><style>
body{{margin:0;font-family:system-ui,'Noto Sans Devanagari','Noto Sans Tamil','Noto Sans Bengali',sans-serif;background:#FBF6EE;color:#3B1410}}
main{{max-width:420px;margin:0 auto;padding:24px 20px 40px;text-align:center}}
h1{{font-size:22px;margin:8px 0 4px}} .amt{{font-size:44px;font-weight:800;color:#A0521D;margin:6px 0 2px}}
.lbl{{font-size:15px;color:#6B5048}} img{{width:260px;height:260px;margin:18px auto 8px;display:block;
background:#fff;border-radius:16px;padding:10px;box-shadow:0 2px 12px rgba(59,20,16,.12)}}
.upi{{font-size:17px;font-weight:600;word-break:break-all;margin:8px 0}} .note{{font-size:14px;color:#6B5048;line-height:1.5}}
.btn{{display:block;margin:14px 0 0;padding:15px;border-radius:14px;font-size:17px;font-weight:700;text-decoration:none;border:0;width:100%}}
.pay{{background:#1F7A4D;color:#fff}} .copy{{background:#F3E7D3;color:#3B1410;cursor:pointer}}
.warn{{background:#FCE3D6;border-radius:12px;padding:10px;font-size:14px;margin-top:12px}} footer{{margin-top:24px;font-size:12px;color:#8A6B60}}
</style></head><body><main>{body}<footer>Khata Vaani</footer></main></body></html>"""
    return HTMLResponse(page, status_code=status, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@app.get("/pay/{token}", response_class=HTMLResponse)
def pay_page(token: str) -> HTMLResponse:
    p = accounts.get_pay_link(token)
    if not p:
        t = PAY_TEXT["en"]
        return _pay_page(f"<h1>Khata Vaani</h1><p class='note'>{PAY_TEXT['hi'][7]}<br>{t[7]}</p>", "Khata Vaani", 404)
    # the customer's own language; else the shop's
    lang = next((x for x in (p["customer_lang"], p["shop_lang"]) if x in PAY_TEXT), "hi")
    t = PAY_TEXT[lang]
    e = html.escape
    if p["settled"]:
        return _pay_page(f"<h1>{e(p['shop_name'])}</h1><div class='lbl'>{e(p['customer_name'])}</div>"
                         f"<p class='note' style='margin-top:18px'>{t[8]}</p>", p["shop_name"], lang=lang)
    body = f"""<h1>{e(p['shop_name'])}</h1><div class="lbl">{e(p['customer_name'])} · {t[0]}</div>
<div class="amt">{e(money(p['amount'], 'en'))}</div>
<img src="/pay/{e(token)}/qr.png" alt="UPI QR code for {e(p['upi_id'])}">
<p class="note">{t[4]}</p><div class="upi">{e(p['upi_id'])}</div>
<a class="btn pay" href="{e(p['uri'])}">{t[1]}</a>
<button class="btn copy" onclick="navigator.clipboard.writeText('{e(p['upi_id'])}').then(()=>this.textContent='{t[3]}')">{t[2]}</button>
<p class="note" style="margin-top:16px">{t[5]}</p>{f'<div class="warn">{t[6]}</div>' if p['is_demo'] else ''}"""
    return _pay_page(body, f"{p['shop_name']} · {money(p['amount'], 'en')}", lang=lang)


@app.get("/pay/{token}/qr.png")
def pay_qr(token: str) -> Response:
    p = accounts.get_pay_link(token)
    if not p or p["settled"]:
        raise HTTPException(404, "not found")
    return Response(accounts.qr_png(p["uri"]), media_type="image/png", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- the customer's own hisaab page
H_TEXT = {
    "hi": dict(hello="नमस्ते {name} जी", due="आपका बाकी", adv="आपका एडवांस जमा", zero="कुछ बाकी नहीं 🙏",
               pay="UPI से चुकाएं", entries="आपकी एंट्री (पिछली {n})", udhaar="उधार", jama="जमा", cash="नकद खरीद",
               cancelled="रद्द", items="सामान देखें", ok="✓ सही है", wrong="✗ गलत है",
               wrong_ph="क्या गलत है? (ज़रूरी नहीं) जैसे: मैंने 150 का ही लिया था", send="भेजें",
               said_ok="✓ आपने सही बताया", said_wrong="⚠ आपने गलत बताया — दुकानदार देखेंगे",
               kept="दुकानदार ने एंट्री जाँची, वही रखी", fixed="✓ दुकानदार ने ठीक कर दिया",
               private="यह पेज सिर्फ़ आपके लिए है। लिंक किसी और को न भेजें।",
               thanks_ok="धन्यवाद! आपने एंट्री सही बताई।", thanks_wrong="धन्यवाद! दुकानदार को आपका सवाल भेज दिया गया है।",
               notfound="यह लिंक नहीं मिला या दुकानदार ने बंद कर दिया है।", limit="बहुत बार जवाब दिया गया। कल फिर कोशिश करें।",
               empty="अभी कोई एंट्री नहीं है।", demo="डेमो दुकान: यह असली खाता नहीं है।", other="English"),
    "en": dict(hello="Namaste {name} ji", due="You owe", adv="Your advance", zero="Nothing due 🙏",
               pay="Pay by UPI", entries="Your entries (last {n})", udhaar="Udhaar", jama="Paid", cash="Cash purchase",
               cancelled="cancelled", items="See items", ok="✓ Correct", wrong="✗ Wrong",
               wrong_ph="What is wrong? (optional) e.g. I took only 150", send="Send",
               said_ok="✓ You marked this correct", said_wrong="⚠ You marked this wrong — the shop will check",
               kept="The shop checked and kept this entry", fixed="✓ The shop corrected this",
               private="This page is only for you. Please don't forward the link.",
               thanks_ok="Thank you! You marked the entry correct.", thanks_wrong="Thank you! Your question was sent to the shop.",
               notfound="This link was not found or the shop has turned it off.", limit="Too many answers. Please try again tomorrow.",
               empty="No entries yet.", demo="Demo shop: this is not a real account.", other="हिंदी"),
    "ta": dict(hello="வணக்கம் {name}", due="உங்கள் மீதி", adv="உங்கள் முன்பணம்", zero="மீதி இல்லை 🙏",
               pay="UPI மூலம் செலுத்துங்கள்", entries="உங்கள் பதிவுகள் (கடைசி {n})", udhaar="கடன்", jama="வரவு",
               cash="ரொக்க வாங்குதல்", cancelled="ரத்து", items="பொருட்கள்", ok="✓ சரி", wrong="✗ தவறு",
               wrong_ph="என்ன தவறு? (விருப்பம்) உதா: நான் 150 தான் வாங்கினேன்", send="அனுப்பு",
               said_ok="✓ நீங்கள் சரி என்றீர்கள்", said_wrong="⚠ நீங்கள் தவறு என்றீர்கள் — கடைக்காரர் பார்ப்பார்",
               kept="கடைக்காரர் சரிபார்த்து அப்படியே வைத்தார்", fixed="✓ கடைக்காரர் திருத்தினார்",
               private="இந்தப் பக்கம் உங்களுக்கு மட்டும். இணைப்பை யாருக்கும் அனுப்ப வேண்டாம்.",
               thanks_ok="நன்றி! பதிவு சரி என்று சொன்னீர்கள்.", thanks_wrong="நன்றி! உங்கள் கேள்வி கடைக்கு அனுப்பப்பட்டது.",
               notfound="இந்த இணைப்பு இல்லை அல்லது கடைக்காரர் நிறுத்திவிட்டார்.", limit="அதிக முறை பதில். நாளை முயற்சிக்கவும்.",
               empty="இன்னும் பதிவுகள் இல்லை.", demo="டெமோ கடை: இது உண்மையான கணக்கு அல்ல.", other="English"),
    "mr": dict(hello="नमस्कार {name}", due="तुमची बाकी", adv="तुमचे आगाऊ जमा", zero="काही बाकी नाही 🙏",
               pay="UPI ने भरा", entries="तुमच्या नोंदी (शेवटच्या {n})", udhaar="उधार", jama="जमा", cash="रोख खरेदी",
               cancelled="रद्द", items="सामान पहा", ok="✓ बरोबर", wrong="✗ चूक",
               wrong_ph="काय चूक आहे? (ऐच्छिक) उदा: मी फक्त 150 चे घेतले", send="पाठवा",
               said_ok="✓ तुम्ही बरोबर सांगितले", said_wrong="⚠ तुम्ही चूक सांगितली — दुकानदार पाहतील",
               kept="दुकानदाराने तपासून नोंद तशीच ठेवली", fixed="✓ दुकानदाराने दुरुस्त केले",
               private="हे पान फक्त तुमच्यासाठी आहे. लिंक कोणालाही पाठवू नका.",
               thanks_ok="धन्यवाद! तुम्ही नोंद बरोबर सांगितली.", thanks_wrong="धन्यवाद! तुमचा प्रश्न दुकानदाराला पाठवला.",
               notfound="ही लिंक सापडली नाही किंवा दुकानदाराने बंद केली आहे.", limit="खूप वेळा उत्तर दिले. उद्या पुन्हा प्रयत्न करा.",
               empty="अजून नोंदी नाहीत.", demo="डेमो दुकान: हे खरे खाते नाही.", other="English"),
    "bn": dict(hello="নমস্কার {name}", due="আপনার বাকি", adv="আপনার অগ্রিম জমা", zero="কিছু বাকি নেই 🙏",
               pay="UPI দিয়ে দিন", entries="আপনার হিসাব (শেষ {n}টি)", udhaar="ধার", jama="জমা", cash="নগদ কেনা",
               cancelled="বাতিল", items="জিনিস দেখুন", ok="✓ ঠিক আছে", wrong="✗ ভুল",
               wrong_ph="কী ভুল? (ঐচ্ছিক) যেমন: আমি শুধু 150-এর নিয়েছিলাম", send="পাঠান",
               said_ok="✓ আপনি ঠিক বলেছেন", said_wrong="⚠ আপনি ভুল বলেছেন — দোকানদার দেখবেন",
               kept="দোকানদার দেখে এন্ট্রি রেখেছেন", fixed="✓ দোকানদার ঠিক করেছেন",
               private="এই পাতা শুধু আপনার জন্য। লিংক কাউকে পাঠাবেন না।",
               thanks_ok="ধন্যবাদ! আপনি এন্ট্রি ঠিক বলেছেন।", thanks_wrong="ধন্যবাদ! আপনার প্রশ্ন দোকানে পাঠানো হয়েছে।",
               notfound="এই লিংক পাওয়া যায়নি বা দোকানদার বন্ধ করেছেন।", limit="অনেকবার উত্তর দেওয়া হয়েছে। কাল আবার চেষ্টা করুন।",
               empty="এখনও কোনো এন্ট্রি নেই।", demo="ডেমো দোকান: এটা আসল খাতা নয়।", other="English"),
}

H_LANG_NAME = {"hi": "हिंदी", "en": "English", "ta": "தமிழ்", "mr": "मराठी", "bn": "বাংলা"}

_H_CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,'Noto Sans Devanagari','Noto Sans Tamil','Noto Sans Bengali',sans-serif;background:#FBF6EE;color:#3B1410}
main{max-width:460px;margin:0 auto;padding:18px 16px 40px}
.top{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:#6B5048}
.top a{color:#A0521D}
h1{font-size:21px;margin:10px 0 2px}.hello{font-size:15px;color:#6B5048}
.bal{margin:14px 0;background:#fff;border-radius:16px;padding:16px;box-shadow:0 2px 12px rgba(59,20,16,.10);text-align:center}
.bal small{display:block;font-size:14px;color:#6B5048}.bal b{font-size:40px;font-weight:800}
.due b{color:#B3261E}.adv b{color:#1F7A4D}
.btn{display:block;text-align:center;margin-top:12px;padding:14px;border-radius:12px;font-size:17px;font-weight:700;text-decoration:none;border:0;width:100%;cursor:pointer;font-family:inherit}
.pay{background:#1F7A4D;color:#fff}
h2{font-size:16px;margin:20px 0 8px}
.e{background:#fff;border-radius:14px;padding:12px 14px;margin:0 0 10px;box-shadow:0 1px 6px rgba(59,20,16,.08)}
.e.x{opacity:.55}.e.x .amt{text-decoration:line-through}
.row{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.kind{font-weight:700}.kind.u{color:#B3261E}.kind.j{color:#1F7A4D}.date{font-size:13px;color:#6B5048}
.amt{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}
.item{font-size:14px;color:#6B5048;margin-top:2px}
details{margin-top:6px;font-size:14px}summary{cursor:pointer;color:#A0521D}
.lines div{display:flex;justify-content:space-between;border-bottom:1px dashed #e5d8c4;padding:3px 0}
.acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.acts form{flex:1;margin:0}.acts button,.acts summary{width:100%}
.okb{background:#E6F3EC;color:#1F7A4D;border:1px solid #9CCDB2;padding:10px;border-radius:10px;font-size:15px;font-weight:700;font-family:inherit;cursor:pointer}
.wrb{background:#FCE3D6;color:#B3261E;border:1px solid #F0B39A;padding:10px;border-radius:10px;font-size:15px;font-weight:700;list-style:none;text-align:center}
.wrb::-webkit-details-marker{display:none}
.wrongbox{flex:1}.wrongbox[open]{flex-basis:100%}
textarea{width:100%;box-sizing:border-box;margin-top:8px;border-radius:10px;border:1px solid #d9c6ad;padding:8px;font:inherit;font-size:15px}
.send{background:#B3261E;color:#fff;margin-top:6px;padding:10px}
.st{margin-top:8px;font-size:14px;padding:6px 10px;border-radius:8px;background:#F3E7D3}
.st.ok{background:#E6F3EC;color:#1F7A4D}.st.w{background:#FCE3D6;color:#B3261E}
.flash{background:#E6F3EC;color:#1F7A4D;border-radius:12px;padding:10px 12px;margin:10px 0;font-weight:600}
.note{font-size:13px;color:#6B5048;text-align:center;margin-top:18px;line-height:1.5}
.warn{background:#FCE3D6;border-radius:12px;padding:10px;font-size:14px;margin-top:10px;text-align:center}
footer{margin-top:20px;font-size:12px;color:#8A6B60;text-align:center}
"""


def _h_page(body: str, title: str, lang: str, status: int = 200) -> HTMLResponse:
    page = f"""<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer"><title>{html.escape(title)}</title><style>{_H_CSS}</style></head>
<body><main>{body}<footer>Khata Vaani</footer></main></body></html>"""
    return HTMLResponse(page, status_code=status, headers={
        "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"})


def _h_lang(d: dict, lang: str | None) -> str:
    return lang if lang in H_TEXT else d["lang"]


@app.get("/h/{token}", response_class=HTMLResponse)
def hisaab_page(token: str, lang: str | None = None, done: str | None = None) -> HTMLResponse:
    d = hisaab.page_data(token)
    if not d:
        return _h_page(f"<h1>Khata Vaani</h1><p class='note'>{H_TEXT['hi']['notfound']}<br>{H_TEXT['en']['notfound']}</p>",
                       "Khata Vaani", "hi", 404)
    L = _h_lang(d, lang)
    t = H_TEXT[L]
    e = html.escape
    other = "en" if L != "en" else (d["lang"] if d["lang"] != "en" else "hi")
    bal = d["balance"]
    if bal > 0:
        bal_html = f"<div class='bal due'><small>{t['due']}</small><b>{e(money(bal, 'en'))}</b>"
        if d["pay_path"]:
            bal_html += f"<a class='btn pay' href='{e(d['pay_path'])}'>{t['pay']}</a>"
        bal_html += "</div>"
    elif bal < 0:
        bal_html = f"<div class='bal adv'><small>{t['adv']}</small><b>{e(money(-bal, 'en'))}</b></div>"
    else:
        bal_html = f"<div class='bal'><b style='font-size:22px'>{t['zero']}</b></div>"
    flash = ""
    if done in ("ok", "wrong"):
        flash = f"<div class='flash'>{t['thanks_ok'] if done == 'ok' else t['thanks_wrong']}</div>"
    elif done == "limit":
        flash = f"<div class='warn'>{t['limit']}</div>"
    cards = []
    for x in d["entries"]:
        kind, cls = {"credit_given": (t["udhaar"], "u"), "credit_received": (t["jama"], "j")}.get(x["type"], (t["cash"], ""))
        lines = ""
        if x["lines"]:
            lines = "<details><summary>" + t["items"] + "</summary><div class='lines'>" + "".join(
                f"<div><span>{e(l['name'])}{' × ' + format(l['qty'], 'g') if l['qty'] else ''}</span>"
                f"<span>{e(money(l['amount'], 'en'))}</span></div>" for l in x["lines"]) + "</div></details>"
        item = f"<div class='item'>{e(x['item'])}</div>" if x["item"] else ""
        if x["cancelled"]:
            state = f"<div class='st'>{t['cancelled']}</div>"
        elif x["resolution"] == "kept":
            state = f"<div class='st'>{t['kept']}</div>"
        elif x["resolution"]:
            state = f"<div class='st ok'>{t['fixed']}</div>"
        else:
            said = ""
            if x["verdict"] == "ok":
                said = f"<div class='st ok'>{t['said_ok']}</div>"
            elif x["verdict"] == "wrong":
                said = f"<div class='st w'>{t['said_wrong']}{(': “' + e(x['note']) + '”') if x['note'] else ''}</div>"
            act = f"/h/{e(token)}/e/{x['id']}?lang={L}"
            state = said + f"""<div class="acts">
<form method="post" action="{act}"><input type="hidden" name="verdict" value="ok"><button class="okb" type="submit">{t['ok']}</button></form>
<details class="wrongbox"><summary class="wrb">{t['wrong']}</summary>
<form method="post" action="{act}"><input type="hidden" name="verdict" value="wrong">
<textarea name="note" maxlength="200" rows="2" placeholder="{e(t['wrong_ph'])}"></textarea>
<button class="btn send" type="submit">{t['send']}</button></form></details></div>"""
        cards.append(f"""<div class="e{' x' if x['cancelled'] else ''}" id="e{x['id']}"><div class="row">
<span><span class="kind {cls}">{kind}</span> <span class="date">· {e(x['date'])}</span></span>
<span class="amt">{e(money(x['amount'], 'en'))}</span></div>{item}{lines}{state}</div>""")
    body = f"""<div class="top"><span>🔒 {t['private'].split('.')[0].split('।')[0]}</span><a href="?lang={other}">{H_LANG_NAME[other]}</a></div>
<h1>{e(d['shop_name'])}</h1><div class="hello">{e(t['hello'].format(name=d['name']))}</div>{flash}{bal_html}
<h2>{t['entries'].format(n=len(d['entries']))}</h2>{''.join(cards) or '<p class=note>' + t['empty'] + '</p>'}
{f"<div class='warn'>{t['demo']}</div>" if d['is_demo'] else ''}<p class="note">{t['private']}</p>"""
    return _h_page(body, d["shop_name"], L)


@app.post("/h/{token}/e/{eid}")
async def hisaab_feedback(token: str, eid: int, request: Request, lang: str | None = None):
    form = await request.form()
    verdict = str(form.get("verdict", ""))
    note = str(form.get("note", ""))[:400]
    q = f"lang={lang}&" if lang in H_TEXT else ""
    try:
        hisaab.give_feedback(token, eid, verdict, note)
        done = verdict
    except PermissionError:
        done = "limit"
    except (LookupError, ValueError):
        return RedirectResponse(f"/h/{token}?{q}", status_code=303)
    return RedirectResponse(f"/h/{token}?{q}done={done}#e{eid}", status_code=303)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/manifest.webmanifest")
def manifest() -> Response:
    data = {
        "name": "Khata Vaani", "short_name": "Khata Vaani", "id": "/", "start_url": "/?src=app",
        "scope": "/", "display": "standalone", "orientation": "portrait", "background_color": "#FBF6EE",
        "theme_color": "#7a1f12", "lang": "hi", "dir": "ltr", "categories": ["business", "finance", "productivity"],
        "description": "Voice khata for kirana shops: udhaar, bills and stock by speaking.",
        "icons": [
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "बोलो — Speak", "short_name": "बोलो", "url": "/?mic=1",
             "description": "Open straight to the microphone",
             "icons": [{"src": "/static/icons/mic-96.png", "sizes": "96x96", "type": "image/png"}]},
            {"name": "दुकान बंद — Close shop", "short_name": "दुकान बंद", "url": "/?close=1",
             "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"}]},
        ],
    }
    import json
    return Response(json.dumps(data, ensure_ascii=False), media_type="application/manifest+json",
                    headers={"Cache-Control": "no-cache"})


@app.get("/.well-known/assetlinks.json")
def assetlinks() -> Response:
    """Android app (PWABuilder / Trusted Web Activity): proves the app and this site belong together, so the
    installed app opens full-screen with no address bar. Paste PWABuilder's assetlinks.json into the Render
    environment variable ASSETLINKS_JSON; no code change or new commit needed."""
    raw = os.environ.get("ASSETLINKS_JSON", "").strip()
    if not raw:
        return Response("[]", media_type="application/json", status_code=404)
    return Response(raw, media_type="application/json", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def service_worker() -> FileResponse:
    return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/login")
def login_page() -> Response:
    return _page("login.html")


@app.get("/")
def index() -> Response:
    return _page("index.html")


def _asset_version() -> str:
    """A short fingerprint of the app's code and styles. Pages link /static/app.js?v=<this>, so after every
    update phones load the new files at once instead of a stale copy from the browser cache."""
    h = hashlib.sha256()
    for name in ("style.css", "ui.css", "login.css", "i18n.js", "i18n-ui.js", "i18n-gst.js", "app.js", "login.js", "intro.js"):
        p = STATIC / name
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:10]


ASSET_V = _asset_version()


def _page(name: str) -> Response:
    html_text = (STATIC / name).read_text(encoding="utf-8").replace("__V__", ASSET_V)
    # X-Khata-Vaani marks a page from this app: the service worker keeps only these, never a host's "waking up" page
    return Response(html_text, media_type="text/html; charset=utf-8",
                    headers={"Cache-Control": "no-cache", "X-Khata-Vaani": "1"})


