"""Pasted bank SMS: a debit is never a customer's payment, and a balance is never the amount."""
from app import upi_sms

DEBIT = "A/c XX3018 debited by Rs. 2.00 via UPI with Ref No. 670597648928 Total Bal Rs. 29.11 Clr Bal Rs. 29.11. -CBoI"


def test_debit_is_money_out():
    assert upi_sms.parse(DEBIT) is None
    assert upi_sms.parse_out(DEBIT) == {"amount": 2.0}


def test_balance_is_not_the_amount():
    s = "Rs.200.00 credited to a/c XX1234 by VPA ramesh.k@okhdfc (UPI Ref No 412345678901). Avl Bal Rs 5,029.11"
    assert upi_sms.parse(s)["amount"] == 200.0


def test_name_after_by_rs():
    s = "A/c XX3018 credited by Rs. 150.00 via UPI from ANUP KUMAR Ref No 670597648999. Total Bal Rs. 179.11 -CBoI"
    p = upi_sms.parse(s)
    assert p["amount"] == 150.0 and p["name"] == "Anup Kumar"


def test_debit_reply(client=None):
    from app import dialog, ledger
    ledger.reset_demo(); dialog.reset_sessions()
    r = dialog.handle("d", DEBIT, reply_lang="en")
    assert "going out" in r["reply"]["text"] and "₹2" in r["reply"]["text"] and r["state"] == "idle"
