"""Kal kya lana hai: the shopping list for the next trip to the wholesaler.

    "कल क्या लाना है?"  ->  "कल लाना है: Maggi 14 पैकेट, Amul Taaza 8 पैकेट ..."

How the list is made (plain arithmetic, so the shopkeeper can check it):
  * For every counted item: how much was sold in the last 7 days (bills and khata entries that named it)
    and how much is left now.
  * Bring enough for another week like the last one:  sold in 7 days - left now.
  * An item at or under its low-stock alert is always on the list, at least up to that alert level again.

The list is the shopkeeper's own: quantities can be changed, items removed or added by hand, and an item
ticked as bought. When the goods arrive ("Maggi 14 aaye"), the item is ticked by itself. The list is a
to-do list, not part of the ledger, so it is kept as one small setting per shop and may change freely.
"""
from __future__ import annotations

import json
import math
from datetime import timedelta

from . import ledger
from .replies import render, qty_text

DAYS = 7


def _key() -> str:
    return f"shop:{ledger.shop_id()}:buylist"


def _today() -> str:
    return ledger.now_ist().date().isoformat()


def _load() -> dict:
    r = ledger._one("SELECT value FROM app_settings WHERE key = ?", (_key(),))
    try:
        d = json.loads(r[0]) if r else {}
    except (TypeError, ValueError):
        d = {}
    d.setdefault("items", [])
    d.setdefault("next", 1)
    return d


def _save(d: dict) -> None:
    with ledger._lock:
        ledger.db().execute("INSERT INTO app_settings(key, value) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (_key(), json.dumps(d)))
        ledger.db().commit()


def sold_last_days(days: int = DAYS) -> dict[int, float]:
    """Product id -> quantity sold in the last `days` days, today included (sales that were undone left out)."""
    since = (ledger.now_ist().date() - timedelta(days=days - 1)).isoformat()
    rows = ledger._all("""SELECT m.product_id, -SUM(m.qty) AS q FROM stock_moves m
                          WHERE m.shop_id = ? AND m.kind = 'sale' AND substr(m.created_at,1,10) >= ?
                          AND NOT EXISTS (SELECT 1 FROM stock_moves r WHERE r.reverses_id = m.id)
                          GROUP BY m.product_id""", (ledger.shop_id(), since))
    return {r["product_id"]: round(float(r["q"] or 0), 3) for r in rows}


def _up(q: float) -> float:
    """Whole packets / kilos, rounded up."""
    return float(math.ceil(q - 1e-9))


def suggestions(products: list[dict] | None = None) -> list[dict]:
    """What to bring, from the last 7 days of sales and today's stock. Items never counted are left out."""
    products = products if products is not None else ledger.list_products()
    sold = sold_last_days()
    out = []
    for p in products:
        if not p["counted"]:
            continue
        s = sold.get(p["id"], 0.0)
        need = max(s, p["low_stock"]) - max(p["stock"], 0)
        if p["low"] and need <= 0:
            need = p["low_stock"]
        need = _up(need)
        if need > 0:
            out.append({"pid": p["id"], "name": p["label"], "unit": p["unit"], "qty": need,
                        "sold": s, "left": max(p["stock"], 0), "low": p["low"]})
    out.sort(key=lambda x: (not x["low"], -x["sold"], x["name"]))
    return out


def get_list() -> list[dict]:
    """The list as it stands now: fresh suggestions merged with what the shopkeeper changed by hand.
    A hand-changed quantity is kept; an item removed or bought today stays that way until tomorrow."""
    d = _load()
    today = _today()
    # yesterday's ticked and removed items are done with
    items = [i for i in d["items"] if not ((i.get("bought") or i.get("removed")) and i.get("day") != today)]
    sug = {s["pid"]: s for s in suggestions()}
    keep = []
    for i in items:
        s = sug.pop(i["pid"], None) if i.get("pid") else None
        if s:
            i.update(sold=s["sold"], left=s["left"], low=s["low"], name=s["name"])
            if not i.get("edited") and not i.get("bought") and not i.get("removed"):
                i["qty"] = s["qty"]
        elif i.get("auto") and not i.get("edited") and not i.get("bought") and not i.get("removed"):
            continue                       # no longer needed (stock came in some other way)
        keep.append(i)
    for s in sug.values():
        keep.append({"id": d["next"], "pid": s["pid"], "name": s["name"], "unit": s["unit"], "qty": s["qty"],
                     "sold": s["sold"], "left": s["left"], "low": s["low"], "auto": True, "day": today})
        d["next"] += 1
    d["items"] = keep
    _save(d)
    return [dict(i) for i in keep]


def open_items() -> list[dict]:
    return [i for i in get_list() if not i.get("bought") and not i.get("removed")]


def _find(d: dict, iid: int) -> dict:
    for i in d["items"]:
        if i["id"] == iid:
            return i
    raise KeyError("no such item on the list")


def set_qty(iid: int, qty: float) -> list[dict]:
    get_list()
    d = _load()
    i = _find(d, iid)
    if qty is None or qty <= 0:
        i["removed"], i["day"] = True, _today()
    else:
        i["qty"], i["edited"], i["removed"] = round(float(qty), 3), True, False
    _save(d)
    return get_list()


def remove(iid: int) -> list[dict]:
    return set_qty(iid, 0)


def mark_bought(iid: int, bought: bool = True) -> list[dict]:
    get_list()
    d = _load()
    i = _find(d, iid)
    i["bought"] = ledger._now() if bought else None
    i["day"] = _today()
    _save(d)
    return get_list()


def add(name: str, qty: float | None = None, unit: str | None = None) -> list[dict]:
    """An item added by hand: a catalogue item when the name fits one, otherwise just the name."""
    name = (name or "").strip()
    if not name:
        raise ValueError("item needs a name")
    get_list()
    d = _load()
    from . import billing
    from .textnorm import normalize
    products = ledger.list_products()
    cand = billing.match(normalize(name).split(), products)[0] if products else []
    p = cand[0] if len(cand) == 1 else None
    for i in d["items"]:                    # already on the list: change it instead of adding it twice
        if (p and i.get("pid") == p["id"]) or (not p and not i.get("pid") and i["name"].lower() == name.lower()):
            i.update(qty=round(float(qty or i["qty"] or 1), 3), edited=True, removed=False, bought=None, day=_today())
            _save(d)
            return get_list()
    d["items"].append({"id": d["next"], "pid": p["id"] if p else None, "name": p["label"] if p else name,
                       "unit": (p["unit"] if p else unit) or None, "qty": round(float(qty or 1), 3),
                       "sold": None, "left": p["stock"] if p and p["counted"] else None, "low": bool(p and p["low"]),
                       "auto": False, "edited": True, "day": _today()})
    d["next"] += 1
    _save(d)
    return get_list()


def arrived(pid: int) -> None:
    """Goods came in ('Maggi 14 aaye'): the item is ticked on the list."""
    d = _load()
    hit = False
    for i in d["items"]:
        if i.get("pid") == pid and not i.get("bought") and not i.get("removed"):
            i["bought"], i["day"], hit = ledger._now(), _today(), True
    if hit:
        _save(d)


# ------------------------------------------------------------------ spoken answer
def _line(i: dict, lang: str) -> str:
    return f"{i['name']} {qty_text(i['qty'], i['unit'], lang)}".strip()


def answer(lang: str, products: list[dict] | None = None) -> tuple[dict, dict]:
    """(reply, table) for "kal kya lana hai?"; with one product named, just that item."""
    items = open_items()
    if products:
        ids = {p["id"] for p in products}
        mine = [i for i in items if i.get("pid") in ids]
        if not mine:
            p = products[0]
            return render("buy_item_none", lang, name=p["label"],
                          left=qty_text(max(p["stock"], 0), p["unit"], lang)), {"title": "", "rows": []}
        i = mine[0]
        sold = qty_text(i["sold"] or 0, i["unit"], lang)
        return render("buy_item", lang, name=i["name"], qty=qty_text(i["qty"], i["unit"], lang), sold=sold,
                      left=qty_text(i["left"] or 0, i["unit"], lang), days=DAYS), {"title": "", "rows": []}
    if not items:
        return render("buy_none", lang), {"title": "", "rows": []}
    lines = ", ".join(_line(i, lang) for i in items)
    rows = [[i["name"], qty_text(i["qty"], i["unit"], lang)] for i in items]
    return render("buy_list", lang, lines=lines, n=len(items)), \
        {"title": render("buy_title", lang)["text"], "rows": rows, "buy": True}
