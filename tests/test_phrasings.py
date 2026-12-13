"""Every common way to say yes / no / cancel / undo / change, in 5 languages, on every card.
Found by a sweep of ~200 phrasings; each one here once failed or is a close relative of one that did.

Robustness sweep: every common way to say yes / no / cancel / undo / change, in 5 languages, in every state."""
import pytest

from app import dialog, ledger

ENTRY = {"hi": "Ramesh ko 100 udhaar", "en": "Ramesh took 100 on credit", "mr": "रमेशला 100 उधार",
         "bn": "রমেশকে 100 টাকা ধার", "ta": "Rameshukku 100 kadan"}
BIG = {"hi": "Ramesh ko 9000 udhaar", "en": "Ramesh took 9000 on credit", "mr": "रमेशला 9000 उधार",
       "bn": "রমেশকে 9000 টাকা ধার", "ta": "Rameshukku 9000 kadan"}
MULTI = {"hi": "Ramesh ko 100 udhaar, Anup ko 50 udhaar", "en": "Ramesh took 100 on credit, Anup took 50 on credit",
         "mr": "रमेशला 100 उधार, अनुपला 50 उधार", "bn": "রমেশকে 100 টাকা ধার, অনুপকে 50 টাকা ধার",
         "ta": "Rameshukku 100 kadan, Anupukku 50 kadan"}
YES = {
 "hi": ["haan", "हाँ", "हां", "हा", "हाँ जी", "जी हाँ", "हां जी", "ठीक है", "सही है", "सब सही", "सब सही है", "बिल्कुल",
        "हाँ सही है", "ओके", "ok", "okay", "हाँ हाँ", "सेव करो", "सेव कर दो", "लिख दो", "हाँ लिख दो", "हां ठीक है", "जी", "हाँ भाई",
        "ha", "haa", "han", "ji haan", "theek hai", "sahi hai", "sab sahi", "haan likh do", "save karo"],
 "en": ["yes", "yeah", "yep", "ok", "okay", "correct", "right", "sure", "all good", "all correct", "that's right",
        "yes save it", "save", "go ahead", "fine", "perfect", "confirm", "done", "yes please", "save it"],
 "mr": ["हो", "होय", "हो बरोबर", "बरोबर", "बरोबर आहे", "चालेल", "ठीक आहे", "सगळं बरोबर", "हो लिहा", "लिहा", "हो हो"],
 "bn": ["হ্যাঁ", "হ্যা", "হাঁ", "ঠিক আছে", "ঠিক", "সব ঠিক", "হ্যাঁ ঠিক আছে", "আচ্ছা", "লিখে দাও", "ওকে", "হুম"],
 "ta": ["ஆமாம்", "ஆம்", "சரி", "சரிதான்", "எல்லாம் சரி", "ஆமா", "ok", "ஓகே", "சரி எழுது", "ஆமாங்க", "சரிங்க"],
}
NO = {
 "hi": ["नहीं", "नही", "ना", "नहीं जी", "गलत", "गलत है", "नहीं गलत है", "no", "nahi", "nahin", "galat hai"],
 "en": ["no", "nope", "wrong", "not correct", "no that's wrong", "incorrect"],
 "mr": ["नाही", "चूक", "चुकीचं", "नाही चूक आहे"],
 "bn": ["না", "ভুল", "না ভুল", "ঠিক না"],
 "ta": ["இல்லை", "இல்ல", "தப்பு", "சரியில்லை"],
}
CANCEL = {
 "hi": ["रद्द", "रद्द करो", "रद्द करें", "रद्द कर दो", "कैंसिल", "कैंसल", "cancel", "छोड़ो", "छोड़ दो", "रहने दो",
        "मत लिखो", "रेड", "रद", "cancel karo", "chhodo", "rehne do", "mat likho", "रद्द कीजिए", "कैंसिल करो"],
 "en": ["cancel", "cancel it", "leave it", "forget it", "never mind", "stop", "don't save", "cancel this"],
 "mr": ["रद्द करा", "राहू दे", "नको लिहू", "सोडा", "रद्द", "नको"],
 "bn": ["বাতিল", "বাতিল করো", "থাক", "ছাড়ো", "লিখো না", "বাদ দাও"],
 "ta": ["ரத்து", "ரத்து செய்", "வேண்டாம் விடு", "விடுங்க", "கேன்சல்", "வேண்டாம்"],
}
UNDO = {
 "hi": ["पिछली एंट्री हटाओ", "पिछली एंट्री हटाएं", "पिछली एंट्री हटा दो", "पिछली एंट्री मिटाओ", "पिछली एंट्री डिलीट करो",
        "आखिरी एंट्री हटाओ", "एंट्री हटाओ", "एंट्री कैंसल करो", "गलत एंट्री हटाओ", "undo", "pichli entry hatao",
        "last entry hatao", "pichhli entry delete karo", "पिछला वाला हटाओ", "जो अभी लिखा वो हटाओ"],
 "en": ["undo", "delete last entry", "remove the last entry", "undo last entry", "cancel last entry", "delete that entry"],
 "mr": ["शेवटची नोंद काढा", "मागची नोंद काढून टाका", "शेवटची एंट्री काढा"],
 "bn": ["শেষ এন্ট্রি মুছে দাও", "আগের এন্ট্রি বাতিল করো", "শেষেরটা মুছে দাও"],
 "ta": ["கடைசி பதிவை நீக்கு", "கடைசி entry நீக்குங்க", "கடைசியை நீக்கு"],
}
CHANGE_AMT = {"hi": ["रकम बदलो", "अमाउंट बदलो", "पैसे गलत हैं", "amount galat hai", "रकम गलत है"],
              "en": ["change the amount", "amount is wrong", "wrong amount"],
              "mr": ["रक्कम बदला", "रक्कम चुकीची आहे"], "bn": ["টাকা ভুল", "টাকার অঙ্ক বদলাও"],
              "ta": ["தொகை தப்பு", "தொகையை மாத்து"]}
CHANGE_NAME = {"hi": ["नाम बदलो", "नाम गलत है", "गलत नाम", "naam galat hai"], "en": ["change the name", "wrong name", "name is wrong"],
               "mr": ["नाव बदला", "नाव चुकीचं आहे"], "bn": ["নাম ভুল", "নাম বদলাও"], "ta": ["பெயர் தப்பு", "பெயரை மாத்து"]}

WORDS = {w for d in (YES, NO, CANCEL, UNDO, CHANGE_AMT, CHANGE_NAME) for v in d.values() for x in v for w in x.split()}
LANGS = ("hi", "en", "mr", "bn", "ta")


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def say(t, lang):
    return dialog.handle("s", t, reply_lang=lang)


def run(lang, setup, word):
    for s in setup:
        say(s, lang)
    r = say(word, lang)
    bad = [c["name"] for c in ledger.list_customers() if set(c["name"].split()) & WORDS]
    assert not bad, f"a command word became a customer: {bad} ({word!r})"
    return r


def cases(table):
    return [(lang, w) for lang in LANGS for w in table[lang]]


@pytest.mark.parametrize("lang,word", cases(YES))
def test_yes_saves_on_every_card(lang, word):
    for setup in ([ENTRY[lang]], [BIG[lang]], [MULTI[lang]]):
        ledger.reset_demo(); dialog.reset_sessions()
        assert run(lang, setup, word)["changed"], (setup, word)


@pytest.mark.parametrize("lang,word", cases(NO))
def test_no_never_saves(lang, word):
    r = run(lang, [ENTRY[lang]], word)
    assert not r["changed"] and r["state"] != "idle"


@pytest.mark.parametrize("lang,word", cases(CANCEL))
def test_cancel_saves_nothing_anywhere(lang, word):
    for setup in ([ENTRY[lang]], [BIG[lang]], [MULTI[lang]], ["Anu ko 50 udhaar"], ["100 udhaar"]):
        ledger.reset_demo(); dialog.reset_sessions()
        r = run(lang, setup, word)
        assert not r["changed"] and r["state"] == "idle", (setup, word, r["reply"]["text"])


@pytest.mark.parametrize("lang,word", cases(UNDO))
def test_undo_after_saving(lang, word):
    for extra in ([], [NO[lang][0]]):
        ledger.reset_demo(); dialog.reset_sessions()
        assert run(lang, [ENTRY[lang], YES[lang][0]] + extra, word)["state"] == "confirm_undo", (extra, word)


@pytest.mark.parametrize("lang,word", cases(CHANGE_AMT) + cases(CHANGE_NAME))
def test_change_asks_instead_of_saving(lang, word):
    r = run(lang, [ENTRY[lang]], word)
    assert not r["changed"] and r["state"] in ("ask_field", "confirm", "choose_customer")


@pytest.mark.parametrize("setup", [["Ramesh 15 tareekh ko 300 dega"], ["Ramesh ko 100 udhaar", "haan", "pichli entry hatao"],
                                   ["chai ka kharcha 150"], ["maggi 2 packet 28"]])
@pytest.mark.parametrize("word", ["रहने दो", "मत लिखो", "रद्द करें", "रेड", "cancel", "never mind", "नको लिहू", "বাদ দাও", "ரத்து"])
def test_cancel_on_promise_undo_expense_and_bill(setup, word):
    r = run("hi", setup, word)
    assert not r["changed"] and r["state"] == "idle", r["reply"]["text"]


@pytest.mark.parametrize("text,yes,no", [("not correct", False, True), ("सही नहीं है", False, True), ("ठीक नहीं", False, True),
                                         ("ठीक है", True, False), ("don't save", False, False)])
def test_not_turns_yes_into_no(text, yes, no):
    from app import nlu
    p = nlu.parse(text, [])
    assert (p.yes, p.no) == (yes, no)


def test_no_with_a_new_amount_is_a_correction():
    say(ENTRY["hi"], "hi")
    r = say("नहीं, 200 लिखो", "hi")
    assert r["state"] == "confirm" and r["pending"]["entry"]["amount"] == 200
