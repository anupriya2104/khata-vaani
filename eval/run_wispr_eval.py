"""Accuracy of Wispr Flow dictation -> parser, on real speech.

How to use:
1. Open eval/audio/labels.csv to see the phrases (one per row, in order).
2. Open Notepad. For each phrase, hold the Wispr Flow key, SAY the phrase, release,
   press Enter. One line per phrase, same order as labels.csv. Do not fix typos:
   we want exactly what Wispr typed.
3. Save it as eval/wispr/transcripts.txt (UTF-8).
4. python -m eval.run_wispr_eval
   Fresh held-out rounds:  python -m eval.run_wispr_eval final   (or round3, ...)
   (reads eval/wispr/labels_<name>.csv + eval/wispr/transcripts_<name>.txt, writes eval/REPORT_wispr_<name>.md)
   If eval/wispr/customers_<name>.txt exists (one name per line), those customers are created
   first, like regular customers who already have an account in a real shop.

Prints what Wispr typed, what the app understood, and the accuracy per field.
Also writes eval/REPORT_wispr.md for the README and deck.
"""
from __future__ import annotations

import csv
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "wispr.db"))
os.environ["LLM_API_KEY"] = ""  # rules only, so the number is reproducible
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ledger  # noqa: E402
from app.nlu import parse  # noqa: E402
from app.textnorm import phonetic_key  # noqa: E402

HERE = Path(__file__).resolve().parent


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else None
    lfile = HERE / "wispr" / f"labels_{name}.csv" if name else HERE / "audio" / "labels.csv"
    labels = list(csv.DictReader(lfile.open(encoding="utf-8-sig")))
    tfile = HERE / "wispr" / (f"transcripts_{name}.txt" if name else "transcripts.txt")
    cfile = HERE / "wispr" / f"customers_{name}.txt"
    known = []
    if name and cfile.exists():
        known = [ln.strip() for ln in cfile.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        for nm in known:
            ledger.create_customer(nm)
    if not tfile.exists():
        sys.exit(f"Create {tfile} first (see the top of this file).")
    lines = [ln.strip() for ln in tfile.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
    if len(lines) != len(labels):
        print(f"Warning: {len(lines)} transcript lines but {len(labels)} labels; comparing the first {min(len(lines), len(labels))}.")
    customers = ledger.list_customers()  # demo customers + any created above
    ok = {"customer": 0, "amount": 0, "type": 0, "all": 0}
    rows, n = [], min(len(lines), len(labels))
    for lab, heard in zip(labels, lines):
        p = parse(heard, customers)
        who = p.customer
        if p.customer_candidates:  # matched an existing account: judge by that account's real name
            who = ledger.get_customer(p.customer_candidates[0][0])["name"]
            p.customer = who
        c = bool(who) and phonetic_key(who).startswith(phonetic_key(lab["customer"]))
        a = p.amount is not None and abs(p.amount - float(lab["amount"])) < 0.01
        t = p.type == lab["type"]
        for k, v in (("customer", c), ("amount", a), ("type", t), ("all", c and a and t)):
            ok[k] += v
        rows.append((lab["text"], heard, p.customer, p.amount, p.type, c, a, t))
        mark = lambda b: "OK " if b else "XX "  # noqa: E731
        print(f"{mark(c)}{mark(a)}{mark(t)} said: {lab['text']!r:45} wispr: {heard!r:45} -> {p.customer}, {p.amount}, {p.type}")
    print(f"\nPhrases: {n}")
    for k in ("customer", "amount", "type", "all"):
        print(f"{k:9} {ok[k]}/{n} = {100 * ok[k] / max(n, 1):.0f}%")

    md = ["# Wispr Flow dictation -> Khata Vaani parser (real speech)", "",
          f"{n} phrases dictated with Wispr Flow, rules-only parser, no LLM.", ""]
    if known:
        md += [f"Customers with an existing account before the test: {', '.join(known)} (plus the demo customers).", ""]
    md += [
          "| Field | Correct | Accuracy |", "|---|---|---|"]
    md += [f"| {k} | {ok[k]}/{n} | {100 * ok[k] / max(n, 1):.0f}% |" for k in ("customer", "amount", "type", "all")]
    md += ["", "## Misses", "", "| Said | Wispr typed | Understood |", "|---|---|---|"]
    misses = [r for r in rows if not (r[5] and r[6] and r[7])]
    md += [f"| {r[0]} | {r[1]} | {r[2]}, {r[3]}, {r[4]} |" for r in misses] or ["| — | — | none |"]
    md += ["", "Every entry is still read back and needs 'haan' before it is saved."]
    out = HERE / (f"REPORT_wispr_{name}.md" if name else "REPORT_wispr.md")
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nWrote eval/{out.name}")


if __name__ == "__main__":
    main()
