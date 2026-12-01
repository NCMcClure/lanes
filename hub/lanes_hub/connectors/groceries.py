"""Groceries: one shopping list, what gets bought again and again, and the product usually bought.

This source keeps only the person's own list and what it learns from it. It makes no outside
calls and holds no credentials, so every tool is READ or SAVE. Searching a store and filling a
cart happen in Duet's own browser, at whichever store the person uses; the Home lane does that
and stops before checkout.

Documents per person: `list`, `seq`, `history` (when each thing was bought), `usual` (item ->
the product they buy for it) and `last_nudge`. Older hubs may also hold `store` and
`cart_token` from a store link this source no longer has; nothing reads them now.
"""
from __future__ import annotations

import re
import statistics
import time

from ..sdk import READ, SAVE, Connector, Ctx, ToolError

connector = Connector("groceries", "Groceries", lane="home", about=(
    "Keeps your shopping list, learns what you buy often so it can remind you, and remembers the "
    "product you usually get for an item. It only stores what you tell it: no store sign-in, no "
    "outside calls, nothing bought."))

MAX_LIST = 200
MAX_HISTORY = 400
MAX_USUAL = 400
USUAL_LEN = 120
DAY = 86400


# ---------------------------------------------------------------- the list
def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().lower()


def _split(text: str) -> tuple[str, str]:
    """'2 oat milk' -> ('oat milk', '2'); 'eggs x12' -> ('eggs', '12'). Anything else keeps its words."""
    text = re.sub(r"\s+", " ", text).strip()[:120]
    if m := re.fullmatch(r"(\d+)\s*x?\s+(.+)", text):
        return m.group(2), m.group(1)
    if m := re.fullmatch(r"(.+?)\s*x\s*(\d+)", text):
        return m.group(1), m.group(2)
    return text, ""


def _find(items: list[dict], ref: str) -> dict | None:
    key = _norm(_split(ref)[0])
    return next((i for i in items if i["id"] == ref.strip() or _norm(i["name"]) == key), None)


def _plain(text: str, limit: int) -> str:
    """One line of plain text: control characters dropped, runs of space folded, cut to `limit`."""
    text = "".join(c if c.isprintable() else " " for c in text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


@connector.tool(READ, "The shopping list as it stands: each item with its id, quantity, note, and 'usual', the "
                      "product this person usually buys for it ('' when none is known yet).")
async def items(ctx: Ctx) -> dict:
    usual = ctx.get("usual", {})
    return {"items": [{**i, "usual": usual.get(_norm(i["name"]), "")} for i in ctx.get("list", [])]}


@connector.tool(SAVE, "Add items to the shopping list. Plain words, one item each, e.g. ['oat milk', '2 lemons']. "
                      "An item already on the list is not added twice.")
async def add(ctx: Ctx, items: list[str], note: str = "") -> dict:
    current, added, already = ctx.get("list", []), [], []
    for raw in items:
        name, qty = _split(raw)
        if not name:
            continue
        if found := _find(current, name):
            if qty:
                found["qty"] = qty
            already.append(found["name"])
            continue
        if len(current) >= MAX_LIST:
            raise ToolError(f"the list is full ({MAX_LIST} items)")
        seq = ctx.get("seq", 0) + 1
        ctx.put("seq", seq)
        current.append({"id": f"g{seq}", "name": name, "qty": qty, "note": note[:120], "added": int(time.time())})
        added.append(name)
    ctx.put("list", current)
    return {"added": added, "already_on_list": already, "count": len(current)}


@connector.tool(SAVE, "Take items off the shopping list without recording them as bought (a mistake, a change of "
                      "mind). Give ids or names.")
async def remove(ctx: Ctx, items: list[str]) -> dict:
    current, removed, missing = ctx.get("list", []), [], []
    for ref in items:
        if found := _find(current, ref):
            current.remove(found)
            removed.append(found["name"])
        else:
            missing.append(ref)
    ctx.put("list", current)
    return {"removed": removed, "not_on_list": missing, "count": len(current)}


@connector.tool(SAVE, "Record items as bought and take them off the list. Give ids or names; leave items empty for "
                      "'I bought everything'. Something bought that was never on the list can be named too. "
                      "This is what teaches the hub which things are staples.")
async def bought(ctx: Ctx, items: list[str] = []) -> dict:  # noqa: B006 (the default is never changed)
    current, history, now, done = ctx.get("list", []), ctx.get("history", {}), int(time.time()), []
    for ref in (items or [i["id"] for i in current]):
        found = _find(current, ref)
        name = found["name"] if found else _split(ref)[0]
        if not name:
            continue
        if found:
            current.remove(found)
        history[_norm(name)] = [*history.get(_norm(name), []), now][-12:]
        done.append(name)
    if len(history) > MAX_HISTORY:  # forget what was bought longest ago
        keep = sorted(history, key=lambda k: history[k][-1], reverse=True)[:MAX_HISTORY]
        history = {k: history[k] for k in keep}
    ctx.put("list", current)
    ctx.put("history", history)
    return {"bought": done, "left_on_list": [i["name"] for i in current]}


@connector.tool(SAVE, "Remember the product this person usually buys for an item, so the next cart is right "
                      "without asking, e.g. item 'oat milk', usual 'Oatly Barista 1L'. Plain text, one line. "
                      "An empty usual forgets it. The item does not have to be on the list.")
async def set_usual(ctx: Ctx, item: str, usual: str) -> dict:
    name = _norm(_split(item)[0])
    if not name:
        raise ToolError("item needs a name, e.g. 'oat milk'")
    text, known = _plain(usual, USUAL_LEN), ctx.get("usual", {})
    previous = known.pop(name, "")
    if text:
        if len(known) >= MAX_USUAL:
            raise ToolError(f"too many usual products remembered ({MAX_USUAL}); clear one with an empty usual first")
        known[name] = text
    ctx.put("usual", known)
    return {"item": name, "usual": text, "previous": previous}


def _staples(ctx: Ctx) -> list[dict]:
    on_list, out, now = {_norm(i["name"]) for i in ctx.get("list", [])}, [], time.time()
    usual = ctx.get("usual", {})
    for name, times in ctx.get("history", {}).items():
        if len(times) < 3:
            continue
        gap = statistics.median(b - a for a, b in zip(times, times[1:])) / DAY
        if gap < 2:
            continue
        since = (now - times[-1]) / DAY
        out.append({"name": name, "times_bought": len(times), "usual_gap_days": round(gap),
                    "days_since": round(since), "due": since >= gap * 0.9 and name not in on_list,
                    "on_list": name in on_list, "usual": usual.get(name, "")})
    return sorted(out, key=lambda s: s["days_since"] - s["usual_gap_days"], reverse=True)


@connector.tool(READ, "Things this person buys again and again, with how often and how long it has been. 'due' "
                      "means the usual gap has passed and it is not on the list; 'usual' is the product they "
                      "usually buy for it ('' when none is known yet).")
async def staples(ctx: Ctx) -> dict:
    return {"staples": _staples(ctx)}


@connector.gate
async def running_low(ctx: Ctx) -> dict | None:
    """Worth a word in the Home lane when staples are due, at most twice a week."""
    if time.time() - ctx.get("last_nudge", 0) < 3 * DAY:
        return None
    due = [s["name"] for s in _staples(ctx) if s["due"]]
    if not due:
        return None
    ctx.put("last_nudge", time.time())
    return {"lane": "home", "reason": "staples are probably running low", "due": due[:8]}
