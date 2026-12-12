"""Phone test 12 Dec: 'खाता वाणी' heard as 'खतौनी', a customer with a supplier's surname, a two-word name as the
answer to 'नाम बोलिए', and 'उधार' heard as near words."""
import pytest

from app import dialog, ledger
from app.lexicon import fix_stt, strip_wake


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()


def say(t, lang="hi"):
    return dialog.handle("s", t, reply_lang=lang)


@pytest.mark.parametrize("heard", ["खतौनी", "खटौनी", "कटौनी", "खतोनी", "खातौनी", "khatauni", "Khatoni", "गाता वाणी",
                                   "खाता वाणी", "खटवानी", "Khata Vaani"])
def test_wake_variants(heard):
    rest, named = strip_wake(heard + " रमेश को 50 उधार")
    assert named and rest == "रमेश को 50 उधार"


@pytest.mark.parametrize("plain", ["खतरा है", "कटौती करो", "खाता खोलो", "Khan ko 50 udhaar"])
def test_not_wake(plain):
    assert not strip_wake(plain)[1]


@pytest.mark.parametrize("t", ["खतौनी गुड्डू शर्मा का 50 उधार", "गुड्डू शर्मा को 50 उधार", "Guddu Sharma ko 50 udhaar",
                               "गुड्डू शर्मा का 50 उदाहरण"])
def test_customer_with_supplier_surname(t):
    r = say(t)
    assert r["state"] == "confirm" and "गुड्डू" in r["reply"]["text"].replace("Guddu", "गुड्डू") and "Sharma Traders" not in r["reply"]["text"]
    assert "खतौनी" not in r["reply"]["text"]


@pytest.mark.parametrize("t", ["शर्मा को 500 दिए", "Sharma Traders se 12 Maggi aayi, 1680 baaki", "शर्मा से 12 मैगी आई, 1680 बाकी",
                               "कल शर्मा से 12 मैगी आई, 1680 बाकी"])
def test_supplier_still_supplier(t):
    assert say(t)["state"] == "sup_confirm"


@pytest.mark.parametrize("name,shown", [("गुड्डू शर्मा", "गुड्डू"), ("रमेश", "Ramesh"), ("Anup", "Anup"), ("नया ग्राहक गुड्डू", "गुड्डू")])
def test_name_answer(name, shown):
    assert say("50 उधार")["state"] == "ask_field"
    r = say(name)
    assert r["state"] == "confirm" and shown in r["reply"]["text"] and "₹50" in r["reply"]["text"]


@pytest.mark.parametrize("t", ["रमेश को 50 उद्धार", "रमेश को 50 आधार", "रमेश को 50 उतार", "Ramesh ko 50 uthar",
                               "Ramesh ko 50 aadhar", "रमेश को 50 उदाहरण", "रमेश को 50 उधर"])
def test_udhaar_heard_as_near_words(t):
    r = say(t)
    assert r["state"] == "confirm" and "₹50 उधार" in r["reply"]["text"]


@pytest.mark.parametrize("t", ["रमेश ने 50 जमां किए", "रमेश ने 50 जमाँ"])
def test_jama_nasal(t):
    r = say(t)
    assert r["state"] == "confirm" and "₹50 मिले" in r["reply"]["text"]


@pytest.mark.parametrize("t", ["मेरा आधार कार्ड", "आधार नंबर बताओ", "उतार दो"])
def test_real_words_untouched(t):
    assert fix_stt(t) == t


@pytest.mark.parametrize("silences", [1, 2, 3, 5])
def test_silence_never_drops_the_entry(silences):
    assert say("रमेश को 50 उधार")["state"] == "confirm"
    for _ in range(silences):
        r = say("")
        assert r["state"] == "confirm" and not (r.get("action") or {}).get("type") == "open_form"
    r = say("हाँ")
    assert r["state"] == "offer_receipt" and "₹950" in r["reply"]["text"]


def test_real_nonsense_still_gives_up():
    say("रमेश को 50 उधार")
    for _ in range(4):
        r = say("ब्लू व्हेल पतंग")
    assert r["state"] == "idle"
