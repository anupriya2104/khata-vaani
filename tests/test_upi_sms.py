"""UPI SMS matching: a pasted bank / UPI credit message becomes a jama entry, through the usual read-back."""
import pytest

from app import dialog, ledger, upi_sms


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("sms", line, reply_lang=lang)
    return out


def bal(name):
    return next(c["balance"] for c in ledger.list_customers() if c["name"] == name)


@pytest.mark.parametrize("sms,amount,name,ref", [
    ("Rs.200.00 credited to a/c XX1234 on 07-12-26 by VPA ramesh.k@okhdfc (UPI Ref No 412345678901).", 200, "Ramesh", "412345678901"),
    ("Dear Customer, INR 450 credited to your A/c XX9876 from ANUP SHARMA. UPI Ref 334455667788 - SBI", 450, "Anup Sharma", "334455667788"),
    ("You have received ₹310 from LAKSHMI via Google Pay. UPI Ref: 998877665544", 310, "Lakshmi", "998877665544"),
    ("Received Rs. 1,250 from VIKRAM SINGH on PhonePe. Ref no 556677889900", 1250, "Vikram Singh", "556677889900"),
])
def test_reading_credit_messages(sms, amount, name, ref):
    assert upi_sms.parse(sms) == {"amount": amount, "name": name, "ref": ref}


@pytest.mark.parametrize("text", [
    "Rs 1,500 debited from a/c XX1234 to VPA shop@ybl UPI Ref 1234567",      # money going out
    "Ramesh ko 200 udhaar", "Ramesh ne 200 diye", "aaj kitni bikri hui?",
])
def test_other_text_is_not_an_sms(text):
    assert upi_sms.parse(text) is None


def test_a_known_customer_is_offered_as_jama():
    r = talk("Rs.200.00 credited to a/c XX1234 by VPA ramesh.k@okhdfc (UPI Ref No 412345678901).")
    assert r["state"] == "confirm" and "📩 UPI SMS" in r["reply"]["text"] and "Ramesh (chai stall)" in r["reply"]["text"]
    talk("haan")
    assert bal("Ramesh") == 700


def test_the_right_one_of_two_with_the_same_name():
    r = talk("Your a/c XX12 is credited with INR 120.00 by UPI/anu.tailor@okicici. UPI Ref 111222333444")
    assert "Anu (tailor)" in r["reply"]["text"]


def test_an_unknown_sender_asks_whose_account():
    r = talk("Received Rs. 75 from VIKRAM SINGH on PhonePe. Ref no 556677889900")
    assert r["state"] == "ask_field" and "Vikram Singh" in r["reply"]["text"]
    talk("Lakshmi", "haan")
    assert bal("Lakshmi") == 235


@pytest.mark.parametrize("lang,word", [("mr", "मिळाले"), ("ta", "வந்தது"), ("bn", "পেলাম"), ("en", "received")])
def test_in_every_language(lang, word):
    r = talk("You have received ₹310 from LAKSHMI via Google Pay. UPI Ref: 998877665544", lang=lang)
    assert r["state"] == "confirm" and r["reply"]["lang"] == lang


def test_the_qr_card():
    from app import hisaab
    from tests.test_accounts import client
    c = client()
    c.post("/api/auth/demo")
    r = c.get("/api/customers/4/card")                       # never had a link: the card makes one
    assert r.status_code == 200 and "data:image/svg+xml" in r.text and "Ramesh" in r.text
    assert hisaab.status(4, "http://x")["active"]
    c.post("/api/customers/4/hisaab", json={"active": False})
    assert c.get("/api/customers/4/card").status_code == 409     # turned off on purpose: stays off
