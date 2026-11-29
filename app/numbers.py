"""Spoken-number parser for Hindi / Hinglish, English and Tamil.

Handles digits ("200", "₹1,500"), number words ("teen sau pachas", "दो हज़ार"),
Indian fractions ("dedh sau" = 150, "dhai sau" = 250, "sava do sau" = 225,
"saade teen sau" = 350, "paune do kilo" = 1.75 kg, "aadha kilo" = 0.5 kg), Tamil
compound hundreds ("irunooru" = 200) and phone numbers spoken as digit groups.
Each number is classified as an amount (money), a quantity (has a unit) or plain.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .lexicon import (AMBIGUOUS_MULTIPLIERS, AMBIGUOUS_NUMBER_WORDS, AMOUNT_PARTICLES, COMPOUND_HUNDREDS,
                      CURRENCY_AFTER, CURRENCY_BEFORE, FIXED_FRACTIONS, FRACTION_PREFIX, MULTIPLIERS,
                      NUMBER_JOINERS, NUMBER_WORDS, UNITS)

_DIGITS = re.compile(r"^\d+(\.\d+)?$")


@dataclass
class NumSpan:
    start: int
    end: int          # exclusive token index
    value: float
    kind: str         # "amount" | "qty" | "plain"
    unit: str | None = None
    strong: bool = False   # explicit currency marker
    ambiguous: bool = False


def _is_digits(tok: str) -> bool:
    return bool(_DIGITS.match(tok))


def _context_follows(toks: list[str], j: int) -> bool:
    if j >= len(toks):
        return False
    t = toks[j]
    return (t in MULTIPLIERS and t not in AMBIGUOUS_MULTIPLIERS) or t in UNITS or t in CURRENCY_AFTER

def _saath_amount(toks: list[str], j: int) -> bool:
    """'saath ka udhaar' = 60, but 'Ramesh ke saath' = with Ramesh."""
    return toks[j] in ("saath", "साठ") and j + 1 < len(toks) and toks[j + 1] in AMOUNT_PARTICLES \
        and not (j > 0 and toks[j - 1] in AMOUNT_PARTICLES)

def _parse_at(toks: list[str], i: int) -> tuple[float, int, bool] | None:
    n = len(toks)
    total = 0.0
    current = 0.0
    have_current = False
    after_mult = False
    frac: float | None = None
    consumed = False
    ambiguous = False
    j = i
    while j < n:
        t = toks[j]
        if _is_digits(t):
            if have_current and not after_mult:
                break
            current, have_current, after_mult, consumed = float(t), True, False, True
            j += 1
            continue
        if t in NUMBER_WORDS:
            if t in AMBIGUOUS_NUMBER_WORDS and frac is None and not _context_follows(toks, j + 1) \
                    and not _saath_amount(toks, j):
                break
            if have_current and not after_mult:
                break
            current, have_current, after_mult, consumed = float(NUMBER_WORDS[t]), True, False, True
            ambiguous = ambiguous or t in AMBIGUOUS_NUMBER_WORDS
            j += 1
            continue
        if t in COMPOUND_HUNDREDS:
            if have_current and not after_mult:
                break
            total += COMPOUND_HUNDREDS[t]
            current, have_current, after_mult, consumed = 0.0, False, True, True
            j += 1
            continue
        if t in FRACTION_PREFIX:
            if consumed:
                break
            frac = FRACTION_PREFIX[t]
            j += 1
            continue
        if t in FIXED_FRACTIONS:
            if have_current and not after_mult:
                break
            current, have_current, after_mult, consumed = FIXED_FRACTIONS[t], True, False, True
            j += 1
            continue
        if t in MULTIPLIERS:
            if t in AMBIGUOUS_MULTIPLIERS and not have_current:
                break
            base = current if have_current else 1.0
            if frac is not None:
                base += frac
                frac = None
            total += base * MULTIPLIERS[t]
            current, have_current, after_mult, consumed = 0.0, False, True, True
            j += 1
            continue
        if t in NUMBER_JOINERS and after_mult and j + 1 < n and (toks[j + 1] in NUMBER_WORDS or _is_digits(toks[j + 1])):
            j += 1
            continue
        break
    if not consumed:
        return None
    if frac is not None and have_current:
                # "paune 200" / "saadhe 400": dictation writes "do sau" as 200, so scale the fraction.
        if current >= 100 and current == int(current):
            scale = 1
            while current % (scale * 10) == 0:
                scale *= 10
            current += frac * scale
        else:
            current += frac
    value = total + (current if have_current else 0.0)
    return value, j, ambiguous


def find_phone(toks: list[str]) -> tuple[str | None, set[int]]:
    """Join consecutive digit groups ("98765 43210", "9 8 7 ...") into a phone number."""
    best: tuple[str | None, set[int]] = (None, set())
    i = 0
    while i < len(toks):
        if toks[i].isdigit():
            j, digits = i, ""
            while j < len(toks) and toks[j].isdigit():
                digits += toks[j]
                j += 1
            if len(digits) >= 10 and (j - i > 1 or len(toks[i]) >= 10):
                if digits.startswith("91") and len(digits) == 12:
                    digits = digits[2:]
                elif digits.startswith("0") and len(digits) == 11:
                    digits = digits[1:]
                best = (digits, set(range(i, j)))
            i = j
        else:
            i += 1
    return best


def valid_phone(phone: str | None) -> bool:
    return bool(phone) and bool(re.fullmatch(r"[6-9]\d{9}", phone))


def parse_numbers(toks: list[str], skip: set[int] | None = None) -> list[NumSpan]:
    skip = skip or set()
    spans: list[NumSpan] = []
    i = 0
    while i < len(toks):
        if i in skip:
            i += 1
            continue
        res = _parse_at(toks, i)
        if res is None:
            i += 1
            continue
        value, end, ambiguous = res
        nxt = toks[end] if end < len(toks) else ""
        prev = toks[i - 1] if i > 0 else ""
        span = NumSpan(i, end, value, "plain", ambiguous=ambiguous)
        if nxt in UNITS:
            span.kind, span.unit = "qty", UNITS[nxt]
        elif nxt in CURRENCY_AFTER or prev in CURRENCY_BEFORE:
            span.kind, span.strong = "amount", True
        elif nxt in AMOUNT_PARTICLES:
            span.kind = "amount"
        spans.append(span)
        i = end
    return spans


def pick_amount(spans: list[NumSpan]) -> NumSpan | None:
    """Money is the number with a currency marker, else the last number without a unit."""
    strong = [s for s in spans if s.kind == "amount" and s.strong]
    if strong:
        return strong[-1]
    marked = [s for s in spans if s.kind == "amount"]
    if marked:
        return marked[-1]
    plain = [s for s in spans if s.kind == "plain" and s.value > 0]
    return plain[-1] if plain else None


def pick_quantity(spans: list[NumSpan]) -> NumSpan | None:
    q = [s for s in spans if s.kind == "qty"]
    return q[0] if q else None
