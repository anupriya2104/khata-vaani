"""Customer's own hisaab link: receipts, 'sahi hai / galat hai', questions for the shopkeeper, privacy."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["LLM_API_KEY"] = ""
os.environ["SARVAM_API_KEY"] = ""
os.environ["OTP_MODE"] = "demo"
os.environ["DEMO_MODE"] = "true"

import pytest  # noqa: E402

from app import dialog, hisaab, ledger  # noqa: E402
from tests.test_accounts import _wipe_real_shops, client, sign_up  # noqa: E402

ANUP, LAKSHMI = 3, 5


@pytest.fixture(autouse=True)
def fresh():
    _wipe_real_shops()
    dialog.reset_sessions()
    yield
    _wipe_real_shops()


def shop():
    c = client()
    assert c.post("/api/auth/demo").status_code == 200
    return c


def link_path(c, cid=ANUP):
    url = c.get(f"/api/customers/{cid}/hisaab").json()["url"]
    return url[url.index("/h/"):]


def first_entry(c, cid=ANUP):
    return next(e for e in c.get(f"/api/customers/{cid}").json()["entries"] if e["type"] != "reversal")


def test_link_is_private_reused_and_needs_no_login():
    c = shop()
    path = link_path(c)
    assert len(path.split("/")[-1]) >= 24                       # unguessable
    assert link_path(c) == path                                  # one link per customer
    page = client().get(path)                                    # the customer has no login
    assert page.status_code == 200
    assert "Anup" in page.text and "Apna Kirana Store" in page.text
    assert "9000000003" not in page.text and "Ramesh" not in page.text   # no phones, no other customers
    assert page.headers["x-robots-tag"].startswith("noindex") and page.headers["cache-control"] == "no-store"
    assert client().get("/h/not-a-real-token-123456789").status_code == 404


def test_galat_hai_raises_a_question_and_changes_nothing():
    c = shop()
    path, e = link_path(c), first_entry(c)
    bal = c.get(f"/api/customers/{ANUP}").json()["customer"]["balance"]
    r = client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong", "note": "maine 150 ka hi liya"},
                      follow_redirects=False)
    assert r.status_code == 303 and "done=wrong" in r.headers["location"]
    assert c.get(f"/api/customers/{ANUP}").json()["customer"]["balance"] == bal     # ledger untouched
    qs = c.get("/api/questions").json()
    assert len(qs) == 1 and qs[0]["note"] == "maine 150 ka hi liya" and qs[0]["entry"]["id"] == e["id"]
    assert c.get("/api/summary").json()["questions"] == 1
    marks = {x["id"]: x["customer_mark"] for x in c.get("/api/entries").json()}
    assert marks[e["id"]] == "wrong"


def test_sahi_hai_marks_the_entry():
    c = shop()
    path, e = link_path(c), first_entry(c)
    client().post(f"{path}/e/{e['id']}", data={"verdict": "ok"})
    assert c.get("/api/questions").json() == []
    assert first_entry(c)["customer_mark"] == "ok"
    assert "✓" in client().get(path).text


@pytest.mark.parametrize("action,amount", [("kept", None), ("reversed", None), ("corrected", 150)])
def test_shopkeeper_resolves_question(action, amount):
    c = shop()
    path, e = link_path(c), first_entry(c)
    bal = c.get(f"/api/customers/{ANUP}").json()["customer"]["balance"]
    client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong"})
    q = c.get("/api/questions").json()[0]
    r = c.post(f"/api/questions/{q['id']}", json={"action": action, "amount": amount})
    assert r.status_code == 200
    after = c.get(f"/api/customers/{ANUP}").json()["customer"]["balance"]
    expected = {"kept": bal, "reversed": bal - e["effect"],
                "corrected": bal - e["effect"] + (150 if e["effect"] > 0 else -150)}[action]
    assert after == expected
    assert c.get("/api/questions").json() == []
    assert c.post(f"/api/questions/{q['id']}", json={"action": "kept"}).status_code == 404   # only once


def test_corrected_needs_an_amount_and_changes_nothing_without_it():
    c = shop()
    path, e = link_path(c), first_entry(c)
    client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong"})
    q = c.get("/api/questions").json()[0]
    bal = c.get(f"/api/customers/{ANUP}").json()["customer"]["balance"]
    assert c.post(f"/api/questions/{q['id']}", json={"action": "corrected"}).status_code == 422
    assert c.get(f"/api/customers/{ANUP}").json()["customer"]["balance"] == bal
    assert len(c.get("/api/questions").json()) == 1


def test_link_cannot_touch_other_customers_or_cancelled_entries():
    c = shop()
    path = link_path(c, ANUP)
    other = first_entry(c, LAKSHMI)
    r = client().post(f"{path}/e/{other['id']}", data={"verdict": "wrong"}, follow_redirects=False)
    assert "done=" not in r.headers["location"] and c.get("/api/questions").json() == []
    e = first_entry(c)
    c.post(f"/api/entries/{e['id']}/reverse")
    r = client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong"}, follow_redirects=False)
    assert "done=" not in r.headers["location"]


def test_turning_link_off_and_on_gives_a_new_address():
    c = shop()
    old = link_path(c)
    assert c.post(f"/api/customers/{ANUP}/hisaab", json={"active": False}).json()["active"] is False
    assert client().get(old).status_code == 404
    st = c.get(f"/api/customers/{ANUP}").json()["hisaab"]
    assert st == {"active": False, "url": None, "ever": True}
    new = c.post(f"/api/customers/{ANUP}/hisaab", json={"active": True}).json()["url"]
    assert new[new.index("/h/"):] != old and client().get(new[new.index("/h/"):]).status_code == 200
    assert client().get(old).status_code == 404


def test_answers_are_rate_limited_and_notes_escaped():
    c = shop()
    path, e = link_path(c), first_entry(c)
    for _ in range(hisaab.MAX_PER_ENTRY):
        client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong", "note": "<script>alert(1)</script>"})
    r = client().post(f"{path}/e/{e['id']}", data={"verdict": "ok"}, follow_redirects=False)
    assert "done=limit" in r.headers["location"]
    page = client().get(path).text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


def test_feedback_is_append_only():
    c = shop()
    path, e = link_path(c), first_entry(c)
    client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong"})
    for sql in ("UPDATE entry_feedback SET verdict = 'ok'", "DELETE FROM entry_feedback"):
        with pytest.raises(ledger.IntegrityError):              # SQLite and PostgreSQL both refuse
            ledger.db().execute(sql)
        ledger.db().rollback()


def test_other_shop_never_sees_questions():
    a = shop()
    path, e = link_path(a), first_entry(a)
    client().post(f"{path}/e/{e['id']}", data={"verdict": "wrong"})
    q = a.get("/api/questions").json()[0]
    b = client()
    assert sign_up(b, "9876500044").status_code == 200
    assert b.get("/api/questions").json() == []
    assert b.post(f"/api/questions/{q['id']}", json={"action": "reversed"}).status_code == 404
    assert b.get(f"/api/customers/{ANUP}/hisaab").status_code == 404
    assert len(a.get("/api/questions").json()) == 1


def test_receipt_in_customers_language_with_link():
    c = shop()
    e = first_entry(c, LAKSHMI)                                  # Lakshmi speaks Tamil
    r = c.get(f"/api/entries/{e['id']}/receipt").json()
    assert "வணக்கம்" in r["message"] and "/h/" in r["message"] and r["whatsapp_url"].startswith("https://api.whatsapp.com/send?phone=91")
    assert "கணக்கு" in client().get(r["hisaab_url"][r["hisaab_url"].index("/h/"):]).text


def test_voice_offers_receipt_after_entry():
    c = shop()

    def say(t):
        return c.post("/api/utterance", json={"session_id": "v", "text": t, "lang": "hi"}).json()
    say("Anup ko 200 ka udhaar")
    r = say("haan")
    assert r["state"] == "offer_receipt" and "रसीद" in r["reply"]["text"]
    r = say("haan bhejo")
    assert r["action"]["type"] == "receipt" and "/h/" in r["action"]["receipt"]["message"]
    # anything else after the offer is handled normally
    say("Anup ko 50 ka udhaar"); say("haan")
    r = say("Ramesh ko 100 udhaar")
    assert r["state"] == "confirm"
    # the shop can turn the question off
    say("nahi")
    c.post("/api/prefs", json={"ask_receipt": False})
    say("Anup ko 10 ka udhaar")
    assert say("haan")["state"] == "idle"
