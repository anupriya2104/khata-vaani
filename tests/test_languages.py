"""Every shop language, on a real (non-demo) shop: new customer, udhaar, the amount guard, a promise,
a bill, stock in, the reminder and the customer's pay page. Every reply must be in the shop's language."""
import os
import string
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import dialog, ledger, main, replies  # noqa: E402
from tests.test_accounts import _wipe_real_shops  # noqa: E402

PHRASES = {
    "hi": dict(U="Kavya ko 300 udhaar", Y="haan", S="chhodo", BIG="Kavya ko 60000 udhaar", C="cancel",
               P="Kavya 20 tareekh ko degi", BILL=["maggi 2 packet 28", "bas", "nakad", "haan"],
               STOCK=["maggi 10 packet aaya", "haan"]),
    "en": dict(U="Kavya took 300 on credit", Y="yes", S="skip", BIG="Kavya took 60000 on credit", C="cancel",
               P="Kavya will pay on 20th", BILL=["maggi 2 packets 28", "done", "cash", "yes"],
               STOCK=["maggi 10 packets arrived", "yes"]),
    "ta": dict(U="Kavyakku 300 kadan", Y="ஆமாம்", S="வேண்டாம்", BIG="Kavyakku 60000 kadan", C="வேண்டாம்",
               P="Kavya 20 ஆம் தேதி தருவார்", BILL=["மேகி 2 பாக்கெட் 28", "போதும்", "ரொக்கம்", "ஆமாம்"],
               STOCK=["மேகி 10 பாக்கெட் வந்தது", "ஆமாம்"]),
    "mr": dict(U="कव्याला 300 उधार", Y="हो", S="सोडा", BIG="कव्याला 60000 उधार", C="रद्द",
               P="कव्या 20 तारखेला देईल", BILL=["मॅगी 2 पाकीट 28", "बस", "रोख", "हो"], STOCK=["मॅगी 10 पाकीट आले", "हो"]),
    "bn": dict(U="কাব্যকে 300 টাকা ধার", Y="হ্যাঁ", S="বাদ", BIG="কাব্যকে 60000 টাকা ধার", C="বাতিল",
               P="কাব্য 20 তারিখে দেবে", BILL=["ম্যাগি 2 প্যাকেট 28", "ব্যস", "নগদ", "হ্যাঁ"],
               STOCK=["ম্যাগি 10 প্যাকেট এসেছে", "হ্যাঁ"]),
}
GOOD = {"owner_name": "Sunil Paswan", "shop_name": "Sunil Store", "email": "", "upi_id": "sunil.store@okicici",
        "city": "Patna", "upi_confirmed": True, "accept_terms": True}


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    dialog.reset_sessions()
    main._ip_sends.clear()
    yield
    _wipe_real_shops()


def new_shop(lang: str, mobile: str) -> TestClient:
    c = TestClient(main.app)
    s = c.post("/api/auth/otp/send", json={"mobile": mobile}).json()
    v = c.post("/api/auth/otp/verify", json={"mobile": mobile, "otp": s["demo_otp"]}).json()
    r = c.post("/api/auth/signup", json={"signup_token": v["signup_token"], **GOOD, "lang": lang})
    assert r.status_code == 200, r.text
    return c


@pytest.mark.parametrize("lang", list(PHRASES))
def test_real_shop_works_end_to_end_in_its_language(lang):
    ph = PHRASES[lang]
    c = new_shop(lang, "98765" + str(41000 + list(PHRASES).index(lang)))
    states = []

    def say(text):
        # no language sent by the client: the server uses the shop's own language
        r = c.post("/api/utterance", json={"session_id": "x", "text": text}).json()
        assert r["reply"]["lang"] == lang, (text, r["reply"])
        states.append(r["state"])
        return r

    r = say(ph["U"])                                       # a new customer goes straight to confirm
    while r["state"] in ("ask_phone", "ask_nickname"):
        r = say(ph["S"])
    assert r["state"] == "confirm"
    assert say(ph["Y"])["changed"]
    kavya = c.get("/api/customers").json()[0]
    assert kavya["balance"] == 300 and kavya["lang"] == lang and "naya" not in kavya["label"]

    r = say(ph["BIG"])                                     # new shop, no history: ₹60,000 is questioned
    assert r["pending"]["entry"]["guard"]["scope"] == "default"
    say(ph["C"])

    assert say(ph["P"])["state"] == "vaada_confirm"
    say(ph["Y"])
    assert c.get(f"/api/customers/{kavya['id']}").json()["promise"]["amount"] == 300

    for t in ph["BILL"]:
        r = say(t)
    assert r["action"]["type"] == "bill_saved"
    assert not any(p["low"] for p in c.get("/api/products").json())   # never counted: no false alarms
    for t in ph["STOCK"]:
        r = say(t)
    assert r["changed"]

    rem = c.get("/api/reminders").json()[0]
    assert rem["lang"] == lang and rem["promise"]
    page = c.get("/pay/" + rem["pay_url"].rsplit("/", 1)[-1]).text
    assert f'<html lang="{lang}">' in page


def test_every_reply_exists_in_every_language_with_the_same_blanks():
    fields = lambda s: {f for _, f, _, _ in string.Formatter().parse(s) if f}     # noqa: E731
    for key, by_lang in replies.T.items():
        assert set(by_lang) >= set(replies.LANGS), key
        assert all(fields(by_lang[x]) == fields(by_lang["hi"]) for x in replies.LANGS), key


def test_new_shop_starts_with_a_starter_list_that_is_not_counted():
    c = new_shop("hi", "9876542001")
    prods = c.get("/api/products").json()
    assert len(prods) == len(ledger.CATALOGUE) and all(not p["counted"] and not p["low"] for p in prods)


def test_login_page_is_english_only():
    page = TestClient(main.app).get("/login").text
    assert '<html lang="en">' in page and "ui-lang" not in page


def test_speech_slip_saudi_is_read_as_sau_diye():
    ledger.reset_demo()
    r = dialog.handle("s", "अनूप ने सऊदी मार्केट 20 तारीख को देगा", reply_lang="hi")
    assert r["pending"]["entry"]["type"] == "credit_received" and r["pending"]["entry"]["amount"] == 100


def test_follow_up_promise_uses_the_last_customer():
    ledger.reset_demo()
    dialog.handle("f", "Ramesh ne 200 diye", reply_lang="hi")
    dialog.handle("f", "haan", reply_lang="hi")
    r = dialog.handle("f", "baaki 20 tareekh ko dega", reply_lang="hi")
    assert r["state"] == "vaada_confirm" and r["pending"]["customer_label"].startswith("Ramesh")


def test_advance_reads_as_deposited_not_due():
    adv, due = replies.Money(-100), replies.Money(250)
    want = {"hi": "एडवांस जमा", "mr": "आगाऊ जमा", "bn": "অগ্রিম জমা", "en": "has ₹100 in advance", "ta": "அட்வான்ஸ்"}
    for lang in replies.LANGS:
        r = replies.render("saved", lang, name="Sita", bal=adv)
        assert want[lang] in r["text"], (lang, r["text"])
        assert "एडवांस बाकी" not in r["speak"] and "owes" not in r["text"]
        assert replies.render("saved", lang, name="Sita", bal=due)["text"] == replies.T["saved"][lang].format(name="Sita", bal="₹250")
    assert "₹100 in advance)" in replies.render("remind_ready", "en", name="Sita", bal=adv)["text"]
