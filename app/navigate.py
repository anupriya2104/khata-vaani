"""Moving around the app by voice: "स्टॉक दिखाओ", "open suppliers", "Ramesh ka khata kholo", "what can you do".

Voice-first means the shopkeeper never has to hunt for a button. Only short commands with no amount are taken
here; anything with a number is an entry or a question and goes on to the usual parser.
"""
from __future__ import annotations

import re

from .textnorm import normalize


def _n(words):
    return frozenset(normalize(w) for w in words)


OPEN = _n(["open", "show", "go", "goto", "take", "jao", "chalo", "जाओ", "चलो", "see", "view", "display", "take", "dikhao", "dikha", "dikhaao", "kholo", "khol",
           "दिखाओ", "दिखा", "दिखाइए", "दिखाना", "खोलो", "खोल", "खोलिए", "ले", "चलो", "उघडा", "उघड", "दाखवा", "दाखव",
           "দেখাও", "খোলো", "খুলুন", "காட்டு", "காட்டுங்க", "திற", "திறங்க"])
TABS = {
    "stock": _n(["stock", "stocks", "inventory", "goods", "maal", "स्टॉक", "स्टाक", "माल", "सामान", "साठा", "স্টক", "মাল",
                 "ஸ்டாக்", "சரக்கு"]),
    "supplier": _n(["supplier", "suppliers", "vendor", "vendors", "wholesaler", "wholesale", "सप्लायर", "सप्लायरों",
                    "व्यापारी", "होलसेल", "पुरवठादार", "সাপ্লায়ার", "சப்ளையர்"]),
    "bahi": _n(["ledger", "bahi", "entries", "history", "बही", "एंट्री", "एंट्रियाँ", "नोंदी", "বহি", "লেজার", "பதிவுகள்"]),
    "khata": _n(["accounts", "customers", "khate", "grahak", "ग्राहक", "खाते", "ग्राहकों", "हिसाब-किताब", "গ্রাহক",
                 "খদ্দের", "வாடிக்கையாளர்"]),
    "talk": _n(["home", "homepage", "main", "back", "होम", "मुख्य", "मेन", "वापस", "पीछे", "मुखपृष्ठ", "হোম", "முகப்பு"]),
    "settings": _n(["settings", "setting", "सेटिंग", "सेटिंग्स", "सेटिंग्ज", "সেটিং", "செட்டிங்"]),
}
HELP = _n(["help", "madad", "मदद", "सहायता", "मदत", "সাহায্য", "உதவி"])
HELP_PHRASES = [
    "what can you do", "what all can you do", "how to use", "how do i use", "how does this work",
    "क्या क्या कर सकते", "क्या कर सकते हो", "कैसे इस्तेमाल", "कैसे चलाएं", "तुम क्या कर", "आप क्या कर",
    "kya kya kar sakte", "kya kar sakte", "kaise use",
    "काय करू शकतो", "काय काय करू", "कसे वापरा",
]
ACCOUNT = _n(["khata", "खाता", "account", "page", "पेज", "खाते", "খাতা", "கணக்கு"])
_DIGIT = re.compile(r"\d")


def understand(text: str) -> tuple[str, str | None] | None:
    """("tab", id) | ("help", None) | ("customer", None) for "<name> ka khata kholo" | None."""
    if _DIGIT.search(text or ""):
        return None
    low = (text or "").lower()
    w = set(normalize(text).split())
    if not w or len(w) > 7:
        return None
    if w & HELP or any(ph in low for ph in HELP_PHRASES):
        return ("help", None)
    opened = bool(w & OPEN)
    for tab, words in TABS.items():
        if w & words and (opened or len(w) == 1):       # "stock" alone, or "stock dikhao"; never "entry hatao"
            return ("tab", tab)
    if opened and w & ACCOUNT:
        return ("customer", None)
    return None
