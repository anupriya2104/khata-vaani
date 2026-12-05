"""Several khata entries in one sentence:
"Anu tailor 50, Ramesh 100, Lakshmi ne 200 diye" -> three entries, one read-back, one "haan".

split() finds the entries in two ways:
  1. separators: commas, "aur", "phir", "and", "और", "आणि", "আর", "மற்றும்" ...
  2. no separators (speech recognition often drops commas): each known customer's name starts a new entry.
It returns entries only when there are 2 to 8 of them and EVERY part is a complete entry (a name and an
amount). Anything else ("doodh aur bread 80", "50 aur 30") stays one sentence for the normal flow.

A part without "udhaar" / "jama" gets no type here: the dialogue asks once for all such parts, because
guessing which way money moved is not safe.
"""
from __future__ import annotations

import re

from . import lexicon as L
from . import nlu
from .textnorm import normalize

MAX_ENTRIES = 8
SEP_RE = re.compile(r"[,;\n।|]|\b(?:aur|and|phir|then|plus)\b|और|फिर|आणि|এবং|\bআর\b|மற்றும்|அப்புறம்", re.I)
REMOVE = L.REMOVE_WORDS | L._n(["hatao", "हटाओ", "remove", "nikalo", "निकालो", "काढा", "বাদ", "নীক্কু", "நீக்கு"])


def _complete(p: nlu.Parsed) -> bool:
    return p.intent in ("entry", "unknown") and p.amount is not None and bool(p.customer) and p.type != "sale"


def _by_separators(text: str) -> list[str]:
    return [s.strip() for s in SEP_RE.split(text) if s and s.strip()]


def _by_names(text: str, customers: list[dict]) -> list[str]:
    """No separators: cut the sentence where each known customer's name begins."""
    toks = normalize(text).split()
    raw = text.split()
    if len(toks) != len(raw):           # normalisation changed the word count: cannot map back safely
        raw = toks
    starts, used = [], set()
    while True:
        span, cands = nlu._match_known(toks, customers, used)
        if not span or not cands or cands[0][1] < 0.85:
            break
        starts.append(span[0])
        used |= set(range(*span))
    starts = sorted(set(starts))
    if len(starts) < 2:
        return []
    starts[0] = 0
    bounds = starts + [len(toks)]
    return [" ".join(raw[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]


def split(text: str, customers: list[dict]) -> list[dict] | None:
    """[{text, parsed}, ...] when the sentence holds 2-8 complete entries, else None."""
    for parts in (_by_separators(text), _by_names(text, customers)):
        if not 2 <= len(parts) <= MAX_ENTRIES:
            continue
        parsed = [nlu.parse(part, customers) for part in parts]
        if all(_complete(p) for p in parsed):
            return [{"text": t, "parsed": p} for t, p in zip(parts, parsed)]
    return None
