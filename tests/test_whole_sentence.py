"""Whole sentences with several things in them (phone test 12 Dec): the person and the verb carry over, a promise
inside the sentence is a promise, and the phone waits for the rest. The LLM helps only when the rules cannot, and
only with amounts and names that were said."""
import pytest

from app import dialog, ledger, llm, vaada


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    ledger.reset_demo()
    dialog.reset_sessions()


def say(t, lang="hi"):
    return dialog.handle("s", t, reply_lang=lang)


def ramesh():
    return [c for c in ledger.list_customers() if "Ramesh" in c["label"]][0]


@pytest.mark.parametrize("t,lines", [
    ("रमेश ने 50 दिए और 100 लिए", ["से ₹50 मिले", "₹100 उधार"]),
    ("ramesh ne 50 diye aur 100 liye", ["से ₹50 मिले", "₹100 उधार"]),
    ("Ramesh paid 50 and took 100 on credit", ["से ₹50 मिले", "₹100 उधार"]),
    ("रमेश ने 100 दिए और अनूप ने 50", ["Ramesh (chai stall) से ₹100 मिले", "Anup से ₹50 मिले"]),
    ("रमेश ने 200 दिए, बाकी 300 अगले हफ्ते देगा", ["से ₹200 मिले", "₹300", "(वादा)"]),
    ("रमेश ने 200 दिए बाकी 300 अगले हफ्ते देगा", ["से ₹200 मिले", "(वादा)"]),
    ("Ramesh ko 50 udhaar aur Anup ne 100 diye", ["₹50 उधार", "Anup से ₹100 मिले"]),
])
def test_whole_sentence(t, lines):
    r = say(t, "hi")
    assert r["state"] == "multi_confirm", r["reply"]["text"]
    for ln in lines:
        assert ln in r["reply"]["text"]


def test_payment_and_promise_saved():
    b0 = ramesh()["balance"]
    say("रमेश ने 200 दिए, बाकी 300 अगले हफ्ते देगा")
    r = say("हाँ")
    c = ramesh()
    assert c["balance"] == b0 - 200 and "वादा भी लिखा" in r["reply"]["text"]
    pr = vaada.active(c["id"])
    assert pr and pr["amount"] == 300


def test_two_actions_saved():
    b0 = ramesh()["balance"]
    say("ramesh ne 50 diye aur 100 liye")
    say("haan")
    assert ramesh()["balance"] == b0 - 50 + 100


@pytest.mark.parametrize("t,state", [("रमेश को 20 और अनूप को 30", "multi_ask_type"), ("doodh aur bread 80", None),
                                     ("रमेश को 50 उधार", "confirm"), ("Ramesh ka hisaab", None)])
def test_unchanged(t, state):
    r = say(t)
    if state:
        assert r["state"] == state
    else:
        assert not r["state"].startswith("multi")


# ---- the LLM: only when the rules cannot, and every amount / name checked
HARD = "आज रमेश आया था, 50 देकर गया और 100 का सामान ले गया"


def with_llm(monkeypatch, actions):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setattr(llm, "read_actions", lambda text, timeout=4.0: actions)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: None)


def test_llm_reads_what_rules_cannot(monkeypatch):
    with_llm(monkeypatch, [{"kind": "credit_received", "customer": "रमेश", "amount": 50, "when": None},
                           {"kind": "credit_given", "customer": "रमेश", "amount": 100, "when": None}])
    r = say(HARD)
    assert r["state"] == "multi_confirm" and "₹50 मिले" in r["reply"]["text"] and "₹100 उधार" in r["reply"]["text"]


def test_llm_promise_date_is_ours(monkeypatch):
    with_llm(monkeypatch, [{"kind": "credit_received", "customer": "रमेश", "amount": 50, "when": None},
                           {"kind": "promise", "customer": "रमेश", "amount": 100, "when": "अगले हफ्ते"}])
    r = say("आज रमेश आया, 50 देकर गया, 100 अगले हफ्ते दे जाएगा")
    assert r["state"] == "multi_confirm" and "(वादा)" in r["reply"]["text"]


@pytest.mark.parametrize("actions", [
    [{"kind": "credit_received", "customer": "रमेश", "amount": 50}, {"kind": "credit_given", "customer": "रमेश", "amount": 1000}],  # 1000 not said
    [{"kind": "credit_received", "customer": "सुरेश", "amount": 50}, {"kind": "credit_given", "customer": "सुरेश", "amount": 100}],  # name not said
    [{"kind": "credit_received", "customer": "रमेश", "amount": 50}, {"kind": "something", "customer": "रमेश", "amount": 100}],
    [{"kind": "promise", "customer": "रमेश", "amount": 50, "when": "कभी"}, {"kind": "credit_given", "customer": "रमेश", "amount": 100}],
    None,                                                                         # slow / down
])
def test_llm_guard_rails(monkeypatch, actions):
    with_llm(monkeypatch, actions)
    r = say(HARD)
    assert r["state"] != "multi_confirm"


def test_llm_not_called_when_rules_suffice(monkeypatch):
    called = []
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setattr(llm, "read_actions", lambda *a, **k: called.append(1) or None)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: None)
    say("रमेश ने 50 दिए और 100 लिए")
    say("रद्द")
    say("रमेश को 50 उधार")
    assert not called
