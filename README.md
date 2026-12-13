# Khata Vaani

**A voice-first shop assistant for India's kirana stores.** The shopkeeper just talks, and the books write themselves:
credit, bills, stock, suppliers, GST invoices, expenses, the cash drawer and the day's close, all by voice.

It understands **English, Hindi, Hinglish, Marathi, Bengali and Tamil** (screens and replies also in Telugu and Kannada).
Every entry is read back with the old and new balance, and nothing is saved until the shopkeeper says "yes".

> "Anup took 150 on credit" → *"Anup: ₹150 on credit. Balance goes from ₹450 to ₹600. Correct?"* → "yes" → saved.
>
> The same works in Hinglish ("Anup ko dedh sau udhaar") or Hindi ("अनूप को डेढ़ सौ उधार"); the reply comes in the shop's language.

Built for **India Runs on Voice** (Scaler × Wispr Flow), Small business track, by team **Ctrl Alt Victory: Ajeet Kumar and Anu Priya**.

**Live app:** https://khata-vaani-finale.onrender.com. Tap **Try demo** (no OTP needed), allow the microphone, and speak. Free hosting, so the first load can take about a minute.
**Demo video (earlier version):** https://youtu.be/i4tM-flPsFE

<p align="center"><img src="docs/demo.gif" alt="Saying a payment: the app reads it back, the shopkeeper confirms, and the balance updates" width="300"></p>

| Speak, hear it back, confirm | Customer accounts | Append-only ledger |
|---|---|---|
| ![Talk tab: a credit entry read back with the old and new balance and confirm buttons](docs/screen-bolo.png) | ![Customers tab: customers with their balances](docs/screen-khate.png) | ![Ledger tab: entries newest first, marked as unchangeable](docs/screen-bahi.png) |

## The problem

India has about 13 million kirana stores, and only about 1 in 10 is digitised. Most still keep credit in a paper notebook.
Each credit sale is written later, with hands full and a queue waiting, so entries go missing and money is never asked for.
Ledger apps exist, but they need typing, and typing is exactly what a shopkeeper serving customers cannot do.
Voice is the only input that works while you serve.

## What it does

Every example below is in English; the Hinglish, Hindi, Marathi, Bengali and Tamil forms work the same way.

### Credit and payments

| You say | What happens |
|---|---|
| `Ramesh took 50 on credit` | Read back: "₹50 on credit. Balance goes from ₹900 to ₹950. Correct?" Saved after "yes" |
| `No, 250` (during the read-back) | Changes only the amount and reads the whole entry back again |
| `Ramesh paid 500` | Payment received, read back with the new balance |
| `Anu tailor 50, Ramesh 100` | Several entries in one sentence, one read-back, one "yes" |
| `Anu took 100 on credit` (two customers called Anu) | "There are 2 accounts with this name: 1. Anu (tailor), ₹230; 2. the other Anu, ₹120. Which one?" |
| `Kavya temple lane took 300 on credit` (new name) | Opens a new account in the same breath; a phone number can be added later |
| `Anup paid 1000` (owes ₹450) | "Only ₹450 is due. Record the extra ₹550 as advance?" Never silently zeroes a balance |
| `Undo the last entry` | Cancels the last entry or bill with a reversing entry linked to the original; goods go back to stock; nothing is deleted |
| `How much does Ramesh owe?` / `How much credit is pending?` | Spoken balance, or the shop's total due with the highest debtor |
| `Ramesh will pay on the 15th` | Records a promise to pay; kept or missed is worked out from real payments |
| `Ramesh limit 1000` | A credit limit; crossing it gives a warning on the read-back |
| `Send a reminder to Lakshmi` | A polite WhatsApp reminder in the **customer's** language, with the shop's UPI QR and a pay link. The shopkeeper presses Send; nothing goes out by itself |
| An unusually large amount | "This looks high for Ramesh. Correct?" The app learns each customer's usual range |
| Paste a bank/UPI "credited" SMS | Becomes a "payment received" entry for the matching customer, after the read-back |

### Bills and stock

| You say | What happens |
|---|---|
| `Make a bill for Ramesh` | Starts a bill for that customer |
| `Maggi 3 packets 42, Tata salt 2 packets 56` | Two lines and a running total. "done" → cash, UPI, credit or part payment |
| `Maggi 3 packets` (price said before) | The last price is saved and fills itself; saying a new price updates it |
| Questions during a bill (`how much does Ramesh owe?`) | Answered without losing the bill |
| `How many Maggi are left?` / `What is running low?` | Stock left, and items to reorder |
| `What should I buy tomorrow?` | A shopping list for the wholesaler from the last 7 days of sales and what is left |
| `Who took the most credit this week?` | Plain-language questions about the shop: totals, one customer, rankings, by week or month |
| Every bill | A **PDF GST invoice**: shop details with GSTIN, bill number, items, total in words, payment, and a UPI QR for anything left due |

### Suppliers and purchases

| You say / do | What happens |
|---|---|
| `Got 12 Maggi from Sharma Traders` | Stock +12, then "How much is the bill?"; the supplier's due is updated |
| `How much do I owe Sharma Traders?` | "You owe Sharma Traders ₹2,200, due by Wed 16 Dec." |
| Purchase invoice (form) | Rate × quantity fills the total; stock and supplier dues update; stock is valued at weighted-average cost |

### Cash drawer, expenses and closing time

| You say | What happens |
|---|---|
| `Opening cash 2000` | Morning cash noted |
| `Expense 100 for tea` / `Electricity bill 1200 by UPI` | Shop expense, read back, saved after "yes" |
| `Cash in drawer 4350` (evening) | "Should be ₹4,500, drawer has ₹4,350: ₹150 short", with the sum shown |
| `Close the shop` | The day's summary: sales by cash, UPI and credit, money collected, expenses, total due, who has owed longest, low stock. Offers tomorrow's reminders and sends the summary to the owner's WhatsApp. "okay" closes and locks the shop |

### Moving around by voice

`Open stock`, `Show suppliers`, `Open Ramesh's account`, `Go home`, `What can you do?`: the shopkeeper never hunts for a button.
In hands-free mode, the app acts only on sentences that start with the wake word **"Khata Vaani"**, so customers talking nearby are ignored.

### The customer's side

After an entry is saved, the app offers a WhatsApp receipt in the customer's language. The link opens a private page just for that customer:
their balance, a UPI pay button and their last 20 entries, each with a **right** / **wrong** button in their language. "Wrong" changes nothing in the ledger;
it shows the shopkeeper a question, who keeps, cancels or corrects the entry. Links are long random tokens, show no phone numbers, and can be turned off.

### Shop setup, login and safety

- Sign in with a mobile number and OTP (Firebase phone auth, or an on-screen demo OTP). **Try demo** opens a seeded demo shop with no OTP.
- Shop setup: owner, shop name, language, UPI ID (with a live QR preview), optional **GSTIN checked by its check digit**, city and email.
- Many shops on one server; one shop can never see another's data. Bill numbers start at 1 for every shop.
- 4-digit PIN lock at closing time, checked on the server; easy PINs refused; PINs stored as salted hashes.
- **Offline notebook:** with no network, typed entries wait on the phone and are confirmed one by one when it returns.
- Installable on Android (an Android app wrapper, or "Add to home screen"), light and dark themes.

## How it works

```
mic ─► speech to text (phone's own recognition, Sarvam Saaras, or Wispr Flow dictation)
    ─► fix-up layer for common mishearings ("U.P.I." → UPI, number words → amounts)
    ─► rule parser: our own Indian-number parser, names, intent, items, dates
    ─► AI second look (Gemini, optional) only when the rules are unsure
    ─► dialogue engine: ask one question / read back / confirm
    ─► append-only ledger (SQLite or PostgreSQL)
    ─► reply templates in 8 languages ─► text to speech (Sarvam Bulbul, or the phone's voice)
```

**Design choices that matter for money**

- **Nothing is saved without a confirmed read-back.** A missing customer, amount or type leads to one specific question.
- **The AI cannot invent money.** An amount from the AI is accepted only if the rule parser also heard that number; otherwise the app asks.
- **Replies are templates, not generated text**, so the amount read back is exactly what will be saved.
- **Append-only ledger, enforced by the database.** Triggers reject every update and delete on entries, bills, stock moves and promises. Balances are computed, corrections are reversal rows.
- **It costs ₹0 per sentence by default.** The rules understand most sentences with no API call; paid speech and AI are optional add-ons with fallbacks.
- **Customers have internal IDs.** Phone numbers are optional (families share phones), and names are never merged by similarity alone.
- **Respectful, gender-neutral wording.** Gender is never guessed from a name.

**Spoken Indian numbers:** digits, ₹1,500, English and Hindi number words, sau / hazaar / lakh, dedh (1.5), dhai (2.5), sava (+¼), saade (+½), paune (−¼), aadha,
Marathi and Bengali forms (दीडशे / দেড়শো = 150), Tamil (nooru, irunooru, aayiram…), and phone numbers spoken in groups.

## Accuracy and tests

```bash
python -m pytest -q tests           # 1,400+ automated tests (also run on PostgreSQL)
python -m eval.run_eval --heldout   # 30 phrases written separately from tuning
python -m eval.run_eval             # 72-phrase development set
```

| Test | Result |
|---|---|
| Held-out phrases, first run | 29/30 fully correct (the one miss was fixed afterwards) |
| Development set (tuned on, so not a fair measure) | 72/72 |
| Fresh Wispr Flow dictation, 15 new phrases | 13/15 fully correct; customer 15/15; amount 15/15 |
| Fresh Wispr Flow dictation, 10 unseen phrases (earlier round) | 6/10 fully correct; amount 9/10 |

Every miss became a question or a visible read-back before saving; for example, "dedh hazaar" heard as "10,000" was read back as ₹10,000 for the shopkeeper to reject.
Reports are in `eval/`.

## Run it

```bash
docker compose up --build
# open http://localhost:3000 in Chrome, allow the microphone, tap the mic
```

Or without Docker (Python 3.10+):

```bash
pip install -r requirements.txt pytest
uvicorn app.main:app --port 3000 --reload
```

With no `.env` the app runs fully: the phone's own speech recognition and voice, and the built-in rule parser.
The microphone works only on `localhost` or HTTPS (a browser rule). You can also type, or dictate with Wispr Flow: dictated text is sent automatically.

### Configuration (`.env.example`)

| Variable | Purpose | Without it |
|---|---|---|
| `SARVAM_API_KEY` | Server speech to text (`saaras`) and text to speech (`bulbul`) | Phone's own recognition and voices |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any OpenAI-compatible AI (Gemini, Sarvam, Groq, OpenAI) for the second look | Rule parser only |
| `OTP_MODE` | `demo` (code shown on screen) or `firebase` (real SMS) | Firebase if its keys are set, else demo |
| `FIREBASE_PROJECT_ID`, `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN` | Firebase phone auth | Demo OTP |
| `DATABASE_URL` | PostgreSQL (e.g. Neon) so data survives redeploys | SQLite file at `DB_PATH` |
| `PUBLIC_BASE_URL` | Address used in pay and invoice links | Taken from the request |
| `APP_SECRET` | Hashes OTPs, sessions and link signatures | Random secret kept in the database |
| `DEMO_MODE` | Seeds the demo shop and shows a reset button | `true` |

## Project layout

```
app/
  main.py        FastAPI routes + serves the web app
  dialog.py      conversation engine (confirm, correct, choose, new customer, bills, suppliers, expenses…)
  nlu.py         rule-based understanding → strict structure
  numbers.py     spoken-number parser          lexicon.py   word lists and mishearing fixes
  understand.py  AI second look, with guard rails   llm.py   OpenAI-compatible client
  multi.py       several entries in one sentence     navigate.py   moving around by voice
  ledger.py      append-only ledger, products, stock, bills   db.py   SQLite or PostgreSQL
  billing.py     bill lines, saved prices, stock in and stock questions
  supplier.py    supplier dues and goods in      kharid.py   tomorrow's shopping list
  invoice.py     PDF GST invoice                 poochho.py  questions about the shop
  galla.py       cash drawer and expenses        closing.py  the day's close
  vaada.py       promises to pay                 limits.py   credit limits, age of dues
  guard.py       unusual-amount guard            upi_sms.py  bank/UPI SMS → payment entry
  hisaab.py      customer's own page and receipts   reminders.py   WhatsApp reminders
  accounts.py    OTP, shops, GSTIN, UPI QR, pay links   pinlock.py   PIN lock
  replies.py     reply templates in every language      speech.py   Sarvam speech
static/          mobile web app (vanilla JS, no build step), offline notebook, light/dark themes
eval/            phrase sets, accuracy reports, Wispr Flow dictation tests
tests/           pytest suite, runs on SQLite and PostgreSQL
```

## Built by voice with Wispr Flow

We dictated prompts, docs and this README with Wispr Flow. In the app, Flow is a first-class input: dictate into the text box,
the text is sent automatically, and the same parser, read-back and confirmation run. Real Wispr transcripts shaped the parser;
for example, Flow writes "do sau" as "200", so "paune 200" is read as ₹175.

## Shaped by real users

A business owner tested the app and sent 10 requests; we shipped 9 the same day: GSTIN at sign-up, PDF invoices, per-shop bill numbers,
saved prices, purchase invoices, stock value at average cost, rate × quantity totals, editing stock, and a Home button.
The 10th, filling shop details from the GST portal, needs a captcha, so we check the GSTIN's check digit instead.

## Limitations and next steps

- Tamil, Marathi, Bengali, Telugu and Kannada are beta: tested on typed sentences; they need native speakers and real recordings next.
  Telugu and Kannada speech is heard as Hindi/Hinglish for now.
- Speech recognition needs internet; offline, the shopkeeper types into the notebook instead.
- Real SMS OTP needs Firebase's paid plan; the demo uses an on-screen OTP or **Try demo**.
- Reminders are sent by the shopkeeper; the WhatsApp Business API and SMS (DLT) are future work.
- Next: a 10-shop pilot to measure week-2 retention, accuracy in loud shops, and what shopkeepers will pay for GST filing.

## Team

**Ctrl Alt Victory**: Ajeet Kumar and Anu Priya.
