# खाता वाणी · Khata Vaani

**A voice-first udhaar (credit) ledger for kirana shops.** The shopkeeper speaks in English, Hindi, Hinglish, Marathi, Bengali or Tamil (screens also in Telugu and Kannada).
The app reads the entry back in the same language and saves it only after a spoken "haan".

> "Anup ko dedh sau ka udhaar" → *"Anup — ₹150 उधार। पहले ₹450 बाकी, अब ₹600 हो जाएगा। सही है?"* → "haan" → saved.

Built for **India Runs on Voice** (Scaler × Wispr Flow), Small business track.

**▶ Demo video:** https://youtu.be/i4tM-flPsFE · **Live app:** https://khata-vaani-finale.onrender.com (tap **Try demo**, no OTP needed; free hosting: the first load can take about a minute; open it in Chrome and allow the microphone)

<p align="center"><img src="docs/demo.gif" alt="Saying 'Ramesh ne 500 rupaye diye': the app reads it back, the shopkeeper says haan, and the balance updates" width="300"></p>

| Speak, hear it back, confirm | Customer accounts | Append-only ledger |
|---|---|---|
| ![Bolo tab: 'Anup ko dedh sau ka udhaar' read back as Anup ₹150, balance ₹450 to ₹600, with confirm buttons](docs/screen-bolo.png) | ![Khate tab: five customers with their balances](docs/screen-khate.png) | ![Bahi tab: entries newest first, marked as unchangeable](docs/screen-bahi.png) |

## Run it (one command, no keys needed)

```bash
docker compose up --build
# open http://localhost:3000 in Chrome, allow the microphone, tap the red mic
```

With no `.env` file the app still runs fully. Speech goes through the browser's own recognition (Chrome, hi-IN / en-IN / mr-IN / bn-IN / ta-IN),
understanding uses the built-in Hinglish parser, and server features show "key not set". To use Sarvam AI speech and an LLM,
copy `.env.example` to `.env` and add keys.

> The microphone works only on `localhost` or HTTPS (a browser rule). You can also type, or dictate into the text box with Wispr Flow:
> dictated text is sent automatically after about a second, so the shopkeeper does not need to click or press Enter.

## Choose the shop's language

On first launch a picker asks for the shop's language: **Hindi, English, Marathi (beta), Bengali (beta), Tamil (beta), Telugu (beta) or Kannada (beta)**.
Telugu and Kannada have full screens and replies; speech for them is heard as Hindi/Hinglish for now. Marathi and Bengali include their own spoken numbers (दीडशे / দেড়শো = 150,
अडीचशे / আড়াইশো = 250), case endings glued to names (अनुपला, অনুপকে, রমেশের), and "taka" for rupees in Bengali. The choice (changeable from the 🌐 button in the header) controls:

- the microphone: speech recognition listens in that language (hi-IN / en-IN / mr-IN / bn-IN / ta-IN; Hinglish words still work),
- every spoken and written reply: always in the chosen language, even if the shopkeeper mixes in another one,
- the voice: the read-back uses a voice for that language (Sarvam Bulbul, or the browser's voice for it). If the phone has no voice installed for that language, the app says how to add one instead of reading Tamil with an English voice,
- all screen text (tabs, buttons, prompts).

Reminder messages still go out in each **customer's** own language.

## What it does

| You say | What happens |
|---|---|
| `Anup ko dedh sau ka udhaar` / `अनूप को डेढ़ सौ उधार` / `Anup took 150 on credit` | Credit entry, read back, saved after "haan" |
| `Ramesh ne 500 diye` / `Lakshmi 200 kuduthaar` | Payment received; reply in the shop's chosen language |
| `paune do kilo cheeni, 85 rupaye udhaar` | Quantity 1.75 kg and amount ₹85 kept apart |
| `Anu ko 100 udhaar` (two customers called Anu) | "Which one: 1. Anu (tailor) ₹230, 2. Anu (mandir gali) ₹120?" |
| `nahi, 120` (during read-back) | Changes only the amount and reads the whole entry back again |
| `Kavya ko 300 udhaar` (new name) | Asks once for a phone number (checks 10 digits, 6-9), else a nickname, else marks the account "(naya)" |
| `Anup ne 1000 diye` (owes ₹450) | "Only ₹450 is due. Record the extra ₹550 as advance?" Never silently zeroes the balance |
| `pichla hata do` / `pichli entry galat thi, 140 karo` | Writes a reversing entry linked to the original; nothing is deleted |
| `Ramesh ne sab chukta kar diya` | Settles the exact balance, after confirmation |
| `Anu ka kitna baaki hai` / `aaj kitna udhaar baaki hai` | Spoken balance / day summary |
| `Lakshmi ko reminder bhejo` | Drafts a polite reminder in the customer's language and opens WhatsApp (wa.me) to send. Never auto-sends |
| Two unclear tries | "Aawaz saaf nahi aayi…", then a manual form opens |

### At the counter: bills and stock

| You say | What happens |
|---|---|
| `tata namak 2 packet 56, maggi 3 packet 42 aur cheeni 2 kilo 90` | One bill with three lines and a running total. The last price said for an item is saved, so next time `maggi 3 packet` fills the price itself; a new price updates it |
| `tata salt 1 kg 90 Rs` | Tata Salt 1 kg pack, ₹90 |
| `maggi 3 packet, 14 wala` | 3 × ₹14 = ₹42 |
| `amul doodh 2` / `cheeni 90 ka` | Price or weight missing: "Amul Taaza 2 packet — how much?" / "Cheeni ₹90 — how many kg?" (the weight is needed for stock) |
| `nahi, tata namak 56` | Same product again corrects that line: new price, count kept |
| `namak 2 packet` (two brands in stock) | "Which salt? 1. Annapurna Salt 1 kg, 2. Tata Salt 1 kg" |
| `maggi hatao` / `bill cancel` | Removes a line / drops the bill; nothing is saved |
| `bas` → `nakad` / `UPI` / `Anup ke khate mein` / `100 nakad, baaki Anu ke khate mein` | Cash, UPI, udhaar, or part payment. The udhaar part goes into the customer's khata. Read back, saved after "haan", with a WhatsApp bill to share |
| `tata namak 1 kilo 20 packet aaya` / `cheeni 50 kilo aaya` | Stock arrival, read back with the new count, saved after "haan" |
| `maggi kitni bachi` / `kya khatam ho raha hai` / `aaj kitni bikri hui` | Stock left / items running low / today's sales by cash, UPI and udhaar |
| `pichla hata do` (after a bill) | Cancels the whole bill: reversal entries, goods back in stock |
| `Anup ko 3 kilo chawal 200 ka udhaar` | Normal khata entry, and 3 kg chawal leaves stock |

The 📦 Stock tab lists every product with its stock (low items first), takes new products and stock arrivals by form
(brand, pack size, quantity, optional purchase cost; no selling price), lets the shopkeeper fix a count after checking the shelf, and shows
today's bills. Bills and stock moves are append-only like the ledger: a mistake is corrected with a reversing move.
Bill and stock replies are written in Hindi and English; Marathi falls back to Hindi, Tamil and Bengali to English for now.

### Suppliers, purchases and GST invoices

| You say / do | What happens |
|---|---|
| `Got 12 Maggi from Sharma Traders` / `Sharma se 12 maggi aaye` | Stock +12 and Sharma's due goes up, read back first |
| `Sharma ko 2000 diye` / `Sharma ka kitna dena hai?` | Supplier payment, or how much the shop owes the supplier |
| Purchase invoice (form) | Rate × quantity fills the total; stock and supplier dues update; stock is valued at weighted-average cost |
| `Make a bill for Ramesh` / `Ramesh ke naam pe bill banao` | A bill linked to the customer; a **PDF GST invoice** with the shop's GSTIN, total in words and a UPI QR |
| Shop setup | Optional GSTIN, checked by its check digit; bill numbers start at 1 for every shop |

### New customers in one step, and closing time

| You say | What happens |
|---|---|
| `Kavya mandir gali ko 300 udhaar` | "Kavya (mandir gali) (naya khata) — ₹300 udhaar. Sahi hai?" One read-back, no phone question at the counter |
| `Kavya school wali ko 200 udhaar` (a Kavya already exists) | "Kavya naam ka khata pehle se hai: 1. Kavya (mandir gali). Wahi hain ya nayi Kavya (school wali)?" |
| `Raju dhobi 98765 11111 ko 100 udhaar` | New khata with the number said in the same breath (checked against other customers' numbers) |
| `Kavya ka number 98765 43210` | Adds the number later, after a read-back. Customers without one show a "+ number jodein" tag in Khate |
| `dukaan band` / `aaj ka hisaab` / `kadai moodu` / `আজকের হিসাব` | Spoken summary: udhaar given, money received, sales by cash/UPI/udhaar, total due, the 3 customers owing longest (oldest unpaid udhaar, first in first out), low stock, open customer questions. Then "Kal in 3 ko yaad dilaun?" prepares their reminders; "mujhe WhatsApp karo" sends the summary to the shop's own number |
| `Anup ka hisaab` | Anup's balance |

### Galla match: does the cash drawer add up?

| You say | What happens |
|---|---|
| `galle mein 2000 se shuru` (morning) | Opening cash noted |
| `chai ka kharcha 150` / `bijli ka bill 1200 upi se bhara` / `kiraya 5000 diya` | Shop expense, read back, saved after "haan" (cash unless UPI is said). `pichla hata do` cancels it with a reversal |
| `galle mein 4350 hai` (evening) | "Hona chahiye ₹4,500, galle mein ₹4,350 — ₹150 kam hai" with the sum (morning + cash sales + udhaar paid in cash − cash expenses) and a hint. Say the forgotten expense and the drawer is checked again |

Udhaar paid by UPI ("Lakshmi ne 50 UPI se diye") and UPI expenses are kept out of the drawer. The Bahi tab shows the
day's galla card and expenses; the "dukaan band" summary adds expenses and the drawer result.

### PIN lock and installable app

- **Closing time:** the shopkeeper says "dukaan band". The app shows the day's summary and every entry of the day
  (udhaar, payments, cash sales, expenses), and offers to remind the oldest dues. Saying "okay" closes the shop: with a
  PIN the app locks (the lock survives restarts; next morning the PIN opens it), without a PIN this phone is logged out
  and needs the OTP again. "Nahi" keeps the shop open. The app does not lock while the shopkeeper is working.
- **PIN lock:** Settings → 🔒 PIN lock. A 4-digit PIN locks the app at closing time and on "Lock now". An extra
  lock after 5/15/30 minutes without use is optional (Settings, off by default; server default `PIN_LOCK_MINUTES`).
  It is checked on the server: while locked, every khata API answers 423.
  Easy PINs (1111, 1234, 9876) are refused; PINs are stored as salted PBKDF2 hashes. 5 wrong PINs: wait 5 minutes;
  10: the phone is logged out and needs the OTP again. Forgot the PIN: log in again with OTP, then set a new PIN within
  10 minutes. In the shared demo shop a PIN belongs to one browser only, so one visitor cannot lock out the others.
- **Installable:** "Add to home screen" (Settings, or the browser menu) installs Khata Vaani like an app, with its own
  icon and no browser bar. Long-press the icon for shortcuts: **बोलो** opens straight to the mic, **दुकान बंद** gives
  the day's summary. The service worker never caches ledger data; balances always come live from the server.

### The customer's own hisaab: receipts and "sahi hai / galat hai"

Disputes ("maine itna nahi liya tha") are the biggest pain of a paper khata, because only the shopkeeper can see it.

1. After a khata entry is saved, the app asks: "Anup ko WhatsApp par raseed bhejun?" Saying "haan bhejo" (or tapping
   the button) prepares a receipt in the customer's language: the entry, the new balance and a link. The shopkeeper
   presses Send in WhatsApp. Saying anything else, or nothing, skips it. The question can be turned off in Settings.
2. The link opens a page just for that customer, with no login: the shop's name, their first name, their balance,
   a UPI pay button, and their last 20 entries (bill items included). Each entry has **Sahi hai** and **Galat hai**
   (with an optional line).
3. "Galat hai" changes nothing in the ledger. The Khate tab shows a red badge and the question, and the shopkeeper
   chooses: keep the entry, cancel it, or write the correct amount (a reversal plus a new entry). The customer's page
   then shows that the shop checked it.

Privacy and safety: links are long random tokens, one per customer; the page shows no phone numbers and no other
customer, is not indexed or cached, and escapes everything the customer types. A link only reaches that customer's
own, not-cancelled entries; answers are limited per entry and per day. The shopkeeper can turn a link off; turning it
on again makes a new address. Feedback and resolutions are append-only rows, like the ledger.

## How it works

```
mic ─► STT (Sarvam Saaras, or browser) ─► rule parser (numbers, names, intent) ─► optional LLM gap-filler
    ─► dialogue engine (ask one question / read back / confirm) ─► append-only SQLite ledger
    ─► reply templates (hi / en / mr / bn / ta) ─► TTS (Sarvam Bulbul, or browser voice)
```

**Design choices that matter for a money ledger**

- **Nothing is saved without a confirmed read-back.** Confidence below 0.7, or a missing customer, amount or type, leads to one specific question.
- **The LLM cannot invent money.** An amount from the LLM is accepted only if the rule parser also heard that number. Otherwise the app asks.
- **Replies are templates, not generated text**, so the amount read back is exactly what will be saved.
- **Append-only ledger, enforced by the database.** SQLite triggers reject every `UPDATE` and `DELETE` on entries. Balances are computed (credit_given +, credit_received −, sale 0). Undo and corrections add reversal rows.
- **Customers have internal IDs.** Phone numbers are optional contact details (families share phones), and a shared phone prompts "Is this the same customer?". Names are never merged by similarity alone.
- **Gender-neutral, respectful wording** ("aap" form). Gender is never guessed from a name.

**Spoken Indian numbers handled:** digits, ₹1,500, Hindi 1–99 in Roman and Devanagari, sau / hazaar / lakh, dedh (1.5), dhai (2.5),
sava (+¼), saade (+½), paune (−¼), aadha, English words, Tamil (nooru, irunooru, aayiram…), and phone numbers spoken in groups.
"likh do" is not read as 2.

## Accuracy (text understanding, no API keys)

```bash
python -m eval.run_eval --heldout   # 30 phrases written separately from tuning
python -m eval.run_eval             # 72-phrase development set (incl. Marathi, Bengali)
```

| Set | Fully correct |
|---|---|
| Held-out, first run | 29/30 (one miss, "mil gaye", fixed afterwards) |
| Development (tuned on) | 72/72. Not a fair measure |

These numbers are on typed transcripts. Real speech was tested with Wispr Flow dictation (`eval/run_wispr_eval.py`):

| Real-speech test (Wispr Flow dictation, Hinglish / Hindi / English) | Result |
|---|---|
| Fresh round: 10 unseen phrases, never tuned on | **6/10 fully correct** on the first try; **amount correct 9/10** |
| Earlier round: 20 phrases, used to find and fix misses | 60% → 90% after fixes (tuned on, so not a fair measure on its own) |
| Second fresh round: 15 new phrases; 9 customers already had accounts and their names were in Wispr's dictionary | **13/15 fully correct**; customer 15/15; amount 15/15 |

Every miss in the first fresh round became a question or a visible read-back before saving. For example, Wispr heard "dedh hazaar" as "10,000", and the app read back ₹10,000 for the shopkeeper to reject. Nothing is saved without a spoken "haan".
Reports: `eval/REPORT_wispr_final.md`, `eval/REPORT_wispr_round2.md`, `eval/REPORT_wispr_round3.md`. Recorded-audio testing with Sarvam STT
(`eval/run_stt_eval.py`) has not been run yet.

## Configuration (`.env.example`)

| Variable | Purpose | Without it |
|---|---|---|
| `SARVAM_API_KEY` | Server STT (`saaras:v3`) and TTS (`bulbul:v3`) | Browser speech recognition and voices |
| `SARVAM_STT_MODEL`, `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER` | Model versions (change without code) | Defaults |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any OpenAI-compatible chat API (Sarvam, Gemini, Groq, OpenAI) | Rule parser only |
| `SHOP_NAME` | Name used in reminders | "Apna Kirana Store" |
| `DEMO_MODE` | Seeds 5 demo customers and shows a reset button | `true` |
| `OTP_MODE` | `demo` (code shown on screen) or `firebase` (real SMS) | Firebase if its keys are set, else demo |
| `FIREBASE_PROJECT_ID`, `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN` | Firebase phone auth for real OTP SMS | Demo OTP |
| `APP_SECRET` | Hashes OTPs and session tokens | Random secret kept in the database |
| `PUBLIC_BASE_URL` | Address used in pay links (set to your Render URL) | Taken from the request |
| `DATABASE_URL` | PostgreSQL (e.g. Neon): data survives restarts and redeploys | SQLite file at `DB_PATH` |

## Database

SQLite on a laptop; PostgreSQL in production. Set `DATABASE_URL` (a free Neon database works) and the
app creates its tables, append-only triggers and the demo shop on first start. The same append-only rules
hold in both: entries, bills, stock moves and promises can never be updated or deleted, even with SQL typed
by hand; corrections are reversal entries. The whole test suite runs on both:
`TEST_DATABASE_URL=postgresql://.../kvtest python -m pytest -q tests` (an empty database made only for
tests). The tests ignore `DATABASE_URL`, so they can never wipe the live shops.

## Login and accounts

- Sign in with a mobile number and a 6-digit OTP. A new number goes to shop setup: owner name, shop name,
  app language, UPI ID (with a live QR preview the shopkeeper scans to confirm), and optional city and email.
  Everything except city and email is required and checked on the browser and on the server.
- Many shops on one server: every customer and entry belongs to a shop, and one shop can never see another's data.
- "Demo shop" button opens the seeded demo without an OTP; reset works only on the demo shop.
- Reminders carry the shop's UPI ID and a pay link (`/pay/<token>`): a public page with the amount, a UPI QR and an
  "open UPI app" button. On Android, "QR के साथ भेजें" shares the QR image and message through the share sheet (WhatsApp);
  elsewhere it falls back to a WhatsApp message with the pay link.
- OTP: demo mode shows the code on screen and limits sends (30 s apart, 5 per hour) and tries (5). Because the code
  is shown, demo mode lets an existing shop log in only from the browser that created it; use Firebase for real shops.
  Old pay links always ask for the amount due now, and show "nothing due" once the khata is settled. For real SMS, create a
  Firebase project, turn on Phone sign-in, add your Render domain and `localhost` to Authorized domains, and set the
  Firebase variables.

## Project layout

```
app/
  main.py        FastAPI routes + serves the web app
  dialog.py      conversation state machine (confirm, correct, choose, new customer, overpay, undo, fix, bill, stock)
  nlu.py         rule-based understanding → strict JSON
  numbers.py     spoken-number parser (dedh sau, paune do kilo, irunooru…)
  lexicon.py     Hindi / English / Marathi / Bengali / Tamil word lists
  textnorm.py    Unicode normalisation, Devanagari/Tamil transliteration, phonetic name keys
  llm.py         optional LLM gap-filler with guard rails
  ledger.py      append-only ledger, products, stock moves, bills, demo seed
  db.py          SQLite or PostgreSQL (DATABASE_URL): same SQL, append-only triggers on both
  guard.py       unusual-amount guard (usual range per customer / price per unit)
  vaada.py       promises to pay; kept / missed worked out from the ledger
  dates.py       spoken due dates in five languages
  accounts.py    login: OTP (demo / Firebase), shops, sessions, UPI QR, pay links
  hisaab.py      customer's own hisaab link, WhatsApp receipts, "sahi / galat" answers and questions
  closing.py     "dukaan band": the day's summary, oldest dues, reminders for tomorrow
  pinlock.py     4-digit PIN lock, checked on the server
  galla.py       cash drawer: opening, expenses, evening count
  billing.py     counter speech: bill lines, brands and pack sizes, stock arriving, stock questions
  replies.py     reply templates hi / en / mr / bn / ta (display + spoken)
  reminders.py   WhatsApp reminder drafts (wa.me)
  speech.py      Sarvam STT / TTS
static/          mobile web app (vanilla JS, no build step)
eval/            phrase sets, accuracy reports, Wispr Flow dictation test, speech test on recordings
tests/           pytest: numbers, ledger rules, dialogue flows, accounts, shop isolation, billing and stock, hisaab links, closing summary, PIN lock, galla
```

```bash
# Without Docker you need Python 3.10 or newer
pip install -r requirements.txt pytest && python -m pytest -q tests     # all tests on a throw-away SQLite file (never your real database)
uvicorn app.main:app --port 3000 --reload                               # dev server without Docker
```

## Built by voice with Wispr Flow

We dictated prompts, docs and this README in Hinglish with Wispr Flow. In the app, Flow is the main input method:
dictate into the text box, the text is sent automatically, and the same parser, read-back and "haan" confirmation run.
Real Wispr transcripts shaped the parser: for example, Flow writes "do sau" as "200", so "paune 200" is read as ₹175, not ₹199.75.

## Limitations and next steps

- Tamil, Marathi and Bengali are beta: replies and screens are fully translated, and parsing covers common phrasing and
  numbers, but they have been tested only on typed sentences. They need native speakers and real recordings next.
- Offline notebook: with no network, typed entries wait on the phone and are confirmed one by one when it returns. A UPI ID cannot be checked with a bank without a payment provider, so the shopkeeper confirms it by scanning the QR. Reminders are sent by the shopkeeper; the WhatsApp Business API and SMS (DLT) are future work.
- Speech recognition (Wispr Flow, browser, or Sarvam) needs internet; offline, the shopkeeper types into the notebook instead.
- Real SMS OTP needs Firebase's paid plan; the demo uses on-screen OTP or **Try demo**.
- New customers take three extra steps (name, phone, nickname). Making this faster at a busy counter is next.

Team Ctrl Alt Victory: Ajeet Kumar and Anu Priya.
