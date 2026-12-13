"""Phone test 13 Dec: 'मैगी और टाटा सॉल्ट का बिल बनाओ' opened a bill for a customer called 'टाटा सॉल्ट';
'... और बस' at the end of the items goes straight to the payment question."""
import pytest

from app import dialog, ledger


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()


def say(t):
    return dialog.handle("b", t, "hi", "hi")


@pytest.mark.parametrize("text", ["मैगी और टाटा सॉल्ट का बिल बनाओ", "maggi aur tata salt ka bill banao",
                                  "एक मैगी और एक टाटा सॉल्ट का बिल बनाओ"])
def test_goods_named_with_ka_bill_are_items_not_a_customer(text):
    r = say(text)
    names = [l["name"] for l in dialog.get_session("b").bill["lines"]]
    assert any("Maggi" in n for n in names) and any("Tata Salt" in n for n in names), r["reply"]["text"]
    assert not (dialog.get_session("b").bill.get("pay") or {}).get("new_name")


@pytest.mark.parametrize("text", ["Ramesh ka bill banao", "सुरेश यादव का बिल बनाओ"])
def test_a_customers_bill_still_opens_for_them(text):
    r = say(text)
    assert r["state"] == "bill" and dialog.get_session("b").bill["pay"]


@pytest.mark.parametrize("text", ["एक मैगी एक टाटा सॉल्ट बस", "2 maggi bas", "एक मैगी और एक टाटा सॉल्ट और बस"])
def test_items_then_bas_asks_how_it_was_paid(text):
    r = say(text)
    assert r["state"] == "bill_pay" and "और कुछ" not in r["reply"]["text"]


@pytest.mark.parametrize("text", ["tata sat", "टाटा सत", "टाटा सोल्ट", "टाटा नमक"])
def test_misheard_tata_salt_in_an_open_bill(text):
    say("1 maggi")
    say(text)
    assert any("Tata Salt" in l["name"] for l in dialog.get_session("b").bill["lines"])


@pytest.fixture
def sizes():
    ledger.create_product("salt", "Tata Salt", "packet", brand="Tata", size=500, size_unit="g",
                          aliases="tata namak टाटा", opening_stock=20, price=15)
    ledger.create_product("atta", "Aashirvaad Atta", "packet", brand="Aashirvaad", size=10, size_unit="kg",
                          opening_stock=5, price=480)


def line_names():
    return [l["name"] for l in dialog.get_session("b").bill["lines"]]


@pytest.mark.parametrize("answer,want", [("2", "Tata Salt 500 g"), ("आधा किलो वाला", "Tata Salt 500 g"),
                                         ("छोटा वाला", "Tata Salt 500 g"), ("बड़ा वाला", "Tata Salt 1 kg"),
                                         ("1 kilo wala", "Tata Salt 1 kg")])
def test_two_sizes_ask_which_and_the_size_answers(sizes, answer, want):
    r = say("एक टाटा सॉल्ट")
    assert r["state"] == "bill_choose" and "500 g" in r["reply"]["text"]
    say(answer)
    assert line_names() == [want]


def test_size_said_up_front_needs_no_question(sizes):
    r = say("आधा किलो टाटा सॉल्ट")
    assert r["state"] == "bill" and line_names() == ["Tata Salt 500 g"]


@pytest.mark.parametrize("answer,amount", [("2 किलो", 90), ("आधा किलो", 22.5), ("50 रुपये की", 50)])
def test_loose_item_alone_asks_how_many_kilo(answer, amount):
    r = say("चीनी")
    assert r["state"] == "bill_ask" and "किलो" in r["reply"]["text"]
    say(answer)
    assert dialog.get_session("b").bill["lines"][0]["amount"] == amount


@pytest.mark.parametrize("text,total", [("रमेश को दो पारले जी उधार", 20), ("रमेश को दो किलो चीनी उधार", 90),
                                        ("रमेश ने दो पारले जी लिए उधार पर", 20)])
def test_goods_on_credit_are_priced_on_the_khata(text, total):
    r = say(text)
    b = dialog.get_session("b").bill
    assert r["state"] == "bill_confirm" and b["pay"]["customer_label"].startswith("Ramesh")
    assert sum(l["amount"] for l in b["lines"]) == total


@pytest.mark.parametrize("text", ["रमेश को 50 उधार चीनी के", "रमेश को 100 का सामान उधार", "ramesh ko 2 maggi 28 rupaye udhaar"])
def test_money_said_stays_money(text):
    r = say(text)
    assert r["state"] in ("confirm", "bill_confirm", "bill")
    if r["state"] == "confirm":
        assert dialog.get_session("b").pending["amount"] in (50, 100, 28)


@pytest.mark.parametrize("text", ["भैया ज़रा एक पारले जी दे दो और साथ में एक मैगी भी",
                                  "बिल बनाओ भाई एक तेल का पैकेट, दो पैकेट दूध, और हाँ एक पारले जी भी",
                                  "सुनो ना वो लाल वाली चाय पत्ती देना एक"])
def test_goods_inside_everyday_talk(text):
    say(text)
    assert dialog.get_session("b").bill and (dialog.get_session("b").bill["lines"] or dialog.get_session("b").bill["choices"])
