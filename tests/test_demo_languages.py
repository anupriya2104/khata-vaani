"""The finale demo, in all 5 languages: every sentence of the demo script must do what the script says."""
import pytest

from app import dialog, galla, ledger


@pytest.fixture(autouse=True)
def fresh_db():
    ledger.reset_demo()
    dialog.reset_sessions()
    yield


DEMO = {
 "hi": [("udhaar", ["Ramesh ko 50 ka udhaar", "haan", "nahi"]), ("payment", ["Anup ne 100 diye", "sab sahi", "nahi"]),
        ("cancel", ["Lakshmi ko 30 udhaar", "रद्द करें"]), ("undo", ["पिछली एंट्री हटाओ", "haan"]),
        ("new", ["Sunita mandir wali ko 40 udhaar", "haan", "nahi"]), ("which", ["Anu ko 50 ka udhaar", "tailor wali", "haan", "nahi"]),
        ("stockin", ["maggi 10 packet aaye", "haan"]), ("bill", ["maggi 2 packet 28", "bas", "upi", "haan"]),
        ("damage", ["2 maggi expire ho gaye", "haan"]), ("left", ["maggi kitni bachi hai?"]),
        ("galla", ["galle mein 2000 se shuru"]), ("expense", ["chai ka kharcha 40", "haan"]), ("expect", ["galle mein kitna hona chahiye?"]),
        ("ask", ["aaj kitna kharcha hua?"]), ("ask2", ["is hafte kitna udhaar gaya?"]), ("close", ["dukaan band"]), ("ok", ["okay"])],
 "en": [("udhaar", ["Ramesh took 50 on credit", "yes", "no"]), ("payment", ["Anup paid 100", "all good", "no"]),
        ("cancel", ["Lakshmi took 30 on credit", "don't save"]), ("undo", ["undo the last entry", "yes"]),
        ("new", ["Sunita from mandir took 40 on credit", "yes", "no"]), ("which", ["Anu took 50 on credit", "tailor", "yes", "no"]),
        ("stockin", ["Maggi 10 packets arrived", "yes"]), ("bill", ["Maggi 2 packets 28", "done", "UPI", "yes"]),
        ("damage", ["2 Maggi expired", "yes"]), ("left", ["how much Maggi is left?"]),
        ("galla", ["opening cash 2000"]), ("expense", ["tea expense 40", "yes"]), ("expect", ["how much should be in the drawer?"]), ("count", ["drawer has 1900"]),
        ("ask", ["how much was spent today?"]), ("ask2", ["how much credit was given this week?"]), ("close", ["close the shop"]), ("ok", ["okay"])],
 "mr": [("udhaar", ["रमेशला 50 उधार", "हो", "नाही"]), ("payment", ["अनुपने 100 दिले", "हो", "नाही"]),
        ("cancel", ["लक्ष्मीला 30 उधार", "रद्द करा"]), ("undo", ["शेवटची नोंद काढा", "हो"]),
        ("new", ["सुनीता मंदिरवालीला 40 उधार", "हो", "नाही"]), ("which", ["अनुला 50 उधार", "टेलर", "हो", "नाही"]),
        ("stockin", ["मॅगी 10 पाकीट आले", "हो"]), ("bill", ["मॅगी 2 पाकीट 28", "बस", "यूपीआय", "हो"]),
        ("damage", ["2 मॅगी खराब झाले", "हो"]), ("left", ["मॅगी किती उरली?"]),
        ("galla", ["गल्ल्यात 2000 ने सुरुवात"]), ("expense", ["चहाचा खर्च 40", "हो"]), ("expect", ["गल्ल्यात किती असायला हवे?"]),
        ("ask", ["आज किती खर्च झाला?"]), ("ask2", ["या आठवड्यात किती उधार गेले?"]), ("close", ["दुकान बंद"]), ("ok", ["ओके"])],
 "ta": [("udhaar", ["ரமேஷ் 50 கடன்", "ஆமா", "வேண்டாம்"]), ("payment", ["அனுப் 100 கொடுத்தார்", "ஆமா", "வேண்டாம்"]),
        ("cancel", ["லட்சுமி 30 கடன்", "ரத்து"]), ("undo", ["கடைசி பதிவை நீக்கு", "ஆமா"]),
        ("new", ["சுனிதாவுக்கு 40 கடன்", "ஆமா", "வேண்டாம்"]), ("which", ["அனு 50 கடன்", "டெய்லர்", "ஆமா", "வேண்டாம்"]),
        ("stockin", ["மேகி 10 பாக்கெட் வந்தது", "ஆமா"]), ("bill", ["மேகி 2 பாக்கெட் 28", "போதும்", "UPI", "ஆமா"]),
        ("damage", ["2 மேகி கெட்டுப்போச்சு", "ஆமா"]), ("left", ["மேகி எவ்வளவு மீதி?"]),
        ("galla", ["கல்லாவில் 2000 வைத்து தொடக்கம்"]), ("expense", ["டீ செலவு 40", "ஆமா"]), ("expect", ["கல்லாவில் எவ்வளவு இருக்க வேண்டும்?"]),
        ("ask", ["இன்று எவ்வளவு செலவு?"]), ("ask2", ["இந்த வாரம் எவ்வளவு கடன் போனது?"]), ("close", ["கடை மூடு"]), ("ok", ["சரி"])],
 "bn": [("udhaar", ["রমেশকে 50 টাকা ধার", "হ্যাঁ", "না"]), ("payment", ["অনুপ 100 টাকা দিল", "হ্যাঁ", "না"]),
        ("cancel", ["লক্ষ্মীকে 30 টাকা ধার", "বাতিল"]), ("undo", ["শেষ এন্ট্রি মুছে দাও", "হ্যাঁ"]),
        ("new", ["সুনীতা মন্দির পাড়া 40 টাকা ধার", "হ্যাঁ", "না"]), ("which", ["অনুকে 50 টাকা ধার", "1", "হ্যাঁ", "না"]),
        ("stockin", ["ম্যাগি 10 প্যাকেট এসেছে", "হ্যাঁ"]), ("bill", ["ম্যাগি 2 প্যাকেট 28", "ব্যস", "UPI", "হ্যাঁ"]),
        ("damage", ["2 ম্যাগি নষ্ট হয়েছে", "হ্যাঁ"]), ("left", ["ম্যাগি কত বাকি?"]),
        ("galla", ["ক্যাশবাক্সে 2000 দিয়ে শুরু"]), ("expense", ["চায়ের খরচ 40", "হ্যাঁ"]), ("expect", ["ক্যাশবাক্সে কত থাকার কথা?"]),
        ("ask", ["আজ কত খরচ হল?"]), ("ask2", ["এই সপ্তাহে কত ধার গেল?"]), ("close", ["দোকান বন্ধ"]), ("ok", ["ঠিক আছে"])],
}

# the state the app must be in after each scene's last sentence
END = {"udhaar": "idle", "payment": "idle", "cancel": "idle", "undo": "idle", "new": "idle", "which": "idle",
       "stockin": "idle", "bill": "idle", "damage": "idle", "left": "idle", "galla": "idle", "expense": "idle",
       "expect": "idle", "count": "idle", "ask": "idle", "ask2": "idle", "close": "offer_remind", "ok": "idle"}


@pytest.mark.parametrize("lang", ["hi", "en", "mr", "ta", "bn"])
def test_the_whole_demo_works_in_every_language(lang):
    maggi = next(p for p in ledger.list_products() if "Maggi" in p["label"])
    start = maggi["stock"]
    n_cust = len(ledger.list_customers())
    for name, lines in DEMO[lang]:
        sid = "close" if name == "ok" else name
        r = None
        for t in lines:
            r = dialog.handle(sid, t, reply_lang=lang)
        assert r["state"] == END[name], f"{lang} {name}: {lines[-1]!r} -> {r['state']}: {r['reply']['text']}"
    after = next(p for p in ledger.list_products() if "Maggi" in p["label"])["stock"]
    assert after == start + 10 - 2 - 2                     # 10 came in, 2 sold, 2 damaged
    assert len(ledger.list_customers()) == n_cust + 1      # Sunita, once
    g = galla.today()
    assert g["opening"] == 2000 and g["expenses_total"] == 40
    assert "Toor" not in str(ledger.list_bills(10, today_only=True))
