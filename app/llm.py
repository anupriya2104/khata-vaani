"""Optional LLM extraction through any OpenAI-compatible endpoint (Sarvam, Gemini, Groq, OpenAI...).

The LLM only helps *understand* an utterance the rules could not fully parse.
Guard rails:
  * Never used for what the app says back (templates in replies.py do that).
  * A money amount from the LLM is accepted only if the rule parser heard the
    same number; otherwise the app asks the shopkeeper for the amount.
  * Any error/timeout silently falls back to the rule parser.
"""
from __future__ import annotations

import json
import os
import re

import httpx

from .nlu import Parsed, _match_known
from .textnorm import normalize

SYSTEM_PROMPT = """You turn ONE spoken sentence from an Indian kirana shopkeeper into a ledger action.
The sentence may be Hindi, English, Tamil, or a mix, in Devanagari, Tamil or Roman script.
Reply with ONLY one JSON object, no prose:
{"intent":"entry|query|undo|fix|remind|settle|unknown","customer":null,"item":null,"quantity":null,
 "unit":null,"amount":null,"type":null,"language":"hi|en|ta","confidence":0.0}
- amount: rupees as a number. Indian spoken numbers: dedh sau=150, dhai sau=250, sava do sau=225,
  saade teen sau=350, paune do sau=175, sava sau=125, irunooru=200, ainooru=500, do hazaar=2000.
- quantity/unit: goods amount, unit one of kg,g,l,ml,packet,dozen,piece,bottle,bori (paune do kilo = 1.75 kg).
- type: credit_given (goods/money given on udhaar/credit/khata), credit_received (customer paid back:
  "X ne 200 diye", "jama", "paid", "kuduthaar"), sale (cash sale, no customer needed).
- customer: the person's name exactly as spoken, without ji/bhai/didi/anna/akka. null if no name.
- Never invent a name or number that is not in the sentence; use null instead.
- confidence: how sure you are about customer, amount and type together (0 to 1)."""

FEW_SHOT = [
    ("Anu ko dedh sau ka udhaar likho", {"intent": "entry", "customer": "Anu", "item": None, "quantity": None,
     "unit": None, "amount": 150, "type": "credit_given", "language": "hi", "confidence": 0.95}),
    ("रमेश ने पाँच सौ जमा किए", {"intent": "entry", "customer": "रमेश", "item": None, "quantity": None,
     "unit": None, "amount": 500, "type": "credit_received", "language": "hi", "confidence": 0.95}),
    ("Lakshmi akka irunooru rubai kuduthaanga", {"intent": "entry", "customer": "Lakshmi", "item": None,
     "quantity": None, "unit": None, "amount": 200, "type": "credit_received", "language": "ta", "confidence": 0.9}),
]


def config() -> dict:
    return {
        "base": os.environ.get("LLM_BASE_URL", "https://api.sarvam.ai/v1").rstrip("/"),
        "key": os.environ.get("LLM_API_KEY", "").strip(),
        # the conversations model answers without a reasoning pass: fast enough to use while the shopkeeper waits
        "model": os.environ.get("LLM_MODEL", "sarvam-105b-conversations").strip(),
    }


def enabled() -> bool:
    return bool(config()["key"])


def _tune(body: dict, model: str) -> dict:
    """Gemini 2.5 Flash / Flash-Lite think before answering unless told not to; a shop cannot wait for that."""
    m = (model or "").lower()
    if m.startswith("gemini-2.5-flash"):
        body["reasoning_effort"] = "none"
    elif m.startswith("gemini-3"):            # Gemini 3 cannot switch thinking off; "low" is the least it takes
        body["reasoning_effort"] = "low"
    return body


def _post(client, cfg: dict, headers: dict, body: dict):
    """POST, and once more without JSON mode if the provider refuses it (not every OpenAI-compatible API has it)."""
    r = client.post(f"{cfg['base']}/chat/completions", headers=headers, json=_tune(body, cfg["model"]))
    if r.status_code == 400 and "response_format" in body:
        body = {k: v for k, v in body.items() if k != "response_format"}
        r = client.post(f"{cfg['base']}/chat/completions", headers=headers, json=_tune(body, cfg["model"]))
    r.raise_for_status()
    return r


def _extract_json(content: str) -> dict | None:
    content = re.sub(r"<think>.*?</think>", "", content or "", flags=re.S)
    m = re.search(r"\{.*\}", content, flags=re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def llm_extract(text: str, timeout: float = 12.0) -> dict | None:
    cfg = config()
    if not cfg["key"]:
        return None
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for u, a in FEW_SHOT:
        messages += [{"role": "user", "content": u}, {"role": "assistant", "content": json.dumps(a, ensure_ascii=False)}]
    messages.append({"role": "user", "content": text})
    headers = {"Authorization": f"Bearer {cfg['key']}", "Content-Type": "application/json"}
    if "sarvam.ai" in cfg["base"]:
        headers["api-subscription-key"] = cfg["key"]
    body = {"model": cfg["model"], "messages": messages, "temperature": 0, "max_tokens": 300,
            "response_format": {"type": "json_object"}}
    try:
        with httpx.Client(timeout=timeout) as client:
            r = _post(client, cfg, headers, body)
            return _extract_json(r.json()["choices"][0]["message"]["content"])
    except Exception:
        return None


def ask_json(system: str, text: str, timeout: float = 12.0) -> dict | None:
    """One JSON answer for a fixed-choice task (used by 'khata se poochho'). Errors give None."""
    cfg = config()
    if not cfg["key"]:
        return None
    headers = {"Authorization": f"Bearer {cfg['key']}", "Content-Type": "application/json"}
    if "sarvam.ai" in cfg["base"]:
        headers["api-subscription-key"] = cfg["key"]
    body = {"model": cfg["model"], "temperature": 0, "max_tokens": 200,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
    try:
        with httpx.Client(timeout=timeout) as client:
            r = _post(client, cfg, headers, body)
            return _extract_json(r.json()["choices"][0]["message"]["content"])
    except Exception:
        return None


def enhance(p: Parsed, customers: list[dict]) -> Parsed:
    """Fill gaps in the rule parse using the LLM, without letting it invent money."""
    if not enabled():
        return p
    needs = (p.intent == "unknown" and len(p.text.strip()) > 3) or (p.intent == "entry" and p.confidence < 0.8)
    if not needs:
        return p
    # a live shop cannot wait: 5 s at most, then the rules' answer stands (LLM_TIMEOUT to change it)
    j = llm_extract(p.text, timeout=float(os.environ.get("LLM_TIMEOUT", "5")))
    if not j:
        return p
    p.source = "hybrid"
    if p.intent == "unknown" and j.get("intent") in {"entry", "query", "undo", "fix", "remind", "settle"}:
        p.intent = j["intent"]
    if p.type is None and j.get("type") in {"sale", "credit_given", "credit_received"}:
        p.type = j["type"]
        p.confidence = min(0.95, p.confidence + 0.1)
    amt = j.get("amount")
    if isinstance(amt, (int, float)) and amt > 0:
        heard = any(abs(v - amt) < 0.01 for v in p.number_values)
        if p.amount is None and heard:
            p.amount = float(amt)
            p.confidence = min(0.95, p.confidence + 0.15)
        elif p.amount is None:
            p.amount = float(amt)               # unverified: dialog will ask for the amount
            p.confidence = min(p.confidence, 0.6)
            p.amount_explicit = False
            p.amount_unverified = True
        elif abs(p.amount - amt) > 0.01:
            p.confidence = max(0.0, p.confidence - 0.1)  # disagreement: rules win, readback will confirm
    if not p.customer and j.get("customer"):
        name = str(j["customer"]).strip()
        toks = normalize(name).split()
        span, cands = _match_known(toks, customers, set())
        p.customer = name
        p.customer_candidates = cands
        p.new_name = not cands
    if p.item is None and j.get("item"):
        p.item = str(j["item"])
    if p.quantity is None and isinstance(j.get("quantity"), (int, float)):
        p.quantity, p.unit = float(j["quantity"]), j.get("unit")
    if p.language is None and j.get("language") in {"hi", "en", "ta"}:
        p.language = j["language"]
    if p.intent == "unknown" and p.amount is not None:
        p.intent = "entry"
    return p


# ---------------------------------------------------------------- a whole sentence with several things in it
ACTIONS_PROMPT = """You read ONE spoken sentence from an Indian kirana shopkeeper and list EVERY ledger action in it,
in the order said. Hindi, English, Marathi, Bengali, Tamil or a mix, in any script.
Reply with ONLY this JSON: {"actions":[{"kind":"...","customer":"...","amount":0,"when":null}]}
kind is one of:
- credit_received: the customer paid / gave money back ("X ne 50 diye", "jama", "paid", "dile", "dilo", "kuduthaar")
- credit_given: the customer took goods or money on udhaar / credit ("X ko 50 udhaar", "100 liye", "took", "ghetle")
- promise: the customer WILL pay later ("baaki 300 agle hafte dega", "will pay 200 on Monday"); "when" = the time
  words exactly as spoken ("agle hafte", "15 tareekh", "do mahine baad")
customer: the person's name exactly as spoken (without ji / bhai / didi). When a part has no name it is the same
person as the part before it. amount: rupees as a number, exactly as spoken. Never invent a name or an amount.
If the sentence is not about money with customers, reply {"actions":[]}."""

ACTIONS_SHOTS = [
    ("रमेश ने 50 दिए और 100 लिए", {"actions": [{"kind": "credit_received", "customer": "रमेश", "amount": 50, "when": None},
                                                {"kind": "credit_given", "customer": "रमेश", "amount": 100, "when": None}]}),
    ("Sita paid 200, the rest 300 she will give next week", {"actions": [
        {"kind": "credit_received", "customer": "Sita", "amount": 200, "when": None},
        {"kind": "promise", "customer": "Sita", "amount": 300, "when": "next week"}]}),
]


def read_actions(text: str, timeout: float | None = None) -> list[dict] | None:
    """Every action in a sentence the rules could not split, from the LLM. None on any error or timeout; the
    caller checks every amount and name against what was actually said before using any of it."""
    cfg = config()
    if not cfg["key"]:
        return None
    timeout = timeout or float(os.environ.get("LLM_TIMEOUT", "5"))
    messages = [{"role": "system", "content": ACTIONS_PROMPT}]
    for u, a in ACTIONS_SHOTS:
        messages += [{"role": "user", "content": u}, {"role": "assistant", "content": json.dumps(a, ensure_ascii=False)}]
    messages.append({"role": "user", "content": text})
    headers = {"Authorization": f"Bearer {cfg['key']}", "Content-Type": "application/json"}
    if "sarvam.ai" in cfg["base"]:
        headers["api-subscription-key"] = cfg["key"]
    body = {"model": cfg["model"], "messages": messages, "temperature": 0, "max_tokens": 400,
            "response_format": {"type": "json_object"}}
    try:
        with httpx.Client(timeout=timeout) as client:
            r = _post(client, cfg, headers, body)
            j = _extract_json(r.json()["choices"][0]["message"]["content"])
    except Exception:
        return None
    acts = (j or {}).get("actions")
    return acts if isinstance(acts, list) else None
