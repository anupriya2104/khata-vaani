"""Several khata entries in one sentence:
"Anu tailor 50, Ramesh 100, Lakshmi ne 200 diye" -> three entries, one read-back, one "haan".

split() finds the entries in two ways:
  1. separators: commas, "aur", "phir", "and", "और", "आणि", "আর", "மற்றும்" ...
  2. no separators (speech recognition often drops commas): each known customer's name starts a new entry.
  3. no separators and new names: "<name> ne/ko" after an amount starts a new entry
     ("रमेश को 200 का उधार सीता ने सौ दिए").
It returns entries only when there are 2 to 8 of them and EVERY part is a complete entry (a name and an
amount). Anything else ("doodh aur bread 80", "50 aur 30") stays one sentence for the normal flow.

A part without "udhaar" / "jama" gets no type here: the dialogue asks once for all such parts, because
guessing which way money moved is not safe.
"""
from __future__ import annotations

import re

from . import lexicon as L
from . import nlu
from .numbers import parse_numbers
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


def _by_particles(text: str) -> list[str]:
    """No separators, names not in the khata yet: a word followed by ne/ko/se, after an amount, starts a new entry."""
    toks = normalize(text).split()
    raw = text.split()
    if len(toks) != len(raw):
        raw = toks
    num_at = {i for sp in parse_numbers(toks) for i in range(sp.start, sp.end)}
    starts, seen_amount = [0], False
    for i, t in enumerate(toks):
        if (seen_amount and i > starts[-1] and i + 1 < len(toks) and toks[i + 1] in L.PARTICLES
                and i not in num_at and t not in L.STOPWORDS and not any(ch.isdigit() for ch in t)):
            starts.append(i)
            seen_amount = False
        if i in num_at:
            seen_amount = True
    if len(starts) < 2:
        return []
    bounds = starts + [len(toks)]
    return [" ".join(raw[a:b]) for a, b in zip(bounds, bounds[1:]) if b > a]


def split(text: str, customers: list[dict]) -> list[dict] | None:
    """[{text, parsed}, ...] when the sentence holds 2-8 complete entries, else None."""
    for parts in (_by_separators(text), _by_names(text, customers), _by_particles(text)):
        if not 2 <= len(parts) <= MAX_ENTRIES:
            continue
        parsed = [nlu.parse(part, customers) for part in parts]
        if all(_complete(p) for p in parsed):
            return [{"text": t, "parsed": p} for t, p in zip(parts, parsed)]
    return None
