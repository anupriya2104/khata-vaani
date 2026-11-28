"""Accuracy table for the understanding step (transcript -> structured entry).

Usage:  python -m eval.run_eval            # rules only (no keys needed), development set
        python -m eval.run_eval --heldout  # held-out set (never used for tuning)
        LLM_API_KEY=... python -m eval.run_eval --llm   # rules + LLM fallback
Writes eval/REPORT.md. This measures text understanding; measure speech-to-text
separately with eval/run_stt_eval.py on real recordings.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "eval.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ledger, llm  # noqa: E402
from app.nlu import parse  # noqa: E402
from app.textnorm import phonetic_key  # noqa: E402

HERE = Path(__file__).resolve().parent
FIELDS = ["intent", "customer", "amount", "type", "quantity"]


def customer_ok(got: str | None, exp: str | None) -> bool:
    if exp is None:
        return got is None
    if not got:
        return False
    g, e = phonetic_key(got), phonetic_key(exp)
    from difflib import SequenceMatcher
    first = g.split()[0] if g else g
    return g == e or first == e or g.startswith(e) or SequenceMatcher(None, first, e).ratio() >= 0.8


def main() -> None:
    use_llm = "--llm" in sys.argv
    dataset = "heldout" if "--heldout" in sys.argv else "phrases"
    if not use_llm:
        os.environ["LLM_API_KEY"] = ""
    customers = ledger.list_customers()
    rows = [json.loads(line) for line in (HERE / f"{dataset}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    per_field = defaultdict(lambda: [0, 0])
    per_group = defaultdict(lambda: [0, 0])
    failures, t0 = [], time.time()
    for r in rows:
        p = parse(r["text"], customers)
        if use_llm:
            p = llm.enhance(p, customers)
        exp = r["expect"]
        checks = {
            "intent": p.intent == exp["intent"],
            "customer": customer_ok(p.customer, exp["customer"]),
            "amount": (p.amount is None and exp["amount"] is None) or (
                p.amount is not None and exp["amount"] is not None and abs(p.amount - exp["amount"]) < 0.01),
            "type": exp["intent"] != "entry" or p.type == exp["type"],
            "quantity": (exp["quantity"] is None and p.quantity is None) or (
                exp["quantity"] is not None and p.quantity is not None and abs(p.quantity - exp["quantity"]) < 0.01
                and p.unit == exp["unit"]),
        }
        for f in FIELDS:
            per_field[f][0] += checks[f]
            per_field[f][1] += 1
        all_ok = all(checks.values())
        per_group[r["group"]][0] += all_ok
        per_group[r["group"]][1] += 1
        if not all_ok:
            failures.append((r, p, [f for f in FIELDS if not checks[f]]))
    ms = (time.time() - t0) * 1000 / max(len(rows), 1)
    total_ok = sum(v[0] for v in per_group.values())
    title = "held-out set, never tuned on" if dataset == "heldout" else "development set (parser was tuned on it)"
    out = [f"# Khata Vaani understanding accuracy: {title} ({'rules + LLM' if use_llm else 'rules only, no API keys'})", "",
           f"{len(rows)} test utterances (Hinglish, Devanagari Hindi, English, Tamil/Tanglish, messy speech). "
           f"Average {ms:.1f} ms per utterance.", "",
           f"**Fully correct (every field): {total_ok}/{len(rows)} = {100 * total_ok / len(rows):.0f}%**", "",
           "| Field | Correct | Accuracy |", "|---|---|---|"]
    out += [f"| {f} | {per_field[f][0]}/{per_field[f][1]} | {100 * per_field[f][0] / per_field[f][1]:.0f}% |" for f in FIELDS]
    out += ["", "| Group | Fully correct | Accuracy |", "|---|---|---|"]
    out += [f"| {g} | {v[0]}/{v[1]} | {100 * v[0] / v[1]:.0f}% |" for g, v in per_group.items()]
    out += ["", "## Misses", "", "| Utterance | Wrong fields | Got |", "|---|---|---|"]
    for r, p, bad in failures:
        got = {k: getattr(p, k) for k in ("intent", "customer", "amount", "type", "quantity", "unit")}
        out.append(f"| {r['text']} | {', '.join(bad)} | `{json.dumps(got, ensure_ascii=False)}` |")
    if not failures:
        out.append("| — | none | — |")
    out += ["", "Every entry is still read back and needs a spoken 'haan' before it is saved, so a miss here "
                "becomes a correction question, not a wrong ledger entry."]
    report = "\n".join(out) + "\n"
    (HERE / f"REPORT_{dataset}{'_llm' if use_llm else ''}.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
