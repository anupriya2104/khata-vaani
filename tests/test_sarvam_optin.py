"""The Sarvam key alone must not move every phone off the browser mic: Sarvam mic is a per-phone switch unless
SARVAM_STT=on; the Bulbul voice is on with the key unless SARVAM_TTS=off."""
import pytest
from fastapi.testclient import TestClient

from app import speech
from app.main import app


@pytest.mark.parametrize("env,stt_all,stt_avail,tts", [
    ({}, False, False, False),
    ({"SARVAM_API_KEY": "k"}, False, True, True),
    ({"SARVAM_API_KEY": "k", "SARVAM_STT": "on"}, True, True, True),
    ({"SARVAM_API_KEY": "k", "SARVAM_TTS": "off"}, False, True, False),
    ({"SARVAM_STT": "on"}, False, False, False),           # no key, nothing
])
def test_switches(monkeypatch, env, stt_all, stt_avail, tts):
    for k in ("SARVAM_API_KEY", "SARVAM_STT", "SARVAM_TTS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert (speech.stt_default(), speech.stt_enabled(), speech.tts_enabled()) == (stt_all, stt_avail, tts)
    f = TestClient(app).get("/api/health").json()["features"]
    assert (f["server_stt"], f["server_stt_available"], f["server_tts"]) == (stt_all, stt_avail, tts)


def test_stt_endpoint_works_with_key_alone(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    monkeypatch.delenv("SARVAM_STT", raising=False)
    monkeypatch.setattr(speech, "transcribe", lambda *a, **k: {"transcript": "रमेश को 50 उधार", "language": "hi"})
    c = TestClient(app)
    c.post("/api/auth/demo")
    r = c.post("/api/stt", files={"audio": ("s.webm", b"x" * 100, "audio/webm")}, data={"lang": "hi"})
    assert r.status_code == 200 and r.json()["transcript"] == "रमेश को 50 उधार"


def test_settings_switches_in_page():
    html = open("static/index.html", encoding="utf-8").read()
    assert 'id="sarvamMic"' in html and 'id="sarvamVoice"' in html and 'id="sarvamMicRow" hidden' in html
