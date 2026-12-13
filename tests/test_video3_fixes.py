"""Phone test (video 3): English, Hindi and Marathi phrases that were misheard or misread."""
import pytest

from app import dialog, ledger
from app.lexicon import fix_stt
from app.textnorm import latin_display


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("v3", fix_stt(line), reply_lang=lang)
    return out


def text(r):
    return r["reply"]["text"]


@pytest.mark.parametrize("lang,said", [("en", "how much total credit is due"), ("hi", "कुल कितना उधार है"),
                                       ("mr", "एकूण किती उधार बाकी आहे")])
def test_total_due_is_what_is_owed(lang, said):
    t = text(talk(said, lang=lang))
    assert "2,780" not in t and "2,010" in t


def test_total_given_still_answers_given():
    assert "2,780" in text(talk("कुल कितना उधार दिया"))


@pytest.mark.parametrize("said", ["send reminders", "send reminders to all", "remind everyone", "reminders"])
def test_english_remind_everyone(said):
    r = talk(said, lang="en")
    assert r["action"] == {"type": "show_tab", "tab": "remind"}


@pytest.mark.parametrize("lang,said", [("hi", "रमेश को हिसाब लिंक भेजो"), ("en", "send Ramesh his hisaab link"),
                                       ("en", "send Ramesh his hisabling"), ("mr", "रमेशला हिशोब लिंक पाठवा"),
                                       ("hi", "रमेश को हिसाब भेजो"), ("en", "send Ramesh his account")])
def test_hisaab_link(lang, said):
    r = talk(said, lang=lang)
    assert r["action"]["type"] == "hisaab_link"


def test_hisaab_alone_still_tells_balance():
    assert "₹900" in text(talk("रमेश का हिसाब"))


@pytest.mark.parametrize("lang,said", [("mr", "शर्माला 500 दिले"), ("en", "ped Sharma 500"), ("en", "paid Sharma 500")])
def test_paying_the_supplier(lang, said):
    assert "Sharma Traders" in text(talk(said, lang=lang))


@pytest.mark.parametrize("lang,said", [("mr", "शर्माकडून 12 मॅगी आल्या, 1680 बाकी"), ("en", "Sharma sent 12 Maggi 1682")])
def test_goods_from_the_supplier(lang, said):
    t = text(talk(said, lang=lang))
    assert "Sharma Traders" in t and "+12" in t


@pytest.mark.parametrize("said", ["spent Rs 20 on tea", "spent 20 on tea", "spend rupees 20"])
def test_english_expense(said):
    t = text(talk(said, lang="en"))
    assert t.startswith("Expense:") and "₹20" in t and "expense," not in t


def test_drawer_count_misheard():
    for heard in ["cash in Raw is 1950", "casan Roar is 1950"]:
        dialog.reset_sessions()
        t = text(talk("opening cash 2000", heard, lang="en"))
        assert "₹50 short" in t, heard


def test_count_without_item_asks_which():
    assert "Which item" in text(talk("two packet got damaged", lang="en"))


def test_sold_two_misheard():
    assert "Soul" not in text(talk("soul to Maggi and one milk", lang="en"))


def test_marathi_tees_udhaar_misheard():
    assert "₹30 उधार" in text(talk("सुनिता लाती सुधार", lang="mr"))


def test_english_has_no_hindi_words():
    t = text(talk("close the shop", lang="en"))
    assert "udhaar" not in t and "hisaab" not in t
    t = text(talk("सुनीता को 30 उधार", "हाँ", lang="hi"))
    dialog.reset_sessions()
    t = text(talk("Sunita took 31 credit", lang="en"))
    assert "Sunita" in t and "सुनीता" not in t


def test_latin_display():
    assert latin_display("सुनीता (मंदिर गली)") == "Sunita (Mandir Gali)"
    assert latin_display("Ramesh (chai stall)") == "Ramesh (chai stall)"


def test_marathi_joins_the_ending():
    t = text(talk("सुनीताला 30 उधार", "हो", lang="mr"))
    assert "सुनीताला WhatsApp" in t


def test_give_up_points_to_typing_not_a_form():
    from app.replies import render
    for lang in ("hi", "en", "mr", "bn", "ta"):
        assert "form" not in render("give_up", lang)["text"].lower() and "फ़ॉर्म" not in render("give_up", lang)["text"]


def test_sau_diye_heard_as_sorry():
    assert "₹100" in text(talk("अनूप ने सॉरी"))
