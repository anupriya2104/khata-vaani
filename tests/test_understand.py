"""The AI's second look (app/understand.py), with the AI replaced by fixed readings.

Checks the plumbing and every guard rail: the AI is asked only where the rules are weak, its reading goes
back through the rules as a plain sentence, and an amount / name / id that was not said is never used."""
import pytest

from app import dialog, ledger, understand


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9")
    ledger.reset_demo()
    dialog.reset_sessions()
    seen = []
    readings = {}

    def fake(text, customers, lang, waiting_on=None, timeout=None):
        seen.append((text, waiting_on))
        r = readings.get(text)
        return r(customers) if callable(r) else r
    monkeypatch.setattr(understand, "ask", fake)
    # the older one-field fallback must not reach the network in tests
    monkeypatch.setattr(dialog.llm, "llm_extract", lambda *a, **k: None)
    return readings, seen


def cid(name, nick=None):
    for c in ledger.list_customers():
        if c["name"] == name and (nick is None or c.get("nickname") == nick):
            return c["id"]
    raise KeyError(name)


def say(text, sid="u"):
    return dialog.handle(sid, text, "hi", "hi")


def test_rules_first_short_sentences_never_wait_for_the_ai(ai):
    readings, seen = ai
    for t in ["Ramesh ko 50 udhaar", "haan"]:
        say(t)
    say("Ramesh ko 100 udhaar, Anup ko 50 udhaar")
    assert seen == []


def test_pronoun_is_the_person_before_even_without_ai():
    ledger.reset_demo(); dialog.reset_sessions()
    r = dialog.handle("p", "रमेश को 100 उधार और उसने 50 वापस भी दिए", "hi", "hi")
    assert r["state"] == "multi_confirm"
    names = {ln["name"] for ln in dialog.get_session("p").multi["lines"]}
    assert names == {"Ramesh"}, names


def test_screenshot_sentence_asks_which_anu_once_and_taylor_picks_tailor():
    ledger.reset_demo(); dialog.reset_sessions()
    r = dialog.handle("p", "अनु को तीन सौ रुपया उधार और उसने पाँच सौ रुपया पहले लिया था", "hi", "hi")
    assert r["state"] == "multi_choose"
    r = dialog.handle("p", "Anu Taylor", "hi", "hi")
    assert r["state"] == "multi_confirm"
    lines = dialog.get_session("p").multi["lines"]
    assert [ln["amount"] for ln in lines] == [300, 500]
    assert all(ln["customer_id"] == cid("Anu", "tailor") for ln in lines)


@pytest.mark.parametrize("answer,nick", [("टेलर वाली", "tailor"), ("मंदिर वाली", "mandir gali"), ("tailor", "tailor")])
def test_describing_word_picks_the_customer(answer, nick):
    ledger.reset_demo(); dialog.reset_sessions()
    dialog.handle("c", "अनु को 50 उधार", "hi", "hi")
    r = dialog.handle("c", answer, "hi", "hi")
    assert r["state"] == "confirm"
    assert dialog.get_session("c").pending["customer_id"] == cid("Anu", nick)


def test_free_sentence_with_describing_words_goes_to_the_right_customer(ai):
    readings, seen = ai
    t = "वो जो चाय वाला रमेश है ना उसको 80 रुपये लिख दो"
    readings[t] = lambda cs: {"kind": "entries", "actions": [
        {"kind": "credit_given", "customer_id": cid("Ramesh"), "name": "रमेश", "amount": 80}]}
    r = say(t)
    assert seen and r["state"] == "confirm"
    p = dialog.get_session("u").pending
    assert p["customer_id"] == cid("Ramesh") and p["amount"] == 80 and p["type"] == "credit_given"
    assert p["transcript"] == t            # the shopkeeper's own words are kept, not the rewrite


def test_ai_amount_that_was_not_said_is_refused(ai):
    readings, seen = ai
    t = "वो जो चाय वाला रमेश है ना उसको 80 रुपये लिख दो"
    readings[t] = lambda cs: {"kind": "entries", "actions": [
        {"kind": "credit_given", "customer_id": cid("Ramesh"), "name": "रमेश", "amount": 800}]}
    say(t)
    p = dialog.get_session("u").pending
    assert seen and (p is None or p.get("amount") != 800)


def test_ai_name_that_was_not_said_is_refused(ai):
    readings, seen = ai
    t = "वो जो चाय वाला है ना उसको 80 रुपये लिख दो"
    readings[t] = {"kind": "entries", "actions": [{"kind": "credit_given", "customer_id": None, "name": "Mohan", "amount": 80}]}
    say(t)
    s = dialog.get_session("u")
    assert not (s.pending and s.pending.get("new_customer") == "Mohan")


def test_ai_id_without_its_name_said_is_refused(ai):
    readings, seen = ai
    t = "सीता दीदी ने कल वाले 150 लौटा दिए हैं जी"
    readings[t] = lambda cs: {"kind": "entries", "actions": [
        {"kind": "credit_received", "customer_id": cid("Ramesh"), "name": "Ramesh", "amount": 150}]}
    say(t)
    p = dialog.get_session("u").pending
    assert not p or p.get("customer_id") != cid("Ramesh")


def test_goods_on_credit_for_a_new_customer(ai):
    readings, seen = ai
    t = "सुरेश जी आए थे दो किलो चीनी ले गए पैसे बाद में देंगे"
    readings[t] = {"kind": "entries", "actions": [{"kind": "credit_given", "customer_id": None, "name": "सुरेश",
                                                   "amount": None, "item": "चीनी", "quantity": 2, "unit": "kg"}]}
    r = say(t)
    s = dialog.get_session("u")
    # goods on credit become a bill on a new khata for Suresh, priced from the shop's rates
    assert r["state"] == "bill_confirm", r["reply"]["text"]
    assert s.bill["pay"]["new_name"] == "सुरेश" and s.bill["lines"][0]["amount"] == 90


def test_promise_date_is_worked_out_by_our_code(ai):
    readings, seen = ai
    t = "रमेश भाई बोले कि बाकी के 300 वो अगले हफ्ते पक्का दे जाएंगे"
    readings[t] = lambda cs: {"kind": "entries", "actions": [
        {"kind": "promise", "customer_id": cid("Ramesh"), "name": "रमेश", "amount": 300, "when": "अगले हफ्ते"}]}
    r = say(t)
    assert r["state"] == "vaada_confirm", r["reply"]["text"]


def test_chat_gets_a_real_answer_not_awaaz_saaf_nahi(ai):
    readings, seen = ai
    readings["आज मौसम कैसा है"] = {"kind": "chat", "reply": "मौसम मुझे पता नहीं, मैं दुकान का हिसाब रखता हूँ।"}
    r = say("आज मौसम कैसा है")
    assert r["state"] == "idle" and "मौसम" in r["reply"]["text"]
    assert dialog.get_session("u").fails == 0


def test_chat_that_claims_a_save_is_refused(ai):
    readings, seen = ai
    readings["आज मौसम कैसा है"] = {"kind": "chat", "reply": "ठीक है, सेव हो गया।"}
    r = say("आज मौसम कैसा है")
    assert "सेव हो गया" not in r["reply"]["text"]


def test_chat_while_a_card_waits_asks_the_question_again(ai):
    readings, seen = ai
    say("Ramesh ko 50 udhaar")
    readings["ये ऐप किसने बनाया है"] = {"kind": "chat", "reply": "इसे दो छात्रों ने बनाया है।"}
    r = say("ये ऐप किसने बनाया है")
    assert r["state"] == "confirm"
    assert "छात्रों" in r["reply"]["text"] and "Ramesh" in r["reply"]["text"]
    assert seen[-1][1]                       # the AI was told what the app is waiting on


def test_answer_to_a_waiting_question_in_free_words(ai):
    readings, seen = ai
    say("Ramesh ko 50 udhaar")
    readings["जी बिल्कुल वैसा ही करो जैसा बोला"] = {"kind": "answer", "answer": "yes"}
    r = say("जी बिल्कुल वैसा ही करो जैसा बोला")
    assert r["state"] != "confirm"
    assert "सेव" in r["reply"]["text"]


def test_question_rewritten_for_the_rules(ai):
    readings, seen = ai
    t = "चाय वाले भैया पर अपना कितना निकलता है"
    readings[t] = {"kind": "question", "rewrite": "Ramesh ka kitna baaki hai"}
    r = say(t)
    assert "Ramesh" in r["reply"]["text"] and "₹" in r["reply"]["text"]


def test_ai_down_keeps_the_rules_answer(ai):
    readings, seen = ai
    t = "वो जो चाय वाला रमेश है ना उसको 80 रुपये लिख दो"
    r1 = say(t)                                # no reading: the AI timed out
    assert seen
    assert r1["state"] in dialog.PROPOSAL_STATES or r1["state"] == "idle"


def test_ai_dropping_a_part_keeps_the_rules_reading(ai):
    readings, seen = ai
    t = "रमेश को 100 उधार और उसने 50 वापस भी दिए थे कल"
    readings[t] = lambda cs: {"kind": "entries", "actions": [
        {"kind": "credit_given", "customer_id": cid("Ramesh"), "name": "रमेश", "amount": 100}]}
    say(t)
    s = dialog.get_session("u")
    assert s.multi and len(s.multi["lines"]) == 2


def test_two_parts_from_the_ai_with_a_pronoun(ai):
    readings, seen = ai
    t = "आज अनु टेलर आई थी तीन सौ ले गई उसने पाँच सौ पहले भी लिया था"
    readings[t] = lambda cs: {"kind": "entries", "actions": [
        {"kind": "credit_given", "customer_id": cid("Anu", "tailor"), "name": "अनु", "amount": 300},
        {"kind": "credit_given", "customer_id": None, "name": "उसने", "amount": 500}]}
    r = say(t)
    s = dialog.get_session("u")
    assert r["state"] == "multi_confirm", r["reply"]["text"]
    assert [ln["customer_id"] for ln in s.multi["lines"]] == [cid("Anu", "tailor")] * 2


def _only(*names):
    """A shop like a real one: no demo customers, only these."""
    ledger.reset_demo()
    dialog.reset_sessions()
    conn = ledger.connect()
    try:
        for c in ledger.list_customers():
            conn.execute("UPDATE customers SET name = ?, nickname = NULL WHERE id = ?", (f"Demo{c['id']}", c["id"]))
        conn.commit()
    finally:
        conn.close()
    for n in names:
        ledger.create_customer(n)


def test_full_names_in_one_sentence_are_two_new_accounts_when_asked():
    _only("अनु", "रमेश")
    r = dialog.handle("f", "अनु शर्मा को 500 उधार और अनु गुप्ता को 300 उधार", "hi", "hi")
    assert r["state"] == "multi_choose" and "अनु शर्मा" in r["reply"]["text"] and "नया" in r["reply"]["text"]
    r = dialog.handle("f", "नया", "hi", "hi")
    assert "अनु गुप्ता" in r["reply"]["text"]
    r = dialog.handle("f", "नया", "hi", "hi")
    assert r["state"] == "multi_confirm"
    dialog.handle("f", "हाँ", "hi", "hi")
    names = {c["name"] for c in ledger.list_customers()}
    assert {"अनु शर्मा", "अनु गुप्ता", "अनु"} <= names
    # next time the full name is found directly
    dialog.reset_sessions()
    r = dialog.handle("f", "अनु शर्मा को 70 उधार", "hi", "hi")
    assert r["state"] == "confirm" and dialog.get_session("f").pending["customer_name"] == "अनु शर्मा"


def test_full_name_can_still_be_the_existing_account():
    _only("अनु", "रमेश")
    dialog.handle("g", "अनु शर्मा को 50 उधार और रमेश को 30 उधार", "hi", "hi")
    r = dialog.handle("g", "1", "hi", "hi")
    assert r["state"] == "multi_confirm"
    lines = dialog.get_session("g").multi["lines"]
    assert lines[0]["name"] == "अनु" and lines[1]["name"] == "रमेश"


def test_talk_mistaken_for_a_question_gets_the_ai_reply(ai):
    readings, seen = ai
    t = "यह बताओ कि तुम काम क्या करते हो"
    readings[t] = {"kind": "chat", "reply": "मैं आपका उधार-खाता बोलकर लिखता हूँ।"}
    r = say(t)
    assert "उधार-खाता" in r["reply"]["text"]


def test_a_plain_question_is_not_sent_to_the_ai(ai):
    readings, seen = ai
    r = say("सबसे ज्यादा उधार किसका है भाई बताओ")
    assert seen == [] and "₹" in r["reply"]["text"]
