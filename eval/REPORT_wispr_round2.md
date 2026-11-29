# Wispr Flow dictation -> Khata Vaani parser (real speech)

20 phrases dictated with Wispr Flow, rules-only parser, no LLM.

| Field | Correct | Accuracy |
|---|---|---|
| customer | 19/20 | 95% |
| amount | 20/20 | 100% |
| type | 18/20 | 90% |
| all | 18/20 | 90% |

## Misses

| Said | Wispr typed | Understood |
|---|---|---|
| Anu ko 100 udhaar | ko sau kau tha | Kau, 100.0, None |
| Lakshmi ne dedh sau lautaaye | Lakshmi ne dedh sau ulta hai. | lakshmi, 150.0, None |

Every entry is still read back and needs 'haan' before it is saved.
