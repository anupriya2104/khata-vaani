# Khata Vaani understanding accuracy: development set (parser was tuned on it) (rules only, no API keys)

72 test utterances (Hinglish, Devanagari Hindi, English, Tamil/Tanglish, messy speech). Average 0.5 ms per utterance.

**Fully correct (every field): 72/72 = 100%**

| Field | Correct | Accuracy |
|---|---|---|
| intent | 72/72 | 100% |
| customer | 72/72 | 100% |
| amount | 72/72 | 100% |
| type | 72/72 | 100% |
| quantity | 72/72 | 100% |

| Group | Fully correct | Accuracy |
|---|---|---|
| hinglish | 20/20 | 100% |
| hindi | 12/12 | 100% |
| english | 10/10 | 100% |
| tamil | 8/8 | 100% |
| hard | 6/6 | 100% |
| marathi | 8/8 | 100% |
| bengali | 8/8 | 100% |

## Misses

| Utterance | Wrong fields | Got |
|---|---|---|
| — | none | — |

Every entry is still read back and needs a spoken 'haan' before it is saved, so a miss here becomes a correction question, not a wrong ledger entry.
