"""Bills in Marathi, Tamil and Bengali: items said without 'and', the words for 'and', and a bill on a khata."""
import pytest

from app import billing, dialog, ledger


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def talk(*lines, lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle("bl", line, reply_lang=lang)
    return out


def names(text):
    return [(ln["name"].split()[0], ln["qty"], ln["amount"]) for ln in billing.parse_items(text)["lines"]]


@pytest.mark.parametrize("said", [
    "2 maggi 1 parle g", "2 maggi aur 1 parle g", "2 மேகி 1 பார்லே ஜி", "2 maggi matrum 1 parle g",
    "2 maggi ar 1 parle g", "2টা ম্যাগি আর 1টা পার্লে জি", "2 मॅगी आणि 1 पार्ले जी", "two maggi one parle g",
    "2 packet maggi 1 packet parle g",
])
def test_two_goods_without_and_are_two_lines(said):
    got = names(said)
    assert [(n, q) for n, q, _ in got] == [("Maggi", 2), ("Parle-G", 1)], said
    assert not billing.parse_items(said)["choices"]


def test_prices_stay_with_their_goods():
    assert names("2 maggi 28 rupaye 1 parle g 10 rupaye") == [("Maggi", 2, 28), ("Parle-G", 1, 10)]
    assert names("maggi 2 packet 28 parle g 1 packet 10") == [("Maggi", 2, 28), ("Parle-G", 1, 10)]


def test_one_product_named_in_two_words_is_not_split():
    assert names("tata namak 1 kilo 28") == [("Tata", 1, 28)]
    assert names("amul taaza 2 packet 54") == [("Amul", 2, 54)]
    assert names("3 parle g 30 rupaye") == [("Parle-G", 3, 30)]


def test_goods_arriving_without_and():
    r = talk("maggi 12 aaye parle g 20 aaye")
    assert r["state"] == "stock_confirm" and "Maggi" in r["reply"]["text"] and "Parle-G" in r["reply"]["text"]


@pytest.mark.parametrize("lang,said,ok", [
    ("hi", "2 maggi 1 parle g", "कितने रुपये"),
    ("ta", "2 மேகி 1 பார்லே ஜி", "எவ்வளவு"),
    ("bn", "2 maggi ar 1 parle g", "কত টাকা"),
    ("mr", "2 मॅगी आणि 1 पार्ले जी", "किती रुपये"),
])
def test_the_bill_asks_the_price_instead_of_which_biscuit(lang, said, ok):
    # "parle g" is not taken as "which biscuit?", and items with a saved price need no price said
    r = talk(said, lang=lang)
    assert r["state"] == "bill" and "Maggi" in r["reply"]["text"] and "Parle" in r["reply"]["text"]
    assert r["pending"]["total"] == 38                      # saved prices: 2 × ₹14 + 1 × ₹10


@pytest.mark.parametrize("lang,said,yes", [
    ("mr", "Ramesh च्या खात्यावर 2 maggi 28 रुपये", "हो"),
    ("ta", "Ramesh கணக்கில் 2 maggi 28 ரூபாய்", "ஆம்"),
    ("bn", "Ramesh-এর খাতায় 2 maggi 28 টাকা", "হ্যাঁ"),
    ("hi", "Ramesh ke khate me 2 maggi 28 rupaye", "हाँ"),
    ("mr", "Ramesh च्या खात्यावर 200 उधार", "हो"),
    ("ta", "Ramesh கணக்கில் 200 எழுதுங்க", "ஆம்"),
])
def test_on_a_customers_khata_in_every_language(lang, said, yes):
    ramesh = next(c for c in ledger.list_customers() if c["name"] == "Ramesh")
    before = ramesh["balance"]
    r = talk(said, lang=lang)
    assert r["state"] == "confirm" and "Ramesh (chai stall)" in r["reply"]["text"], r["reply"]["text"]
    talk(yes, lang=lang)
    amt = 28 if "maggi" in said else 200
    assert ledger.balance(ramesh["id"]) == before + amt


# seen on a phone: "दो" before goods was lost, and Chrome hears English "two" as "टू" / "তু"
@pytest.mark.parametrize("said,want", [
    ("दो मैग्गी एक पारले-जी", [("Maggi", 2), ("Parle-G", 1)]),
    ("दो मैगी एक पारले जी", [("Maggi", 2), ("Parle-G", 1)]),
    ("तीन मैगी दो पारले जी", [("Maggi", 3), ("Parle-G", 2)]),
    ("do maggi do parle g", [("Maggi", 2), ("Parle-G", 2)]),
    ("তু ম্যাগি", [("Maggi", 2)]), ("टू मैगी", [("Maggi", 2)]), ("दो किलो चीनी", [("Cheeni", 2)]),
    ("maggi do", [("Maggi", 1)]),                       # after the goods it is "give"
])
def test_two_before_goods_is_a_count(said, want):
    from app import billing
    got = [(l["name"], l["qty"]) for l in billing.parse_items(said)["lines"]]
    assert [(n, q) for (n, q) in got if True] and len(got) == len(want), (said, got)
    for (name, q), (part, wq) in zip(got, want):
        assert part in name and q == wq, (said, got)


@pytest.mark.parametrize("lang,lines", [
    ("hi", ["दो मैग्गी एक पारले-जी", "२८", "१०", "बस", "नगद", "हाँ"]),
    ("bn", ["তু ম্যাগি", "২৮ টাকা", "ব্যস", "নগদ", "হ্যাঁ"]),
    ("ta", ["ரெண்டு மேகி", "௨௮", "போதும்", "ரொக்கம்", "ஆம்"]),
])
def test_bill_with_local_digits_and_nagad_saves(lang, lines):
    r = talk(*lines, lang=lang)
    assert r["changed"] and "Maggi" in r["reply"]["text"]
