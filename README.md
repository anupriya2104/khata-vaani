# खाता वाणी · Khata Vaani

**A voice-first udhaar (credit) ledger for kirana shops.** The shopkeeper speaks in Hindi, Hinglish, English, Marathi, Bengali or Tamil.
The app reads the entry back in the same language and saves it only after a spoken "haan".

> "Anup ko dedh sau ka udhaar" → *"Anup — ₹150 उधार। पहले ₹450 बाकी, अब ₹600 हो जाएगा। सही है?"* → "haan" → saved.

Built for **India Runs on Voice** (Scaler × Wispr Flow), Small business track.

**▶ Demo video:** https://youtu.be/i4tM-flPsFE · **Live app:** https://khata-vaani.onrender.com (free hosting: the first load can take about a minute; open it in Chrome and allow the microphone)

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

On first launch a picker asks for the shop's language: **Hindi, English, Marathi (beta), Bengali (beta) or Tamil (beta)**.
Telugu and Kannada are shown as "coming soon". Marathi and Bengali include their own spoken numbers (दीडशे / দেড়শো = 150,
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
| Second fresh round: 15 new phrases; 9 customers already had accounts and their names were in Wispr's dictionary | **13/15 fully correct**; customer 15/15; amount 15/15 
| Every miss in the first fresh round became a question or a visible read-back before saving. For example, Wispr heard "dedh hazaar" as "10,000", and the app read back ₹10,000 for the shopkeeper to reject. Nothing is saved without a spoken "haan".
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

## Project layout

```
app/
  main.py        FastAPI routes + serves the web app
  dialog.py      conversation state machine (confirm, correct, choose, new customer, overpay, undo, fix)
  nlu.py         rule-based understanding → strict JSON
  numbers.py     spoken-number parser (dedh sau, paune do kilo, irunooru…)
  lexicon.py     Hindi / English / Marathi / Bengali / Tamil word lists
  textnorm.py    Unicode normalisation, Devanagari/Tamil transliteration, phonetic name keys
  llm.py         optional LLM gap-filler with guard rails
  ledger.py      append-only SQLite ledger, demo seed
  replies.py     reply templates hi / en / mr / bn / ta (display + spoken)
  reminders.py   WhatsApp reminder drafts (wa.me)
  speech.py      Sarvam STT / TTS
static/          mobile web app (vanilla JS, no build step)
eval/            phrase sets, accuracy reports, Wispr Flow dictation test, speech test on recordings
tests/           pytest: numbers, ledger rules, dialogue flows
```

```bash
# Without Docker you need Python 3.10 or newer
pip install -r requirements.txt pytest && python -m pytest -q tests     # 32 tests
uvicorn app.main:app --port 3000 --reload                               # dev server without Docker
```

## Built by voice with Wispr Flow

We dictated prompts, docs and this README in Hinglish with Wispr Flow. In the app, Flow is the main input method:
dictate into the text box, the text is sent automatically, and the same parser, read-back and "haan" confirmation run.
Real Wispr transcripts shaped the parser: for example, Flow writes "do sau" as "200", so "paune 200" is read as ₹175, not ₹199.75.

## Limitations and next steps

- Tamil, Marathi and Bengali are beta: replies and screens are fully translated, and parsing covers common phrasing and
  numbers, but they have been tested only on typed sentences. They need native speakers and real recordings next.
- Single shop, no login, no offline mode yet. Reminders are sent by the shopkeeper; the WhatsApp Business API and SMS (DLT) are future work.
- Speech recognition (Wispr Flow, browser, or Sarvam) needs internet. A shopkeeper we visited asked for offline use; it is the first item on our roadmap.
- New customers take three extra steps (name, phone, nickname). Making this faster at a busy counter is next.

Team: Ctrl Alt Victory by Ajeet Kumar and Anu Priya.
