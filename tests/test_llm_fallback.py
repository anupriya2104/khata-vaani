"""With an LLM key set (Gemini / Sarvam), the LLM is a fallback: the everyday sentences never wait for it."""
import json

import httpx
import pytest

from app import dialog, ledger, llm, understand


@pytest.fixture
def calls(monkeypatch):
    seen = []
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setattr(llm, "llm_extract", lambda text, timeout=12.0: seen.append(text) or None)
    monkeypatch.setattr(llm, "read_actions", lambda text, timeout=None: seen.append(text) or None)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: None)
    monkeypatch.setattr(understand, "ask", lambda text, *a, **k: seen.append(text) or None)
    ledger.reset_demo()
    dialog.reset_sessions()
    return seen


def say(t, lang="hi"):
    return dialog.handle("s", t, reply_lang=lang)


def test_everyday_never_waits(calls):
    for t in ["रमेश को 50 उधार", "हाँ सही है", "रमेश ने 50 दिए", "नहीं", "रद्द", "dukaan band", "रमेश का हिसाब",
              "50 उधार", "गुड्डू शर्मा", "हाँ", "sabko yaad dilao", "Ramesh took 50 on credit", "yes", "रमेश 500 देगा", "कल"]:
        say(t)
    assert calls == []


def test_not_understood_gets_one_llm_try(calls):
    r = say("ब्लू व्हेल पतंग उड़ाओ आसमान में")
    assert calls == ["ब्लू व्हेल पतंग उड़ाओ आसमान में"]
    assert r["state"] == "idle"


def test_short_noise_never_goes(calls):
    say("ब्लू व्हेल")
    assert calls == []


def test_while_confirming_only_a_sentence_the_rules_missed_goes(calls):
    say("रमेश को 50 उधार")
    say("ब्लू व्हेल पतंग उड़ाओ आसमान में")                     # not understood: the AI gets one look
    assert calls == ["ब्लू व्हेल पतंग उड़ाओ आसमान में"]
    say("रद्द")
    assert len(calls) == 1                                 # a plain answer never waits for the AI


def _capture(monkeypatch, status_first=200):
    sent = []

    class FakeClient:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, url, headers=None, json=None):
            sent.append(json)
            code = status_first if len(sent) == 1 else 200
            body = {"choices": [{"message": {"content": '{"actions": []}'}}]}
            return httpx.Response(code, json=body, request=httpx.Request("POST", url))
    monkeypatch.setattr(llm.httpx, "Client", FakeClient)
    return sent


def test_gemini_flash_thinking_off(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    monkeypatch.setenv("LLM_MODEL", "gemini-2.5-flash")
    sent = _capture(monkeypatch)
    llm.read_actions("रमेश ने 50 दिए और 100 लिए")
    assert sent[0]["reasoning_effort"] == "none" and sent[0]["model"] == "gemini-2.5-flash"


def test_json_mode_refused_retries_without(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "gemini-2.5-flash")
    sent = _capture(monkeypatch, status_first=400)
    assert llm.read_actions("x") == []
    assert "response_format" in sent[0] and "response_format" not in sent[1]


def test_sarvam_model_not_touched(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    sent = _capture(monkeypatch)
    llm.read_actions("x")
    assert "reasoning_effort" not in sent[0]
