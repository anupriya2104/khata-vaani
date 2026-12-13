"""'बदलाव', 'रकम बदलो', 'naam galat hai' while an entry, promise or bill is read back.
These words must never become a customer's name."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402

from app import dialog, ledger, nlu  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, sid="c"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line, reply_lang="hi")
    return out


@pytest.mark.parametrize("word", ["बदलाव", "badlav", "रकम", "rakam", "नाम", "बदलो", "badlo", "रकम बदलाव"])
def test_change_words_are_never_a_name(word):
    assert nlu.parse(word, ledger.list_customers()).customer is None


def test_badlav_asks_what_to_change_then_rakam_asks_the_amount():
    talk("Ramesh ko 50000 udhaar")
    r = talk("बदलाव")
    assert r["state"] == "confirm" and "क्या बदलना है" in r["reply"]["text"]
    r = talk("रकम")
    assert r["state"] == "ask_field" and "कितने रुपये" in r["reply"]["text"]
    r = talk("500")
    assert r["state"] == "confirm" and r["pending"]["entry"]["amount"] == 500
    assert r["pending"]["entry"]["customer_label"].startswith("Ramesh")


def test_nahi_rakam_badlav_in_one_go():
    talk("Ramesh ko 50000 udhaar")
    r = talk("नहीं रकम बदलाव")
    assert r["state"] == "ask_field" and r["pending"]["entry"]["customer_label"].startswith("Ramesh")


def test_naam_galat_asks_the_name_and_keeps_the_amount():
    talk("Ramesh ko 200 udhaar")
    r = talk("naam galat hai")
    assert r["state"] == "ask_field" and r["pending"]["entry"]["amount"] == 200
    r = talk("Anup")
    assert r["pending"]["entry"]["customer_label"] == "Anup"


def test_badlav_on_a_promise_and_a_bill():
    r = talk("Ramesh 20 tareekh ko dega", "badlav", sid="v")
    assert r["state"] == "vaada_confirm" and "क्या बदलूँ" in r["reply"]["text"]
    r = talk("maggi 2 packet 28", "bas", "nakad", "badlav", sid="b")
    assert r["state"] == "bill" and "क्या बदलना है" in r["reply"]["text"]
    assert not [c for c in ledger.list_customers() if c["name"].lower() in ("badlav", "बदलाव")]
