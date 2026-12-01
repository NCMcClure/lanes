"""Sim racing: the person's own iRacing results, ratings, schedule and telemetry takeaways.

Experimental. Everything comes from the companion on the person's computer, which reads their
own iRacing account and pushes a snapshot: recent races with pace and consistency numbers,
this week's totals, licences, iRating history, the coming race weeks for the series they run,
and one coaching takeaway per telemetry file. The hub only keeps that snapshot and remembers
which races have been talked about. Nothing here can change anything at iRacing.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from ..sdk import READ, SAVE, Connector, Ctx, ToolError

connector = Connector("racing", "Sim racing", lane="racing", about=(
    "Follows your sim racing results and progress; the app on your computer sends a summary of your "
    "own recent races, and your racing sign-in never leaves that computer."))
FRESH_HOURS = 72   # a race older than this is never news


@connector.companion
async def sync(ctx: Ctx, payload: dict) -> dict:
    action = payload.get("action")
    if action == "signed_out":
        ctx.put("signed_out", {"at": time.time(), "why": str(payload.get("why", ""))[:300]})
        return {}
    if action == "snapshot":
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("races"), list):
            raise ToolError("snapshot needs data")
        first = ctx.get("snapshot") is None
        ctx.put("snapshot", {"at": time.time(), **{k: data.get(k) for k in (
            "driver", "week", "season_so_far", "licences", "schedule", "irating_last_12_months", "total_official_races")},
            "races": data["races"][:40], "telemetry": list(data.get("telemetry") or [])[:8]})
        ctx.put("signed_out", None)
        if first:   # a first sync brings years of races: only the last day and a half counts as news
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat()
            ctx.put("reported", [r["id"] for r in data["races"] if r.get("start_time", "") < cutoff])
        return {}
    raise ToolError("unknown action")


def _snapshot(ctx: Ctx) -> dict:
    snap = ctx.get("snapshot")
    if not snap:
        why = (ctx.get("signed_out") or {}).get("why")
        raise ToolError(f"no racing data yet: {why}" if why else
                        "no racing data yet: the person's companion has never synced their iRacing account")
    return snap


def _brief(race: dict) -> dict:
    return {k: v for k, v in race.items() if k not in ("lap_times", "start_time")}


def _unreported(ctx: Ctx, snap: dict) -> list[dict]:
    reported = set(ctx.get("reported", []))
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=FRESH_HOURS)).isoformat()
    return [r for r in snap["races"] if r["id"] not in reported and r.get("start_time", "") >= cutoff]


@connector.tool(READ, "Whether racing data is connected, when it last synced, and whether the person has to log in "
                      "to iRacing again in their browser.")
async def status(ctx: Ctx) -> dict:
    snap, out = ctx.get("snapshot"), ctx.get("signed_out")
    return {"connected": bool(snap), "driver": snap and snap.get("driver"),
            "last_sync": datetime.fromtimestamp(snap["at"]).isoformat(timespec="minutes") if snap else None,
            "needs_login": out["why"] if out else None}


@connector.tool(READ, "Their races of the last `days` days, newest first: series, car, track, start and finish, "
                      "iRating and Safety Rating change, incidents, pace against the field, lap consistency, and "
                      "milestones. `not_yet_reported` lists the ids of fresh races nobody has talked about yet.")
async def recent(ctx: Ctx, days: int = 14) -> dict:
    snap = _snapshot(ctx)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))).isoformat()
    return {"as_of": datetime.fromtimestamp(snap["at"]).isoformat(timespec="minutes"),
            "races": [_brief(r) for r in snap["races"] if r.get("start_time", "") >= cutoff],
            "not_yet_reported": [r["id"] for r in _unreported(ctx, snap)],
            "needs_login": (ctx.get("signed_out") or {}).get("why")}


@connector.tool(READ, "One race in full, by id: everything in racing_recent plus every lap time with its events "
                      "(lap times are kept for the twelve most recent races).")
async def race(ctx: Ctx, id: int) -> dict:  # noqa: A002
    found = next((r for r in _snapshot(ctx)["races"] if r["id"] == int(id)), None)
    if not found:
        raise ToolError("no race with that id among their last 40")
    return {k: v for k, v in found.items() if k != "start_time"}


@connector.tool(READ, "The last seven days in numbers (races, practice, iRating and Safety Rating change, incidents "
                      "per race, wins, podiums), the season so far, current licences, and this and next race week "
                      "for the series they run, with whether they own each track.")
async def week(ctx: Ctx) -> dict:
    snap = _snapshot(ctx)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    return {"as_of": datetime.fromtimestamp(snap["at"]).isoformat(timespec="minutes"), "totals": snap.get("week"),
            "races": [_brief(r) for r in snap["races"] if r.get("start_time", "") >= cutoff],
            "season_so_far": snap.get("season_so_far"), "licences": snap.get("licences"), "schedule": snap.get("schedule"),
            "total_official_races": snap.get("total_official_races")}


@connector.tool(READ, "Current licences and Safety Ratings, and the iRating history of the last twelve months for "
                      "each category they race, as [date, iRating] points.")
async def progress(ctx: Ctx) -> dict:
    snap = _snapshot(ctx)
    return {"licences": snap.get("licences"), "irating_last_12_months": snap.get("irating_last_12_months")}


@connector.tool(READ, "What their recent telemetry files show: per file the session, best and median lap, and one "
                      "takeaway (which corner costs the most time against their own best lap, and what they do "
                      "differently there), or the plain reason there is none.")
async def telemetry(ctx: Ctx) -> dict:
    files = _snapshot(ctx).get("telemetry") or []
    if not files:
        return {"files": [], "note": "no telemetry has been analysed; the companion needs a telemetry folder in its settings"}
    return {"files": files}


@connector.tool(SAVE, "Record that these races (by id) have been talked about, so they are not brought up as news again.")
async def mark_reported(ctx: Ctx, ids: list[int]) -> dict:
    ctx.put("reported", sorted({*ctx.get("reported", []), *(int(i) for i in ids[:40])})[-400:])
    return {"marked": len(ids[:40])}


@connector.gate
async def new_races(ctx: Ctx) -> dict | None:
    """Worth a word in the Sim Racing lane when they raced and nobody has said anything about it yet."""
    snap = ctx.get("snapshot")
    fresh = _unreported(ctx, snap) if snap else []
    if not fresh:
        return None
    return {"lane": "racing", "reason": f"{len(fresh)} race{'s' if len(fresh) != 1 else ''} since the last report",
            "race_ids": [r["id"] for r in fresh]}
