"""History: what the person has read and watched in their browser, pushed by their companion.

The companion decides what leaves the computer (it drops excluded sites and strips the part of
an address after '?' for most sites). The hub keeps a year and answers questions like "what was
that article about heat pumps" or "what did I spend last week reading".
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from urllib.parse import urlsplit

from ..sdk import READ, Connector, Ctx, ToolError

SCHEMA = """
create table if not exists visits(user text not null, source text not null, ts real not null, url text not null,
    host text not null, title text not null, primary key(user, source, ts, url));
create index if not exists visits_by_time on visits(user, ts);
"""
connector = Connector("history", "Browsing history", lane="library", schema=SCHEMA)
KEEP_DAYS = 400
DAY = 86400


def _host(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


@connector.companion
async def sync(ctx: Ctx, payload: dict) -> dict:
    action = payload.get("action")
    latest = lambda: dict(ctx.sql("select source, max(ts) from visits where user=? group by source", (ctx.user,)))  # noqa: E731
    if action == "hello":
        return {"latest": latest()}
    if action == "visits":
        source = re.sub(r"[^\w:. -]", "", str(payload.get("source", "")))[:60]
        rows, now = [], time.time()
        for v in (payload.get("visits") or [])[:5000]:
            url, ts = str(v.get("url", ""))[:600], float(v.get("ts", 0))
            if not source or not url.startswith(("http://", "https://")) or not now - KEEP_DAYS * DAY < ts <= now + DAY:
                continue
            rows.append((ctx.user, source, ts, url, _host(url), re.sub(r"\s+", " ", str(v.get("title") or ""))[:300]))
        ctx.store.run_many("insert or ignore into visits values(?,?,?,?,?,?)", rows)
        ctx.sql("delete from visits where user=? and ts<?", (ctx.user, now - KEEP_DAYS * DAY))
        ctx.put("sync", {"at": now})
        return {"stored": len(rows), "latest": latest()}
    raise ToolError("unknown action")


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _days(days: int, top: int = KEEP_DAYS) -> float:
    return time.time() - max(1, min(days, top)) * DAY


@connector.tool(READ, "Whether browsing history is connected: how many visits the hub holds, from which browsers, "
                      "over what period, and when the person's computer last synced.")
async def status(ctx: Ctx) -> dict:
    rows = ctx.sql("select source, count(*), min(ts), max(ts) from visits where user=? group by source", (ctx.user,))
    sync_info = ctx.get("sync")
    return {"connected": bool(sync_info), "last_sync": _when(sync_info["at"]) if sync_info else None,
            "sources": [{"source": s, "visits": n, "from": _when(a), "to": _when(b)} for s, n, a, b in rows]}


@connector.tool(READ, "Find pages the person visited, by words in the title or address, e.g. 'heat pump' or "
                      "'youtube espresso'. Every word must match. Each page comes back once, with how often and when "
                      "it was last visited.")
async def recall(ctx: Ctx, query: str, days: int = 90, limit: int = 20) -> dict:
    words = re.findall(r"[\w.-]+", query.lower())[:8]
    if not words:
        raise ToolError("recall needs at least one word")
    where = " and ".join("(lower(title) like ? or lower(url) like ?)" for _ in words)
    args = [a for w in words for a in (f"%{w}%", f"%{w}%")]
    rows = ctx.sql(f"select url, max(title), count(*), max(ts) from visits where user=? and ts>? and {where} "
                   "group by url order by max(ts) desc limit ?", (ctx.user, _days(days), *args, max(1, min(limit, 50))))
    return {"pages": [{"title": t, "url": u, "visits": n, "last_visited": _when(ts)} for u, t, n, ts in rows]}


@connector.tool(READ, "What the person looked at lately, newest first, each page once. host narrows it to one site, "
                      "e.g. 'youtube.com'.")
async def recent(ctx: Ctx, hours: int = 24, limit: int = 50, host: str = "") -> dict:
    host = _host("https://" + host.strip().lower().removeprefix("https://").removeprefix("http://")) if host.strip() else ""
    rows = ctx.sql("select url, max(title), count(*), max(ts) from visits where user=? and ts>? and (?='' or host=? or host like ?) "
                   "group by url order by max(ts) desc limit ?",
                   (ctx.user, time.time() - max(1, min(hours, 24 * 60)) * 3600, host, host, "%." + host, max(1, min(limit, 100))))
    return {"pages": [{"title": t, "url": u, "visits": n, "last_visited": _when(ts)} for u, t, n, ts in rows]}


@connector.tool(READ, "A summary of a stretch of browsing: the sites visited most, and how many pages per day.")
async def rollup(ctx: Ctx, days: int = 7) -> dict:
    since = _days(days, 90)
    hosts = ctx.sql("select host, count(*), count(distinct url) from visits where user=? and ts>? group by host "
                    "order by count(*) desc limit 25", (ctx.user, since))
    per_day = ctx.sql("select date(ts, 'unixepoch', 'localtime'), count(*) from visits where user=? and ts>? group by 1 order by 1",
                      (ctx.user, since))
    return {"days": max(1, min(days, 90)), "top_sites": [{"site": h, "visits": n, "pages": p} for h, n, p in hosts],
            "per_day": [{"day": d, "visits": n} for d, n in per_day]}
