# Wispr Flow dictation -> Khata Vaani parser (real speech)

15 phrases dictated with Wispr Flow, rules-only parser, no LLM.

Customers with an existing account before the test: Bablu, Kamla, Rinku, Pappu, Meena, Sonu (plus the demo customers).

| Field | Correct | Accuracy |
|---|---|---|
| customer | 15/15 | 100% |
| amount | 15/15 | 100% |
| type | 13/15 | 87% |
| all | 13/15 | 87% |

## Misses

| Said | Wispr typed | Understood |
|---|---|---|
| Bablu ne dedh hazaar chukaye | Bablu ne dedh hazaar aur chaukaye. | Bablu, 1500.0, None |
| Kamla ko saade chaar sau ka tel udhaar | Kamla ko saadhe 400 ka teludha | Kamla, 450.0, None |

Every entry is still read back and needs 'haan' before it is saved.
