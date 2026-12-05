"""Step 4: several khata entries in one sentence, one read-back, one 'haan'."""
import pytest

from app import dialog, ledger, multi


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def cid(name, nick=None):
    return next(c["id"] for c in ledger.list_customers() if c["name"] == name and (nick is None or c["nickname"] == nick))


def bal(name, nick=None):
    return ledger.balance(cid(name, nick))


def talk(*lines, sid="m", lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line, reply_lang=lang)
    return out


# ------------------------------------------------------------------ splitting
@pytest.mark.parametrize("text,n", [
    ("Anu tailor 50, Ramesh 100, Lakshmi ne 200 diye", 3),
    ("Anu tailor ko 50 Ramesh ko 100 udhaar Lakshmi ne 200 diye", 3),     # no commas: cut at each known name
    ("Ramesh 100 udhaar aur Lakshmi 50 udhaar", 2),
    ("Anu tailor took 50 and Ramesh took 100 on credit", 2),
    ("அனு டெய்லர் 50 கடன், ரமேஷ் 100 கடன்", 2),
    ("রমেশকে 100 টাকা ধার, লক্ষ্মীকে 50 টাকা ধার", 2),
])
def test_split_into_entries(text, n):
    assert len(multi.split(text, ledger.list_customers())) == n


@pytest.mark.parametrize("text", [
    "Ramesh ko 200 udhaar",                       # one entry
    "Ramesh ko doodh aur bread 80 udhaar",        # items joined by 'aur' are one entry
    "Ramesh ko 200 aur 300 udhaar",               # amounts without names are not separate entries
    "Ramesh ko 100, aur haan",                    # every part must be complete
])
def test_not_split(text):
    assert multi.split(text, ledger.list_customers()) is None


def test_a_bill_stays_a_bill():
    r = talk("maggi 2 packet 28, parle g 1 packet 10")
    assert r["state"] == "bill"


# ------------------------------------------------------------------ dialogue
def test_three_entries_one_yes():
    before = (bal("Anu", "tailor"), bal("Ramesh"), bal("Lakshmi"))
    r = talk("Anu tailor 50, Ramesh 100, Lakshmi ne 200 diye")
    assert r["state"] == "multi_ask_type"                     # Anu and Ramesh had no udhaar / jama word
    assert "Anu (tailor) ₹50" in r["reply"]["text"] and "Ramesh (chai stall) ₹100" in r["reply"]["text"]
    r = talk("udhaar")
    assert r["state"] == "multi_confirm" and r["pending"]["kind"] == "multi"
    assert [ln["type"] for ln in r["pending"]["lines"]] == ["credit_given", "credit_given", "credit_received"]
    assert r["pending"]["given"] == 150 and r["pending"]["received"] == 200
    r = talk("haan")
    assert r["changed"] and len(r["action"]["entry_ids"]) == 3
    assert (bal("Anu", "tailor"), bal("Ramesh"), bal("Lakshmi")) == (before[0] + 50, before[1] + 100, before[2] - 200)
    e = ledger.get_entry(r["action"]["entry_ids"][0])
    assert e["transcript"] == "Anu tailor 50, Ramesh 100, Lakshmi ne 200 diye"


def test_all_typed_goes_straight_to_read_back():
    r = talk("Ramesh 100 udhaar, Lakshmi ne 50 diye")
    assert r["state"] == "multi_confirm" and "2 एंट्री" in r["reply"]["text"]


def test_same_name_twice_asks_which_one():
    r = talk("Anu 50 udhaar, Ramesh 100 udhaar")
    assert r["state"] == "multi_choose" and r["pending"]["options"][0]["label"] == "Anu (tailor)"
    r = talk("2")
    assert r["state"] == "multi_confirm" and r["pending"]["lines"][0]["label"] == "Anu (mandir gali)"


def test_new_name_in_a_batch_becomes_a_new_unverified_customer():
    talk("Sunita 300 udhaar, Sunita ne 100 diye", "haan")
    sunita = [c for c in ledger.list_customers() if c["name"] == "Sunita"]
    assert len(sunita) == 1 and sunita[0]["verified"] == 0 and sunita[0]["balance"] == 200


def test_correct_and_remove_by_name_at_any_point():
    talk("Anu tailor ko 50 Ramesh ko 100 udhaar Lakshmi ne 200 diye")
    r = talk("Ramesh 150")                                 # while it asks udhaar / jama
    assert r["pending"]["lines"][1]["amount"] == 150
    r = talk("Anu hatao")
    assert r["state"] == "multi_confirm" and [ln["label"] for ln in r["pending"]["lines"]] == ["Ramesh (chai stall)", "Lakshmi"]
    r = talk("Lakshmi udhaar")
    assert r["pending"]["lines"][1]["type"] == "credit_given"


def test_removing_every_line_cancels():
    talk("Ramesh 100 udhaar, Lakshmi 50 udhaar")
    talk("Ramesh hatao")
    r = talk("Lakshmi hatao")
    assert r["state"] == "idle" and "रद्द" in r["reply"]["text"]


def test_guard_marks_the_odd_line():
    r = talk("Ramesh ko 10000 udhaar, Anup ko 50 udhaar")
    assert r["pending"]["lines"][0]["guard"] and not r["pending"]["lines"][1]["guard"]
    assert "⚠" in r["reply"]["text"]
    r = talk("badlav")
    assert "किस एंट्री" in r["reply"]["text"]
    r = talk("Ramesh 1000")
    assert not r["pending"]["lines"][0]["guard"]


def test_cancel_saves_nothing():
    n = len(ledger.list_entries(limit=1000))
    talk("Ramesh 100 udhaar, Lakshmi 50 udhaar", "cancel")
    assert len(ledger.list_entries(limit=1000)) == n


def test_batch_is_all_or_nothing():
    n = len(ledger.list_entries(limit=1000))
    with pytest.raises(ValueError):
        ledger.add_batch([{"type": "credit_given", "amount": 100, "customer_id": cid("Ramesh")},
                          {"type": "credit_given", "amount": 50, "customer_id": 999999}])
    assert len(ledger.list_entries(limit=1000)) == n


def test_nickname_said_in_tamil_script():
    r = talk("அனு டெய்லர் 50 கடன், ரமேஷ் 100 கடன்", lang="ta")
    assert r["state"] == "multi_confirm" and r["pending"]["lines"][0]["label"] == "Anu (tailor)"


def test_anu_tailor_alone_needs_no_question():
    r = talk("Anu tailor ko 50 udhaar")
    assert r["state"] == "confirm" and r["pending"]["entry"]["customer_label"] == "Anu (tailor)"


@pytest.mark.parametrize("lang,text,yes", [
    ("en", "Ramesh took 100 on credit and Lakshmi took 50 on credit", "yes"),
    ("ta", "ரமேஷ் 100 கடன், லட்சுமி 50 கடன்", "ஆமாம்"),
    ("mr", "Ramesh 100 udhaar, Lakshmi 50 udhaar", "हो"),
    ("bn", "রমেশকে 100 টাকা ধার, লক্ষ্মীকে 50 টাকা ধার", "হ্যাঁ"),
])
def test_every_language(lang, text, yes):
    r = talk(text, lang=lang)
    assert r["state"] == "multi_confirm" and r["reply"]["lang"] == lang
    r = talk(yes, lang=lang)
    assert r["changed"] and r["reply"]["lang"] == lang


def test_new_names_without_commas_from_speech():
    # what Chrome heard for "Ramesh ko 200 udhaar, Sita ne 100 diye": no comma, उधार -> उधर, सौ दिए -> सऊदी है
    r = talk("रमेश को 200 का उधर सीता ने सऊदी है")
    assert r["state"] == "multi_confirm"
    lines = r["pending"]["multi"]["lines"] if "multi" in r["pending"] else r["pending"]["lines"]
    assert len(lines) == 2
    r = talk("Kavya ko 300 udhaar Gita ne 100 diye")
    assert r["state"] == "multi_confirm"


def test_a_shorter_name_is_not_a_known_customer():
    ledger.create_customer("सुनीता")
    ledger.create_customer("Mohan")
    for text, new in (("Sita ne 100 diye", "Sita"), ("सीता ने 100 दिए", "सीता"), ("Sohan ko 50 udhaar", "Sohan")):
        dialog.reset_sessions()
        e = talk(text)["pending"]["entry"]
        assert e["customer_id"] is None and e["new_customer"]["name"] == new, (text, e)
    dialog.reset_sessions()
    assert talk("Mohan ko 50 udhaar")["pending"]["entry"]["customer_id"] == cid("Mohan")
