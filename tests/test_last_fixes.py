"""13 Dec 1 pm phone test: 'Starter salt' (Tata salt misheard), 'send this bill on WhatsApp'."""
import pytest

from app import dialog, ledger


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()


@pytest.mark.parametrize("text", ["Starter salt two packets", "data salt two packets", "tatha salt 2 packet"])
def test_misheard_brand_next_to_its_kind(text):
    dialog.handle("b", "new bill", "en", "en")
    dialog.handle("b", text, "en", "en")
    lines = dialog.get_session("b").bill["lines"]
    assert lines and lines[0]["name"].startswith("Tata Salt") and lines[0]["qty"] == 2


def test_a_plain_kind_still_asks_which():
    r = dialog.handle("b", "two packets of salt", "en", "en")
    assert r["state"] == "bill_choose"


@pytest.mark.parametrize("text,lang", [("Send this bill on WhatsApp", "en"), ("send bill on whatsapp", "en"),
                                       ("ये बिल व्हाट्सएप पर भेजो", "hi"), ("bill whatsapp pe bhejo", "hi")])
def test_send_on_whatsapp_says_where_the_button_is(text, lang):
    r = dialog.handle("w", text, lang, lang)
    assert "WhatsApp" in r["reply"]["text"] and "account" not in r["reply"]["text"].lower()
    assert "खाता नहीं" not in r["reply"]["text"]


def test_reminder_on_whatsapp_still_makes_the_reminder():
    r = dialog.handle("w", "Ramesh ko reminder bhejo", "en", "en")
    assert "Reminder" in r["reply"]["text"]


def _bill(*said):
    for t in said:
        r = dialog.handle("m", t, "en", "en")
    return r, dialog.get_session("m").bill


@pytest.mark.parametrize("second,qty", [("add two more packets of Maggi", 3), ("one more maggi", 2),
                                        ("दो और मैगी", 3), ("maggi 4 packet", 4)])
def test_more_adds_to_the_line_a_plain_count_replaces_it(second, qty):
    r, b = _bill("one maggi", second)
    assert [l["qty"] for l in b["lines"]] == [qty]


@pytest.mark.parametrize("said", ["building", "okay building", "build done"])
def test_bill_done_heard_as_building(said):
    r, b = _bill("one maggi", said)
    assert r["state"] == "bill_pay"


@pytest.mark.parametrize("said,amount", [("give Himesh to peanut", None), ("give Himesh 2 peanut", None),
                                         ("Ramesh ko 2 peanut udhaar", None), ("Ramesh ko 2 udhaar", 2)])
def test_a_count_of_goods_is_never_rupees(said, amount):
    r = dialog.handle("g", said, "en", "en")
    p = dialog.get_session("g").pending
    assert p and p.get("amount") == amount, r["reply"]["text"]


def test_give_new_name_goods_in_stock_is_a_bill_on_their_khata():
    r = dialog.handle("g", "give Himesh 2 parle g", "en", "en")
    b = dialog.get_session("g").bill
    assert r["state"] == "bill_confirm" and b["pay"]["customer_label"] == "Himesh"


@pytest.mark.parametrize("said", ["give 50 to Ramesh", "send it to Ramesh", "go to stock"])
def test_to_stays_to(said):
    from app.dialog import _two_not_to
    assert _two_not_to(said) == said
