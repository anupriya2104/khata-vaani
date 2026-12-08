"""What browser speech recognition really writes, and how shopkeepers really say "yes": every language."""
import pytest

from app import dialog, ledger
from app import lexicon as L
from app.lexicon import fix_stt


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def ramesh():
    return ledger.balance(next(c["id"] for c in ledger.list_customers() if c["name"] == "Ramesh"))


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("s", line, reply_lang=lang)
    return out


@pytest.mark.parametrize("heard,fixed", [
    ("रमेश को 200 का उधर सीता ने सऊदी है", "रमेश को 200 का उधार सीता ने सौ दिए हैं"),
    ("सीता ने सो दिए", "सीता ने सौ दिए"),
    ("दो सो रुपये उधार", "दो सौ रुपये उधार"),
    ("पांच सो का उधर लिखो", "पांच सौ का उधार लिखो"),
    ("अनु ने जामा किए 50", "अनु ने जमा किए 50"),
    ("ramesh saudi", "ramesh sau diye"),
    ("आज कितनी चीनी बकरी की", "आज कितनी चीनी बिक्री की"),
    ("इस हफ्ते कितना उधर गया", "इस हफ्ते कितना उधार गया"),
    ("बकरी का दूध 40", "बकरी का दूध 40"),
    ("अनूप को 30 उदाहरण लिखो", "अनूप को 30 उधार लिखो"),
    ("इसका एक उदाहरण दो", "इसका एक उदाहरण दो"),
    ("वो उधर गया", "वो उधर गया"),
    # ordinary sentences are left alone
    ("वो उधर बैठा है", "वो उधर बैठा है"),
    ("मैं सो रहा हूँ", "मैं सो रहा हूँ"),
    ("so what", "so what"),
])
def test_speech_slips_are_fixed_and_nothing_else(heard, fixed):
    assert fix_stt(heard) == fixed


def test_the_chat_shows_the_fixed_sentence():
    r = talk("रमेश को 200 का उधर सीता ने सऊदी है")
    assert r["heard"] == "रमेश को 200 का उधार सीता ने सौ दिए हैं" and r["state"] == "multi_confirm"


@pytest.mark.parametrize("lang,entry,yes_words", [
    ("hi", "Ramesh ko 100 udhaar", ["सब सही", "सही है", "ठीक है", "हाँ जी", "sab sahi hai", "bilkul"]),
    ("en", "Ramesh took 100 on credit", ["all correct", "all good", "yes that's right", "correct", "okay"]),
    ("mr", "रमेशला 100 उधार", ["सगळं बरोबर", "बरोबर आहे", "हो", "चालेल"]),
    ("bn", "রমেশকে 100 টাকা ধার", ["সব ঠিক", "ঠিক আছে", "হ্যাঁ"]),
    ("ta", "Rameshukku 100 kadan", ["எல்லாம் சரி", "சரி", "ஆமாம்"]),
])
def test_every_way_of_saying_yes_saves(lang, entry, yes_words):
    for y in yes_words:
        ledger.reset_demo(); dialog.reset_sessions()
        before = ramesh()
        r = talk(entry, lang=lang)
        assert r["state"] == "confirm", (lang, entry, r["state"])
        r = talk(y, lang=lang)
        assert r["changed"], (lang, y, r["state"], r["reply"]["text"])
        assert ramesh() == before + 100, (lang, y)


@pytest.mark.parametrize("lang,text,yes", [
    ("hi", "Ramesh ko 200 udhaar, Sita ne 100 diye", "सब सही"),
    ("en", "Ramesh took 200 on credit, Sita paid 100", "all correct"),
    ("mr", "रमेशला 200 उधार, सीताने 100 दिले", "सगळं बरोबर"),
    ("bn", "রমেশকে 200 টাকা ধার, সীতা 100 টাকা দিল", "সব ঠিক"),
    ("ta", "Rameshukku 200 kadan, Sita 100 kuduthaanga", "எல்லாம் சரி"),
])
def test_all_correct_saves_every_entry(lang, text, yes):
    r = talk(text, lang=lang)
    assert r["state"] == "multi_confirm", (lang, r["state"], r["reply"]["text"])
    r = talk(yes, lang=lang)
    assert r["changed"] and r["state"] != "multi_confirm", (lang, r["reply"]["text"])


@pytest.mark.parametrize("change", ["theek karo", "रकम ठीक करो", "naam sahi karo", "badlav", "galat hai"])
def test_fix_it_still_means_change(change):
    talk("Ramesh ko 100 udhaar")
    r = talk(change)
    assert not r["changed"] and r["state"] != "idle"


def test_two_different_names_are_never_one_which_account_question():
    ledger.create_customer("सीता")
    # speech cut off the end: "... सीता को" with no amount for her. Ramesh's entry is read back, not a choice.
    r = talk("Ramesh ko 200 ka udhaar सीता को")
    ramesh_id = next(c["id"] for c in ledger.list_customers() if c["name"] == "Ramesh")
    assert r["state"] == "confirm" and r["pending"]["entry"]["customer_id"] == ramesh_id


def test_yes_while_choosing_asks_again_without_blaming_the_voice():
    talk("Anu ko 50 udhaar")                     # two Anus in the demo shop
    r = talk("सब सही")
    assert r["state"] == "choose_customer" and "आवाज़" not in r["reply"]["text"]



@pytest.mark.parametrize("cancel", ["रद्द करें रद्द", "रद्द करें", "रेड", "रद करो", "Red", "cancel karo"])
def test_cancel_on_the_confirm_card_is_never_a_new_name(cancel):
    talk("Suresh ko 9000 udhaar")
    r = talk(cancel)
    assert r["state"] == "idle" and not r["changed"], (cancel, r["reply"]["text"])
    assert not any(c["name"] in ("करें", "रेड", "Red") for c in ledger.list_customers())


@pytest.mark.parametrize("undo", ["एंट्री हटाए", "पिछला एंट्री हटाए", "पिछली एंट्री हटा दो", "पिछली एंट्री हटाएं",
                                  "last entry delete karo", "entry hatao"])
def test_every_way_of_removing_the_last_entry(undo):
    before = ramesh()
    talk("Ramesh ko 100 udhaar", "हाँ")
    r = talk(undo)
    assert r["state"] == "confirm_undo", (undo, r["reply"]["text"])
    talk("हाँ")
    assert ramesh() == before


@pytest.mark.parametrize("q", ["आज कितनी बिक्री हुई बच्चे", "आज कितनी बिक्री हुई वैसे"])
def test_a_stray_word_after_bikri_asks_for_total_sales(q):
    r = talk(q)
    assert r["reply"]["text"].startswith("आज बिक्री") or "कुल बिक्री" in r["reply"]["text"], r["reply"]["text"]


@pytest.mark.parametrize("heard,fixed", [
    ("गले में 2000 से शुरू", "गल्ले में 2000 से शुरू"),
    ("गले में 4350 है", "गल्ले में 4350 है"),
    ("गले में दर्द है", "गले में दर्द है"),
])
def test_galle_heard_as_gale(heard, fixed):
    assert fix_stt(heard) == fixed


@pytest.mark.parametrize("heard,fixed", [("मैगी आर्ट पैकेट 112", "मैगी आठ पैकेट 112"), ("रमेश ने आर्ट सौ दिए", "रमेश ने आठ सौ दिए"),
                                         ("art gallery", "art gallery"), ("आर्ट", "आर्ट")])
def test_aath_heard_as_art(heard, fixed):
    assert fix_stt(heard) == fixed


# Chrome (en-IN) writes the app's name many ways; ordinary words must not wake it
@pytest.mark.parametrize("said,rest", [("Catawani yes", "yes"), ("Cut a Vani yes", "yes"), ("Katha Bani Anup", "Anup"),
                                       ("Kata Vani ramesh ko 50", "ramesh ko 50"), ("khatta wani no", "no"),
                                       ("খাতা মানি ২৮", "২৮"), ("கதவாணி", "")])
def test_wake_word_spellings(said, rest):
    assert L.strip_wake(said) == (rest, True)


@pytest.mark.parametrize("said", ["Ramesh took 50", "cat", "got a van", "katha sunao", "Kata 50", "cotton"])
def test_not_the_wake_word(said):
    assert L.strip_wake(said) == (said, False)


# English said into the Hindi recogniser (Telugu / Kannada screen): "took" -> "तोक", "credit" -> "ग्रेड"/"कैरेट"
@pytest.mark.parametrize("said", ["रमेश तोक 250 ऑन क्रेडिट", "रमेश 251 ग्रेड", "रमेश 2 251 कैरेट", "रमेश 250 क्रेडिट"])
def test_english_credit_in_hindi_script(said):
    r = talk(said)
    assert "उधार" in r["reply"]["text"] and "नया खाता" not in r["reply"]["text"] and "कौन" not in r["reply"]["text"], r["reply"]


# seen live: the app's own "ठीक है, रद्द कर दिया। कुछ सेव नहीं हुआ।" came back through the mic as
# "ठीक है रद्द कर दिया कुछ से नहीं हुआ" and "कुछ" became a new customer
@pytest.mark.parametrize("said", ["ठीक है रद्द कर दिया कुछ से नहीं हुआ", "कुछ को 50 उधार", "koi 50 udhaar"])
def test_some_any_is_never_a_customer(said):
    assert "नया खाता" not in talk(said)["reply"]["text"]
