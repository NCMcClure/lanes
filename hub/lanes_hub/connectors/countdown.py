"""Countdowns: dates the person is looking forward to, and a word when one is close.

This is the worked example from docs/connector-guide.md, kept small on purpose. It is a real
source (switch it on with `countdown` in LANES_HUB_CONNECTORS) and its tests run with the rest,
so the guide cannot drift from code that works.
"""
from __future__ import annotations

from datetime import date

from ..sdk import READ, SAVE, Connector, Ctx, ToolError

connector = Connector("countdown", "Countdowns", lane="daily", about=(
    "Counts down the days to dates you care about; the hub keeps only the names and dates you give "
    "it."))
MAX_EVENTS = 50
SOON_DAYS = 3


def _events(ctx: Ctx) -> list[dict]:
    """This person's events with the days left, soonest first. Past ones are dropped."""
    today = date.today()
    out = [{**e, "days_left": (date.fromisoformat(e["on"]) - today).days} for e in ctx.get("events", [])]
    return sorted((e for e in out if e["days_left"] >= 0), key=lambda e: e["days_left"])


@connector.tool(READ, "The dates this person is counting down to, soonest first, with the days left.")
async def upcoming(ctx: Ctx) -> dict:
    return {"events": _events(ctx)}


@connector.tool(SAVE, "Start counting down to something: a name and a date (YYYY-MM-DD). Adding a name that "
                      "already exists moves its date.")
async def add(ctx: Ctx, name: str, on: str) -> dict:
    name = " ".join(name.split())[:80]
    if not name:
        raise ToolError("it needs a name")
    try:
        day = date.fromisoformat(on)
    except ValueError:
        raise ToolError("the date looks like 2027-03-14")
    if day < date.today():
        raise ToolError("that date has passed")
    events = [e for e in ctx.get("events", []) if e["name"].lower() != name.lower()]
    if len(events) >= MAX_EVENTS:
        raise ToolError(f"that's {MAX_EVENTS} countdowns already; remove one first")
    ctx.put("events", [*events, {"name": name, "on": day.isoformat()}])
    return {"added": name, "days_left": (day - date.today()).days}


@connector.tool(SAVE, "Stop counting down to something, by name.")
async def remove(ctx: Ctx, name: str) -> dict:
    events = ctx.get("events", [])
    kept = [e for e in events if e["name"].lower() != name.strip().lower()]
    if len(kept) == len(events):
        raise ToolError("there is no countdown with that name")
    ctx.put("events", kept)
    return {"removed": name.strip()}


@connector.gate
async def nearly_here(ctx: Ctx) -> dict | None:
    """Worth a word once a day while something is three days away or less."""
    soon = [e for e in _events(ctx) if e["days_left"] <= SOON_DAYS]
    today = date.today().isoformat()
    if not soon or ctx.get("last_said") == today:
        return None
    ctx.put("last_said", today)
    return {"lane": "daily", "reason": "a date they are counting down to is close", "events": soon}
