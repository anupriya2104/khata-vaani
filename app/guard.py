"""Unusual-amount guard ("ye zyada lag raha hai").

Speech recognition sometimes hears the wrong number: in our own Wispr test "dedh hazaar" (1,500)
came out as "10,000". The read-back shows the number, but a busy shopkeeper may say "haan" without
listening. This module learns what is normal for each customer (and for the shop as a whole) from
the ledger and flags an amount that is far outside it, so the read-back can ask once more.

Everything here is computed from the database, never guessed:
- Only entries of the same type count, and entries that were later reversed (undo / fix / void) are skipped.
- With 3 or more past entries for this customer, the customer's own range is used.
- With fewer, the shop's range for that type is used, with a wider margin.
- With no history at all (a new shop), only very large amounts are checked.
The guard never blocks a save: it adds one question, and "haan" still saves.
"""
from __future__ import annotations

from statistics import median

from . import ledger

HISTORY = 50                  # most recent entries looked at per customer
SHOP_HISTORY = 300            # most recent entries looked at for the whole shop
MIN_CUSTOMER = 3              # entries needed before a customer's own range is trusted
MIN_SHOP = 5
DEFAULT_LIMIT = 5000.0        # no history at all: ask about udhaar of ₹5,000 or more
CHECKED_TYPES = ("credit_given", "sale")   # payments received are already checked against the balance


def _amounts(type_: str, customer_id: int | None, limit: int) -> list[float]:
    sql = """SELECT e.amount_paise FROM entries e
             WHERE e.shop_id = ? AND e.type = ?
               AND NOT EXISTS (SELECT 1 FROM entries r WHERE r.reverses_id = e.id)"""
    args: list = [ledger.shop_id(), type_]
    if customer_id is not None:
        sql += " AND e.customer_id = ?"
        args.append(customer_id)
    sql += " ORDER BY e.id DESC LIMIT ?"
    args.append(limit)
    return [r[0] / 100 for r in ledger._all(sql, tuple(args))]


def _range(xs: list[float]) -> tuple[float, float]:
    """Usual range: min..max for a short history, 10th..90th percentile once there is enough
    data, so one old outlier does not widen the range for ever."""
    s = sorted(xs)
    if len(s) < 10:
        return s[0], s[-1]
    return s[int(0.1 * (len(s) - 1))], s[int(round(0.9 * (len(s) - 1)))]


def usual(type_: str, customer_id: int | None) -> dict | None:
    """What is normal for this kind of entry: {lo, hi, median, n, scope} or None without history."""
    if type_ not in CHECKED_TYPES:
        return None
    if customer_id is not None:
        own = _amounts(type_, customer_id, HISTORY)
        if len(own) >= MIN_CUSTOMER:
            lo, hi = _range(own)
            return {"lo": lo, "hi": hi, "median": median(own), "n": len(own), "scope": "customer"}
    shop = _amounts(type_, None, SHOP_HISTORY)
    if len(shop) >= MIN_SHOP:
        lo, hi = _range(shop)
        own = _amounts(type_, customer_id, HISTORY) if customer_id is not None else []
        return {"lo": lo, "hi": max([hi] + own), "median": median(shop), "n": len(shop), "scope": "shop"}
    return None


def check(type_: str | None, amount: float | None, customer_id: int | None) -> dict | None:
    """None if the amount looks normal, else what to tell the shopkeeper:
    {direction: 'high'|'low', lo, hi, scope: 'customer'|'shop'|'default', amount}."""
    if not type_ or not amount or amount <= 0 or type_ not in CHECKED_TYPES:
        return None
    u = usual(type_, customer_id)
    if u is None:
        if type_ == "credit_given" and amount >= DEFAULT_LIMIT:
            return {"direction": "high", "lo": None, "hi": None, "scope": "default", "amount": amount}
        return None
    lo, hi = u["lo"], u["hi"]
    if u["scope"] == "customer":
        high = amount > max(3 * hi, hi + 300)
        low = lo >= 200 and amount < lo / 5
    else:   # the shop's range says less about this one customer: wider margin
        high = amount > max(4 * hi, hi + 1000, DEFAULT_LIMIT if type_ == "credit_given" else 0)
        low = False
    if not (high or low):
        return None
    return {"direction": "high" if high else "low", "lo": lo, "hi": hi, "scope": u["scope"], "amount": amount}


# ----------------------------------------------------------------- bills: price per unit
def usual_price(product_id: int) -> dict | None:
    """Median price per unit (packet / kg / ...) from this shop's past, non-voided bills."""
    rows = ledger._all("""SELECT l.line_paise, l.qty FROM bill_lines l JOIN bills b ON b.id = l.bill_id
                          WHERE b.shop_id = ? AND l.product_id = ? AND l.qty > 0
                            AND NOT EXISTS (SELECT 1 FROM bill_voids v WHERE v.bill_id = b.id)
                          ORDER BY l.id DESC LIMIT 30""", (ledger.shop_id(), product_id))
    per_unit = [r[0] / 100 / r[1] for r in rows]
    if len(per_unit) < 2:
        return None
    return {"median": round(median(per_unit), 2), "n": len(per_unit)}


def check_line(line: dict) -> dict | None:
    """A bill line whose price per unit is far from what this shop usually charges
    ('maggi ₹140 ek packet?'). None if normal or if there is no history."""
    pid, amount = line.get("product_id"), line.get("amount")
    if not pid or not amount:
        return None
    u = usual_price(pid)
    if not u or u["median"] <= 0:
        return None
    qty = line.get("qty") or 1
    each = amount / qty
    if each > 3 * u["median"] or each < u["median"] / 3:
        return {"usual_each": u["median"], "each": round(each, 2), "qty": qty}
    return None
