"""A proper PDF invoice for a bill: shop details (with GSTIN when the shop is registered), bill number, date,
items with quantity, rate and amount, total in words, how it was paid, and a UPI QR for any amount left due.

The customer gets it as a link: /invoice/<shop>-<bill>-<signature>.pdf. The signature is made with the app's
secret, so a link for one bill cannot be guessed from another."""
import io
import os
from datetime import datetime

from . import accounts, ledger

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "fonts")
MAROON, INK, SOFT, LINE = (122, 31, 18), (43, 26, 20), (110, 90, 80), (229, 214, 194)


def _sig(sid: int, bid: int) -> str:
    return accounts._hash(f"invoice:{sid}:{bid}")[:20]


def path_for(bid: int) -> str:
    sid = ledger.shop_id()
    return f"/invoice/{sid}-{bid}-{_sig(sid, bid)}.pdf"


def open_link(token: str) -> tuple[int, int] | None:
    """'<shop>-<bill>-<signature>' -> (shop, bill) if the signature is right."""
    try:
        sid, bid, sig = token.split("-", 2)
        sid, bid = int(sid), int(bid)
    except ValueError:
        return None
    return (sid, bid) if accounts.hmac.compare_digest(sig, _sig(sid, bid)) else None


# ----------------------------------------------------------------- rupees in words (Indian system)
_ONES = ("Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen "
         "Seventeen Eighteen Nineteen").split()
_TENS = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])


def _three(n: int) -> str:
    h, r = divmod(n, 100)
    return " ".join(x for x in ((_ONES[h] + " Hundred") if h else "", _two(r) if r else "") if x)


def in_words(amount: float) -> str:
    """1234.5 -> 'Rupees One Thousand Two Hundred Thirty Four and Fifty Paise Only'"""
    rupees, paise = int(amount), int(round((amount - int(amount)) * 100))
    parts, n = [], rupees
    for size, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        q, n = divmod(n, size)
        if q:
            parts.append((in_words(q)[7:-5] if q >= 100 and size == 10_000_000 else _three(q) if q >= 100 else _two(q))
                         + " " + name)
    if n:
        parts.append(_three(n))
    words = " ".join(parts) or "Zero"
    return f"Rupees {words}" + (f" and {_two(paise)} Paise" if paise else "") + " Only"


def _inr(v: float) -> str:
    s = f"{abs(v):,.2f}"
    whole, frac = s.split(".")
    digits = whole.replace(",", "")
    if len(digits) > 3:                                     # 1,23,456: Indian grouping
        head, tail = digits[:-3], digits[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = head + "," + tail
    return ("-" if v < 0 else "") + "₹" + whole + ("" if frac == "00" else "." + frac)


def _qty(q, unit) -> str:
    if q is None:
        return ""
    n = f"{q:g}"
    u = {"packet": "pkt", "piece": "pc", "bottle": "btl", "kg": "kg", "l": "L"}.get(unit or "", unit or "")
    return f"{n} {u}".strip()


# ----------------------------------------------------------------- the PDF
def pdf(bid: int) -> bytes | None:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    b = ledger.get_bill(bid)
    if not b:
        return None
    shop = accounts.get_shop(ledger.shop_id()) or {}
    cust = ledger.get_customer(b["customer_id"]) if b.get("customer_id") else None

    doc = FPDF(format="A4", unit="mm")
    doc.set_auto_page_break(True, margin=18)
    doc.add_font("P", "", os.path.join(FONT_DIR, "Poppins-Regular.ttf"))
    doc.add_font("P", "B", os.path.join(FONT_DIR, "Poppins-Bold.ttf"))
    try:
        doc.set_text_shaping(True)                          # joins Devanagari letters correctly (रमेश, क्षमा)
    except Exception:                                       # shaping library missing: plain text still prints
        pass
    doc.set_title(f"Invoice {b['no']} - {shop.get('shop_name', '')}")
    doc.add_page()
    W = doc.w - 2 * doc.l_margin
    nl = dict(new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # header band
    doc.set_fill_color(*MAROON)
    doc.rect(0, 0, doc.w, 34, "F")
    doc.set_xy(doc.l_margin, 8)
    doc.set_text_color(255, 255, 255)
    doc.set_font("P", "B", 18)
    doc.cell(W * 0.65, 9, shop.get("shop_name") or "Shop")
    doc.set_font("P", "B", 13)
    doc.cell(W * 0.35, 9, "INVOICE", align="R", **nl)
    doc.set_font("P", "", 9.5)
    contact = " · ".join(x for x in (shop.get("city"), ("Mobile " + shop["mobile"]) if shop.get("mobile")
                                     and not shop.get("is_demo") else None) if x)
    doc.cell(W * 0.65, 6, contact)
    doc.cell(W * 0.35, 6, f"No. {b['no']}", align="R", **nl)
    doc.cell(W * 0.65, 6, f"GSTIN: {shop['gstin']}" if shop.get("gstin") else "")
    when = datetime.fromisoformat(b["created_at"])
    doc.cell(W * 0.35, 6, when.strftime("%d %b %Y, %I:%M %p"), align="R", **nl)

    # bill to / payment
    doc.set_text_color(*INK)
    doc.set_y(42)
    doc.set_font("P", "", 9)
    doc.set_text_color(*SOFT)
    doc.cell(W / 2, 5, "BILL TO")
    doc.cell(W / 2, 5, "PAYMENT", align="R", **nl)
    doc.set_text_color(*INK)
    doc.set_font("P", "B", 12)
    doc.cell(W / 2, 7, (cust["label"] if cust else b.get("customer_label")) or "Walk-in customer")
    mode = {"cash": "Paid in cash", "upi": "Paid by UPI", "udhaar": "On credit (khata)",
            "part": "Part paid, rest on khata"}.get(b["mode"], b["mode"])
    doc.cell(W / 2, 7, mode, align="R", **nl)
    if cust and cust.get("phone"):
        doc.set_font("P", "", 9.5)
        doc.cell(W / 2, 5, "Phone " + cust["phone"], **nl)

    # items table
    doc.ln(5)
    cols = (("#", 10, "C"), ("Item", W - 10 - 28 - 32 - 34, "L"), ("Qty", 28, "R"), ("Rate", 32, "R"), ("Amount", 34, "R"))
    doc.set_fill_color(*MAROON)
    doc.set_text_color(255, 255, 255)
    doc.set_font("P", "B", 10)
    for name, w, al in cols:
        doc.cell(w, 9, name, fill=True, align=al, new_x=XPos.RIGHT, new_y=YPos.TOP)
    doc.ln(9)
    doc.set_text_color(*INK)
    doc.set_draw_color(*LINE)
    doc.set_font("P", "", 10)
    for i, l in enumerate(b["lines"], 1):
        rate = _inr(l["amount"] / l["qty"]) if l.get("qty") else ""
        row = (str(i), l["name"], _qty(l.get("qty"), l.get("unit")), rate, _inr(l["amount"]))
        for (name, w, al), v in zip(cols, row):
            doc.cell(w, 9, v, border="B", align=al, new_x=XPos.RIGHT, new_y=YPos.TOP)
        doc.ln(9)

    # totals
    doc.ln(3)
    def total_row(label, value, bold=False, colour=INK):
        doc.set_font("P", "B" if bold else "", 12 if bold else 10)
        doc.set_text_color(*colour)
        doc.cell(W - 34, 8, label, align="R")
        doc.cell(34, 8, value, align="R", **nl)
    total_row("Total", _inr(b["total"]), bold=True)
    if b["mode"] in ("part", "udhaar"):
        total_row("Paid now" + (" (UPI)" if b.get("method") == "upi" else " (cash)" if b.get("paid") else ""),
                  _inr(b["paid"]))
        total_row("Due (added to khata)", _inr(b["due"]), bold=True, colour=MAROON)
    doc.set_text_color(*SOFT)
    doc.set_font("P", "", 9)
    doc.multi_cell(W, 5, in_words(b["total"]), align="R", **nl)
    if shop.get("gstin"):
        doc.multi_cell(W, 5, "Prices are inclusive of GST.", align="R", **nl)
        # the customer can check the shop's GST registration themselves
        doc.multi_cell(W, 5, f"Verify GSTIN {shop['gstin']} at {accounts.gst_verify_url()}", align="R", **nl)

    # pay the due amount by UPI
    if b["due"] > 0 and shop.get("upi_id") and not b.get("voided_at"):
        doc.ln(4)
        y = doc.get_y()
        png = accounts.qr_png(accounts.upi_uri(shop["upi_id"], shop.get("shop_name") or "Shop", b["due"],
                                               f"Bill {b['no']}"), scale=6)
        doc.image(io.BytesIO(png), x=doc.l_margin, y=y, w=32, h=32)
        doc.set_xy(doc.l_margin + 36, y + 6)
        doc.set_text_color(*INK)
        doc.set_font("P", "B", 11)
        doc.cell(W - 36, 7, f"Scan to pay {_inr(b['due'])} by UPI", **nl)
        doc.set_x(doc.l_margin + 36)
        doc.set_font("P", "", 9.5)
        doc.cell(W - 36, 6, "UPI ID: " + shop["upi_id"], **nl)
        doc.set_y(y + 34)

    if b.get("voided_at"):
        doc.set_font("P", "B", 40)
        doc.set_text_color(200, 40, 40)
        with doc.rotation(25, doc.w / 2, doc.h / 2):
            doc.text(doc.w / 2 - 45, doc.h / 2, "CANCELLED")

    # footer
    doc.set_auto_page_break(False)
    doc.set_y(-26)
    doc.set_draw_color(*LINE)
    doc.line(doc.l_margin, doc.get_y(), doc.w - doc.r_margin, doc.get_y())
    doc.ln(2)
    doc.set_text_color(*SOFT)
    doc.set_font("P", "", 9)
    doc.cell(W, 5, "Thank you for shopping with us!", align="C", **nl)
    doc.cell(W, 5, "Made with Khata Vaani", align="C", **nl)
    return bytes(doc.output())
