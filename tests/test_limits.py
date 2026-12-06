"""Step 6: credit limits by voice, the warning when an udhaar crosses one, and reminders by how old the udhaar is."""
from datetime import timedelta

import pytest

from app import dates, dialog, ledger, limits, reminders
from tests.test_accounts import client  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def cid(name, nick=None):
    return next(c["id"] for c in ledger.list_customers() if c["name"] == name and (nick is None or c["nickname"] == nick))


def talk(*lines, lang="hi"):
    r = None
    for line in lines:
        r = dialog.handle("s", line, reply_lang=lang)
    return r


# ------------------------------------------------------------------ setting a limit
@pytest.mark.parametrize("lang,say,yes", [("hi", "Ramesh ki limit 1000", "haan"), ("en", "Ramesh limit 1000", "yes"),
                                          ("mr", "रमेशची लिमिट 1000", "हो"), ("hi", "रमेश की लिमिट 1000 रखो", "हाँ")])
def test_set_a_limit_by_voice(lang, say, yes):
    r = talk(say, lang=lang)
    assert r["state"] == "limit_confirm" and "1,000" in r["reply"]["text"]
    assert limits.get(cid("Ramesh")) is None              # nothing saved before "yes"
    assert talk(yes, lang=lang)["changed"]
    assert limits.get(cid("Ramesh")) == 1000


def test_no_keeps_the_old_limit():
    talk("Ramesh ki limit 1000", "haan")
    talk("Ramesh ki limit 2000", "nahi")
    assert limits.get(cid("Ramesh")) == 1000


def test_ask_and_remove():
    assert "कोई उधार लिमिट नहीं" in talk("Ramesh ki limit kitni hai?")["reply"]["text"]
    talk("Ramesh ki limit 1000", "haan")
    assert "₹1,000" in talk("Ramesh ki limit kitni hai?")["reply"]["text"]
    assert talk("Ramesh ki limit hatao")["state"] == "limit_confirm"
    talk("haan")
    assert limits.get(cid("Ramesh")) is None


def test_two_customers_with_one_name_are_named():
    r = talk("Anu ki limit 500")
    assert r["state"] == "idle" and "tailor" in r["reply"]["text"] and "mandir" in r["reply"]["text"]


# ------------------------------------------------------------------ the warning
def test_crossing_the_limit_warns_and_nahi_cancels():
    talk("Ramesh ki limit 1000", "haan")
    before = ledger.balance(cid("Ramesh"))                    # 900 in the demo shop
    r = talk("Ramesh ko 200 udhaar")
    assert r["state"] == "confirm" and r["pending"]["entry"]["limit"]["new"] == before + 200
    assert "लिमिट ₹1,000" in r["reply"]["text"]
    r = talk("nahi")
    assert r["state"] == "idle" and not r["changed"]
    assert ledger.balance(cid("Ramesh")) == before


def test_haan_still_writes_it():
    talk("Ramesh ki limit 1000", "haan")
    before = ledger.balance(cid("Ramesh"))
    talk("Ramesh ko 200 udhaar")
    assert talk("haan")["changed"] and ledger.balance(cid("Ramesh")) == before + 200


def test_within_the_limit_no_warning():
    talk("Ramesh ki limit 5000", "haan")
    r = talk("Ramesh ko 200 udhaar")
    assert r["pending"]["entry"]["limit"] is None and "लिमिट" not in r["reply"]["text"]
    assert talk("nahi")["state"] != "idle"                    # an ordinary "nahi" asks what to change


def test_payments_never_warn():
    talk("Ramesh ki limit 100", "haan")
    assert talk("Ramesh ne 50 diye")["pending"]["entry"]["limit"] is None


def test_two_entries_add_up_for_one_customer():
    talk("Ramesh ki limit 1000", "haan")                     # Ramesh owes 900
    r = talk("Ramesh ko 50 udhaar, Anup ko 20 udhaar, Ramesh ko 60 udhaar")
    assert r["state"] == "multi_confirm"
    tags = [bool(ln.get("limit")) for ln in r["pending"]["lines"]]
    assert tags == [False, False, True]                      # 900+50 is fine, +60 more crosses 1000
    assert "लिमिट पार" in r["reply"]["text"]


# ------------------------------------------------------------------ storage
def test_limits_are_append_only():
    limits.set_limit(cid("Ramesh"), 1000)
    for sql in ("UPDATE credit_limits SET limit_paise = 1", "DELETE FROM credit_limits"):
        with pytest.raises(ledger.IntegrityError):
            ledger.db().execute(sql)
        ledger.db().rollback()
    limits.set_limit(cid("Ramesh"), None)                    # removing = a new row
    assert limits.get(cid("Ramesh")) is None
    assert ledger._one("SELECT COUNT(*) AS n FROM credit_limits WHERE customer_id = ?", (cid("Ramesh"),))["n"] == 2


def test_another_shop_never_sees_a_limit():
    rid = cid("Ramesh")
    limits.set_limit(rid, 1000)
    token = ledger.CURRENT_SHOP.set(515151)
    try:
        assert limits.get(rid) is None and limits.all_map() == {}
    finally:
        ledger.CURRENT_SHOP.reset(token)


def test_limit_from_the_customer_page():
    c = client()
    c.post("/api/auth/demo")
    rid = cid("Ramesh")
    assert c.post(f"/api/customers/{rid}/limit", json={"limit": 800}).json()["limit"] == 800
    detail = c.get(f"/api/customers/{rid}").json()["customer"]
    assert detail["limit"] == 800
    assert next(x for x in c.get("/api/customers").json() if x["id"] == rid)["limit"] == 800
    assert c.post(f"/api/customers/{rid}/limit", json={"limit": None}).json()["limit"] is None


# ------------------------------------------------------------------ how old the udhaar is
def put(c, kind, rupees, days_ago):
    when = (ledger.now_ist() - timedelta(days=days_ago)).isoformat(timespec="seconds")
    sign = 1 if kind == "credit_given" else -1
    cur = ledger.db().execute(
        """INSERT INTO entries(shop_id, customer_id, type, amount_paise, effect_paise, language, source, created_at)
           VALUES (?,?,?,?,?,?,?,?)""", (ledger.shop_id(), c, kind, rupees * 100, sign * rupees * 100, "hi", "test", when))
    ledger.db().commit()
    return cur.lastrowid


def test_payments_clear_the_oldest_udhaar_first():
    x = ledger.create_customer("Zoya")["id"]
    put(x, "credit_given", 300, 40)
    put(x, "credit_given", 200, 20)
    put(x, "credit_given", 100, 5)
    put(x, "credit_received", 350, 2)          # clears the 300 and 50 of the 200: the 200 (20 days) is the oldest unpaid
    since = limits.unpaid_since()[x]
    assert limits.age_days(since) == 20 and limits.bucket(20) == "15"


def test_an_undone_udhaar_does_not_count():
    x = ledger.create_customer("Zoya")["id"]
    old = put(x, "credit_given", 500, 45)
    put(x, "credit_given", 100, 3)
    ledger.reverse_entry(old)
    assert limits.age_days(limits.unpaid_since()[x]) == 3


@pytest.mark.parametrize("days,b", [(None, "new"), (0, "new"), (6, "new"), (7, "7"), (14, "7"), (15, "15"), (29, "15"),
                                    (30, "30"), (90, "30")])
def test_buckets(days, b):
    assert limits.bucket(days) == b


def test_reminders_are_sorted_by_age_after_promises_and_firmer_when_old():
    drafts = reminders.all_drafts()
    ages = [d["age_days"] for d in drafts if not d["promise"]]
    assert ages == sorted(ages, reverse=True)
    lak = next(d for d in drafts if d["label"] == "Lakshmi")         # the demo shop's 30+ day udhaar
    assert lak["age"] == "30" and str(lak["age_days"]) in lak["message"]
    newest = next(d for d in drafts if d["age"] == "new")
    assert "सुविधा हो तो" in newest["message"]                        # the polite note when it is recent


@pytest.mark.parametrize("lang", ["hi", "en", "mr", "bn", "ta"])
def test_every_tone_in_every_language(lang):
    for tone in ("15", "30"):
        msg = reminders.TONE[tone][lang].format(name="X", shop="S", bal="₹1", days=31)
        assert "31" in msg and "₹1" in msg
    assert dates.today_ist()


def test_limit_for_a_name_not_in_the_khata_says_so():
    r = talk("मोहन की लिमिट 500")
    assert "मोहन" in r["reply"]["text"] and "नहीं मिला" in r["reply"]["text"]
    assert not r.get("changed") and limits.all_map() == {}
    assert "किसकी" in talk("लिमिट 500")["reply"]["text"]     # no name at all: still asks whose
