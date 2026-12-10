"""Text normalisation and transliteration helpers.

Speech-to-text engines return Hindi in Devanagari, Tamil in Tamil script, and
Hinglish/Tanglish in Roman script, often mixed inside one sentence. Everything
downstream (number parsing, keyword spotting, customer matching) works on the
output of `normalize()` and, for names, on `phonetic_key()`.
"""
from __future__ import annotations

import re
import unicodedata

NUKTA = "़"
CHANDRABINDU = "ँ"
ANUSVARA = "ं"

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_TAMIL_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")
_BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
BENGALI_NUKTA = "়"
BENGALI_CHANDRABINDU = "ঁ"
BENGALI_ANUSVARA = "ং"


def has_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


def has_tamil(text: str) -> bool:
    return any("஀" <= ch <= "௿" for ch in text)


def has_bengali(text: str) -> bool:
    return any("ঀ" <= ch <= "৿" for ch in text)


def normalize(text: str) -> str:
    """Lower-case, unify Unicode variants and split numbers from words."""
    if not text:
        return ""
    t = unicodedata.normalize("NFD", text)
    t = t.replace(NUKTA, "").replace(CHANDRABINDU, ANUSVARA)
    t = t.replace(BENGALI_NUKTA, "").replace(BENGALI_CHANDRABINDU, BENGALI_ANUSVARA)
    t = unicodedata.normalize("NFC", t)
    t = t.translate(_DEV_DIGITS).translate(_TAMIL_DIGITS).translate(_BENGALI_DIGITS)
    t = t.lower()
    t = t.replace("₹", " ₹ ").replace("/-", " ")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)            # 1,500 -> 1500
    t = re.sub(r"'s\b", " ", t)                       # Anu's -> Anu
    t = re.sub(r"(\d)\.(?!\d)", r"\1 ", t)            # trailing dot after number
    t = re.sub(r"(?<!\d)\.", " ", t)                  # other dots
    t = re.sub(r"(\d)(?=[^\d\s.])", r"\1 ", t)        # 200rs -> 200 rs
    t = re.sub(r"(?<=[^\d\s.₹])(?=\d)", " ", t)       # rs200 -> rs 200
    t = re.sub(r"[?!,;:\"“”‘’'()\[\]{}।॥|\-–—/\\]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def tokens(text: str) -> list[str]:
    return normalize(text).split()


# --------------------------------------------------------------------------
# Transliteration (only used to compare names across scripts)
# --------------------------------------------------------------------------
_DEV_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri",
               "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e"}
_DEV_MATRAS = {"ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri", "े": "e",
               "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e"}
_DEV_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh",
             "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh",
             "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p",
             "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l",
             "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ळ": "l"}
_DEV_VIRAMA = "्"

_TA_VOWELS = {"அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ii", "உ": "u", "ஊ": "uu", "எ": "e",
              "ஏ": "e", "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au"}
_TA_SIGNS = {"ா": "aa", "ி": "i", "ீ": "ii", "ு": "u", "ூ": "uu", "ெ": "e", "ே": "e",
             "ை": "ai", "ொ": "o", "ோ": "o", "ௌ": "au"}
_TA_CONS = {"க": "k", "ங": "ng", "ச": "s", "ஞ": "nj", "ட": "t", "ண": "n", "த": "th",
            "ந": "n", "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v",
            "ழ": "zh", "ள": "l", "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "sh", "ஸ": "s",
            "ஹ": "h", "க்ஷ": "ksh"}
_TA_PULLI = "்"

_BN_VOWELS = {"অ": "a", "আ": "aa", "ই": "i", "ঈ": "ii", "উ": "u", "ঊ": "uu", "ঋ": "ri", "এ": "e",
              "ঐ": "oi", "ও": "o", "ঔ": "ou"}
_BN_SIGNS = {"া": "aa", "ি": "i", "ী": "ii", "ু": "u", "ূ": "uu", "ৃ": "ri", "ে": "e", "ৈ": "oi",
             "ো": "o", "ৌ": "ou"}
_BN_CONS = {"ক": "k", "খ": "kh", "গ": "g", "ঘ": "gh", "ঙ": "ng", "চ": "ch", "ছ": "chh", "জ": "j",
            "ঝ": "jh", "ঞ": "n", "ট": "t", "ঠ": "th", "ড": "d", "ঢ": "dh", "ণ": "n", "ত": "t", "থ": "th",
            "দ": "d", "ধ": "dh", "ন": "n", "প": "p", "ফ": "ph", "ব": "b", "ভ": "bh", "ম": "m", "য": "j",
            "র": "r", "ল": "l", "শ": "sh", "ষ": "sh", "স": "s", "হ": "h", "ৎ": "t"}
_BN_VIRAMA = "্"


def _translit_word(word: str) -> str:
    out: list[str] = []
    inherent = False  # last emitted char is an inherent 'a'
    for ch in word:
        if ch in _DEV_CONS or ch in _TA_CONS or ch in _BN_CONS:
            out.append((_DEV_CONS.get(ch) or _TA_CONS.get(ch) or _BN_CONS[ch]) + "a")
            inherent = True
        elif ch in _DEV_MATRAS or ch in _TA_SIGNS or ch in _BN_SIGNS:
            if inherent and out:
                out[-1] = out[-1][:-1]
            out.append(_DEV_MATRAS.get(ch) or _TA_SIGNS.get(ch) or _BN_SIGNS[ch])
            inherent = False
        elif ch in (_DEV_VIRAMA, _TA_PULLI, _BN_VIRAMA):
            if inherent and out:
                out[-1] = out[-1][:-1]
            inherent = False
        elif ch in _DEV_VOWELS or ch in _TA_VOWELS or ch in _BN_VOWELS:
            out.append(_DEV_VOWELS.get(ch) or _TA_VOWELS.get(ch) or _BN_VOWELS[ch])
            inherent = False
        elif ch in (ANUSVARA, BENGALI_ANUSVARA):
            out.append("n")
            inherent = False
        elif ch == "ः":
            out.append("h")
            inherent = False
        else:
            out.append(ch)
            inherent = False
    # Hindi drops the final inherent vowel: अनुप -> anup (Tamil names end in a pulli anyway)
    if inherent and out and len(out) > 1 and (has_devanagari(word) or has_bengali(word)):
        out[-1] = out[-1][:-1]
    return "".join(out)


def transliterate(text: str) -> str:
    return " ".join(_translit_word(w) for w in normalize(text).split())


_INDIC_RUN = re.compile(r"[\u0900-\u097F\u0980-\u09FF\u0B80-\u0BFF]+")


def latin_display(text: str) -> str:
    """'सुनीता (मंदिर गली)' -> 'Sunita (Mandir Gali)': names typed in Hindi read in Roman letters on the English
    screen. Only the Indic letters change; brackets, digits and ₹ stay as they are."""
    def one(m: re.Match) -> str:
        w = _translit_word(m.group(0))
        w = w.replace("aa", "a").replace("ii", "i").replace("uu", "u")
        return w[:1].upper() + w[1:]
    return _INDIC_RUN.sub(one, text)


def phonetic_key(text: str) -> str:
    """A loose sound-alike key so that 'अनूप', 'Anoop' and 'Anup' compare equal."""
    t = transliterate(text)
    t = t.replace("chh", "ch").replace("ph", "f").replace("w", "v").replace("z", "j")
    t = t.replace("q", "k").replace("x", "ks").replace("sh", "s")
    t = t.replace("ee", "i").replace("oo", "u").replace("ii", "i").replace("uu", "u")
    t = re.sub(r"([bcdgjkpt])h", r"\1", t)
    t = t.replace("aa", "a").replace("ts", "ks")
    t = re.sub(r"[^a-z ]", "", t)
    t = re.sub(r"(.)\1+", r"\1", t)
    t = re.sub(r"y\b", "i", t)
    return re.sub(r"\s+", " ", t).strip()
