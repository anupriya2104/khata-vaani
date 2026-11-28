"""End-to-end speech test: real recordings -> Sarvam STT -> parser -> did we get the entry right?

1. Record 20-50 short clips on a phone (a real shopkeeper if possible, with shop noise).
   Put them in eval/audio/ as .wav/.m4a/.webm.
2. Write eval/audio/labels.csv:  file,text,customer,amount,type
   e.g.  clip01.m4a,Anup ko dedh sau ka udhaar,Anup,150,credit_given
3. SARVAM_API_KEY=... python -m eval.run_stt_eval
Prints word error rate per clip and whether customer / amount / type survived speech recognition.
"""
from __future__ import annotations

import csv
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "stt.db"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ledger, speech  # noqa: E402
from app.nlu import parse  # noqa: E402
from app.textnorm import normalize, phonetic_key  # noqa: E402

AUDIO = Path(__file__).resolve().parent / "audio"
MIME = {".wav": "audio/wav", ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".webm": "audio/webm", ".ogg": "audio/ogg"}


def wer(ref: str, hyp: str) -> float:
    r, h = phonetic_key(ref).split(), phonetic_key(hyp).split()
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[-1][-1] / max(len(r), 1)


def main() -> None:
    if not speech.stt_enabled():
        sys.exit("Set SARVAM_API_KEY first.")
    labels = AUDIO / "labels.csv"
    if not labels.exists():
        sys.exit(f"Create {labels} (see the docstring at the top of this file).")
    customers = ledger.list_customers()
    rows = list(csv.DictReader(labels.open(encoding="utf-8")))
    ok = {"customer": 0, "amount": 0, "type": 0, "all": 0}
    total_wer = 0.0
    print(f"{'file':14} {'WER':>5}  cust amt type  transcript")
    md = ["| Clip | Said | Speech engine heard | WER | Customer | Amount | Type |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        f = AUDIO / r["file"]
        res = speech.transcribe(f.read_bytes(), f.name, MIME.get(f.suffix.lower(), "audio/wav"))
        hyp = res["transcript"]
        p = parse(hyp, customers)
        w = wer(r["text"], hyp)
        total_wer += w
        c = bool(p.customer) and phonetic_key(p.customer).startswith(phonetic_key(r["customer"])) if r["customer"] else not p.customer
        a = p.amount is not None and abs(p.amount - float(r["amount"])) < 0.01
        t = p.type == r["type"]
        for k, v in (("customer", c), ("amount", a), ("type", t), ("all", c and a and t)):
            ok[k] += v
        print(f"{f.name:14} {w:5.2f}  {'✓' if c else '✗':4} {'✓' if a else '✗':3} {'✓' if t else '✗':4}  {normalize(hyp)}")
        mark = lambda v: "✓" if v else "✗"
        md.append(f"| {f.name} | {r['text']} | {hyp} | {w:.2f} | {mark(c)} | {mark(a)} | {mark(t)} |")
    n = max(len(rows), 1)
    print(f"\nClips: {len(rows)}   mean WER: {total_wer / n:.2f}")
    for k in ("customer", "amount", "type", "all"):
        print(f"{k:9} {ok[k]}/{len(rows)} = {100 * ok[k] / n:.0f}%")
    summary = [f"# Speech test on real recordings ({os.environ.get('SARVAM_STT_MODEL', 'saaras:v3')})", "",
               f"{len(rows)} clips, mean word error rate {total_wer / n:.2f}.", "",
               "| Field | Correct |", "|---|---|"]
    summary += [f"| {k} | {ok[k]}/{len(rows)} = {100 * ok[k] / n:.0f}% |" for k in ("customer", "amount", "type", "all")]
    out = Path(__file__).resolve().parent / "STT_REPORT.md"
    out.write_text("\n".join(summary + ["", "## Every clip", ""] + md) + "\n", encoding="utf-8")
    print(f"\nSaved {out} — commit it so the team (and judges) can see the results.")


if __name__ == "__main__":
    main()
