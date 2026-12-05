"""Khata Vaani HTTP API + static web app (FastAPI)."""
from __future__ import annotations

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

from . import accounts, db, dialog, guard, ledger, llm, reminders, speech, vaada
from .numbers import valid_phone
from .replies import money

STATIC = Path(__file__).resolve().parent.parent / "static"
app = FastAPI(title="Khata Vaani", version="2.0")

# API paths anyone may call without logging in; everything else under /api/ needs a shop session.
PUBLIC_API = ("/api/health", "/api/auth/", "/api/welcome")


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
        shop = accounts.shop_for_session(req.cookies.get(accounts.COOKIE))
        scope.setdefault("state", {})["shop"] = shop
        if path.startswith("/api/") and not path.startswith(PUBLIC_API) and not shop:
            return await JSONResponse({"error": "login_required"}, status_code=401)(scope, receive, send)
        if path == "/" and not shop:
            return await RedirectResponse("/login", status_code=302)(scope, receive, send)
        t_shop = ledger.CURRENT_SHOP.set(shop["id"] if shop else ledger.DEMO_SHOP_ID)
        t_base = reminders.BASE_URL.set(_base_url(req))
        try:
            await self.inner(scope, receive, send)
        finally:
            ledger.CURRENT_SHOP.reset(t_shop)
            reminders.BASE_URL.reset(t_base)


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


class StockIn(BaseModel):
    qty: float = Field(gt=-1_000_000, lt=1_000_000)
    kind: str = "purchase"      # purchase = goods arrived; adjust = count correction (may be negative)
    cost: float | None = Field(default=None, ge=0, lt=10_000_000)
    note: str | None = Field(default=None, max_length=200)


@app.on_event("startup")
def _startup() -> None:
    ledger.db()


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


@app.post("/api/auth/demo")
def demo_login(request: Request):
    return _login_response(request, accounts.demo_login())


@app.post("/api/auth/logout")
def logout(request: Request):
    accounts.end_session(request.cookies.get(accounts.COOKIE))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(accounts.COOKIE, path="/")
    return resp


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


@app.get("/api/health")
def health(request: Request) -> dict:
    cfg = llm.config()
    return {
        "ok": True,
        "features": {
            "server_stt": speech.stt_enabled(),
            "server_tts": speech.tts_enabled(),
            "llm": llm.enabled(),
            "llm_model": cfg["model"] if llm.enabled() else None,
            "database": "postgresql" if db.is_postgres() else "sqlite",
        },
        "messages": {
            "server_stt": None if speech.stt_enabled() else "key not set (SARVAM_API_KEY) — using browser speech",
            "llm": None if llm.enabled() else "key not set (LLM_API_KEY) — using built-in Hinglish parser",
        },
        "shop": (request.scope.get("state", {}).get("shop") or {}).get("shop_name") or reminders.shop_name(),
        "logged_in": bool(request.scope.get("state", {}).get("shop")),
        "demo_mode": os.environ.get("DEMO_MODE", "true").lower() == "true",
    }


@app.post("/api/utterance")
def utterance(u: Utterance) -> dict:
    # conversation state is kept per shop, so two shops can never continue each other's entry
    lang = u.lang if u.lang in dialog.SUPPORTED_LANGS else (reminders.current_shop().get("lang") or "hi")
    return dialog.handle(f"{ledger.shop_id()}:{u.session_id}", u.text, u.lang_hint, lang)


@app.post("/api/stt")
async def stt(audio: UploadFile = File(...), lang: str | None = Form(default=None)):
    if not speech.stt_enabled():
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
    return s


# ----------------------------------------------------------------- catalogue, stock, bills
@app.get("/api/products")
def products(all: bool = False) -> list[dict]:
    return ledger.list_products(include_inactive=all)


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


@app.get("/api/products/{pid}/moves")
def product_moves(pid: int) -> list[dict]:
    return ledger.stock_moves(pid, 100)


@app.get("/api/bills")
def bills(today: bool = False, limit: int = 50) -> list[dict]:
    return ledger.list_bills(min(max(limit, 1), 200), today_only=today)


@app.get("/api/bills/{bid}")
def bill(bid: int) -> dict:
    b = ledger.get_bill(bid)
    if not b:
        raise HTTPException(404, "bill not found")
    return b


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
    for c in out:
        p = live.get(c["id"]) if c["balance"] > 0 else None
        c["promise"] = {"status": p["status"], "due": p["due_date"], "amount": p["amount"]} if p else None
    return out


@app.get("/api/customers/{cid}")
def customer(cid: int) -> dict:
    c = ledger.get_customer(cid)
    if not c:
        raise HTTPException(404, "customer not found")
    a = vaada.active(cid)
    return {"customer": c, "entries": ledger.list_entries(cid, 200), "reminder": reminders.draft(c),
            "promise": a, "promise_record": vaada.record(cid),
            "promises": [p for p in vaada.for_customer(cid) if p["status"] not in ("replaced",)][-10:]}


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
    return ledger.list_entries(limit=min(max(limit, 1), 500))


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
           "bn": "নমস্কার! মাইক টিপে বলুন, যেমন: 'অনুপকে দুশো টাকা ধার' বা 'রমেশ পাঁচশো টাকা দিল'।"}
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
           "After paying, tell the shopkeeper. Your khata updates when they record it.",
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
</style></head><body><main>{body}<footer>खाता वाणी · Khata Vaani</footer></main></body></html>"""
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


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/login")
def login_page() -> FileResponse:
    return FileResponse(STATIC / "login.html")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


