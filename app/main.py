"""Khata Vaani HTTP API + static web app (FastAPI)."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import dialog, ledger, llm, reminders, speech
from .numbers import valid_phone

STATIC = Path(__file__).resolve().parent.parent / "static"
app = FastAPI(title="Khata Vaani", version="1.0")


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


class ContactIn(BaseModel):
    phone: str | None = None
    nickname: str | None = Field(default=None, max_length=30)
    lang: str | None = None


@app.on_event("startup")
def _startup() -> None:
    ledger.db()


@app.get("/api/health")
def health() -> dict:
    cfg = llm.config()
    return {
        "ok": True,
        "features": {
            "server_stt": speech.stt_enabled(),
            "server_tts": speech.tts_enabled(),
            "llm": llm.enabled(),
            "llm_model": cfg["model"] if llm.enabled() else None,
        },
        "messages": {
            "server_stt": None if speech.stt_enabled() else "key not set (SARVAM_API_KEY) — using browser speech",
            "llm": None if llm.enabled() else "key not set (LLM_API_KEY) — using built-in Hinglish parser",
        },
        "shop": reminders.shop_name(),
        "demo_mode": os.environ.get("DEMO_MODE", "true").lower() == "true",
    }


@app.post("/api/utterance")
def utterance(u: Utterance) -> dict:
    return dialog.handle(u.session_id, u.text, u.lang_hint, u.lang)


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
    return ledger.summary()


@app.get("/api/customers")
def customers() -> list[dict]:
    return ledger.list_customers()


@app.get("/api/customers/{cid}")
def customer(cid: int) -> dict:
    c = ledger.get_customer(cid)
    if not c:
        raise HTTPException(404, "customer not found")
    return {"customer": c, "entries": ledger.list_entries(cid, 200), "reminder": reminders.draft(c)}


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
def manual_entry(m: ManualEntry) -> dict:
    """Fallback form. Pressing Save on the form is the shopkeeper's confirmation."""
    if m.type not in ledger.EFFECT_SIGN:
        raise HTTPException(422, "type must be sale, credit_given or credit_received")
    cid = m.customer_id
    if cid is None and m.new_name:
        if m.phone and not valid_phone(m.phone):
            raise HTTPException(422, "phone must be 10 digits starting with 6-9")
        cid = ledger.create_customer(m.new_name, m.nickname, m.phone, m.lang,
                                     verified=bool(m.phone or m.nickname))["id"]
    if m.type != "sale" and cid is None:
        raise HTTPException(422, "credit entries need a customer")
    if cid is not None and not ledger.get_customer(cid):
        raise HTTPException(404, "customer not found")
    e = ledger.add_entry(m.type, m.amount, cid, m.item, m.quantity, m.unit, m.lang, None, source="form")
    bal = ledger.balance(cid) if cid else None
    return {"entry": e, "balance": bal}


@app.post("/api/entries/{eid}/reverse")
def reverse(eid: int) -> dict:
    try:
        return ledger.reverse_entry(eid, transcript="(button)", language=None)
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/api/reminders")
def reminder_list() -> list[dict]:
    return reminders.all_drafts()


@app.post("/api/demo/reset")
def demo_reset() -> dict:
    if os.environ.get("DEMO_MODE", "true").lower() != "true":
        raise HTTPException(403, "demo mode is off")
    ledger.reset_demo()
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


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


