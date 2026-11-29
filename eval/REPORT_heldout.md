# Khata Vaani understanding accuracy: held-out set, never tuned on (rules only, no API keys)

30 test utterances (Hinglish, Devanagari Hindi, English, Tamil/Tanglish, messy speech). Average 0.5 ms per utterance.

**Fully correct (every field): 30/30 = 100%**

| Field | Correct | Accuracy |
|---|---|---|
| intent | 30/30 | 100% |
| customer | 30/30 | 100% |
| amount | 30/30 | 100% |
| type | 30/30 | 100% |
| quantity | 30/30 | 100% |

| Group | Fully correct | Accuracy |
|---|---|---|
| hinglish | 10/10 | 100% |
| hindi | 6/6 | 100% |
| english | 6/6 | 100% |
| tamil | 4/4 | 100% |
| hard | 4/4 | 100% |

## Misses

| Utterance | Wrong fields | Got |
|---|---|---|
| — | none | — |

Every entry is still read back and needs a spoken 'haan' before it is saved, so a miss here becomes a correction question, not a wrong ledger entry.
