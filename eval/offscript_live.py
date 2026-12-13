"""Live check of the AI's second look with YOUR AI key (Gemini / Sarvam), on a throw-away demo shop.

Never touches a real database: DATABASE_URL is ignored and a temporary SQLite file is used.
Run (PowerShell), typing your own key; never paste it anywhere else:

    $env:LLM_API_KEY = "<your key>"
    $env:LLM_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
    $env:LLM_MODEL = "gemini-3.5-flash-lite"
    python -m eval.offscript_live

Each line: what was said -> what the app answered, and how long it took. 'OK' / 'CHECK' is a rough
automatic look (does the answer contain what it should); read the lines marked CHECK yourself.
"""
import os
import sys
import tempfile
import time

os.environ.pop("DATABASE_URL", None)
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="kv-live-"), "live.db")
os.environ.update(DEMO_MODE="true", OTP_MODE="demo", DEMO_PER_VISITOR="false")
sys.path.insert(0, os.getcwd())

from app import dialog, ledger, llm, understand  # noqa: E402

# (conversation, what the last answer should contain - any of these words)
CASES = [
    (["अनु को तीन सौ रुपया उधार और उसने पाँच सौ रुपया पहले लिया था", "Anu Taylor"], ["₹300", "₹500", "tailor"]),
    (["वो जो चाय वाला रमेश है ना उसको 80 रुपये लिख दो"], ["Ramesh", "₹80"]),
    (["रमेश को 100 उधार और उसने 50 वापस भी दिए"], ["₹100", "₹50"]),
    (["सुरेश जी आए थे दो किलो चीनी ले गए पैसे बाद में देंगे"], ["सुरेश"]),
    (["रमेश भाई बोले कि बाकी के 300 वो अगले हफ्ते पक्का दे जाएंगे"], ["वादा", "₹300"]),
    (["सीता दीदी ने कल वाले 150 लौटा दिए"], ["₹150"]),
    (["आज रमेश आया था उसने 200 का सामान लिया और 100 नकद दिए"], ["₹200", "₹100"]),
    (["चाय वाले भैया पर अपना कितना निकलता है"], ["Ramesh", "₹"]),
    (["आज दुकान में कितना उधार गया भाई"], ["₹", "उधार"]),
    (["सबसे ज्यादा पैसा किसके ऊपर बाकी है"], ["₹"]),
    (["तुम कौन हो"], []),
    (["यह ऐप कैसे काम करता है"], []),
    (["आज मौसम कैसा है"], []),
    (["मेरे को समझ नहीं आ रहा क्या बोलूं"], []),
    (["नमस्ते भैया कैसे हो"], []),
    (["रमेश को 50 उधार", "जी बिल्कुल वैसा ही करो जैसा बोला"], ["सेव"]),
    (["रमेश को 50 उधार", "अरे नहीं नहीं ये गलत हो गया छोड़ दो इसे"], ["रद्द"]),
    (["रमेश को 50 उधार", "ये ऐप किसने बनाया है"], ["Ramesh"]),
    (["Ramesh came today, he took goods worth 120 and paid 40"], ["₹120", "₹40"]),
    (["that tea stall guy Ramesh, write 60 on his account"], ["Ramesh", "₹60"]),
    (["how much money is stuck with customers overall"], ["₹"]),
    (["what can you do"], []),
    (["रमेशने आज 200 दिले आणि उरलेले 300 पुढच्या आठवड्यात देईल"], ["₹200", "₹300"]),
    (["রমেশ আজ এসে 100 টাকা দিয়ে গেল আর 50 টাকার জিনিস নিল"], ["₹100", "₹50"]),
    (["ரமேஷ் இன்னைக்கு வந்து 100 கொடுத்தார், 50 க்கு சாமான் வாங்கினார்"], ["₹100", "₹50"]),
]


def main():
    if not llm.enabled():
        print("LLM_API_KEY is not set: set it in this window first (see the top of this file).")
        return
    print(f"AI: {llm.config()['model']} at {llm.config()['base']}\n")
    ok = 0
    pause = float(os.environ.get("LIVE_PAUSE", "5"))    # the free Gemini tier allows a few calls a minute
    for convo, want in CASES:
        time.sleep(pause)
        ledger.reset_demo()
        dialog.reset_sessions()
        lang = "en" if convo[0][:1].isascii() else ("mr" if "आणि" in convo[0] else
                                                    "bn" if "রমেশ" in convo[0] else "ta" if "ரமேஷ்" in convo[0] else "hi")
        for said in convo:
            t0 = time.time()
            r = dialog.handle("live", said, lang, lang)
            ms = int((time.time() - t0) * 1000)
            print(f"> {said}\n    [{r['state']}, {ms} ms] {r['reply']['text'][:220]}")
            if understand.LAST:
                for k in ("model", "error", "raw", "used", "why"):
                    if understand.LAST.get(k):
                        print(f"      AI {k}: " + " ".join(str(understand.LAST[k]).split())[:300])
                understand.LAST.clear()
        text = r["reply"]["text"]
        good = all(w in text for w in want) if want else "साफ़ नहीं" not in text and "again" not in text.lower()
        ok += good
        print("    " + ("OK" if good else "CHECK") + "\n")
    print(f"{ok}/{len(CASES)} look right")


if __name__ == "__main__":
    main()
