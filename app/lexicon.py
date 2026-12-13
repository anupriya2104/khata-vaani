"""Word lists for Hindi / Hinglish, English and Tamil / Tanglish.

All entries are run through `normalize()` at import time, so Devanagari nukta
and chandrabindu variants (ज़/ज, हाँ/हां) match whatever the STT engine returns.
"""
from __future__ import annotations

import re

from .textnorm import normalize


def _n(words) -> frozenset[str]:
    return frozenset(normalize(w) for w in words if normalize(w))


# ----------------------------------------------------------------- numbers
_NUMBER_SPELLINGS: dict[int, list[str]] = {
    0: ["zero", "shunya", "शून्य"],
    1: ["ek", "ekk", "one", "एक", "onnu", "ondru", "ஒன்று", "ஒன்னு"],
    2: ["do", "two", "दो", "rendu", "irandu", "ரெண்டு", "இரண்டு"],
    3: ["teen", "tin", "three", "तीन", "moonu", "munu", "moondru", "மூணு", "மூன்று"],
    4: ["char", "chaar", "four", "चार", "naalu", "nalu", "நாலு", "நான்கு"],
    5: ["paanch", "panch", "paach", "five", "पांच", "पाँच", "पाच", "anju", "ainthu", "அஞ்சு", "ஐந்து"],
    6: ["chhe", "chhah", "chah", "che", "chheh", "six", "छह", "छः", "छे", "छै", "aaru", "ஆறு"],
    7: ["saat", "seven", "सात", "ezhu", "elu", "ஏழு"],
    8: ["aath", "aat", "eight", "आठ", "ettu", "எட்டு"],
    9: ["nau", "nine", "नौ", "onbathu", "ombathu", "ஒன்பது"],
    10: ["das", "dus", "ten", "दस", "pathu", "paththu", "பத்து"],
    11: ["gyarah", "gyara", "giyarah", "eleven", "ग्यारह"],
    12: ["barah", "baarah", "bara", "twelve", "बारह"],
    13: ["terah", "tera", "thirteen", "तेरह"],
    14: ["chaudah", "chouda", "chauda", "fourteen", "चौदह"],
    15: ["pandrah", "pandra", "fifteen", "पंद्रह", "पन्द्रह"],
    16: ["solah", "sola", "sixteen", "सोलह"],
    17: ["satrah", "satra", "seventeen", "सत्रह"],
    18: ["atharah", "athara", "attharah", "eighteen", "अठारह"],
    19: ["unnis", "unees", "nineteen", "उन्नीस"],
    20: ["bees", "bis", "twenty", "बीस", "irupathu", "இருபது"],
    21: ["ikkis", "ikees", "इक्कीस"], 22: ["baais", "bais", "बाईस"], 23: ["teis", "tes", "तेईस"],
    24: ["chaubis", "chobis", "चौबीस"], 25: ["pachchis", "pachis", "pacchis", "पच्चीस"],
    26: ["chhabbis", "chabbis", "छब्बीस"], 27: ["sattais", "sattaees", "सत्ताईस"],
    28: ["atthais", "athais", "अट्ठाईस", "अठाईस"], 29: ["untees", "untis", "उनतीस", "उन्तीस"],
    30: ["tees", "tis", "thirty", "तीस", "muppathu", "முப்பது"],
    31: ["ikattis", "iktees", "इकतीस", "इकत्तीस"], 32: ["battis", "battees", "बत्तीस"],
    33: ["taintis", "tetis", "तैंतीस", "तेंतीस"], 34: ["chautis", "chontis", "चौंतीस", "चौतीस"],
    35: ["paintis", "paitis", "पैंतीस"], 36: ["chhattis", "chattis", "छत्तीस"],
    37: ["saintis", "setis", "सैंतीस"], 38: ["adtis", "artis", "अड़तीस"],
    39: ["untalis", "unchalis", "उनतालीस", "उनचालीस"],
    40: ["chalis", "chaalis", "forty", "चालीस", "naarpathu", "நாற்பது"],
    41: ["iktalis", "iktaalis", "इकतालीस"], 42: ["bayalis", "byalis", "बयालीस", "बियालीस"],
    43: ["taintalis", "tetalis", "तैंतालीस", "तेंतालीस"], 44: ["chavalis", "chauvalis", "चवालीस", "चौवालीस"],
    45: ["paintalis", "pentalis", "पैंतालीस"], 46: ["chhiyalis", "chiyalis", "छियालीस"],
    47: ["saintalis", "setalis", "सैंतालीस"], 48: ["adtalis", "artalis", "अड़तालीस"],
    49: ["unchas", "unachas", "उनचास"],
    50: ["pachas", "pachaas", "fifty", "पचास", "aimbathu", "ambathu", "ஐம்பது"],
    51: ["ikyavan", "ikyawan", "इक्यावन"], 52: ["bavan", "baavan", "बावन"],
    53: ["tirpan", "tirepan", "तिरेपन", "तिरपन"], 54: ["chauvan", "chouvan", "चौवन"],
    55: ["pachpan", "पचपन"], 56: ["chhappan", "chappan", "छप्पन"],
    57: ["sattavan", "sattawan", "सत्तावन"], 58: ["atthavan", "athavan", "अट्ठावन"],
    59: ["unsath", "unsaath", "उनसठ"],
    60: ["saath", "sixty", "साठ", "arubathu", "அறுபது"],
    61: ["iksath", "इकसठ"], 62: ["basath", "baasath", "बासठ"], 63: ["tirsath", "तिरसठ"],
    64: ["chausath", "chaunsath", "चौंसठ", "चौसठ"], 65: ["painsath", "pensath", "पैंसठ"],
    66: ["chhiyasath", "chiyasath", "छियासठ"], 67: ["sadsath", "sarsath", "सड़सठ"],
    68: ["adsath", "arsath", "अड़सठ"], 69: ["unhattar", "उनहत्तर"],
    70: ["sattar", "seventy", "सत्तर", "ezhubathu", "எழுபது"],
    71: ["ikhattar", "इकहत्तर"], 72: ["bahattar", "बहत्तर"], 73: ["tihattar", "तिहत्तर"],
    74: ["chauhattar", "चौहत्तर"], 75: ["pachhattar", "pachattar", "पचहत्तर"],
    76: ["chhihattar", "chihattar", "छिहत्तर"], 77: ["sathattar", "satattar", "सतहत्तर"],
    78: ["athhattar", "athattar", "अठहत्तर"], 79: ["unasi", "unaasi", "उन्यासी", "उनासी"],
    80: ["assi", "eighty", "अस्सी", "embathu", "எண்பது"],
    81: ["ikyasi", "इक्यासी"], 82: ["bayasi", "बयासी"], 83: ["tirasi", "तिरासी"],
    84: ["chaurasi", "चौरासी"], 85: ["pachasi", "पचासी"], 86: ["chhiyasi", "chiyasi", "छियासी"],
    87: ["sattasi", "सत्तासी"], 88: ["athasi", "atthasi", "अट्ठासी"],
    89: ["navasi", "nawasi", "नवासी"],
    90: ["nabbe", "nabbey", "ninety", "नब्बे", "thonnooru", "தொண்ணூறு"],
    91: ["ikyanve", "इक्यानवे"], 92: ["banve", "baanve", "बानवे"], 93: ["tiranve", "तिरानवे"],
    94: ["chauranve", "चौरानवे"], 95: ["pachanve", "पचानवे"], 96: ["chhiyanve", "छियानवे"],
    97: ["sattanve", "सत्तानवे"], 98: ["atthanve", "अट्ठानवे"], 99: ["ninyanve", "निन्यानवे"],
}
NUMBER_WORDS: dict[str, int] = {}
for _v, _ws in _NUMBER_SPELLINGS.items():
    for _w in _ws:
        NUMBER_WORDS[normalize(_w)] = _v

# words that are numbers only when followed by a multiplier / unit / currency
# ("likh do" = "write it", "do sau" = 200; "saath" = "with" or 60)
AMBIGUOUS_NUMBER_WORDS = _n(["do", "दो", "saath", "one", "bis", "tin", "tera", "bara", "che", "tes", "tis"])

MULTIPLIERS: dict[str, int] = {}
for _w in ["sau", "sou", "hundred", "सौ", "nooru", "நூறு"]:
    MULTIPLIERS[normalize(_w)] = 100
for _w in ["hazaar", "hazar", "hajar", "hajaar", "thousand", "हजार", "हज़ार", "aayiram", "ayiram", "ஆயிரம்"]:
    MULTIPLIERS[normalize(_w)] = 1000
for _w in ["lakh", "lac", "lakhs", "लाख"]:
    MULTIPLIERS[normalize(_w)] = 100000
AMBIGUOUS_MULTIPLIERS = _n(["so"])  # English "so" — only after a number word ("do so")
MULTIPLIERS["so"] = 100

# Tamil compound hundreds (irunooru = 200 ...)
COMPOUND_HUNDREDS: dict[str, int] = {}
for _w, _v in [("irunooru", 200), ("munnooru", 300), ("naanooru", 400), ("ainooru", 500),
               ("arunooru", 600), ("ezhunooru", 700), ("ennooru", 800), ("tholaayiram", 900),
               ("இருநூறு", 200), ("முந்நூறு", 300), ("நானூறு", 400), ("ஐநூறு", 500),
               ("அறுநூறு", 600), ("எழுநூறு", 700), ("எண்ணூறு", 800), ("தொள்ளாயிரம்", 900)]:
    COMPOUND_HUNDREDS[normalize(_w)] = _v
# "सोळाशे ऐंशी" (1680), "ষোলশো" (1600): hundreds from 11 to 19 said as one word
for _w, _v in [("अकराशे", 1100), ("बाराशे", 1200), ("तेराशे", 1300), ("चौदाशे", 1400), ("पंधराशे", 1500),
               ("सोळाशे", 1600), ("सतराशे", 1700), ("अठराशे", 1800), ("एकोणीसशे", 1900),
               ("এগারোশো", 1100), ("বারোশো", 1200), ("তেরোশো", 1300), ("চোদ্দশো", 1400), ("পনেরোশো", 1500),
               ("ষোলশো", 1600), ("ষোলোশো", 1600), ("সতেরোশো", 1700), ("আঠারোশো", 1800), ("উনিশশো", 1900)]:
    COMPOUND_HUNDREDS[normalize(_w)] = _v

# fraction prefixes: sava = +1/4, saade = +1/2, paune = -1/4 (applied to the next number)
FRACTION_PREFIX: dict[str, float] = {}
for _w in ["sava", "savaa", "sawa", "savva", "सवा"]:
    FRACTION_PREFIX[normalize(_w)] = 0.25
for _w in ["saade", "saadhe", "sade", "sadhe", "saare", "साढ़े", "साढे", "साडे"]:
    FRACTION_PREFIX[normalize(_w)] = 0.5
for _w in ["paune", "pone", "pauney", "paurne", "पौने"]:
    FRACTION_PREFIX[normalize(_w)] = -0.25

# fixed fractional numbers
FIXED_FRACTIONS: dict[str, float] = {}
for _w in ["dedh", "derh", "dedd", "der", "dhed", "deadh", "डेढ़", "डेढ", "देढ़"]:
    FIXED_FRACTIONS[normalize(_w)] = 1.5
for _w in ["dhai", "dhaai", "adhai", "adhaai", "ढाई", "अढ़ाई", "अढाई"]:
    FIXED_FRACTIONS[normalize(_w)] = 2.5
for _w in ["aadha", "adha", "aadhaa", "aadhi", "adhi", "half", "आधा", "आधी", "arai", "அரை"]:
    FIXED_FRACTIONS[normalize(_w)] = 0.5

NUMBER_JOINERS = _n(["and", "aur", "और"])

# ----------------------------------------------------------------- money & units
CURRENCY_AFTER = _n(["rs", "rupees", "rupee", "rupaye", "rupay", "rupaiye", "rupiya", "rupye", "rupya",
                     "rupaya", "ruppee", "bucks", "रुपये", "रुपए", "रुपया", "रूपये", "रु",
                     "ரூபாய்", "ரூபா", "rubai", "roopai", "rooba", "ruba", "rupa", "₹"])
CURRENCY_BEFORE = _n(["₹", "rs", "inr", "rupees", "रु"])
AMOUNT_PARTICLES = _n(["ka", "ki", "ke", "का", "की", "के"])  # "200 ka saaman"

UNITS: dict[str, str] = {}
for _canon, _ws in {
    "kg": ["kilo", "kg", "kgs", "kilogram", "kilos", "किलो", "கிலோ"],
    "g": ["gram", "grams", "gm", "gms", "ग्राम", "கிராம்"],
    "l": ["litre", "liter", "litres", "liters", "ltr", "लीटर", "லிட்டர்"],
    "ml": ["ml"],
    "packet": ["packet", "packets", "pkt", "packat", "पैकेट", "பாக்கெட்"],
    "dozen": ["dozen", "darjan", "दर्जन", "டஜன்"],
    "piece": ["piece", "pieces", "pcs", "pc", "पीस", "nag", "नग"],
    "bottle": ["bottle", "bottles", "botal", "बोतल"],
    "bori": ["bori", "bag", "बोरी"],
}.items():
    for _w in _ws:
        UNITS[normalize(_w)] = _canon

ITEMS = _n([
    "cheeni", "chini", "sugar", "चीनी", "sakkarai", "சர்க்கரை",
    "aata", "atta", "flour", "आटा", "maida", "मैदा",
    "chawal", "chaawal", "rice", "चावल", "arisi", "அரிசி",
    "dal", "daal", "दाल", "paruppu", "பருப்பு",
    "doodh", "dudh", "milk", "दूध", "paal", "பால்",
    "tel", "oil", "तेल", "ennai", "எண்ணெய்",
    "sabun", "saabun", "soap", "साबुन", "sopu", "சோப்பு",
    "chai", "chaipatti", "tea", "चाय", "patti", "पत्ती", "டீ",
    "namak", "salt", "नमक", "uppu", "உப்பு",
    "ande", "anda", "eggs", "egg", "अंडे", "अंडा", "muttai", "முட்டை",
    "biscuit", "biscuits", "बिस्कुट", "maggi", "मैगी", "bread", "ब्रेड", "pav",
    "masala", "मसाला", "haldi", "हल्दी", "mirch", "मिर्च", "ghee", "घी", "dahi", "दही",
    "paneer", "पनीर", "besan", "बेसन", "poha", "पोहा", "suji", "सूजी", "rava",
    "coffee", "kaapi", "காபி", "detergent", "surf", "sarf", "सर्फ", "shampoo",
    "pyaz", "pyaaz", "प्याज", "aloo", "आलू", "tamatar", "टमाटर", "vengayam", "வெங்காயம்",
])
GOODS_WORDS = _n(["saaman", "samaan", "saman", "maal", "सामान", "माल", "saamaan", "items", "groceries",
                  "porul", "பொருள்", "சாமான்"])

# ----------------------------------------------------------------- transaction type cues
RECEIVED_VERBS = _n([
    "diye", "diya", "dia", "di", "दी", "de", "dediye", "jama", "chukaye", "chukaya", "chukai",
    "lautaye", "lautaya", "wapas", "wapis", "vapas", "mile", "mila", "aaye", "aaya", "bhare", "bhara",
    "paid", "pays", "pay", "gave", "returned", "deposited", "received", "repaid", "cleared",
    "दिए", "दिये", "दिया", "दे", "जमा", "चुकाए", "चुकाया", "लौटाए", "लौटाया", "वापस", "मिले", "मिला", "आए", "आये", "भरे",
    "kuduthaar", "kuduthanga", "koduthaar", "koduthanga", "koduthaanga", "kuduthaanga", "thanthaar",
    "thanthanga", "kattinaar", "kattinanga", "kattunaanga", "vanthathu", "vandhuchu", "vanthuchu",
    "கொடுத்தார்", "கொடுத்தாங்க", "கொடுத்தார்கள்", "தந்தார்", "தந்தாங்க", "கட்டினார்", "கட்டினாங்க", "வந்தது", "வந்துச்சு",
])
GIVEN_WORDS = _n([
        "udhaar", "udhar", "udha", "kaudha", "kaudhaar", "kaudhar","kowdha", "kodha", "samanudhaar", "saamanudhaar", "dudhaar", "doodhudhaar", "teludha", "teludhaar", "udhaari", "udhari", "udaar", "udar", "उधार", "उधारी", "उधर", "उदार",
    "credit", "credits", "khata", "khate", "khaate", "khaata", "खाता", "खाते",
    "likh", "likho", "likhna", "likhdo", "likhiye", "लिख", "लिखो", "लिखिए", "लिखना",
    "borrowed", "borrow", "owes", "owe", "loan",
    "kadan", "kadana", "கடன்", "kanakku", "கணக்கு", "ezhuthu", "ezhuthunga", "எழுது", "எழுதுங்க",
])
PURCHASE_VERBS = _n([
    "liya", "liye", "li", "lia", "le", "gaye", "gaya", "gayi", "took", "taken", "bought", "purchased",
    "लिया", "लिए", "लिये", "ली", "ले", "गए", "गये", "गया", "गई",
    "vaanginaar", "vanginaar", "vaanginaanga", "vanginanga", "vaangunaanga", "வாங்கினார்", "வாங்கினாங்க",
])
GAVE_BY_ME = _n(["kuduthen", "koduthen", "கொடுத்தேன்", "gave him", "lent", "lend", "diye the"])
SALE_WORDS = _n([
    "nakad", "naqad", "nagad", "cash", "नकद", "नगद", "becha", "bechi", "beche", "bikri", "sold", "sale",
    "बेचा", "बेची", "बिक्री", "rokkam", "ரொக்கம்", "virpanai", "விற்பனை", "vithen", "வித்தேன்",
])

# ----------------------------------------------------------------- dialogue cues
YES_WORDS = _n(["aamaam", "aamaa", "amam", "aamanga", "aamaanga", 
    "haan", "han", "ha", "haa", "haanji", "hanji", "ji", "jee", "theek", "thik", "thick", "sahi", "bilkul",
    "yes", "yeah", "yep", "yup", "ok", "okay", "okk", "correct", "right", "done", "save", "sure", "confirm", "good", "fine", "perfect",
    "हां", "हाँ", "हा", "जी", "ठीक", "सही", "बिल्कुल", "हांजी",
    "aama", "aamaa", "aam", "amam", "aamam", "sari", "seri", "சரி", "ஆமா", "ஆமாம்", "ஆம்",
])
NO_WORDS = _n([
    "nahi", "nahin", "nai", "na", "no", "nope", "galat", "wrong", "incorrect",
    "नहीं", "नही", "ना", "गलत",
    "illa", "illai", "illey", "இல்லை", "இல்ல", "thappu", "தப்பு",
])
CANCEL_WORDS = _n([
    "cancel", "rehne", "rehnedo", "rahne", "chhodo", "chodo", "chhod", "stop", "band",
    "रहने", "छोड़ो", "छोडो", "रद्द", "बंद", "vendaam", "vendam", "வேண்டாம்", "venaam",
])
SKIP_WORDS = _n(["skip", "chhodo", "chodo", "chhod", "baad", "later", "nahi hai", "छोड़ो", "छोडो", "बाद",
                 "vendaam", "vendam", "வேண்டாம்", "next", "aage", "आगे"])
NEW_CUSTOMER_WORDS = _n(["naya", "nayi", "new", "नया", "नई", "naye", "pudhu", "puthu", "புது", "புதிய"])

LAST_WORDS = _n(["pichla", "pichli", "pichhla", "pichhli", "pichle", "last", "previous", "पिछला", "पिछली", "पिछले",
                 "kadaisi", "kadasi", "கடைசி", "aakhri", "आखिरी"])
REMOVE_WORDS = _n(["hata", "hatao", "hatado", "hataiye", "delete", "cancel", "remove", "mita", "mitao", "nikalo",
                   "हटा", "हटाओ", "हटाइए", "मिटा", "मिटाओ", "रद्द", "neekku", "neekkunga", "நீக்கு", "நீக்குங்க",
                   "azhi", "அழி"])
UNDO_WORDS = _n(["undo", "अनडू"])
# "एंट्री हटाए", "पिछली एंट्री हटा दो": the way people really say it, and how Chrome writes it
REMOVE_WORDS = REMOVE_WORDS | _n(["हटाए", "हटाएं", "हटाएँ", "हटाइये", "हटादो", "हटाना", "hatae", "hataye", "hatayein",
                                  "hatana", "मिटाए", "मिटाएं", "मिटा", "डिलीट", "dilit", "remove"])
ENTRY_WORDS = _n(["entry", "एंट्री", "एन्ट्री", "इंट्री", "entri", "नोंद", "এন্ট্রি", "பதிவு"])
# command verbs that follow a name or a cancel word: never a customer's name ("रद्द करें")
COMMAND_VERBS = _n(["करें", "करो", "करिए", "कीजिए", "कीजिये", "करना", "करे", "karo", "karein", "karen", "kijiye",
                    "दो", "दीजिए", "दें", "do", "dijiye", "please", "प्लीज"])
WRONG_WORDS = _n(["galat", "wrong", "badlo", "badal", "change", "correct", "sudhaaro", "sudharo",
                  "गलत", "बदलो", "बदल", "सुधारो", "thappu", "தப்பு", "maathu", "மாத்து", "fix"])

QUERY_WORDS = _n(["what", "kitna", "kitne", "kitni", "kitnaa", "how", "much", "balance", "owes", "owe", "outstanding",
                  "कितना", "कितने", "कितनी", "evvalavu", "evlo", "evalo", "எவ்வளவு", "எவ்ளோ", "bata", "batao",
                  "बताओ", "बताइए", "dikhao", "show"])
TOTAL_WORDS = _n(["aaj", "total", "kul", "sab", "sabka", "sabhi", "overall", "today", "all",
                  "आज", "कुल", "सब", "सबका", "सभी", "mottham", "motham", "மொத்தம்", "inniki", "இன்னிக்கு", "இன்று"])
BALANCE_WORDS = _n(["baaki", "baki", "bakaya", "baqaya", "बाकी", "बकाया", "pending", "due", "dues",
                    "meedhi", "meethi", "மீதி", "baakki", "பாக்கி"])
REMIND_WORDS = _n(["remind", "reminder", "yaad", "याद", "रिमाइंडर", "whatsapp", "message", "msg",
                   "nyabagam", "ninaivu", "நினைவூட்டு", "நினைவூட்டல்", "tagada", "तगादा"])
SETTLE_WORDS = _n(["chukta", "chuktaa", "चुकता", "settled", "settle", "nil"])
FULL_WORDS = _n(["pura", "poora", "pure", "poore", "puri", "full", "poori", "पूरा", "पूरे", "पूरी", "sab", "सब",
                 "muzhusa", "muzhuvathum", "முழுசா", "முழுவதும்", "ellam", "எல்லாம்"])
CLEAR_WORDS = _n(["saaf", "saf", "barabar", "clear", "साफ", "बराबर", "hisaab", "hisab", "हिसाब"])

ORDINALS: dict[str, int] = {}
for _v, _ws in {1: ["pehla", "pahla", "pehle", "pahle", "pehli", "first", "पहला", "पहले", "पहली", "mudhal", "முதல்", "1"],
                2: ["doosra", "dusra", "doosri", "dusri", "second", "दूसरा", "दूसरी", "irandaavathu", "இரண்டாவது", "2"],
                3: ["teesra", "tisra", "teesri", "third", "तीसरा", "तीसरी", "moonaavathu", "மூன்றாவது", "3"]}.items():
    for _w in _ws:
        ORDINALS[normalize(_w)] = _v

PARTICLES = _n(["ne", "ko", "ka", "ke", "ki", "se", "ji", "ने", "को", "का", "के", "की", "से",
                "kitta", "கிட்ட", "ku", "kku", "kitte", "idam", "இடம்"])
HONORIFICS = _n(["ji", "जी", "bhai", "bhaiya", "bhaiyya", "didi", "sahab", "saab", "sir", "madam", "aunty",
                 "uncle", "anna", "akka", "amma", "appa", "भाई", "भैया", "दीदी", "साहब", "அண்ணா", "அக்கா", "அம்மா",
                 "wale", "wala", "wali", "वाले", "वाला", "वाली", "mr", "mrs", "ms", "shri", "smt"])

# Words that are never a customer name.
FILLER = _n([
    "hai", "hain", "tha", "the", "thi", "a", "an", "is", "are", "was", "of", "in", "on", "at", "mein", "me", "main",
    "aur", "and", "to", "for", "from", "by", "with", "please", "plz", "abhi", "ab", "aaj", "kal", "account",
    "entry", "add", "karo", "kar", "kardo", "kariye", "kijiye", "do", "dena", "dijiye", "rakho", "daal", "daalo",
    "jodo", "likh", "it", "this", "that", "my", "his", "her", "their", "him", "them", "i", "we", "you", "aap",
    "maine", "mujhe", "humne", "unka", "unke", "unki", "inka", "iska", "uska", "yeh", "ye", "woh", "wo", "vo",
    "hai", "है", "हैं", "था", "थे", "थी", "में", "और", "को", "अभी", "अब", "कल", "करो", "कर", "दो", "दीजिए", "मैंने",
    "पर", "par", "pe", "upar", "wapas", "baad", "rupees", "paise", "paisa", "पैसे", "पैसा", "payment",
    "gave", "got", "has", "have", "had", "will", "be", "been", "sold", "just", "only", "sirf", "सिर्फ",
    "naam", "नाम", "number", "नंबर", "mobile", "phone", "fon", "hello", "namaste", "नमस्ते", "sun", "suno",
    "enna", "ennoda", "oru", "ippo", "inga", "anga", "aachu", "irukku", "irukka", "இருக்கு", "என்ன", "ஒரு",
    "ivlo", "ithu", "athu", "kitta", "kudunga", "kodunga", "panni", "pannunga", "போடு", "podu", "podunga",
    "credit", "debit", "cash", "today", "yesterday", "kitna", "total", "kul", "rupaye", "what", "entry", "एंट्री",
    "एंट्रि", "kya", "क्या", "wala", "woh", "वो", "वह", "dena", "देना", "kiye", "kiya", "किए", "किये", "किया",
])


# ======================================================================= Marathi + Bengali
# Marathi shares Devanagari (and many words) with Hindi; Bengali has its own script and uses "taka" for rupee.
for _v, _ws in {
    1: ["एक", "এক", "একটা", "একটি"], 2: ["दोन", "দুই", "দু", "দুটো", "দুটি"], 3: ["तीन", "তিন", "তিনটে"],
    4: ["चार", "চার", "চারটে"], 5: ["पाच", "পাঁচ", "পাঁচটা"], 6: ["सहा", "ছয়", "ছ"], 7: ["सात", "সাত"],
    8: ["आठ", "আট"], 9: ["नऊ"], 10: ["दहा", "দশ"], 11: ["अकरा", "এগারো"], 12: ["बारा", "বারো"],
    13: ["तेरा", "তেরো"], 14: ["चौदा", "চোদ্দ", "চৌদ্দ"], 15: ["पंधरा", "পনেরো"], 16: ["सोळा", "ষোলো"],
    17: ["सतरा", "সতেরো"], 18: ["अठरा", "আঠারো"], 19: ["एकोणीस", "উনিশ"], 20: ["वीस", "কুড়ি", "বিশ"],
    21: ["एकवीस", "একুশ"], 22: ["बावीस", "বাইশ"], 25: ["पंचवीस", "পঁচিশ"], 30: ["तीस", "তিরিশ", "ত্রিশ"],
    35: ["पस्तीस", "পঁয়ত্রিশ"], 40: ["चाळीस", "চল্লিশ"], 45: ["पंचेचाळीस", "পঁয়তাল্লিশ"], 50: ["पन्नास", "পঞ্চাশ"],
    60: ["साठ", "ষাট"], 70: ["सत्तर", "সত্তর"], 75: ["पंचाहत्तर", "পঁচাত্তর"], 80: ["ऐंशी", "ऐशी", "एैंशी", "आशि", "আশি"],
    90: ["नव्वद", "নব্বই"], 99: ["नव्याण्णव", "নিরানব্বই"],
}.items():
    for _w in _ws:
        NUMBER_WORDS[normalize(_w)] = _v
AMBIGUOUS_NUMBER_WORDS = AMBIGUOUS_NUMBER_WORDS | _n(["নয়"])   # Bengali "noy" = 9 or "is not"
NUMBER_WORDS[normalize("নয়")] = 9
for _w in ["शे", "শো", "শ", "শত"]:
    MULTIPLIERS[normalize(_w)] = 100
for _w in ["হাজার"]:
    MULTIPLIERS[normalize(_w)] = 1000
for _w in ["লাখ", "লক্ষ"]:
    MULTIPLIERS[normalize(_w)] = 100000
for _w, _v in [("शंभर", 100), ("एकशे", 100),("दोनशे", 200), ("तीनशे", 300), ("चारशे", 400), ("पाचशे", 500), ("सहाशे", 600),
               ("सातशे", 700), ("आठशे", 800), ("नऊशे", 900), ("दीडशे", 150), ("अडीचशे", 250),
               ("একশো", 100), ("একশ", 100), ("দুশো", 200), ("দুশ", 200), ("তিনশো", 300), ("চারশো", 400),
               ("পাঁচশো", 500), ("ছশো", 600), ("সাতশো", 700), ("আটশো", 800), ("নশো", 900),
               ("দেড়শো", 150), ("দেড়শ", 150), ("আড়াইশো", 250), ("আড়াইশ", 250)]:
    COMPOUND_HUNDREDS[normalize(_w)] = _v
for _w in ["सव्वा", "সোয়া"]:
    FRACTION_PREFIX[normalize(_w)] = 0.25
for _w in ["সাড়ে"]:
    FRACTION_PREFIX[normalize(_w)] = 0.5
for _w in ["पावणे", "পৌনে"]:
    FRACTION_PREFIX[normalize(_w)] = -0.25
for _w, _v in [("दीड", 1.5), ("अडीच", 2.5), ("अर्धा", 0.5), ("अर्धी", 0.5),
               ("দেড়", 1.5), ("আড়াই", 2.5), ("আধা", 0.5), ("আধ", 0.5)]:
    FIXED_FRACTIONS[normalize(_w)] = _v
CURRENCY_AFTER = CURRENCY_AFTER | _n(["रुपयांचे", "रुपयांचा", "रुपयांची", "रुपयाचे", "टका", "টাকা", "টাকার",
                                      "রুপি", "রুপিয়া", "রুপী"])
for _canon, _ws in {"kg": ["কেজি", "কিলো"], "g": ["ग्रॅम", "গ্রাম"], "l": ["লিটার"], "packet": ["पाकीट", "প্যাকেট"],
                    "dozen": ["डझन", "ডজন"], "piece": ["নগ", "পিস"]}.items():
    for _w in _ws:
        UNITS[normalize(_w)] = _canon
ITEMS = ITEMS | _n(["साखर", "तांदूळ", "पीठ", "डाळ", "साबण", "चहा", "मीठ", "अंडी", "शेंगदाणे",
                    "চিনি", "চাল", "ডাল", "দুধ", "তেল", "আটা", "সাবান", "চা", "নুন", "লবণ", "ডিম", "বিস্কুট", "মুড়ি"])
GOODS_WORDS = GOODS_WORDS | _n(["জিনিস", "মাল", "সামান"])
RECEIVED_VERBS = RECEIVED_VERBS | _n(["दिले", "दिली", "दिला", "দিল", "দিলেন", "দিয়েছে", "দিয়েছেন", "দিয়ে", "দিয়ে গেল"])
MR_BN_STRONG_RECEIVED = _n(["मिळाले", "मिळाली", "परत", "भरले", "भरली", "चुकवले", "फेडले", "जमा",
                            "পেলাম", "পেয়েছি", "জমা", "ফেরত", "শোধ", "মিটিয়ে", "মেটালেন", "মেটাল"])
RECEIVED_VERBS = RECEIVED_VERBS | MR_BN_STRONG_RECEIVED
GIVEN_WORDS = GIVEN_WORDS | _n(["उधारी", "खात्यात", "लिहा", "लिहून", "लिही", "मांडा",
                                "ধার", "বাকিতে", "খাতায়", "লেখো", "লিখুন", "লিখে", "লিখে দাও"])
GAVE_BY_ME = GAVE_BY_ME | _n(["দিলাম", "দিয়েছি", "दिलेत"])
PURCHASE_VERBS = PURCHASE_VERBS | _n(["घेतले", "घेतली", "नेले", "नेली", "নিল", "নিলেন", "নিয়েছে", "কিনল", "কিনলেন"])
SALE_WORDS = SALE_WORDS | _n(["रोख", "विकले", "विक्री", "নগদ", "বিক্রি", "ক্যাশ"])
YES_WORDS = YES_WORDS | _n(["हो", "होय", "बरोबर", "चालेल", "হ্যাঁ", "হ্যা", "হুঁ", "ঠিক", "আচ্ছা"])
NO_WORDS = NO_WORDS | _n(["नाही", "नको", "चूक", "না", "নাহ", "ভুল"])
CANCEL_WORDS = CANCEL_WORDS | _n(["नको", "राहू", "বাতিল", "থাক"])
SKIP_WORDS = SKIP_WORDS | _n(["सोडा", "नको", "नंतर", "বাদ", "থাক", "পরে"])
NEW_CUSTOMER_WORDS = NEW_CUSTOMER_WORDS | _n(["नवीन", "नवा", "नवी", "নতুন"])

# More ways of saying yes / cancel, as shopkeepers say them and as Chrome writes them (from a sweep of
# ~200 phrasings across 5 languages). "Write it" / "save it" on a read-back card means yes.
YES_WORDS = YES_WORDS | _n(["ओके", "ओक", "ओकै", "सेव", "लिख", "लिखो", "लिखिए", "likh", "likho",
                            "लिहा", "लिहून", "হাঁ", "হুম", "ওকে", "লিখে", "লেখো", "লিখুন", "ஓகே", "ஆமாங்க", "சரிங்க",
                            "சரிதான்", "எழுது", "எழுதுங்க", "pakka", "पक्का"])
CANCEL_WORDS = CANCEL_WORDS | _n(["कैंसल", "कैंसिल", "केंसल", "कैन्सल", "छोड़", "छोड", "छोड़ दो", "chhoddo", "सोडा", "सोड",
                                  "ছাড়ো", "ছাড়", "বাদ", "ரத்து", "கேன்சல்", "விடுங்க", "விடு", "radd", "रद्द"])
# a "don't" word with "write / save" means cancel, never yes: "मत लिखो", "don't save", "नको लिहू", "লিখো না"
NEGATION_WORDS = _n(["मत", "mat", "don't", "dont", "not", "नको", "নয়", "না", "வேண்டாம்", "வேணாம்", "नहीं", "nahi"])
WRITE_WORDS = _n(["लिख", "लिखो", "लिखना", "likh", "likho", "likhna", "save", "सेव", "write", "लिहू", "लिहा", "লিখো",
                  "লিখবেন", "লিখে", "எழுத", "எழுது", "எழுதாதே"])
CANCEL_PHRASES = ("never mind", "forget it", "leave it", "don't save", "do not save", "dont save", "don't write",
                  "मत लिखो", "mat likho", "नको लिहू", "লিখো না", "লিখবেন না", "எழுத வேண்டாம்", "வேண்டாம் விடு",
                  "रहने दो", "rehne do", "छोड़ दो", "chhod do", "जाने दो", "jaane do", "बाद दाओ", "বাদ দাও")
# English answers as Chrome's Hindi (hi-IN) recogniser writes them: "yes" -> "यस", "no" -> "नो". Without these, "नो"
# was taken as a customer's name ("नो (नया खाता)"). Also the words of an English entry heard in Hindi script.
YES_WORDS = YES_WORDS | _n(["यस", "येस", "एस", "यस्", "येस्", "यप", "येप", "राइट", "करेक्ट", "कॉरेक्ट", "कोरेक्ट", "डन", "ओके।"])
NO_WORDS = NO_WORDS | _n(["नो", "नॉट", "रॉन्ग", "रोंग"])
CANCEL_WORDS = CANCEL_WORDS | _n(["कैंसल", "कैन्सिल"])
GIVEN_WORDS = GIVEN_WORDS | _n(["क्रेडिट", "टुक", "टूक", "तोक", "टोक", "टेक", "टेकन", "बॉरोड"])
RECEIVED_VERBS = RECEIVED_VERBS | _n(["पेड", "पैड", "गेव", "रिटर्न्ड", "रिसीव्ड", "sent", "transferred", "gpayed", "gpay"])
YES_PHRASES = ("go ahead", "save it", "write it", "हाँ लिख दो", "लिख दो", "likh do", "सेव कर दो", "सेव करो",
               "save karo", "লিখে দাও", "சரி எழுது")
# "the one I just wrote": with a remove word, it means undo the last entry
JUST_WRITTEN = _n(["अभी", "abhi", "लिखा", "likha", "शेवटचं", "শেষেরটা", "শেষেরটাকে", "கடைசியை", "கடைசியா", "கடைசி"])
LAST_WORDS = LAST_WORDS | _n(["मागचा", "मागची", "मागील", "शेवटचा", "शेवटची", "আগের", "শেষ", "শেষের"])
REMOVE_WORDS = REMOVE_WORDS | _n(["काढा", "काढून", "खोडा", "মুছে", "মুছো", "কাটো", "সরাও", "বাতিল"])
WRONG_WORDS = WRONG_WORDS | _n(["चूक", "चुकीचा", "चुकीची", "बदला", "दुरुस्त", "ভুল", "বদলাও", "পাল্টাও"])
QUERY_WORDS = QUERY_WORDS | _n(["किती", "কত", "কতো"])
TOTAL_WORDS = TOTAL_WORDS | _n(["एकूण", "सगळे", "सगळ्यांचे", "सर्व", "মোট", "সব", "সবার", "আজ"])
BALANCE_WORDS = BALANCE_WORDS | _n(["थकबाकी", "येणे", "বাকি", "পাওনা"])
REMIND_WORDS = REMIND_WORDS | _n(["आठवण", "মনে", "রিমাইন্ডার", "তাগাদা", "reminders", "reminding", "आठवणी"])
# "remind everyone", "send reminders to all": everybody who owes, never a customer named "Everyone"
TOTAL_WORDS = TOTAL_WORDS | _n(["everyone", "everybody", "all", "customers", "सबको", "सगळ्यांना", "सर्वांना"])
# "sabko yaad dilao", "সবাইকে রিমাইন্ডার পাঠাও", "எல்லாருக்கும் நினைவூட்டு": same, in the other languages
TOTAL_WORDS = TOTAL_WORDS | _n(["sabko", "sabhi", "sabhiko", "सभी", "सभीको", "sarvanna", "saglyanna", "সবাইকে", "সবাই",
                                "எல்லாருக்கும்", "எல்லோருக்கும்", "ellarukkum"])
FILLER = FILLER | _n(["পাঠাও", "পাঠান", "পাঠিয়ে", "அனுப்பு", "அனுப்புங்க", "anuppu"])
FULL_WORDS = FULL_WORDS | _n(["पूर्ण", "सगळे", "পুরো", "সব"])
CLEAR_WORDS = CLEAR_WORDS | _n(["हिशोब", "চুকতা", "হিসাব", "পরিষ্কার"])
for _v, _ws in {1: ["पहिला", "पहिली", "প্রথম"], 2: ["दुसरा", "दुसरी", "দ্বিতীয়"], 3: ["तिसरा", "तिसरी", "তৃতীয়"]}.items():
    for _w in _ws:
        ORDINALS[normalize(_w)] = _v
HONORIFICS = HONORIFICS | _n(["राव", "ताई", "भाऊ", "काका", "मावशी", "साहेब", "दादा", "দা", "দাদা", "দি", "দিদি",
                              "বাবু", "কাকু", "মাসি", "ভাই"])
FILLER = FILLER | _n(["आहे", "आहेत", "होते", "केले", "केली", "करा", "द्या", "आणि", "मध्ये", "त्यांचे", "त्यांना",
                      "आता", "आज", "আছে", "হয়েছে", "করো", "করুন", "দাও", "দিন", "এবং", "আর", "টা", "টি",
                      "এখন", "এন্ট্রি", "एंट्री", "नोंद", "नोंदी", "আমি", "আমার", "ওর", "ওনার", "থেকে", "কাছে", "কাছ", "টাকা", "গেল", "করে"])
PARTICLES = PARTICLES | _n(["कडे", "कडून", "থেকে"])
# "याद दिलाओ" / "yaad dilao": the verb after yaad is never a customer name
FILLER = FILLER | _n(["दिलाओ", "दिला", "दिलादो", "दिला दो", "दिलाना", "दिलाइए", "दिलाएं", "दिलाएँ", "दिलवाओ",
                      "dilao", "dila", "dilado", "dilana", "dilaiye", "dilwao"])

MARATHI_MARKERS = _n(["आहे", "नाही", "किती", "दिले", "दिली", "उधारी", "मिळाले", "हो", "होय", "बरोबर", "आणि",
                      "घेतले", "परत", "खात्यात", "एकूण", "सगळे", "दीडशे", "अडीचशे", "शंभर", "दोन", "पाच", "दहा",
                      "लिहा", "नको", "मागचा", "काढा", "आठवण", "रोख", "थकबाकी", "दोनशे", "तीनशे", "पाचशे"])
HINDI_DEV_MARKERS = _n(["है", "हैं", "नहीं", "कितना", "कितने", "दिए", "दिया", "को", "का", "की", "के", "लिखो",
                        "मिले", "हां", "और", "दो", "पांच", "सौ", "डेढ़", "ढाई", "पिछला", "हटा", "याद", "नकद", "बाकी"])
MARATHI_SUFFIXES = tuple(normalize(x) for x in ("च्या", "कडून", "कडे", "ला", "ने", "चे", "चा", "ची", "ना"))
BENGALI_SUFFIXES = tuple(normalize(x) for x in ("দের", "কে", "ের", "দা", "দি", "বাবু", "র"))
TO_SUFFIXES = {"mr": (normalize("ला"), normalize("ना")), "bn": (normalize("কে"),)}


# "हद हो गई, रमेश को 100 उधार": an exclamation in front of the entry, never a customer's name
FILLER = FILLER | _n(["हद", "हद्द", "गई", "गयी", "यार", "अरे", "बाप", "रे"])

# "all / everything": part of "सब सही", "सगळं बरोबर", "all correct", never a customer's name
FILLER = FILLER | _n(["सगळं", "सगळ", "सगळा", "सगळी", "सगळ्या", "sagla", "sagle", "सारे", "सारा", "saare", "saara",
                      "everything", "every", "all", "সবই", "সবকিছু", "எல்லாமே", "ellame", "எல்லா"])
# "who owes the most", "who owes me money": what is still owed
BALANCE_WORDS = BALANCE_WORDS | _n(["owes", "owe", "owing", "outstanding", "pending"])
# "send reminders", "Ramesh ko hisaab bhejo", "रमेशला पाठवा": the verb, never a customer's name
FILLER = FILLER | _n(["send", "sending", "bhejo", "bhej", "bhejna", "भेजो", "भेज", "भेजना", "भेजिए", "पाठवा", "पाठव",
                      "पाठवून", "পাঠাও", "পাঠান"])


# "Ramesh च्या खात्यावर 2 maggi", "Ramesh கணக்கில்", "Ramesh-এর খাতায়": on the customer's khata (like Hindi
# "Ramesh ke khate me"); the case word standing alone is never part of the name
PARTICLES = PARTICLES | _n(["च्या", "चा", "ची", "चे", "এর", "র", "இன்", "ஓட"])
GIVEN_WORDS = GIVEN_WORDS | _n(["खात्यावर", "खात्यात", "खात्याला", "खात्यावरती", "khatyavar", "khatyat",
                                "கணக்கில்", "கணக்குல", "கணக்கிலே", "kanakkil", "kanakkula", "খাতাতে", "khatay", "khatate"])


def all_keywords() -> frozenset[str]:
    keys: set[str] = set(NUMBER_WORDS) | set(MULTIPLIERS) | set(COMPOUND_HUNDREDS) | set(FRACTION_PREFIX)
    keys |= set(FIXED_FRACTIONS) | set(UNITS) | set(ORDINALS)
    for s in (CURRENCY_AFTER, CURRENCY_BEFORE, ITEMS, GOODS_WORDS, RECEIVED_VERBS, GIVEN_WORDS, PURCHASE_VERBS,
              SALE_WORDS, YES_WORDS, NO_WORDS, CANCEL_WORDS, SKIP_WORDS, LAST_WORDS, REMOVE_WORDS, UNDO_WORDS,
              WRONG_WORDS, QUERY_WORDS, TOTAL_WORDS, BALANCE_WORDS, REMIND_WORDS, SETTLE_WORDS, FULL_WORDS,
              CLEAR_WORDS, PARTICLES, HONORIFICS, FILLER, NUMBER_JOINERS, NEW_CUSTOMER_WORDS, AMOUNT_PARTICLES,
              GAVE_BY_ME):
        keys |= set(s)
    return frozenset(keys)


STOPWORDS = all_keywords()

# ----------------------------------------------------------------- language markers (Roman script)
HINGLISH_MARKERS = _n(["ne", "ko", "ka", "ki", "ke", "hai", "hain", "diye", "diya", "udhaar", "udhar", "baaki",
                       "baki", "rupaye", "kitna", "kitne", "sab", "aaj", "likh", "likho", "haan", "nahi", "mile",
                       "jama", "sau", "hazaar", "dedh", "dhai", "paune", "sava", "saade", "liya", "gaye", "karo",
                       "pichla", "hata", "chukta", "kilo", "wala", "ji", "bhai", "khata", "se", "mein", "aur"])
TANGLISH_MARKERS = _n(["kadan", "kuduthaar", "kuduthanga", "koduthaar", "koduthanga", "evvalavu", "evlo",
                       "enna", "aama", "aamaa", "illa", "illai", "sari", "rubai", "roopai", "kanakku", "nooru",
                       "aayiram", "vanthathu", "vandhuchu", "meedhi", "baakki", "vaanginaar", "kitta", "anna",
                       "akka", "irukku", "ezhuthu", "mottham", "inniki", "vendaam", "kadaisi", "neekku",
                       "irunooru", "munnooru", "ainooru", "naanooru", "thanthaar", "kattinaar"])
ENGLISH_MARKERS = _n(["the", "paid", "credit", "owes", "how", "much", "add", "took", "yes", "no", "for", "to",
                      "sold", "rupees", "gave", "account", "balance", "remind", "undo", "last", "entry",
                      "cash", "sugar", "rice", "milk", "oil", "kg", "of", "and", "please", "is", "what", "does",
                      "returned", "full", "settled", "wrong", "cancel", "delete", "who", "owe", "today"])


# Known speech-recognition slips, seen in our own tests. Whole words only, applied before parsing.
# "sau diye" (100 given) was heard by the browser as "सऊदी" (Saudi).
# What browser speech recognition writes for common shop words. The fixed sentence is also what the
# shopkeeper sees in the chat, so "सऊदी" never shows up on screen as if they had said it.
STT_FIXES = {"सऊदी": "सौ दिए", "सउदी": "सौ दिए", "सौदी": "सौ दी", "saudi": "sau diye",
             "सो दिए": "सौ दिए", "सो दिये": "सौ दिए", "सो दी": "सौ दी", "so diye": "sau diye",
             "जामा": "जमा", "ज़मा": "जमा", "उधारि": "उधारी", "दिए है": "दिए हैं", "दिये है": "दिए हैं"}
_B, _E = r"(?<!\S)", r"(?![^\s,।.?!])"          # word edges that work for Indian scripts too
_MONEYISH = r"\d[\d,]*|सौ|शंभर|हज़ार|हजार|रुपये|रुपए|रुपया|का|के|की|को|पर|ने"
STT_RULES = [
    # English "credit" said into the Hindi recogniser right after an amount: "250 ग्रेड", "251 कैरेट" (2+ digits, so
    # "2 कैरेट" can still be carrots)
    (re.compile(r"(\d{2,}[\d,]*)\s+(?:ऑन\s+)?(?:ग्रेड|कैरेट|क्रेडिड|केडिट|क्रेडिट्स)" + _E), r"\1 उधार"),
    # "उधार" right after an amount, heard as a near word: उद्धार (salvation), आधार (Aadhaar), उतार, उदहार; Latin too.
    # Only after a number, so "आधार कार्ड" elsewhere is left alone.
    (re.compile(r"(\d[\d,]*)\s+(?:उद्धार|आधार|उतार|उदहार|उधड़|उदधार)" + _E), r"\1 उधार"),
    (re.compile(r"(\d[\d,]*)\s+(?:uddhar|udhhar|uthar|uthaar|aadhar|adhar|aadhaar)\b", re.I), r"\1 udhaar"),
    # "जमा" heard with a nasal mark: जमां / जमाँ / जमें
    (re.compile(r"(?<=\s)(?:जमां|जमाँ|जमें)" + _E), "जमा"),
    # "दो सो रुपये", "पांच सो का उधार": सो (so) is सौ (hundred) next to money words
    (re.compile(_B + r"सो(?= (?:रुपये|रुपए|रूपए|रुपया|दिए|दिये|दी|दिले|का|के|की|उधार|उधर|जमा|मिले)" + _E + ")"), "सौ"),
    (re.compile(r"((?:दो|तीन|चार|पांच|पाँच|छह|छः|सात|आठ|नौ|डेढ़|ढाई|ग्यारह|बारह|तेरह|चौदह|पंद्रह|पन्द्रह|सोलह|सत्रह|अठारह|उन्नीस)) सो" + _E), r"\1 सौ"),
    # "याद दिलाओ" heard as "मत / यार / बात दिलाओ": at the start, or after "X को", it is याद
    (re.compile(r"(^|को )(?:मत|यार|बात|यात|याद्|जाद) (दिला)"), r"\1याद \2"),
    # "16 सो अस्सी बाकी": a number written in digits, then सो, then more of the number
    (re.compile(r"(\d+) सो(?= \S)"), r"\1 सौ"),
    # "शर्मा से पारा मैगी आए": पारा (mercury) is बारह (twelve) in front of goods that came
    (re.compile(_B + r"पारा(?= \S+ (?:आए|आये|आई|आया|आले|आली|पैकेट|पाकीट|किलो)" + _E + ")"), "बारह"),
    # "12 मई आए": मैगी heard as मई (May) right before "came" / a pack word
    (re.compile(r"((?:\d+|बारह|दस|बीस|पांच|पाँच|छह|आठ|चार|तीन|दो)) मई(?= (?:आए|आये|आई|आया|आले|पैकेट|पाकीट)" + _E + ")"),
     r"\1 मैगी"),
    # "200 का उधर": उधर (there) is उधार (credit) next to an amount or before "लिखो / दिया"
    (re.compile("(" + _MONEYISH + r") उधर" + _E), r"\1 उधार"),
    (re.compile(_B + r"उधर(?= (?:लिखो|लिख|लिखिए|दिया|दिए|दे|देना|बाकी|खाते|में|पर)" + _E + ")"), "उधार"),
    # "अनूप को 30 उदाहरण लिखो": Chrome writes उधार as उदाहरण (example) after an amount or before "लिखो"
    (re.compile("(" + _MONEYISH + r") (?:उदाहरण|उधारण|उदार)" + _E), r"\1 उधार"),
    (re.compile(_B + r"(?:उदाहरण|उधारण)(?= (?:लिखो|लिख|लिखिए|दिया|दिए|दे|बाकी)" + _E + ")"), "उधार"),
    # "मैगी आठ पैकेट" heard as "आर्ट" / "art": next to a count word or an amount it is आठ (eight)
    (re.compile(_B + r"(?:आर्ट|आर्ट्स|art|arth)(?= (?:पैकेट|पैकेट्स|पेकेट|पीस|किलो|kilo|kg|लीटर|डिब्बा|डिब्बे|बोतल|"
                r"packet|packets|piece|pieces|सौ|हज़ार|हजार|रुपये|रुपए|का|के|की|को)" + _E + ")", re.I), "आठ"),
    # ---- English, as Chrome's en-IN recogniser writes it in a shop
    # "send Ramesh his hisabling": hisaab link run together
    (re.compile(r"\b(?:hisaab|hisab|hisa|his ab)\s?(?:ling|link|lynk|lin)s?\b", re.I), "hisaab link"),
    # "ped Sharma 500": paid, in front of a name and an amount
    (re.compile(r"(^|\s)(?:ped|pade|payed)(?= \S+ (?:rs\.? |rupees |₹)?\d)", re.I), r"\1paid"),
    # "soul to Maggi and one milk": sold two
    (re.compile(r"\b(?:soul|sole|sold|sol) (?:to|too)\b(?= (?:maggi|milk|tea|sugar|rice|atta|oil|soap|biscuits?|bread|"
                r"eggs?|dal|salt|parle|amul|packets?)\b)", re.I), "sold two"),
    # "12th packet Maggi arrived": a count, not an ordinal, in front of a pack word
    (re.compile(r"\b(\d+)(?:st|nd|rd|th) (?=(?:packets?|packs?|pieces?|kg|kilo|kilos|litres?|liters?|boxes?|bottles?)\b)",
                re.I), r"\1 "),
    # "opening test 2000": opening cash
    (re.compile(r"\bopening (?:test|cast|catch|kesh|kash)\b", re.I), "opening cash"),
    # "cash in Raw is 1950", "casan Roar is 1950": cash in (the) drawer
    (re.compile(r"\b(?:cash in|casan|cashing|cash and|kashin|cash on) (?:the )?(?:raw|roar|draw|drawers?|drover|dror|"
                r"rower|drawer's)\b", re.I), "cash in drawer"),
    # "spent Rs 20 on tea", "spend rupees 20": the shop's own expense
    (re.compile(r"\b(?:spent|spend|spending)\s+(?:(?:rs\.?|rupees|rupee|₹)\s*)?(\d[\d,]*)\b", re.I), r"expense \1"),
    # "अनूप ने सौ दिए" heard as "अनूप ने सॉरी": सौ दी run together
    (re.compile(r"(ने|नी) (?:सॉरी|सोरी|सौरी|सारी)(?=[\s।.,!?]|$)"), r"\1 सौ दिए"),
    # ---- Marathi
    # "सुनीताला तीस उधार" heard as "सुनीता लाती सुधार" / "सुनीताला ती सुधार"
    (re.compile(r"ला ?ती सुधार"), "ला तीस उधार"),
]


# said on its own, "रद्द" (cancel) comes out as "रेड", "रद", "red" ...
_CANCEL_ALONE = re.compile(r"^\s*(?:रेड|रैड|रद|रद्|रद्ध|रड|red|rad|radd)(\s+(?:करें|करो|कर|कर दो|करिए|karo|karein))?\s*[.!।]?\s*$",
                           re.I)
# "गले में 2000" is the galla (cash drawer), not the throat, when money is in the sentence
_GALLE = re.compile(_B + r"गले(?= (?:में|मे)" + _E + r")(?=.*(?:\d|शुरू|कितना|कितने|गिन|बचा))")

# in a question about the shop ("कितना / कितनी ..."), a few more words are safe to fix
_ASKING = re.compile(_B + r"(?:कितना|कितनी|कितने|kitna|kitni|kitne|सबसे|sabse)" + _E)
QUESTION_RULES = [
    (re.compile(_B + r"बकरी" + _E), "बिक्री"),                       # "आज कितनी बिक्री" heard as "बकरी" (goat)
    (re.compile(_B + r"(?:बिकरी|बीक्री|बिकी री)" + _E), "बिक्री"),
    (re.compile(_B + r"उधर(?= (?:गया|गई|गए|दिया|लिया|लिए|हुआ)" + _E + ")"), "उधार"),   # "कितना उधर गया"
]


# The app's name, said first to get its attention in hands-free mode. Chrome writes it many ways ("खटवानी",
# "खटाबरी", "कथा वाणी", "khatavani", "खतौनी"). Kept in step with WAKE_RE in static/app.js.
WAKE_RE = re.compile(r"^\s*(?:(?:ok|okay|hey|hello|arey?|अरे|ओके|हे|हेलो)\s+)?(?:"
                     r"[kcgq]h?[aou]{1,2}t+h?[aeo]*(?:\s+a)?\s*-?\s*[vwb]a*[nr]+(?:i|ee|y|e)"   # Khata Vaani, Catawani, Kata Vani, Cut a Vani, Katha Bani
                     r"|(?:ख|खा|का|क|प|पा|गा|ग)(?:ता|त|टा|ट|था|थ|ठा)\s*-?\s*(?:वा|व|बा|ब|भा)(?:णी|नी|णि|नि|री|ली|ड़ी)"
                     # Chrome also hears the real word "खतौनी" (a land record): खतौनी, खटौनी, कटौनी, खतोनी, खातौनी
                     r"|(?:ख|खा|क|का)(?:त|ट|ता|टा)(?:ौ|ो|ाउ|उ|ऊ)न(?:ी|ि)"
                     r"|[kc]h?a+t+(?:au|ou|o|aw)n+(?:i|ee|y)"
                     r"|(?:খাতা|খাটা|কাতা|খাটো|খতা)\s*(?:বাণী|বানী|ভানী|বাণি|বানি|মানি)"
                     r"|(?:காதா|கத்தா|கதா|காத்தா|கட்டா|கத|காத)\s*(?:வாணி|வானி|பானி|வாணீ)"
                     r")(?=$|[\s,.!।:-])[\s,.!।:-]*", re.I)


def strip_wake(text: str) -> tuple[str, bool]:
    """'खटवानी रमेश को 50 उधार' -> ('रमेश को 50 उधार', True); text without the name -> (text, False)"""
    m = WAKE_RE.match(text or "")
    return ((text[m.end():].strip(), True) if m else (text, False))


_SPLIT_LA = re.compile(r"([\u0900-\u097F]{2,}) (ला|ना) (?=\d|एक|दोन|तीन|चार|पाच|दहा|वीस|तीस|चाळीस|पन्नास|पचास|साठ|सत्तर|ऐंशी|नव्वद|शंभर|सौ)")
_HAJAR_END = re.compile(r"((?:को|ला|ना|ले|कडे|\S+ला)\s+(?:\d{1,3}|एक|दो|तीन|चार|पांच|पाँच|पाच|दस|बीस|वीस|तीस|चालीस|चाळीस|पचास|पन्नास|साठ|सत्तर|अस्सी|ऐंशी|नब्बे|नव्वद|सौ|शंभर))\s+(?:हजार|हज़ार)[\s।.!?]*$")
_KIND_WORD = re.compile(r"उधार|उधारी|जमा|दिए|दिये|दिया|दिले|दिली|लिए|लिया|घेतले|मिले|मिळाले|बाकी|रुपये\s+हजार|हजार\s+रुपये|udh|jama|diye|liye")
# "UPI" said aloud: Chrome writes it spelled out ("U.P.I.", "u p i") or as a near word ("you pay", "UBI")
_UPI_SPELT = re.compile(r"(?<![A-Za-z])(?:u\.?\s*p\.?\s*i\.?|you\s*p\.?\s*i|yu\s*pi|you\s*pee|u\s*b\s*i|"
                        r"यू\.?\s*पी\.?\s*आई|यू\s*पी\s*आय)(?![A-Za-z])", re.I)
_UPI_ALONE = re.compile(r"^\W*(?:by\s+|in\s+|through\s+)?(?:you\s*pay|ubi|upa|up|you\s*be|eupi|u\s*pay|"
                        r"you\s*p|google\s*pay|g\s*pay|phone\s*pa?y?e?|paytm|online|यूपीए|यूबीआई|फोन\s*पे|फ़ोन\s*पे|गूगल\s*पे)\W*$", re.I)


# Chrome's Hindi engine writes "साढ़े तीन" as the clock time "3:30", "ढाई" as "2:30", "सवा तीन" as "3:15",
# "पौने चार" as "3:45". Before a month / week / day / year word that is a count: "3:30 महीना बाद" = 3.5 months
# (it was read as 3 and 30 months, and the 3 became the amount). A clock time ("5:30 बजे") is left alone.
_CLOCK_COUNT = re.compile(r"(?<![\d:.])(\d{1,2})\s*[:.]\s*(15|30|45)(?![\d:])(?=\s*(?:mahin|mahee|month|महीन|महिन|"
                          r"maas|মাস|மாத|மாச|saal|sal\b|साल|year|yr|वर्ष|বছর|வருட|वरुष|ஆண்டு|din|दिन|दिव|day|দিন|"
                          r"நாள|haft|हफ|हफ़|week|आठवड|সপ্তাহ|வார))", re.I)


def _clock_count(m: re.Match) -> str:
    h, mm = int(m.group(1)), int(m.group(2))
    return f"{h}.{ {15: '25', 30: '5', 45: '75'}[mm] }".replace(" ", "")


# a sentence cut off right after "और / and / फिर" (the phone stopped at the pause): drop the dangling word
_DANGLING = re.compile(r"[\s,]+(?:और|फिर|तथा|aur|or|phir|fir|and|then|आणि|आর|এবং|மற்றும்)[\s,।.]*$", re.I)


_EN_N = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "a": 0, "an": 0}
_EN_UNIT = r"(?:kilos?|kgs?|kilograms?|grams?|gms?|litres?|liters?|ltrs?|packets?|packs?|dozens?|pieces?|bottles?|ml)"
_AND_HALF = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+and\s+a\s+half\b", re.I)
_HALF_A = re.compile(r"\bhalf\s+(?:a|an)\s+(?=" + _EN_UNIT + r"\b)", re.I)
_QUARTER = re.compile(r"\b(?:a\s+)?quarter\s+(?:of\s+)?(?:a\s+)?(?=" + _EN_UNIT + r"\b)", re.I)
_THREE_Q = re.compile(r"\bthree\s+quarters?\s+(?:of\s+)?(?:a\s+)?(?=" + _EN_UNIT + r"\b)", re.I)
_A_UNIT = re.compile(r"\b(?:a|an)\s+(?=" + _EN_UNIT + r"\b)", re.I)


def _en_amounts(text: str) -> str:
    """English quantities the number reader does not know: 'one and a half kilo' -> '1.5 kilo', 'half a kilo' ->
    '0.5 kilo', 'a quarter kilo' -> '0.25 kilo', 'three quarters of a litre' -> '0.75 litre', 'a dozen' -> '1 dozen'."""
    if not re.search(r"[a-z]", text, re.I):
        return text
    def half(m):
        w = m.group(1).lower()
        n = int(w) if w.isdigit() else _EN_N[w]
        return f"{n + 0.5:g}"
    text = _AND_HALF.sub(half, text)
    text = _HALF_A.sub("0.5 ", text)
    text = _THREE_Q.sub("0.75 ", text)
    text = _QUARTER.sub("0.25 ", text)
    text = _A_UNIT.sub("1 ", text)
    # "on Ramesh's account" -> "on Ramesh account": the name without the possessive
    return re.sub(r"\b([A-Za-z]{2,})['’]s\b", r"\1", text)


def fix_stt(text: str) -> str:
    text = _DANGLING.sub("", text) if len(text.split()) > 2 else text
    text = _en_amounts(text)
    text = _CLOCK_COUNT.sub(_clock_count, text)
    if _UPI_ALONE.match(text):          # the whole answer to "cash or UPI?" was a near-miss of UPI
        return "UPI"
    text = _UPI_SPELT.sub("UPI", text)
    for wrong, right in STT_FIXES.items():
        text = re.sub(_B + re.escape(wrong) + _E, right, text, flags=re.I)
    for pat, rep in STT_RULES:
        text = pat.sub(rep, text)
    if _CANCEL_ALONE.match(text):
        return "रद्द"
    # "रमेशला पन्नास उधार" heard as "रमेश ला पचास हजार": a sentence that ends in a small number + "हजार", with
    # no उधार/जमा/दिए word anywhere and a name before it, means उधार - no kirana writes ₹50,000 like that
    # Marathi "रमेशला 50" written by the phone as "रमेश ला 50": the suffix belongs to the name
    text = _SPLIT_LA.sub(r"\1\2 ", text)
    if _HAJAR_END.search(text) and not _KIND_WORD.search(text):
        text = _HAJAR_END.sub(r"\1 उधार", text)
    text = _GALLE.sub("गल्ले", text)
    if _ASKING.search(text):
        for pat, rep in QUESTION_RULES:
            text = pat.sub(rep, text)
    return text

# ----------------------------------------------------------------- off-script talk (12 Dec phone test)
# Words people put around an entry ("likh lo yaar", "arre 60 tha", "bhai ramesh ka 50 chadha do"): never a name.
CHATTER = _n(["yaar", "yar", "yaara", "yaaar", "arre", "are", "arey", "areh", "acha", "accha", "achha", "acchha",
              "boss", "dekho", "dekh", "suno", "suniye", "zara", "jara", "bhaisahab", "bhaiyaji", "chalo", "chal",
              "lo", "le", "lijiye", "dijiye", "jaldi", "fatafat", "bas", "okay", "ok", "haan", "matlab", "mtlb", "wese",
              "waise", "vaise", "toh", "to", "tho", "hi", "bhi", "na", "naa", "re", "ji", "please", "pls", "plz",
              "यार", "अरे", "अच्छा", "देखो", "सुनो", "सुनिए", "ज़रा", "जरा", "चलो", "लो", "ले", "लीजिए", "जल्दी", "बस",
              "मतलब", "वैसे", "तो", "भी", "ना", "रे", "hey", "oh", "um", "uh", "hmm", "well", "so", "like", "just",
              "actually", "basically", "dude", "bro", "buddy", "likha", "likhi", "likhe", "likhaa", "लिखा", "लिखी",
              "लिखे", "ho", "gaya", "gayi", "hogaya", "हो", "गया", "गई", "hua", "hui", "हुआ", "हुई"])
FILLER = FILLER | (CHATTER - _n(["bas", "na", "naa", "ok", "okay", "haan", "to", "so", "ji", "le"]))
# "Ramesh ke 50 chadha do", "Ramesh ka 50 jod do", "Ramesh ke khate mein daal do": credit
CREDIT_VERBS = _n(["chadha", "chadhao", "chadhado", "chadhaa", "chadhaao", "charha", "charhao", "chadhana", "chadhaya",
                   "jod", "jodd", "joddo", "jor", "jorh", "joro", "jodna", "jodiye", "add", "daal", "daaldo", "daalna",
                   "चढ़ा", "चढा", "चढ़ाओ", "चढाओ", "चढ़ा दो", "जोड़", "जोड", "जोड़ो", "जोड़िए", "डाल", "डालो", "डाल दो",
                   "put", "note", "record", "enter"])
# 13 Dec venue test (English): "I said Anup paid 100" -> "Said Anup", "Um, can you change the amount to 80?" -> "Can",
# "it's actually Anokh": words of speech around the real content, never a customer's name
SPEECH = _n(["said", "say", "saying", "told", "tell", "telling", "mean", "meant", "i", "im", "i'm", "me", "my", "we",
             "you", "your", "can", "could", "would", "will", "shall", "should", "may", "might", "it", "its", "it's",
             "is", "was", "that", "this", "these", "those", "there", "here", "about", "know", "think", "guess",
             "sorry", "wait", "hold", "on", "uh", "umm", "erm", "kindly", "sir", "madam", "maam", "bhaiya", "didi",
             # commands and shop words: never a customer's name ("Give Ramesh 50", "Add 10 Maggi to stock")
             "give", "put", "write", "take", "make", "start", "show", "open", "sell", "send", "stock", "inventory",
             "goods", "items", "item", "account", "accounts", "please", "kindly", "also", "then", "now"])
CHATTER = CHATTER | (SPEECH - _n(["on", "will"]))
FILLER = FILLER | (SPEECH - _n(["on", "will", "is", "was", "can", "may", "should"]))
STOPWORDS = all_keywords() | CHATTER | CREDIT_VERBS


# English venue mishearings: "what to buy tomorrow" -> "what's the Y tomorrow", "spoiled 2 milk" -> "spoil to milk",
# "Maggi" -> "Maggie" / "Nagal", "tell me" read as "tel" (oil)
_EN_FIXES = [
    # "bill done" heard as one word: "building", "build done", "bill dun", "bilding"
    (re.compile(r"^\s*(?:okay\s+|ok\s+)?(?:building|bilding|build\s+done|bill\s+dun|bill\s+don|billdone|bill\s+then)\s*[.!]?\s*$", re.I), "bill done"),
    # "two" heard as "to" / "too" before a count word: "give Himesh to packets", "to kilo sugar"
    (re.compile(r"\b(?:to|too)\s+(?=(?:packets?|packs?|kilos?|kgs?|kilograms?|grams?|litres?|liters?|pieces?|bottles?|dozens?|more)\b)", re.I), "2 "),
    # questions the rules know in other words
    (re.compile(r"\bwhat\s+(?:did|have)\s+i\s+(?:sell|sold)\s+today\b|\bwhat\s+(?:was|got)\s+sold\s+today\b|\btoday'?s\s+sale\b", re.I), "sales today"),
    (re.compile(r"\bhow\s+much\s+(?:did|have)\s+i\s+(?:spend|spent)(?:\s+today)?\b|\bwhat\s+did\s+i\s+spend(?:\s+today)?\b", re.I), "how much expense today"),
    (re.compile(r"\bhow\s+much\s+(?:did|have)\s+i\s+(?:receive|received|get|got|collect|collected)\s+today\b", re.I), "how much was received today"),
    (re.compile(r"\bhow\s+much\s+(?:did|have)\s+i\s+(?:give|given|gave)\s+(?:on\s+credit\s+)?today\b", re.I), "how much did I give on credit today"),
    # "Sell 2 Maggi for cash" is a bill of 2 Maggi (it became a ₹2 cash sale)
    (re.compile(r"^\s*(?:please\s+)?(?:sell|sold)\s+(?=\d|one|two|three|four|five|a\s)", re.I), ""),
    # "Ramesh paid everything", "cleared his dues": the whole balance
    (re.compile(r"\b(paid|pays|has\s+paid)\s+(?:everything|it\s+all|all\s+of\s+it|all(?:\s+his|\s+her)?\s+(?:dues|money)|in\s+full|(?:his|her)\s+(?:dues|balance|account))\b", re.I), r"\1 full"),
    (re.compile(r"\bcleared\s+(?:his|her|the)?\s*(?:dues|balance|account|khata|udhaar|udhar)\b", re.I), "paid full"),
    (re.compile(r"\b(?:what'?s|what\s+is|what)?\s*(?:the|to|2)?\s*(?:y|why|bye|by)\s+tomorrow\b", re.I), " what to buy tomorrow"),
    (re.compile(r"\b(spoil(?:ed|t|s)?|damaged?|broken?|broke|expired?|rotten|bad)\s+(?:to|too|two)\b", re.I), r"\1 2"),
    (re.compile(r"\b(?:maggie|maggy|magie|magee|nagal|naggi)\b", re.I), "Maggi"),
    (re.compile(r"\b(?:can|could|would)\s+you\s+(?:please\s+)?tell\s+(?:me|us)\b", re.I), " "),
    (re.compile(r"\btell\s+(?:me|us)\b", re.I), " "),
]
_fix_stt_base = fix_stt


def fix_stt(text: str) -> str:
    text = _fix_stt_base(text)
    if re.search(r"[A-Za-z]", text or ""):
        for pat, rep in _EN_FIXES:
            text = pat.sub(rep, text)
        text = re.sub(r"\s{2,}", " ", text).strip()
    return text
