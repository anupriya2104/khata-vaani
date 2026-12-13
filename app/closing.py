"""'Dukaan band': the day's hisaab at closing time, spoken in the shop's language.

It only reads the ledger, bills and stock; nothing is written. It says what came in and went out today,
who has owed the longest, what is running low and whether any customer has raised a question, then offers
to prepare tomorrow's reminders and to send the summary to the shopkeeper's own WhatsApp as a daily record.
"""
from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote

from . import accounts, galla, hisaab, ledger
from .wa import link as wa_link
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
    out["stock"] = stock_day()
    out["entries"] = out["totals"]["count"]
    from . import supplier                    # what was paid to wholesalers today, and what falls due
    out["suppliers"] = supplier.today_summary()
    return out


def stock_day(day: str | None = None) -> dict:
    """What happened to each product today, from the stock book only:
    opening (before today) + bought + corrections - sold = closing. A product that was never counted
    has no known stock: it shows as 'not counted', never as zero. Sales typed without a catalogue item
    are counted separately: their goods are unknown, so they are not guessed into any product."""
    day = day or today_ist().isoformat()
    sid = ledger.shop_id()
    moves = ledger._all("""SELECT m.product_id, m.qty, m.kind, m.created_at, o.kind AS orig_kind
                           FROM stock_moves m LEFT JOIN stock_moves o ON o.id = m.reverses_id
                           WHERE m.shop_id = ?""", (sid,))
    by: dict[int, dict] = {}
    for m in moves:
        r = by.setdefault(m["product_id"], {"opening": 0.0, "in": 0.0, "sold": 0.0, "adjust": 0.0})
        if m["created_at"][:10] < day:
            r["opening"] += m["qty"]
            continue
        if m["created_at"][:10] > day:
            continue
        kind = m["orig_kind"] if m["kind"] == "reversal" else m["kind"]
        if kind == "purchase":
            r["in"] += m["qty"]
        elif kind == "sale":
            r["sold"] -= m["qty"]           # a sale is -qty; its undo is +qty
        else:
            r["adjust"] += m["qty"]
    revenue = {r["product_id"]: r["s"] / 100 for r in ledger._all(
        """SELECT l.product_id, SUM(l.line_paise) AS s FROM bill_lines l JOIN bills b ON b.id = l.bill_id
           WHERE b.shop_id = ? AND substr(b.created_at,1,10) = ? AND l.product_id IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id) GROUP BY l.product_id""", (sid, day))}
    rows = []
    for p in ledger.list_products():
        r = by.get(p["id"], {"opening": 0.0, "in": 0.0, "sold": 0.0, "adjust": 0.0})
        moved = any(abs(r[k]) > 1e-9 for k in ("in", "sold", "adjust"))
        if not p["counted"] and not moved:
            status = "unknown"
        elif p["counted"] and r["opening"] + r["in"] + r["adjust"] - r["sold"] <= 0:
            status = "out"
        elif p["counted"] and r["opening"] + r["in"] + r["adjust"] - r["sold"] <= p["low_stock"]:
            status = "low"
        else:
            status = "ok"
        rnd = lambda v: round(v, 3)  # noqa: E731
        rows.append({"id": p["id"], "label": p["label"], "unit": p["unit"], "low_stock": p["low_stock"],
                     "counted": p["counted"], "opening": rnd(r["opening"]) if p["counted"] else None,
                     "in": rnd(r["in"]), "sold": rnd(r["sold"]), "adjust": rnd(r["adjust"]),
                     "closing": rnd(r["opening"] + r["in"] + r["adjust"] - r["sold"]) if (p["counted"] or moved) else None,
                     "revenue": round(revenue.get(p["id"], 0.0), 2), "status": status})
    sold = sorted([r for r in rows if r["sold"] > 0], key=lambda r: (-r["sold"], r["label"]))
    unlinked = ledger._all("""SELECT l.name, l.line_paise FROM bill_lines l JOIN bills b ON b.id = l.bill_id
                              WHERE b.shop_id = ? AND substr(b.created_at,1,10) = ? AND l.product_id IS NULL
                              AND NOT EXISTS (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id)""", (sid, day))
    loose = ledger._one("""SELECT COUNT(*) FROM entries e WHERE shop_id = ? AND type = 'sale'
                           AND bill_id IS NULL AND substr(created_at,1,10) = ?
                           AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)
                           AND NOT EXISTS (SELECT 1 FROM stock_moves m WHERE m.entry_id = e.id)""", (sid, day))[0]
    units: dict[str, float] = {}
    for r in sold:
        units[r["unit"]] = round(units.get(r["unit"], 0) + r["sold"], 3)
    return {
        "rows": sold + [r for r in rows if r["sold"] <= 0 and (r["in"] or r["adjust"])]
                + [r for r in rows if r["sold"] <= 0 and not r["in"] and not r["adjust"]],
        "sold_count": len(sold),
        "top": sold[:3],
        "least": sold[-3:][::-1] if len(sold) > 3 else [],
        "not_sold": [r["label"] for r in rows if r["counted"] and r["sold"] <= 0 and r["status"] != "out"],
        "low": [r["label"] for r in rows if r["status"] == "low"],
        "out": [r["label"] for r in rows if r["status"] == "out"],
        "units_sold": units,
        "revenue_linked": round(sum(r["revenue"] for r in sold), 2),
        "unlinked": {"count": len(unlinked) + loose, "names": [u["name"] for u in unlinked][:8]},
        "not_counted": sum(1 for r in rows if r["status"] == "unknown"),
    }


TEXT = {
    "hi": dict(exp="खर्च {t}।", gexp="गल्ले में होना चाहिए {e}।", gok="गिना {c}: मिल गया ✓।", gshort="गिना {c}: {d} कम।", gextra="गिना {c}: {d} ज़्यादा।", head="आज का हिसाब ({date}):", ent="{n} एंट्री।", money="उधार दिया {g}, पैसे मिले {r}।",
               sales="बिक्री {t}: नकद {c}, UPI {u}, उधार {d}।", total="कुल बाकी {t}, {n} ग्राहकों पर।",
               overdue="सबसे पुराना बाकी: {list}।", od="{name} {bal} ({days} दिन)", low="कम स्टॉक: {list}।",
               q="{n} ग्राहक सवाल बाकी हैं।", ask="सब ठीक है तो 'ओके' बोलिए — दुकान बंद हो जाएगी।", ask_remind=" कल के लिए 'याद दिलाओ' बोलिए तो इन {n} के रिमाइंडर तैयार कर दूँ।", quiet="आज कोई एंट्री नहीं हुई।"),
    "en": dict(exp="Expenses {t}.", gexp="The drawer should have {e}.", gok="Counted {c}: matches ✓.", gshort="Counted {c}: {d} short.", gextra="Counted {c}: {d} extra.", head="Today's accounts ({date}):", ent="{n} entries.", money="Credit given {g}, received {r}.",
               sales="Sales {t}: cash {c}, UPI {u}, credit {d}.", total="Total due {t} from {n} customers.",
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


STOCK_SAY = {
    "hi": dict(low="ध्यान दीजिए, माल कम है: {list}।", item="{name} सिर्फ़ {q} बचा", out="{list} खत्म हो गया है।", more="और {n} सामान भी कम हैं।"),
    "en": dict(low="Stock is running low: {list}.", item="{name}, only {q} left", out="{list} has run out.", more="{n} more items are low too."),
    "mr": dict(low="लक्ष द्या, माल कमी आहे: {list}.", item="{name} फक्त {q} उरले", out="{list} संपले आहे.", more="आणखी {n} माल कमी आहे."),
    "ta": dict(low="கவனியுங்கள், சரக்கு குறைவு: {list}.", item="{name} {q} மட்டுமே மீதி", out="{list} தீர்ந்துவிட்டது.", more="இன்னும் {n} பொருட்களும் குறைவு."),
    "bn": dict(low="খেয়াল করুন, মাল কম: {list}।", item="{name} মাত্র {q} বাকি", out="{list} শেষ হয়ে গেছে।", more="আরও {n}টি মাল কম।"),
}


def stock_warning(d: dict, lang: str) -> str:
    """'Dhyaan dijiye, maal kam hai: Maggi sirf 6 packet bacha. Parle-G khatam ho gaya hai.' (at most 4 named)"""
    st = d.get("stock") or {}
    t = STOCK_SAY.get(lang, STOCK_SAY["hi"])
    rows = {r["label"]: r for r in st.get("rows", [])}
    out, low = st.get("out", []), st.get("low", [])
    parts = []
    named = 0
    if low:
        items = [t["item"].format(name=l, q=qty_text(max(rows[l]["closing"] or 0, 0), rows[l]["unit"], lang))
                 for l in low[:3] if l in rows]
        named += len(items)
        if items:
            parts.append(t["low"].format(list=", ".join(items)))
    if out:
        parts.append(t["out"].format(list=", ".join(out[:max(1, 4 - named)])))
        named += min(len(out), max(1, 4 - named))
    left = len(low) + len(out) - named
    if left > 0:
        parts.append(t["more"].format(n=left))
    return " ".join(parts)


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
    if speak:
        # right after the sales, clearly and with how much is left, before the long list of dues
        warn = stock_warning(d, lang)
        if warn:
            parts.append(warn)
    g = d.get("galla") or {}
    if g.get("expenses_total"):
        parts.append(t["exp"].format(t=m(g["expenses_total"])))
    if g.get("expected") is not None:
        line = t["gexp"].format(e=m(g["expected"]))
        if g.get("diff") is not None:
            key = "gok" if abs(g["diff"]) < 0.01 else ("gshort" if g["diff"] < 0 else "gextra")
            line += " " + t[key].format(c=m(g["counted"]), d=m(abs(g["diff"])))
        parts.append(line)
    sp = d.get("suppliers") or {}
    if sp.get("paid_today") or sp.get("goods_today") or sp.get("due"):
        from . import supplier
        from .dates import show
        L2 = lang if lang in supplier.TEXT else "hi"
        line = supplier.tx("close", L2)
        if sp.get("paid_today"):
            line += supplier.tx("close_paid", L2, paid=m(sp["paid_today"]))
        if sp.get("goods_today"):
            line += supplier.tx("close_goods", L2, goods=m(sp["goods_today"]))
        line += supplier.tx("close_owe", L2, owe=m(sp.get("owe_total") or 0))
        for x in (sp.get("due") or [])[:2]:
            line += supplier.tx("close_due", L2, name=x["name"], amt=m(x["amount"]), d=show(x["due_date"], L2))
            if x.get("overdue"):
                line = line.rstrip("।.") + supplier.tx("overdue", L2) + ("।" if L2 in ("hi", "bn") else ".")
        parts.append(line)
    if d["customers_owing"]:
        parts.append(t["total"].format(t=m(d["total_outstanding"]), n=d["customers_owing"]))
    if d["overdue"]:
        parts.append(t["overdue"].format(list=", ".join(
            t["od"].format(name=o["label"], bal=m(o["balance"]), days=o["days"]) for o in d["overdue"])))
    if not speak and d["low_stock"]:
        parts.append(t["low"].format(list=", ".join(
            p["label"] + f" ({qty_text(max(p['stock'], 0), p['unit'], lang)})" for p in d["low_stock"][:5])))
    if d["questions"]:
        parts.append(t["q"].format(n=d["questions"]))
    return " ".join(parts[1:] if speak else parts)


HEADLINE = {
    "hi": "आज: बिक्री {s}, उधार वसूली {c}, खर्च {e}। पूरा हिसाब और स्टॉक नीचे कार्ड में है।",
    "en": "Today: sales {s}, credit collected {c}, expenses {e}. The full accounts and stock are in the card below.",
    "mr": "आज: विक्री {s}, उधार वसुली {c}, खर्च {e}. पूर्ण हिशोब आणि स्टॉक खाली कार्डमध्ये आहे.",
    "ta": "இன்று: விற்பனை {s}, கடன் வசூல் {c}, செலவு {e}. முழு கணக்கும் சரக்கும் கீழே உள்ள அட்டையில்.",
    "bn": "আজ: বিক্রি {s}, ধার আদায় {c}, খরচ {e}। পুরো হিসাব আর স্টক নিচের কার্ডে।",
}


def headline(d: dict, lang: str) -> str:
    """The short chat line for 'dukaan band': the card carries the details, the bubble only the gist."""
    t = d.get("totals") or {}
    return HEADLINE.get(lang, HEADLINE["hi"]).format(s=money(t.get("sales", 0), lang), c=money(t.get("collected", 0), lang),
                                                     e=money(t.get("expenses", 0), lang))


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
                    "note": None if ledger.move_reason(m["note"]) else m["note"], "reason": ledger.move_reason(m["note"]),
                    "cancelled": bool(m["reversed_by"]), "id": f"m{m['id']}"})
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


# ------------------------------------------------------------- the end-of-day WhatsApp report
# One message a shopkeeper can keep in WhatsApp as the day's record: a bold heading per section, one item per line,
# only the sections that have something in them. *text* is bold in WhatsApp.
REPORT = {
    "hi": dict(title="आज का हिसाब", sales="बिक्री", cash="नकद", upi="UPI", udhaar="उधार", entries="{n} एंट्री",
               khata="उधार खाता", given="दिया", got="वसूला", due="कुल बाकी {t} ({n} ग्राहक)",
               exp="खर्च", galla="गल्ला", g_expected="होना चाहिए {e}", g_ok="गिना {c} ✓", g_short="गिना {c} · {d} कम ⚠️",
               g_extra="गिना {c} · {d} ज़्यादा", oldest="सबसे पुराना बाकी", days="{n} दिन", promise="आज वादा",
               missed="वादा टूटा", sup="सप्लायर", sup_owe="कुल देना {t}", sup_due="{name} {amt} — {d}",
               overdue="तारीख निकल गई", low="कम स्टॉक", buy="कल क्या लाना है", q="{n} ग्राहक सवाल बाकी",
               quiet="आज कोई एंट्री नहीं हुई।", sign="— खाता वाणी"),
    "en": dict(title="Today's hisaab", sales="Sales", cash="cash", upi="UPI", udhaar="udhaar", entries="{n} entries",
               khata="Udhaar khata", given="given", got="collected", due="Total due {t} ({n} customers)",
               exp="Expenses", galla="Cash drawer", g_expected="should have {e}", g_ok="counted {c} ✓",
               g_short="counted {c} · {d} short ⚠️", g_extra="counted {c} · {d} extra", oldest="Owing longest",
               days="{n} days", promise="Promised for today", missed="Promise missed", sup="Suppliers",
               sup_owe="You owe {t} in all", sup_due="{name} {amt} — {d}", overdue="overdue", low="Running low",
               buy="To buy tomorrow", q="{n} customer questions open", quiet="No entries today.", sign="— Khata Vaani"),
    "mr": dict(title="आजचा हिशोब", sales="विक्री", cash="रोख", upi="UPI", udhaar="उधार", entries="{n} नोंदी",
               khata="उधार खाते", given="दिले", got="वसूल", due="एकूण बाकी {t} ({n} ग्राहक)",
               exp="खर्च", galla="गल्ला", g_expected="हवे {e}", g_ok="मोजले {c} ✓", g_short="मोजले {c} · {d} कमी ⚠️",
               g_extra="मोजले {c} · {d} जास्त", oldest="सर्वात जुनी बाकी", days="{n} दिवस", promise="आज वचन",
               missed="वचन मोडले", sup="पुरवठादार", sup_owe="एकूण देणे {t}", sup_due="{name} {amt} — {d}",
               overdue="तारीख उलटली", low="कमी स्टॉक", buy="उद्या काय आणायचं", q="{n} ग्राहक प्रश्न बाकी",
               quiet="आज एकही नोंद नाही.", sign="— खाता वाणी"),
    "ta": dict(title="இன்றைய கணக்கு", sales="விற்பனை", cash="ரொக்கம்", upi="UPI", udhaar="கடன்", entries="{n} பதிவுகள்",
               khata="கடன் கணக்கு", given="கொடுத்தது", got="வசூல்", due="மொத்த மீதி {t} ({n} பேர்)",
               exp="செலவு", galla="கல்லா", g_expected="இருக்க வேண்டியது {e}", g_ok="எண்ணியது {c} ✓",
               g_short="எண்ணியது {c} · {d} குறைவு ⚠️", g_extra="எண்ணியது {c} · {d} அதிகம்", oldest="நீண்ட நாள் மீதி",
               days="{n} நாள்", promise="இன்று வாக்குறுதி", missed="வாக்குறுதி தவறியது", sup="சப்ளையர்",
               sup_owe="மொத்தம் கொடுக்க வேண்டியது {t}", sup_due="{name} {amt} — {d}", overdue="தேதி கடந்தது",
               low="குறைந்த சரக்கு", buy="நாளை வாங்க வேண்டியது", q="{n} வாடிக்கையாளர் கேள்விகள்",
               quiet="இன்று பதிவுகள் இல்லை.", sign="— காதா வாணி"),
    "bn": dict(title="আজকের হিসাব", sales="বিক্রি", cash="নগদ", upi="UPI", udhaar="ধার", entries="{n}টি এন্ট্রি",
               khata="ধারের খাতা", given="দেওয়া", got="আদায়", due="মোট বাকি {t} ({n} জন)",
               exp="খরচ", galla="ক্যাশবাক্স", g_expected="থাকার কথা {e}", g_ok="গোনা {c} ✓", g_short="গোনা {c} · {d} কম ⚠️",
               g_extra="গোনা {c} · {d} বেশি", oldest="সবচেয়ে পুরনো বাকি", days="{n} দিন", promise="আজ কথা দিয়েছে",
               missed="কথা রাখেনি", sup="সাপ্লায়ার", sup_owe="মোট দিতে হবে {t}", sup_due="{name} {amt} — {d}",
               overdue="তারিখ পেরিয়ে গেছে", low="কম স্টক", buy="কাল কী আনতে হবে", q="{n}টি গ্রাহক প্রশ্ন বাকি",
               quiet="আজ কোনো এন্ট্রি হয়নি।", sign="— খাতা বাণী"),
}


def report_text(d: dict, lang: str) -> str:
    """The end-of-day report as WhatsApp text (bold headings, bullets). Telugu / Kannada get English."""
    lang = lang if lang in REPORT else ("en" if lang in ("te", "kn") else "hi")
    r = REPORT[lang]
    m = lambda v: money(v, lang)  # noqa: E731
    shop = accounts.get_shop(ledger.shop_id()) or {}
    from datetime import timedelta
    from .dates import show
    day = date.fromisoformat(d["date"])
    when = show(day, lang, today=day + timedelta(days=10))      # "9 दिसंबर, बुधवार" (not "आज", the title says it)
    out = [f"🧾 *{shop.get('shop_name') or r['title']}*", f"{r['title']} · {when}", ""]
    tt = d.get("totals") or {}
    if not d.get("entries"):
        out.append(r["quiet"])
    else:
        sales = tt.get("sales", 0)
        if sales:
            split = " · ".join(f"{r[k]} {m(tt.get(k, 0))}" for k in ("cash", "upi", "udhaar") if tt.get(k))
            out.append(f"💰 *{r['sales']} {m(sales)}*" + (f"\n{split}" if split else ""))
        out.append(f"📝 {r['entries'].format(n=d['entries'])}")
    lines = []
    if d.get("given") or d.get("received"):
        lines.append(f"{r['given']} {m(d.get('given', 0))} · {r['got']} {m(d.get('received', 0))}")
    if d.get("customers_owing"):
        lines.append(r["due"].format(t=m(d["total_outstanding"]), n=d["customers_owing"]))
    if lines:
        out += ["", f"📒 *{r['khata']}*"] + lines
    g = d.get("galla") or {}
    if g.get("expenses_total") or g.get("expected") is not None:
        out += [""]
        if g.get("expenses_total"):
            out.append(f"💸 *{r['exp']} {m(g['expenses_total'])}*")
        if g.get("expected") is not None:
            line = f"🗄 {r['galla']}: " + r["g_expected"].format(e=m(g["expected"]))
            if g.get("diff") is not None:
                key = "g_ok" if abs(g["diff"]) < 0.01 else ("g_short" if g["diff"] < 0 else "g_extra")
                line += " · " + r[key].format(c=m(g["counted"]), d=m(abs(g["diff"])))
            out.append(line)
    if d.get("overdue"):
        out += ["", f"⏰ *{r['oldest']}*"] + [f"• {o['label']} — {m(o['balance'])} ({r['days'].format(n=o['days'])})"
                                             for o in d["overdue"]]
    try:
        from . import vaada
        b = vaada.board()
        if b["today"]:
            out += ["", f"🤝 *{r['promise']}*"] + [f"• {p['label']} — {m(p['amount'])}" for p in b["today"][:5]]
        if b["missed"]:
            out += ["", f"⚠️ *{r['missed']}*"] + [f"• {p['label']} — {m(p['amount'])}" for p in b["missed"][:3]]
    except Exception:  # noqa: BLE001 -- a report without promises is better than no report
        pass
    sp = d.get("suppliers") or {}
    if sp.get("owe_total") or sp.get("paid_today") or sp.get("due"):
        out += ["", f"🚚 *{r['sup']}*", r["sup_owe"].format(t=m(sp.get("owe_total") or 0))]
        for x in (sp.get("due") or [])[:3]:
            when = show(x["due_date"], lang) + (f" ({r['overdue']})" if x.get("overdue") else "")
            out.append("• " + r["sup_due"].format(name=x["name"], amt=m(x["amount"]), d=when))
    if d.get("low_stock"):
        out += ["", f"📦 *{r['low']}*"] + [f"• {p['label']} ({qty_text(max(p['stock'], 0), p['unit'], lang)})"
                                          for p in d["low_stock"][:6]]
    try:
        from . import kharid
        buy = [i for i in kharid.get_list() if not i.get("bought") and (i.get("qty") or 0) > 0]
        if buy:
            out += ["", f"🛒 *{r['buy']}*"] + [f"• {i['name']} — {qty_text(i['qty'], i['unit'], lang)}" for i in buy[:8]]
    except Exception:  # noqa: BLE001
        pass
    if d.get("questions"):
        out += ["", "❓ " + r["q"].format(n=d["questions"])]
    out += ["", r["sign"]]
    return "\n".join(out)


def self_whatsapp(d: dict, lang: str) -> dict:
    """The end-of-day report as a WhatsApp message to the shop's own number: a daily record outside the app.
    The demo shop has no number of its own, so WhatsApp asks whom to send it to."""
    shop = accounts.get_shop(ledger.shop_id()) or {}
    msg = report_text(d, lang)
    mobile = shop.get("mobile")
    url = wa_link(msg, mobile if mobile and not shop.get("is_demo") else None)
    return {"message": msg, "whatsapp_url": url}
