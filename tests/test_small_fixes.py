"""Small fixes before the freeze: a bill on a khata checks the credit limit; an exclamation is not a name."""
import pytest

from app import dialog, ledger, limits


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("fx", line, reply_lang=lang)
    return out


def ramesh():
    return next(c for c in ledger.list_customers() if c["name"] == "Ramesh")


def test_a_bill_on_a_khata_warns_past_the_limit():
    limits.set_limit(ramesh()["id"], 1000)
    r = talk("2 maggi 28 rupaye aur 10 parle g 100 rupaye", "bas", "Ramesh ke khate mein")
    assert r["state"] == "bill_confirm" and "लिमिट ₹1,000" in r["reply"]["text"] and "₹1,028" in r["reply"]["text"]
    talk("haan")
    assert ledger.balance(ramesh()["id"]) == 1028


def test_a_bill_under_the_limit_says_nothing():
    limits.set_limit(ramesh()["id"], 5000)
    r = talk("2 maggi 28 rupaye", "bas", "Ramesh ke khate mein")
    assert "लिमिट" not in r["reply"]["text"]


@pytest.mark.parametrize("said", ["हद हो गई, रमेश को 100 उधार", "यार, रमेश को 100 उधार"])
def test_an_exclamation_is_not_a_name(said):
    r = talk(said)
    assert r["state"] == "confirm" and "Ramesh (chai stall)" in r["reply"]["text"]


def test_yaad_dilao_alone_is_not_a_name():
    from app.nlu import parse
    for t in ["याद दिलाओ", "याद दिलाओ।", "yaad dilao", "याद दिलाइए"]:
        p = parse(t, [])
        assert p.intent == "remind" and p.customer is None, t
    p = parse("रमेश को याद दिलाओ", [])
    assert p.intent == "remind" and p.customer


def test_yaad_dilao_misheard():
    from app.lexicon import fix_stt
    from app.nlu import parse
    for t in ["मत दिलाओ।", "यार दिलाओ", "बात दिलाओ", "रमेश को मत दिलाओ"]:
        assert parse(fix_stt(t), []).intent == "remind", t
    assert fix_stt("उसको मत दो") == "उसको मत दो"


def test_marathi_la_split_and_hajar_heard_for_udhaar():
    from app.lexicon import fix_stt
    assert fix_stt("रमेश ला पचास हजार") == "रमेशला पचास उधार"
    assert fix_stt("रमेश ला 50 उधार").startswith("रमेशला 50")
    assert fix_stt("रमेश ने 5 हजार दिए") == "रमेश ने 5 हजार दिए"     # a real amount with its verb stays
    assert fix_stt("रमेश को पचास हजार उधार") == "रमेश को पचास हजार उधार"
    assert fix_stt("दूध ला दो") == "दूध ला दो"                    # Hindi "bring milk" is left alone
