"""'Dukaan band': the day's hisaab at closing time, spoken in the shop's language.

It only reads the ledger, bills and stock; nothing is written. It says what came in and went out today,
who has owed the longest, what is running low and whether any customer has raised a question, then offers
to prepare tomorrow's reminders and to send the summary to the shopkeeper's own WhatsApp as a daily record.
"""
from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote

from . import accounts, galla, hisaab, ledger
from .dates import today_ist
from . import lexicon as L
from .replies import money, qty_text
from .textnorm import normalize

SHOP_WORDS = L._n(["dukaan", "dukan", "dukaan", "shop", "store", "दुकान", "दूकान", "kadai", "கடை", "দোকান"])
CLOSE_WORDS = L._n(["band", "bandh", "close", "closing", "closed", "बंद", "moodu", "mooduren", "மூடு", "மூடுறேன்",
                    "বন্ধ"])
DAY_WORDS = L._n(["aaj", "aj", "today", "din", "आज", "दिन", "आजचा", "आजचे", "இன்று", "இன்னைக்கு", "আজ", "আজকের"])
HISAAB_WORDS = L._n(["hisaab", "hisab", "hishab", "summary", "हिसाब", "हिशोब", "हिशेब", "kanakku", "கணக்கு", "হিসাব",
                     "হিসেব", "report", "रिपोर्ट"])
SELF_WORDS = L._n(["mujhe", "mujhko", "मुझे", "मला", "எனக்கு", "আমাকে", "me", "myself"])


def is_close_request(text: str) -> bool:
    """'dukaan band', 'aaj ka hisaab', 'kadai moodu', 'আজকের হিসাব' ..."""
    s = set(normalize(text).split())
    return bool((s & SHOP_WORDS and s & CLOSE_WORDS) or (s & DAY_WORDS and s & HISAAB_WORDS)
                or {"day", "close"} <= s or {"closing"} <= s)


def wants_self_whatsapp(text: str) -> bool:
    s = set(normalize(text).split())
    return bool(s & SELF_WORDS) and bool(s & L._n(["whatsapp", "bhejo", "bhej", "send", "karo", "भेजो", "भेज",
                                                    "करो", "पाठवा", "அனுப்பு", "পাঠাও"]))


def oldest_unpaid_days(cid: int, today: date | None = None) -> int:
    """Age of the oldest udhaar not yet covered by payments (first in, first out)."""
    rows = ledger._all("""SELECT type, effect_paise, created_at FROM entries WHERE shop_id = ? AND customer_id = ?
                          AND effect_paise != 0 ORDER BY id""", (ledger.shop_id(), cid))
    paid = -sum(r["effect_paise"] for r in rows if r["effect_paise"] < 0)
    run = 0
    for r in rows:
        if r["effect_paise"] > 0:
            run += r["effect_paise"]
            if run > paid:
                d = datetime.fromisoformat(r["created_at"]).date()
                return max(((today or today_ist()) - d).days, 0)
    return 0


def day_summary() -> dict:
    s = ledger.summary()
    sales = ledger.sales_today()
    owing = [c for c in ledger.list_customers() if c["balance"] > 0]
    for c in owing:
        c["days"] = oldest_unpaid_days(c["id"])
    overdue = sorted(owing, key=lambda c: (-c["days"], -c["balance"]))[:3]
    low = [p for p in ledger.list_products() if p["low"]]
    out = {
        "date": today_ist().isoformat(), "entries": s["today_entries"], "given": s["today_given"],
        "received": s["today_received"], "sales": sales, "total_outstanding": s["total_outstanding"],
        "customers_owing": s["customers_owing"],
        "overdue": [{"id": c["id"], "label": c["label"], "balance": c["balance"], "days": c["days"]} for c in overdue],
        "low_stock": [{"id": p["id"], "label": p["label"], "stock": p["stock"], "unit": p["unit"]} for p in low],
        "questions": len(hisaab.open_questions()),
        "galla": {k: v for k, v in galla.today().items() if k != "expenses"},
    }
    tx = transactions()
    out["transactions"] = tx
    out["totals"] = totals(tx, s, out["galla"])
    out["entries"] = out["totals"]["count"]
    return out


TEXT = {
    "hi": dict(exp="खर्च {t}।", gexp="गल्ले में होना चाहिए {e}।", gok="गिना {c}: मिल गया ✓।", gshort="गिना {c}: {d} कम।", gextra="गिना {c}: {d} ज़्यादा।", head="आज का हिसाब ({date}):", ent="{n} एंट्री।", money="उधार दिया {g}, पैसे मिले {r}।",
               sales="बिक्री {t}: नकद {c}, UPI {u}, उधार {d}।", total="कुल बाकी {t}, {n} ग्राहकों पर।",
               overdue="सबसे पुराना बाकी: {list}।", od="{name} {bal} ({days} दिन)", low="कम स्टॉक: {list}।",
               q="{n} ग्राहक सवाल बाकी हैं।", ask="सब ठीक है तो 'ओके' बोलिए — दुकान बंद हो जाएगी।", ask_remind=" कल के लिए 'याद दिलाओ' बोलिए तो इन {n} के रिमाइंडर तैयार कर दूँ।", quiet="आज कोई एंट्री नहीं हुई।"),
    "en": dict(exp="Expenses {t}.", gexp="The drawer should have {e}.", gok="Counted {c}: matches ✓.", gshort="Counted {c}: {d} short.", gextra="Counted {c}: {d} extra.", head="Today's hisaab ({date}):", ent="{n} entries.", money="Udhaar given {g}, received {r}.",
               sales="Sales {t}: cash {c}, UPI {u}, udhaar {d}.", total="Total due {t} from {n} customers.",
               overdue="Owing longest: {list}.", od="{name} {bal} ({days} days)", low="Running low: {list}.",
               q="{n} customer questions are open.", ask="If all is fine, say 'okay' and the shop closes.", ask_remind=" Say 'remind' to prepare reminders for these {n} for tomorrow.",
               quiet="No entries today."),
    "ta": dict(exp="செலவு {t}.", gexp="கல்லாவில் {e} இருக்க வேண்டும்.", gok="எண்ணியது {c}: சரி ✓.", gshort="எண்ணியது {c}: {d} குறைவு.", gextra="எண்ணியது {c}: {d} அதிகம்.", head="இன்றைய கணக்கு ({date}):", ent="{n} பதிவுகள்.", money="கடன் கொடுத்தது {g}, வந்தது {r}.",
               sales="விற்பனை {t}: ரொக்கம் {c}, UPI {u}, கடன் {d}.", total="மொத்த மீதி {t}, {n} வாடிக்கையாளர்களிடம்.",
               overdue="நீண்ட நாள் மீதி: {list}.", od="{name} {bal} ({days} நாள்)", low="குறைந்த சரக்கு: {list}.",
               q="{n} வாடிக்கையாளர் கேள்விகள் உள்ளன.", ask="எல்லாம் சரி என்றால் 'ஓகே' சொல்லுங்கள் — கடை மூடப்படும்.", ask_remind=" நாளைக்கு இந்த {n} பேருக்கு நினைவூட்டல் வேண்டுமானால் 'நினைவூட்டு' சொல்லுங்கள்.",
               quiet="இன்று பதிவுகள் இல்லை."),
    "mr": dict(exp="खर्च {t}.", gexp="गल्ल्यात {e} हवे.", gok="मोजले {c}: जुळले ✓.", gshort="मोजले {c}: {d} कमी.", gextra="मोजले {c}: {d} जास्त.", head="आजचा हिशोब ({date}):", ent="{n} नोंदी.", money="उधार दिले {g}, पैसे मिळाले {r}.",
               sales="विक्री {t}: रोख {c}, UPI {u}, उधार {d}.", total="एकूण बाकी {t}, {n} ग्राहकांकडे.",
               overdue="सर्वात जुनी बाकी: {list}.", od="{name} {bal} ({days} दिवस)", low="कमी स्टॉक: {list}.",
               q="{n} ग्राहकांचे प्रश्न बाकी आहेत.", ask="सगळं ठीक असेल तर 'ओके' म्हणा — दुकान बंद होईल.", ask_remind=" उद्यासाठी 'आठवण करा' म्हणा, या {n} जणांच्या आठवणी तयार करतो.", quiet="आज एकही नोंद नाही."),
    "bn": dict(exp="খরচ {t}।", gexp="ক্যাশবাক্সে {e} থাকার কথা।", gok="গোনা {c}: মিলেছে ✓।", gshort="গোনা {c}: {d} কম।", gextra="গোনা {c}: {d} বেশি।", head="আজকের হিসাব ({date}):", ent="{n}টি এন্ট্রি।", money="ধার দেওয়া {g}, পাওয়া গেছে {r}।",
               sales="বিক্রি {t}: নগদ {c}, UPI {u}, ধার {d}।", total="মোট বাকি {t}, {n} জন খদ্দেরের কাছে।",
               overdue="সবচেয়ে পুরনো বাকি: {list}।", od="{name} {bal} ({days} দিন)", low="কম স্টক: {list}।",
               q="{n}টি গ্রাহকের প্রশ্ন বাকি।", ask="সব ঠিক থাকলে 'ওকে' বলুন — দোকান বন্ধ হবে।", ask_remind=" কালকের জন্য 'মনে করাও' বললে এই {n} জনের রিমাইন্ডার তৈরি করে দেব।", quiet="আজ কোনো এন্ট্রি হয়নি।"),
}


def render_summary(d: dict, lang: str, speak: bool = False) -> str:
    """Display text, or (speak=True) the spoken version without the date and stock numbers."""
    t = TEXT.get(lang, TEXT["hi"])
    m = lambda v: money(v, lang, speak)  # noqa: E731
    tt = d.get("totals") or {}
    sales = {"total": tt.get("sales", d["sales"]["total"]), "cash": tt.get("cash", d["sales"]["cash"]),
             "upi": tt.get("upi", d["sales"]["upi"]), "udhaar": tt.get("udhaar", d["sales"]["udhaar"])}
    parts = [t["head"].format(date=datetime.fromisoformat(d["date"]).strftime("%d/%m"))]
    if not d["entries"]:
        parts.append(t["quiet"])
    else:
        parts.append(t["ent"].format(n=d["entries"]))
        if d["given"] or d["received"]:
            parts.append(t["money"].format(g=m(d["given"]), r=m(d["received"])))
        if sales["total"]:
            split = [(k, sales[k]) for k in ("cash", "upi", "udhaar") if sales[k]]
            line = t["sales"].format(t=m(sales["total"]), c=m(sales["cash"]), u=m(sales["upi"]), d=m(sales["udhaar"]))
            if len(split) == 1:          # all one way: "Bikri ₹28 (nakad)" is enough
                head, rest = line.split(":", 1)
                label = {"cash": rest.split(",")[0], "upi": rest.split(",")[1], "udhaar": rest.split(",")[2]}[split[0][0]]
                line = f"{head} ({label.strip().rsplit(' ', 1)[0]})" + line[-1]
            parts.append(line)
    g = d.get("galla") or {}
    if g.get("expenses_total"):
        parts.append(t["exp"].format(t=m(g["expenses_total"])))
    if g.get("expected") is not None:
        line = t["gexp"].format(e=m(g["expected"]))
        if g.get("diff") is not None:
            key = "gok" if abs(g["diff"]) < 0.01 else ("gshort" if g["diff"] < 0 else "gextra")
            line += " " + t[key].format(c=m(g["counted"]), d=m(abs(g["diff"])))
        parts.append(line)
    if d["customers_owing"]:
        parts.append(t["total"].format(t=m(d["total_outstanding"]), n=d["customers_owing"]))
    if d["overdue"]:
        parts.append(t["overdue"].format(list=", ".join(
            t["od"].format(name=o["label"], bal=m(o["balance"]), days=o["days"]) for o in d["overdue"])))
    if d["low_stock"]:
        parts.append(t["low"].format(list=", ".join(
            p["label"] + ("" if speak else f" ({qty_text(max(p['stock'], 0), p['unit'], lang)})") for p in d["low_stock"][:5])))
    if d["questions"]:
        parts.append(t["q"].format(n=d["questions"]))
    return " ".join(parts[1:] if speak else parts)


def ask_line(d: dict, lang: str) -> str:
    """'Say okay and the shop closes', and the reminder offer when someone owes money."""
    t = TEXT.get(lang, TEXT["hi"])
    return t["ask"] + (t["ask_remind"].format(n=len(d["overdue"])) if d["overdue"] else "")


def _who(name, nick) -> str:
    return (name or "") + (f" ({nick})" if nick else "")


def transactions(day: str | None = None) -> list[dict]:
    """Every money or stock event of the day, oldest first, for 'aaj ki saari entry'.

    A bill is one row (with its items), not the sale and udhaar entries it wrote into the ledger, so
    nothing shows twice. Each row: at (date-time), kind, who, items, amount, method, note, cancelled."""
    day = day or today_ist().isoformat()
    sid = ledger.shop_id()
    out = []
    bills = ledger._all("""SELECT b.*, c.name AS cname, c.nickname AS cnick,
                           (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id) AS voided
                           FROM bills b LEFT JOIN customers c ON c.id = b.customer_id
                           WHERE b.shop_id = ? AND substr(b.created_at,1,10) = ?""", (sid, day))
    for b in bills:
        lines = ledger._all("SELECT name, qty, unit, line_paise, product_id FROM bill_lines WHERE bill_id = ? ORDER BY id",
                            (b["id"],))
        total, paid = b["total_paise"] / 100, b["paid_paise"] / 100
        out.append({"at": b["created_at"], "kind": "bill", "who": _who(b["cname"], b["cnick"]),
                    "items": [{"name": l["name"], "qty": l["qty"], "unit": l["unit"], "amount": l["line_paise"] / 100,
                               "linked": l["product_id"] is not None} for l in lines],
                    "amount": total, "paid": paid, "due": round(total - paid, 2),
                    "method": b["mode"], "paid_method": b["method"], "note": None,
                    "cancelled": bool(b["voided"]), "id": f"b{b['id']}"})
    for e in ledger._all("""SELECT e.*, c.name AS cname, c.nickname AS cnick,
                            (SELECT r.id FROM entries r WHERE r.reverses_id = e.id) AS reversed_by
                            FROM entries e LEFT JOIN customers c ON c.id = e.customer_id
                            WHERE e.shop_id = ? AND substr(e.created_at,1,10) = ? AND e.type != 'reversal'
                            AND e.bill_id IS NULL""", (sid, day)):
        method = {"credit_given": "udhaar", "sale": "cash"}.get(e["type"])
        if e["type"] in ("credit_received", "sale"):
            method = "upi" if galla._is_upi(e["transcript"]) or "UPI" in (e["item"] or "") else "cash"
        item = e["item"]
        out.append({"at": e["created_at"], "kind": e["type"], "who": _who(e["cname"], e["cnick"]),
                    "items": [{"name": item, "qty": e["quantity"], "unit": e["unit"], "amount": None,
                               "linked": False}] if item else [],
                    "amount": e["amount_paise"] / 100, "method": method, "note": None,
                    "cancelled": bool(e["reversed_by"]), "id": e["id"]})
    for x in galla.list_expenses(day, 500):
        out.append({"at": x["created_at"], "kind": "expense", "who": x["category"], "items": [],
                    "amount": x["amount"], "method": x["method"], "note": x.get("note"),
                    "cancelled": bool(x["reversed_by"]), "id": f"x{x['id']}"})
    for m in ledger._all("""SELECT m.*, p.name AS pname, p.unit AS punit,
                            (SELECT r.id FROM stock_moves r WHERE r.reverses_id = m.id) AS reversed_by
                            FROM stock_moves m JOIN products p ON p.id = m.product_id
                            WHERE m.shop_id = ? AND substr(m.created_at,1,10) = ? AND m.kind IN ('purchase','adjust')""",
                         (sid, day)):
        out.append({"at": m["created_at"], "kind": "stock_in" if m["kind"] == "purchase" else "stock_adjust",
                    "who": None, "items": [{"name": m["pname"], "qty": m["qty"], "unit": m["punit"],
                                            "amount": m["cost_paise"] / 100 if m["cost_paise"] else None,
                                            "linked": True}],
                    "amount": m["cost_paise"] / 100 if m["cost_paise"] else None, "method": None,
                    "note": m["note"], "cancelled": bool(m["reversed_by"]), "id": f"m{m['id']}"})
    for r in out:
        r["time"] = r["at"][11:16]
    return sorted(out, key=lambda r: r["at"])


def totals(tx: list[dict], s: dict, g: dict) -> dict:
    """The closing card's numbers, kept apart so nothing counts twice:
    sales = cash + UPI + udhaar (goods given on credit); udhaar collected is an old receivable coming in,
    not a sale; expenses are separate. Stock bought is not an expense here (profit uses the cost of goods)."""
    live = [r for r in tx if not r["cancelled"]]
    cash = upi = udhaar = 0.0
    for r in live:
        if r["kind"] == "bill":
            if r["paid"]:
                if r["paid_method"] == "upi":
                    upi += r["paid"]
                else:
                    cash += r["paid"]
            udhaar += r["due"]
        elif r["kind"] == "sale":
            if r["method"] == "upi":
                upi += r["amount"]
            else:
                cash += r["amount"]
        elif r["kind"] == "credit_given":
            udhaar += r["amount"]
    coll = [r for r in live if r["kind"] == "credit_received"]
    exp = [r for r in live if r["kind"] == "expense"]
    rnd = lambda v: round(v, 2)  # noqa: E731
    return {"sales": rnd(cash + upi + udhaar), "cash": rnd(cash), "upi": rnd(upi), "udhaar": rnd(udhaar),
            "collected": rnd(sum(r["amount"] for r in coll)),
            "collected_cash": rnd(sum(r["amount"] for r in coll if r["method"] != "upi")),
            "collected_upi": rnd(sum(r["amount"] for r in coll if r["method"] == "upi")),
            "expenses": rnd(sum(r["amount"] for r in exp)),
            "count": len(live), "outstanding": s["total_outstanding"], "customers_owing": s["customers_owing"],
            "cash_in_hand": g.get("expected"), "profit": None}


# A second "okay" (a double tap, or the voice and the button together) within this many seconds is the same closing.
DOUBLE_TAP_SECONDS = 120


def record_closing(d: dict | None = None) -> dict:
    """Save the day's closing figures once. Returns the closing row (the earlier one on a double tap)."""
    import json
    from datetime import timedelta
    last = ledger._one("SELECT id, day, figures, created_at FROM day_closings WHERE shop_id = ? ORDER BY id DESC LIMIT 1",
                       (ledger.shop_id(),))
    now = ledger.now_ist()
    if last and datetime.fromisoformat(last["created_at"]) > now - timedelta(seconds=DOUBLE_TAP_SECONDS):
        return {"id": last["id"], "day": last["day"], "figures": json.loads(last["figures"]), "at": last["created_at"],
                "repeat": True}
    d = d or day_summary()
    at = now.isoformat(timespec="seconds")
    with ledger._lock:
        conn = ledger.db()
        try:
            cur = conn.execute("INSERT INTO day_closings(shop_id, day, figures, created_at) VALUES (?,?,?,?)",
                               (ledger.shop_id(), d["date"], json.dumps(d["totals"]), at))
            cid = cur.lastrowid
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return {"id": cid, "day": d["date"], "figures": d["totals"], "at": at, "repeat": False}


def list_closings(limit: int = 30) -> list[dict]:
    import json
    rows = ledger._all("SELECT id, day, figures, created_at FROM day_closings WHERE shop_id = ? ORDER BY id DESC LIMIT ?",
                       (ledger.shop_id(), limit))
    return [{"id": r["id"], "day": r["day"], "at": r["created_at"], "figures": json.loads(r["figures"])} for r in rows]


def self_whatsapp(d: dict, lang: str) -> dict:
    """The summary as a WhatsApp message to the shop's own number: a daily record outside the app."""
    shop = accounts.get_shop(ledger.shop_id()) or {}
    text = render_summary(d, lang)
    msg = f"🧾 {shop.get('shop_name', '')}\n" + text.replace(": ", ":\n", 1).replace("। ", "।\n").replace(". ", ".\n")
    mobile = shop.get("mobile")
    url = f"https://wa.me/91{mobile}?text={quote(msg)}" if mobile and not shop.get("is_demo") else \
        f"https://wa.me/?text={quote(msg)}"
    return {"message": msg, "whatsapp_url": url}
