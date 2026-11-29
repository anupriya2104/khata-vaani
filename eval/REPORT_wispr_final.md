# Wispr Flow dictation -> Khata Vaani parser (real speech)

10 phrases dictated with Wispr Flow, rules-only parser, no LLM.

| Field | Correct | Accuracy |
|---|---|---|
| customer | 8/10 | 80% |
| amount | 9/10 | 90% |
| type | 7/10 | 70% |
| all | 6/10 | 60% |

## Misses

| Said | Wispr typed | Understood |
|---|---|---|
| Rinku ko paune paanch sau ka saamaan udhaar | Rinku ko paune paanch sau ka samanudhaar | Rin, 475.0, None |
| Kamla ko sava sau ka doodh udhaar | Kamlapur sawa sau ka dudhaar | Kamlapur, 125.0, None |
| Bablu paid 750 | Bamboo bed 750 | None, 750.0, None |
| Mohan ne dedh hazaar lautaye | Mohan ne 10,000 lautaye. | Mohan, 10000.0, credit_received |

Every entry is still read back and needs 'haan' before it is saved.
