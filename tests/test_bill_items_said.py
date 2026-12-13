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
