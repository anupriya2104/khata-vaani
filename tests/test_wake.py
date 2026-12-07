"""The app's name ("खाता वाणी") in all the ways Chrome writes it: alone it means "जी, बोलिए", before a sentence
it is dropped. Kept in step with WAKE_RE in static/app.js."""
import pytest

from app import dialog, ledger
from app.lexicon import strip_wake

SPELLINGS = ["खाता वाणी", "खटवानी", "खटाबरी", "खटवाणी", "खाटवानी", "खाता वानी", "खाता बानी", "कथा वाणी", "खतवानी",
             "khatavani", "khata vani", "Khata Vaani", "khatwani", "khatabari", "ok khata vani", "খাতা বাণী", "காதா வாணி"]
NOT_THE_NAME = ["खटाई", "खाता", "Ramesh ko 50 do", "khata mein likho", "बनी", "खट्टा", "कथा सुनाओ", "khatam",
                "खत्म हो गया", "कटवा दो", "Katha", "khaata khol do", "कितनी बची"]


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


@pytest.mark.parametrize("name", SPELLINGS)
def test_the_name_alone_is_answered(name):
    assert strip_wake(name) == ("", True)
    r = dialog.handle("w", name, reply_lang="hi")
    assert r["reply"]["text"] == "जी, बोलिए।" and r["state"] == "idle"


@pytest.mark.parametrize("name", SPELLINGS)
def test_the_name_before_a_sentence_is_dropped(name):
    r = dialog.handle("w", f"{name} Ramesh ko 50 ka udhaar", reply_lang="hi")
    assert r["state"] == "confirm" and r["heard"] == "Ramesh ko 50 ka udhaar"


@pytest.mark.parametrize("text", NOT_THE_NAME)
def test_lookalikes_are_not_the_name(text):
    assert strip_wake(text) == (text, False)


def test_the_name_alone_keeps_an_open_question_open():
    dialog.handle("w", "Ramesh ko 50 ka udhaar", reply_lang="hi")
    r = dialog.handle("w", "खटवानी", reply_lang="hi")
    assert r["state"] == "confirm"
    assert dialog.handle("w", "haan", reply_lang="hi")["state"] == "offer_receipt"


def test_pata_vani_is_the_wake_word():
    from app import lexicon as L
    assert L.strip_wake("पता वाणी") == ("", True)
    assert L.strip_wake("पता वाणी शर्मा को 680 दिए") == ("शर्मा को 680 दिए", True)
    assert L.strip_wake("वाणी को 200 उधार")[1] is False          # a customer called Vani stays a name
