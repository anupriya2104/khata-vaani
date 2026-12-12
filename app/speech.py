"""Server-side speech through Sarvam AI (optional; the browser is the fallback).

STT: POST https://api.sarvam.ai/speech-to-text  (multipart, <=30 s, webm/ogg/wav accepted)
TTS: POST https://api.sarvam.ai/text-to-speech  (JSON, returns base64 WAV in `audios`)
Model names are configurable because Sarvam versions them (saaras:v3/v4, bulbul:v3/v4-flash).
"""
from __future__ import annotations

import base64
import os

import httpx

SARVAM_BASE = "https://api.sarvam.ai"
LANG_CODES = {"hi": "hi-IN", "en": "en-IN", "ta": "ta-IN", "mr": "mr-IN", "bn": "bn-IN"}


class KeyNotSet(RuntimeError):
    pass


def _key() -> str:
    k = os.environ.get("SARVAM_API_KEY", "").strip()
    if not k:
        raise KeyNotSet("SARVAM_API_KEY not set")
    return k


def stt_available() -> bool:
    """A Sarvam key is set: /api/stt works for a phone that turned on 'Sarvam mic' in Settings."""
    return bool(os.environ.get("SARVAM_API_KEY", "").strip())


def stt_enabled() -> bool:
    """Sarvam is the mic for everyone only with SARVAM_STT=on. With just the key set, the tested browser mic
    stays the default, and the key gives the Sarvam voice for replies (SARVAM_TTS) and an opt-in Sarvam mic."""
    return stt_available() and os.environ.get("SARVAM_STT", "off").lower() in ("on", "true", "1", "yes")


def tts_enabled() -> bool:
    return stt_available() and os.environ.get("SARVAM_TTS", "on").lower() != "off"


def transcribe(audio: bytes, filename: str, content_type: str, lang: str | None = None) -> dict:
    model = os.environ.get("SARVAM_STT_MODEL", "saaras:v3").strip()
    data = {"model": model}
    if model.startswith("saaras"):
        data["mode"] = os.environ.get("SARVAM_STT_MODE", "transcribe")
    # 'unknown' lets Sarvam detect the language per utterance (code-mixed speech works best this way)
    data["language_code"] = LANG_CODES.get(lang or "", "unknown") if os.environ.get("SARVAM_FORCE_LANG") else "unknown"
    with httpx.Client(timeout=30) as client:
        r = client.post(f"{SARVAM_BASE}/speech-to-text", headers={"api-subscription-key": _key()},
                        data=data, files={"file": (filename, audio, (content_type or "audio/webm").split(";")[0].strip())})
    if r.status_code >= 400:
        raise RuntimeError(f"Sarvam STT error {r.status_code}: {r.text[:300]}")
    j = r.json()
    code = (j.get("language_code") or "").split("-")[0] or None
    return {"transcript": j.get("transcript", ""), "language": code if code in LANG_CODES else None,
            "language_probability": j.get("language_probability"), "engine": f"sarvam {model}"}


def synthesize(text: str, lang: str) -> bytes:
    body = {"text": text[:2500], "language_code": LANG_CODES.get(lang, "hi-IN"),
            "model": os.environ.get("SARVAM_TTS_MODEL", "bulbul:v3")}
    speaker = os.environ.get("SARVAM_TTS_SPEAKER", "").strip()
    if speaker:
        body["speaker"] = speaker
    with httpx.Client(timeout=30) as client:
        r = client.post(f"{SARVAM_BASE}/text-to-speech",
                        headers={"api-subscription-key": _key(), "Content-Type": "application/json"}, json=body)
    if r.status_code >= 400:
        raise RuntimeError(f"Sarvam TTS error {r.status_code}: {r.text[:300]}")
    audios = r.json().get("audios") or []
    return base64.b64decode("".join(audios)) if audios else b""
