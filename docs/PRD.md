# Khata Vaani: product requirements document

Dec 24, 2026 · Anu Priya

Khata Vaani lets a kirana shopkeeper record credit by speaking, while still serving customers. The first version is live. This PRD covers what shipped and the next release: a 10-shop pilot. The product is built by a team of two, Ajeet Kumar and Anu Priya.

## Problem and users

Shopkeepers write credit in a paper notebook after the customer leaves, so entries get missed and money is never asked for. Khatabook and similar ledger apps need typing, which a shopkeeper cannot do with full hands and a queue.

- **Main user:** the shop owner at the counter, often more comfortable speaking than typing.
- **Second user:** the customer who buys on credit and wants to trust the balance.

**Evidence so far:** a review of competing apps, and one business owner who tested the app and sent 10 requests. Nine shipped the same day. One tester is not enough to prove demand, which is why the next release is a pilot.

## Goals and success metrics

The pilot must show that shopkeepers keep using voice after the first week, and that no wrong amount gets saved. Pilot targets are proposals to be checked against the first week of data.

| Metric | Today | Pilot target |
| --- | --- | --- |
| Shops still recording entries in week 2 | Not measured | 6 of 10 |
| Entries made by voice, not typing | Not measured | 70% |
| Unseen phrases understood fully | 29 of 30 (test set) | 90% in real shops |
| Confirmed entries with a wrong amount | Not measured | Under 1% |

**Not in the pilot:** income-tax filing, automatic WhatsApp or SMS sending, and paid plans.

## Requirements

Priority follows one rule: anything that protects the shopkeeper’s money comes first. P0 is needed for the product to be safe to use, P1 makes it useful every day, and P2 can wait.

| Priority | User story | Acceptance criteria | Status |
| --- | --- | --- | --- |
| P0 | As a shopkeeper, I want to say a credit entry so that I don’t have to stop serving. | “Anup took 150 on credit” gives the right customer, amount and type. If any of these is missing, the app asks one question. | Shipped |
| P0 | As a shopkeeper, I want to hear the entry before it is saved so that I can catch mistakes. | The app reads back the amount and the old and new balance. Nothing is saved until I say or tap yes. | Shipped |
| P0 | As a shopkeeper, I want to undo a wrong entry so that my balance stays right. | Undo adds a reversing entry linked to the original. Nothing is deleted. | Shipped |
| P0 | As a shopkeeper with two customers called Anu, I want to choose the right one. | The app lists both with their balances and waits for a choice. | Shipped |
| P1 | As a shopkeeper, I want to make a bill by voice so that stock and credit stay in step. | The bill totals correctly, reduces stock, and gives a PDF GST invoice. | Shipped |
| P1 | As a customer, I want to see my balance so that I can trust it. | A private link shows the last 20 entries. Marking one wrong alerts the shopkeeper and does not change the ledger. | Shipped |
| P0 | As the product team, we want usage data from each pilot shop so that we can judge the metrics above. | Counts of voice, typed, corrected and cancelled entries per shop per day, with no customer names or phone numbers. | Pilot |
| P1 | As a shopkeeper in a loud shop, I want the app to work with noise around me. | At least 90% of 100 real recorded phrases are understood fully. Unclear ones become a question. | Pilot |
| P2 | As a shopkeeper, I want reminders to go out by themselves. | Reminders are sent only to customers the shopkeeper has approved. | Later |

## Wireframes

The main journey is three steps: speak, confirm, saved. The confirm step is the most important screen, because a mistake there means wrong money.

![Three wireframes: speak an entry, confirm the read-back, see the saved balance](wireframes.png)

## Roadmap

Two phases have shipped. The pilot has to pass its gate before growth work starts.

| Phase | What it delivers | Result or gate |
| --- | --- | --- |
| MVP (shipped, Nov 2026) | Credit and payments by voice, read-back, undo, ledger | Result: shortlisted for the India Runs on Voice finale |
| Finale release (shipped, Dec 2026) | Bills, stock, suppliers, GST invoices, cash drawer, offline notebook | Result: Grand Finalist; 9 of 10 tester requests shipped |
| Next: 10-shop pilot | Usage data, noise testing with real recordings, native-speaker checks for beta languages | Gate: 6 of 10 shops active in week 2, under 1% wrong amounts |
| Later: growth | Automatic reminders, GST filing support, paid plan | Gate: pilot shops agree to pay |

## Risks and open questions

- **Noise:** speech may fail in loud shops. The app asks again instead of guessing, and typing always works.
- **Internet:** speech needs a connection. Offline, entries can be typed and wait on the phone until it returns.
- **Languages:** Marathi, Bengali, Tamil, Telugu and Kannada are still in beta and need native speakers to test them.
- **Open:** which 10 shops will join, and in which city?
- **Open:** what will shopkeepers pay for: the ledger itself, or GST filing?
