"""Phone test 13 Dec, 4:50 am: a verb taken as a surname, a cut-off 'और', a new several-part sentence while a
card is open."""
import pytest

from app import dialog, ledger
from app.lexicon import fix_stt


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()


def say(t):
    return dialog.handle("s", t, reply_lang="hi")


@pytest.mark.parametrize("t", ["आज रमेश आया था 50", "रमेश आया था 50", "कल रमेश आई थी 50"])
def test_verb_never_a_surname(t):
    r = say(t)
    assert r["state"] == "ask_field" and "Ramesh (chai stall), ₹50" in r["reply"]["text"]


@pytest.mark.parametrize("t,out", [("रमेश ने 50 दिए और", "रमेश ने 50 दिए"), ("Ramesh paid 50 and", "Ramesh paid 50"),
                                   ("रमेश ने 50 दिए फिर", "रमेश ने 50 दिए"), ("दाल और", "दाल और")])
def test_dangling_joiner(t, out):
    assert fix_stt(t) == out


def test_new_sentence_while_card_open_starts_fresh():
    assert say("रमेश ने 50 दिए")["state"] == "confirm"
    r = say("रमेश ने 200 दिए और बाकी 300 अगले हफ्ते देगा")
    assert r["state"] == "multi_confirm" and "₹200 मिले" in r["reply"]["text"] and "(वादा)" in r["reply"]["text"]


def test_correction_still_a_correction():
    say("रमेश को 20 उधार")
    r = say("नहीं रमेश नहीं अनूप")
    assert r["state"] == "confirm" and "Anup — ₹20 उधार" in r["reply"]["text"]


def test_full_names_kept():
    assert "सुरेश यादव" in say("सुरेश यादव को 50 उधार")["reply"]["text"]
