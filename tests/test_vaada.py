"""Vaada (U2): promises to pay. Dates, parsing, the dialogue, kept / missed from the ledger, reminders, API."""
import os
import sqlite3
import tempfile
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import dates, dialog, ledger, nlu, reminders, vaada  # noqa: E402
from app.main import app  # noqa: E402
from app.textnorm import normalize  # noqa: E402

SAT = date(2026, 12, 5)   # a Saturday


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


def cid(name, nick=None):
    return next(c["id"] for c in ledger.list_customers() if c["name"] == name and (nick is None or c["nickname"] == nick))


def talk(*lines, sid="v", lang="hi"):
    out = None
    for line in lines:
        out = dialog.handle(sid, line, reply_lang=lang)
    return out


def past_promise(customer_id, amount, due_days_ago, made_days_ago):
    """Promises with a past due date cannot be made through the app, so tests insert them."""
    now = ledger.now_ist()
    with ledger._lock:
        ledger.db().execute("""INSERT INTO promises(shop_id, customer_id, amount_paise, due_date, balance_paise, source,
                               created_at) VALUES (1,?,?,?,?,?,?)""",
                            (customer_id, int(amount * 100), (now - timedelta(days=due_days_ago)).date().isoformat(),
                             int(amount * 100), "test", (now - timedelta(days=made_days_ago)).isoformat(timespec="seconds")))
        ledger.db().commit()


# ------------------------------------------------------------------ spoken dates
@pytest.mark.parametrize("text,due", [
    ("15 tareekh ko dega", "2026-12-15"), ("3 tareekh", "2027-01-03"), ("agle somvar", "2026-12-07"),
    ("somvar ko", "2026-12-07"), ("shanivar", "2026-12-12"), ("kal tak", "2026-12-06"), ("parso", "2026-12-07"),
    ("3 din mein", "2026-12-08"), ("ek hafte mein", "2026-12-12"), ("do hafte mein", "2026-12-19"),
    ("mahine ke end tak", "2026-12-31"), ("agle mahine", "2027-01-01"), ("20 dec tak", "2026-12-20"),
    ("dec 20", "2026-12-20"), ("15/12", "2026-12-15"), ("5 jan", "2027-01-05"), ("31 tareekh", "2026-12-31"),
    ("पंद्रह तारीख को", "2026-12-15"), ("अगले सोमवार", "2026-12-07"), ("will pay on 20th", "2026-12-20"),
    ("by next week", "2026-12-12"),
    ("রমেশ ১৫ তারিখে দেবে", "2026-12-15"), ("ரமேஷ் 15 ஆம் தேதி தருவார்", "2026-12-15"), ("उद्या देईल", "2026-12-06"),
    ("aaj shaam tak", "2026-12-05"), ("Ramesh 500 dega", None),
])
def test_spoken_due_dates(text, due):
    found = dates.find_due(normalize(dates.rewrite_numeric(text)).split(), SAT)
    assert (found[0].isoformat() if found else None) == due


def test_date_words_are_removed_with_their_glue():
    toks = normalize("Ramesh bola 15 tareekh ko dega").split()
    _, used = dates.find_due(toks, SAT)
    assert [t for i, t in enumerate(toks) if i not in used] == ["ramesh", "bola", "dega"]


def test_date_shown_in_each_language():
    assert dates.show(date(2026, 12, 15), "hi", SAT) == "15 दिसंबर, मंगलवार"
    assert dates.show(date(2026, 12, 6), "hi", SAT) == "कल, 6 दिसंबर"
    assert dates.show(date(2026, 12, 15), "en", SAT) == "Tue 15 Dec"
    assert dates.show(date(2027, 1, 5), "ta", SAT).startswith("5 ஜனவரி 2027")


def test_shop_time_is_india_time():
    gap = ledger.now_ist() - datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs(gap - timedelta(hours=5, minutes=30)) < timedelta(seconds=5)


# ------------------------------------------------------------------ understanding
@pytest.mark.parametrize("text,intent,amount,has_due", [
    ("Ramesh bola 15 tareekh ko dega", "promise", None, True),
    ("Ramesh 500 15 tareekh ko dega", "promise", 500, True),        # 15 is the date, 500 the amount
    ("Anup will pay next Monday", "promise", None, True),
    ("रमेश बोला 15 तारीख को देगा", "promise", None, True),
    ("Lakshmi 20/12 ko degi", "promise", None, True),
    ("Ramesh 15 tareekh ko jama karega", "promise", None, True),     # future "jama karega" is not a payment
    ("Lakshmi ka vaada likho", "promise", None, False),
    ("Ramesh ka vaada", "promise_query", None, False),
    ("aaj kiska vaada hai", "promise_query", None, False),
    ("Anup ka vaada hatao", "promise_cancel", None, False),
    ("Ramesh ne 200 diye, baaki 15 tareekh ko dega", "entry", 200, True),   # payment now, promise offered after
    ("Ramesh ko 200 udhaar", "entry", 200, False),
    ("Ramesh 500 dega", "promise", 500, False),                       # "will give 500": a promise, date asked next
    ("pichla theek karo, 150", "fix", 150, False),
    ("pichla theek hai", "unknown", None, False),
])
def test_promise_understanding(text, intent, amount, has_due):
    p = nlu.parse(text, ledger.list_customers())
    assert p.intent == intent and p.amount == amount and bool(p.due) == has_due


def test_a_date_is_never_a_new_customer():
    p = nlu.parse("20 tareekh", ledger.list_customers())
    assert p.customer is None


# ------------------------------------------------------------------ dialogue
def test_promise_by_voice_replaces_todays_and_is_saved():
    r = talk("Ramesh bola 15 tareekh ko dega")
    assert r["state"] == "vaada_confirm"
    t = r["reply"]["text"]
    assert "₹900" in t and "पुराना वादा" in t and "2 में से 2" in t
    assert r["pending"]["kind"] == "vaada" and r["pending"]["old"]["amount"] == 900
    r = talk("haan")
    assert r["state"] == "idle" and r["changed"]
    a = vaada.active(cid("Ramesh"))
    assert a["amount"] == 900 and a["status"] == "open" and a["supersedes_id"]


def test_change_the_date_and_amount_before_saving():
    talk("Ramesh bola 15 tareekh ko dega")
    r = talk("nahi, 20 tareekh")
    assert r["pending"]["due"].endswith("-20") and r["state"] == "vaada_confirm"
    r = talk("500")
    assert r["pending"]["amount"] == 500
    talk("haan")
    assert vaada.active(cid("Ramesh"))["amount"] == 500


def test_amount_is_capped_at_the_balance():
    r = talk("Ramesh 5000 kal dega")
    assert r["pending"]["amount"] == 900 and "सिर्फ़ ₹900" in r["reply"]["text"]


def test_will_give_without_a_date_asks_when():
    r = talk("Ramesh 500 dega")
    assert r["state"] == "vaada_ask_date" and r["pending"]["amount"] == 500


def test_ask_the_date_when_missing():
    r = talk("Lakshmi ka vaada likho")
    assert r["state"] == "vaada_ask_date"
    r = talk("kal")
    assert r["state"] == "vaada_confirm"
    talk("haan")
    assert vaada.active(cid("Lakshmi"))["amount"] == 310


def test_two_anus_are_asked_which_one():
    r = talk("Anu agle somvar dega")
    assert r["state"] == "vaada_choose"
    talk("1", "haan")
    assert vaada.active(cid("Anu", "tailor"))


def test_nothing_due_means_no_promise():
    c = ledger.create_customer("Kavya")
    r = talk("Kavya 15 tareekh ko degi")
    assert r["state"] == "idle" and "बाकी नहीं" in r["reply"]["text"] and not vaada.active(c["id"])


def test_payment_with_a_promise_for_the_rest():
    r = talk("Anup ne 100 diye, baaki 20 tareekh ko dega")
    assert r["state"] == "confirm"
    r = talk("haan")
    assert r["state"] == "vaada_confirm" and r["pending"]["amount"] == 350
    talk("haan")
    assert ledger.balance(cid("Anup")) == 350 and vaada.active(cid("Anup"))["amount"] == 350


def test_board_and_customer_questions():
    r = talk("aaj kiska vaada hai")
    assert "Ramesh" in r["reply"]["text"] and "Anup" in r["reply"]["text"]
    assert r["action"] == {"type": "show_tab", "tab": "remind"}
    r = talk("Anup ka vaada")
    assert "टूटा" in r["reply"]["text"] and "1 में से 0" in r["reply"]["text"]


def test_cancel_a_promise_by_voice():
    r = talk("Ramesh ka vaada hatao")
    assert r["state"] == "vaada_cancel"
    talk("haan")
    assert vaada.active(cid("Ramesh")) is None


def test_cancel_words_drop_an_unsaved_promise():
    talk("Ramesh 15 tareekh ko dega")
    r = talk("cancel")
    assert r["state"] == "idle" and vaada.active(cid("Ramesh"))["due_date"] == ledger.now_ist().date().isoformat()


@pytest.mark.parametrize("lang,word", [("en", "promise"), ("ta", "வாக்குறுதி"), ("mr", "वचन"), ("bn", "কথা")])
def test_promise_read_back_in_every_language(lang, word):
    r = talk("Ramesh bola 15 tareekh ko dega", lang=lang)
    assert word in r["reply"]["text"]


def test_fix_last_entry_with_theek_karo():
    talk("Ramesh ko 200 udhaar", "haan")
    r = talk("pichla theek karo, 150")
    assert r["state"] == "confirm_fix"


# ------------------------------------------------------------------ kept / missed, worked out from the ledger
def test_kept_when_paid_by_the_due_date():
    r = cid("Ramesh")
    p = vaada.add(r, 500, ledger.now_ist().date() + timedelta(days=3))
    assert p["status"] == "open"
    ledger.add_entry("credit_received", 300, customer_id=r)
    assert vaada.get(p["id"])["status"] == "open" and vaada.get(p["id"])["paid"] == 300
    ledger.add_entry("credit_received", 200, customer_id=r)
    assert vaada.get(p["id"])["status"] == "kept"


def test_a_reversed_payment_does_not_keep_a_promise():
    r = cid("Ramesh")
    p = vaada.add(r, 500, ledger.now_ist().date() + timedelta(days=3))
    e = ledger.add_entry("credit_received", 500, customer_id=r)
    ledger.reverse_entry(e["id"])
    assert vaada.get(p["id"])["status"] == "open"


def test_missed_then_paid_late():
    a = cid("Anup")
    p = next(x for x in vaada.for_customer(a) if x["amount"] == 450)
    assert p["status"] == "missed" and not p["paid_late"]
    ledger.add_entry("credit_received", 450, customer_id=a)
    p = vaada.get(p["id"])
    assert p["status"] == "missed" and p["paid_late"]       # still counts as missed in the record
    assert vaada.active(a) is None and vaada.record(a) == {"kept": 0, "total": 1}


def test_seeded_record_and_board():
    assert vaada.record(cid("Ramesh")) == {"kept": 2, "total": 2}
    b = vaada.board()
    assert [x["label"] for x in b["today"]] == ["Ramesh (chai stall)"]
    assert [x["label"] for x in b["missed"]] == ["Anup"]


def test_promises_are_append_only():
    p = vaada.add(cid("Ramesh"), 100, ledger.now_ist().date() + timedelta(days=1))
    with pytest.raises(ledger.IntegrityError):
        ledger.db().execute("UPDATE promises SET amount_paise = 1 WHERE id = ?", (p["id"],))
    with pytest.raises(ledger.IntegrityError):
        ledger.db().execute("DELETE FROM promises WHERE id = ?", (p["id"],))


def test_no_promise_in_the_past():
    with pytest.raises(ValueError):
        vaada.add(cid("Ramesh"), 100, ledger.now_ist().date() - timedelta(days=1))


# ------------------------------------------------------------------ reminders
def test_reminder_mentions_the_promise_and_comes_first():
    drafts = reminders.all_drafts()
    assert drafts[0]["label"].startswith("Ramesh") and drafts[0]["promise"]["status"] == "due_today"
    assert "आज ₹900 देने की बात हुई थी" in drafts[0]["message"]
    assert drafts[1]["label"] == "Anup" and "अभी बाकी है" in drafts[1]["message"]
    assert "निभाए" not in drafts[0]["message"]          # the record is never sent to the customer


# ------------------------------------------------------------------ API
def test_api_add_list_cancel_and_customer_view():
    c = TestClient(app)
    assert c.post("/api/auth/demo").status_code == 200
    lk = cid("Lakshmi")
    due = (ledger.now_ist().date() + timedelta(days=4)).isoformat()
    r = c.post("/api/promises", json={"customer_id": lk, "due": due})
    assert r.status_code == 200 and r.json()["amount"] == 310
    assert c.post("/api/promises", json={"customer_id": lk, "due": "2020-01-01"}).status_code == 422
    assert c.post("/api/promises", json={"customer_id": lk, "due": "15 dec"}).status_code == 422
    d = c.get(f"/api/customers/{lk}").json()
    assert d["promise"]["due_date"] == due and d["promise_record"] == {"kept": 0, "total": 0}
    assert any(x["promise"] for x in c.get("/api/customers").json() if x["id"] == lk)
    assert {x["label"] for x in c.get("/api/promises").json()["upcoming"]} >= {"Lakshmi"}
    assert c.post(f"/api/promises/{r.json()['id']}/cancel").status_code == 200
    assert c.post(f"/api/promises/{r.json()['id']}/cancel").status_code == 409
    assert c.get(f"/api/customers/{lk}").json()["promise"] is None


def test_another_shop_cannot_see_or_cancel_a_promise():
    pid = vaada.active(cid("Ramesh"))["id"]
    token = ledger.CURRENT_SHOP.set(424242)
    try:
        assert vaada.get(pid) is None and vaada.board() == {"today": [], "missed": [], "upcoming": []}
        with pytest.raises(ValueError):
            vaada.cancel(pid)
    finally:
        ledger.CURRENT_SHOP.reset(token)
