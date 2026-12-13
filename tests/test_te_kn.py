"""Telugu / Kannada (beta): the screen is translated; speech is English or Hindi and replies follow it."""
import json
import re
import shutil
import subprocess

import pytest

from tests.test_accounts import _wipe_real_shops, client, sign_up  # noqa: F401
from app import accounts, dialog, ledger


@pytest.fixture(autouse=True)
def fresh():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield
    _wipe_real_shops()


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_a_shop_can_pick_telugu_or_kannada(lang):
    c = client()
    r = sign_up(c, "98765000" + ("41" if lang == "te" else "42"), lang=lang)
    assert r.status_code == 200, r.text
    me = c.get("/api/me").json()
    assert (me.get("shop") or me).get("lang") == lang, me


@pytest.mark.parametrize("lang", ["te", "kn"])
@pytest.mark.parametrize("said,reply_lang,word", [
    ("Ramesh took 50 on credit", "en", "Ramesh"), ("रमेश को 50 उधार", "hi", "उधार"),
])
def test_replies_follow_what_is_spoken(lang, said, reply_lang, word):
    r = dialog.handle("tk", said, lang_hint=lang, reply_lang=lang)
    assert r["reply"]["lang"] == reply_lang and word in r["reply"]["text"] and "50" in r["reply"]["text"]
    yes = "yes" if reply_lang == "en" else "हाँ"
    assert dialog.handle("tk", yes, lang_hint=lang, reply_lang=lang)["changed"]


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_short_answers_and_welcome_and_closing(lang):
    c = client()
    c.post("/api/auth/demo")
    w = c.get(f"/api/welcome?lang={lang}").json()
    assert w["lang"] == lang and "udhaar" in w["text"]
    r = c.post("/api/utterance", json={"session_id": "s", "text": "yes", "lang": lang}).json()
    assert r["reply"]["lang"] in ("en", "hi") and r["reply"]["text"]
    d = c.get(f"/api/day-close?lang={lang}").json()
    assert d["text"] and not re.search(r"[ఀ-೿]", d["text"])     # English summary, not blank


def test_screen_text_is_complete_with_the_same_placeholders():
    src = "global.window={};eval(require('fs').readFileSync('static/i18n.js','utf8'));" \
          "process.stdout.write(JSON.stringify({L:window.BK_LANGS,I:window.BK_I18N}))"
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    # encoding: Windows would read node's output as cp1252 and break on Telugu / Kannada text
    run = subprocess.run(["node", "-e", src], capture_output=True, encoding="utf-8", errors="replace", check=True)
    out = json.loads(run.stdout)
    en, langs = out["I"]["en"], {x["code"]: x for x in out["L"]}
    for code, script in (("te", "ఀ-౿"), ("kn", "ಀ-೿")):
        assert langs[code]["ready"] and langs[code]["beta"] and langs[code]["bcp"] == "hi-IN"
        block = out["I"][code]
        assert set(en) <= set(block), set(en) - set(block)
        for k, v in en.items():
            assert sorted(re.findall(r"\{\w+\}", v)) == sorted(re.findall(r"\{\w+\}", block[k])), (code, k)
        native = sum(1 for v in block.values() if re.search(f"[{script}]", v))
        assert native > 0.9 * len(block), (code, native)


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_english_gets_english_even_if_the_llm_says_hindi(lang, monkeypatch):
    # seen live: "Temes took 50 on credit" on a Kannada screen got a Hindi reply (the LLM tagged it Hindi)
    from app import llm

    def says_hindi(p, customers):
        p.language = "hi"
        return p
    monkeypatch.setattr(llm, "enhance", says_hindi)
    for said, yes, want in (("Temes took 50 on credit", "Yes", "en"), ("Ramesh ko 50 udhaar", "haan", "hi")):
        dialog.reset_sessions()
        assert dialog.handle("tk", said, lang_hint=lang, reply_lang=lang)["reply"]["lang"] == want
        assert dialog.handle("tk", yes, lang_hint=lang, reply_lang=lang)["reply"]["lang"] == want


# seen live: /api/utterance swapped te/kn for the shop's saved language (Hindi on the demo shop), so every reply
# was Hindi. These go through the API, the way the phone sends it.
FLOWS = [["Ramesh took 50 on credit", "yes", "no"], ["Khata Vaani Ramesh paid 100", "yes", "no"],
         ["Anup took 200", "no", "cancel"], ["how much does Ramesh owe"], ["Ramesh limit 1000", "yes"],
         ["2 Maggi 1 Parle G", "28", "10", "that's all", "cash", "yes"], ["Maggi 12 arrived", "yes"],
         ["how much do I owe suppliers"], ["Khata Vaani"]]


@pytest.mark.parametrize("lang", ["te", "kn"])
@pytest.mark.parametrize("flow", FLOWS, ids=[f[0][:24] for f in FLOWS])
def test_api_english_on_a_te_kn_screen_gets_english(lang, flow):
    c = client()
    c.post("/api/auth/demo")
    for said in flow:
        r = c.post("/api/utterance", json={"session_id": "f", "text": said, "lang": lang, "lang_hint": lang}).json()
        assert r["reply"]["lang"] == "en" and not re.search(r"[ऀ-ॿ]", r["reply"]["text"]), (said, r["reply"])


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_api_hindi_on_a_te_kn_screen_gets_hindi(lang):
    c = client()
    c.post("/api/auth/demo")
    for said in ("रमेश को 50 उधार", "हाँ"):
        r = c.post("/api/utterance", json={"session_id": "h", "text": said, "lang": lang, "lang_hint": lang}).json()
        assert r["reply"]["lang"] == "hi", r["reply"]


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_button_commands_keep_the_conversation_language(lang):
    # seen live: the ✕ button sends "nahi"; on a Kannada screen after English it answered "ठीक है" in Hindi
    for said, then in (("Ramesh took 50 on credit", "nahi"), ("Ramesh took 50 on credit", "bill cancel"),
                       ("Ramesh took 50 on credit", "haan")):
        dialog.reset_sessions()
        dialog.handle("b", said, lang_hint=lang, reply_lang=lang)
        assert dialog.handle("b", then, lang_hint=lang, reply_lang=lang)["reply"]["lang"] == "en", then


@pytest.mark.parametrize("lang", ["te", "kn"])
def test_hindi_recogniser_output_on_a_te_kn_screen(lang):
    # the te/kn mic uses Chrome's Hindi recogniser: English "yes"/"no" arrive as "यस"/"नो" and must work as answers
    # in the conversation's language; a Hinglish entry in Hindi script gets a Hindi reply
    for seq, want in ((["Ramesh took 50 on credit", "यस", "नो"], "en"), (["खाता वाणी रमेश को 50 उधार", "यस", "नो"], "hi"),
                      (["रमेश टुक 50 ऑन क्रेडिट", "यस"], "en")):
        dialog.reset_sessions()
        for said in seq:
            r = dialog.handle("d", said, lang_hint=lang, reply_lang=lang)
            assert r["reply"]["lang"] == want, (said, r["reply"])
            assert "नया खाता" not in r["reply"]["text"] and "new account" not in r["reply"]["text"], (said, r["reply"])


@pytest.mark.parametrize("said", ["नो", "यस"])
def test_english_yes_no_in_hindi_script_is_never_a_name(said):
    dialog.reset_sessions()
    dialog.handle("y", "रमेश को 50 उधार", reply_lang="hi")
    r = dialog.handle("y", said, reply_lang="hi")
    assert "नया खाता" not in r["reply"]["text"] and (r["changed"] or "बदलना" in r["reply"]["text"]), r["reply"]


# seen live (Kannada screen): English said into the Hindi recogniser arrives in Hindi script -- "रमेश तोक 50 ऑन
# क्रेडिट", "रमेश 251 ग्रेड" -- and got Hindi replies. English words with no Hindi word -> English reply.
@pytest.mark.parametrize("lang", ["te", "kn"])
@pytest.mark.parametrize("seq,want", [
    (["रमेश तोक 50 ऑन क्रेडिट", "यस", "नो"], "en"), (["रमेश 251 ग्रेड", "यस"], "en"), (["रमेश 250 ऑन क्रेडिट", "ओके"], "en"),
    (["खाता वाणी रमेश तोक 50 ऑन क्रेडिट", "यस"], "en"), (["अनूप पेड 100", "यस"], "en"),
    (["रमेश को 50 उधार", "हाँ"], "hi"), (["रमेश को 50 क्रेडिट", "हाँ"], "hi"),
])
def test_english_in_hindi_script_gets_english(lang, seq, want):
    c = client()
    c.post("/api/auth/demo")
    for said in seq:
        r = c.post("/api/utterance", json={"session_id": "e" + lang, "text": said, "lang": lang, "lang_hint": lang}).json()
        assert r["reply"]["lang"] == want, (said, r["reply"])


@pytest.mark.parametrize("lang", ["te", "kn"])
@pytest.mark.parametrize("said,yes,want", [("ரமேஷ் 50 கடன்", "ஆம்", "ta"), ("রমেশকে 50 টাকা ধার", "হ্যাঁ", "bn")])
def test_tamil_or_bengali_typed_on_a_te_kn_screen_gets_that_language(lang, said, yes, want):
    dialog.reset_sessions()
    assert dialog.handle("tb", said, lang_hint=lang, reply_lang=lang)["reply"]["lang"] == want
    assert dialog.handle("tb", yes, lang_hint=lang, reply_lang=lang)["reply"]["lang"] == want


def test_yes_heard_as_es():
    dialog.reset_sessions()
    dialog.handle("es", "रमेश को 50 उधार", reply_lang="kn")
    assert dialog.handle("es", "एस", reply_lang="kn")["changed"]
