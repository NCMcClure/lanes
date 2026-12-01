"""Media: what the person watches, what to watch next, and requests to their own media server.

Everything here goes through the companion, because the services involved (Overseerr or
Jellyseerr for search and requests, Tautulli for watch history, Radarr and Sonarr for downloads)
live on the person's own network. The companion pushes a snapshot now and then, so taste signals
can be read while their computer is off; searches and requests are relayed to it live.
"""
from __future__ import annotations

import re
import time
from datetime import datetime

from ..sdk import READ, SAVE, WRITE, Connector, Ctx, ToolError

connector = Connector("media", "Media", lane="media", about=(
    "Suggests films and series from what you watch and passes requests to your own media server; the "
    "hub keeps a snapshot of what you watched, its suggestions and how they landed."))
KINDS = ("movie", "tv")
POSTER_PATH = re.compile(r"^/[A-Za-z0-9]+\.(jpg|png)$")   # what the companion will agree to fetch
POSTER_ID = re.compile(r"^(movie|tv)-[0-9]{1,9}$")
POSTER_CACHE = 60      # posters kept per person, most recently used
POSTER_INDEX = 400     # poster_id -> path entries remembered per person


@connector.companion
async def sync(ctx: Ctx, payload: dict) -> dict:
    action = payload.get("action")
    if action == "hello":
        return {}
    if action == "snapshot":
        data = payload.get("data")
        if not isinstance(data, dict):
            raise ToolError("snapshot needs data")
        candidates = list(data.get("candidates") or [])[:80]
        _remember(ctx, candidates)
        ctx.put("snapshot", {"at": time.time(), "services": list(data.get("services") or [])[:8],
                             "watched": list(data.get("watched") or [])[:60],
                             "candidates": candidates,
                             "requests": list(data.get("requests") or [])[:40]})
        return {}
    raise ToolError("unknown action")


def _snapshot(ctx: Ctx) -> dict:
    snap = ctx.get("snapshot")
    if not snap:
        raise ToolError("no media server is connected yet: the person's companion has never synced one")
    return snap


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ToolError("type must be 'movie' or 'tv'")
    return kind


def _key(item: dict) -> str:
    return f"{item.get('type')}:{item.get('tmdb')}"


def _poster_id(item: dict) -> str | None:
    path = item.get("poster_path")
    if item.get("type") in KINDS and isinstance(item.get("tmdb"), int) and isinstance(path, str) and POSTER_PATH.match(path):
        return f"{item['type']}-{item['tmdb']}"
    return None


def _remember(ctx: Ctx, items: list[dict]) -> None:
    """Keep poster_id -> image path for titles this person's own companion gave us. The poster tool
    only ever looks paths up here, so a path never comes from whoever calls the tool."""
    index = ctx.get("poster_index", {})
    for item in items:
        if isinstance(item, dict) and (pid := _poster_id(item)):
            index.pop(pid, None)
            index[pid] = {"path": item["poster_path"], "title": str(item.get("title") or "")[:120]}
    while len(index) > POSTER_INDEX:
        index.pop(next(iter(index)))
    ctx.put("poster_index", index)


def _present(item: dict) -> dict:
    """The title as the model sees it: the raw image path swapped for a flag and an id."""
    pid = _poster_id(item)
    out = {k: v for k, v in item.items() if k != "poster_path"}
    out["has_poster"] = pid is not None
    if pid:
        out["poster_id"] = pid
    return out


@connector.tool(READ, "Whether a media server is connected, which of its services the companion can reach, and when "
                      "it last synced.")
async def status(ctx: Ctx) -> dict:
    snap = ctx.get("snapshot")
    return {"connected": bool(snap), "services": snap["services"] if snap else [],
            "last_sync": datetime.fromtimestamp(snap["at"]).isoformat(timespec="minutes") if snap else None}


@connector.tool(READ, "Everything needed to choose what to suggest: what they watched in the last 90 days (plays, "
                      "how many they finished), a pool of candidates not in their library (each with why it is "
                      "there: similar to something they watched, trending, upcoming), their reactions to earlier "
                      "picks, and what was already suggested. Candidates already picked are left out.")
async def signals(ctx: Ctx) -> dict:
    snap, picks = _snapshot(ctx), ctx.get("picks", [])
    seen = {_key(p) for p in picks}
    return {"as_of": datetime.fromtimestamp(snap["at"]).isoformat(timespec="minutes"),
            "watched_last_90_days": snap["watched"],
            "candidates": [_present(c) for c in snap["candidates"] if _key(c) not in seen][:60],
            "pick_feedback": [{k: p.get(k) for k in ("title", "type", "feedback", "note", "requested")}
                              for p in picks if p.get("feedback") or p.get("requested")][-40:],
            "recently_picked": [p["title"] for p in picks[-30:]]}


@connector.tool(SAVE, "Record which titles were just suggested to the person, so they are not suggested again. "
                      "items is a list of {'type': 'movie' or 'tv', 'tmdb': id, 'title': ...}.")
async def mark_picked(ctx: Ctx, items: list[dict]) -> dict:
    picks = ctx.get("picks", [])
    known = {_key(p) for p in picks}
    for item in items[:20]:
        entry = {"type": _kind(str(item.get("type"))), "tmdb": int(item["tmdb"]), "title": str(item.get("title", ""))[:120],
                 "at": int(time.time())}
        if _key(entry) not in known:
            picks.append(entry)
            known.add(_key(entry))
    ctx.put("picks", picks[-400:])
    return {"recorded": len(items[:20])}


@connector.tool(SAVE, "Record the person's reaction to a suggested title: signal is 'liked' or 'disliked', with their "
                      "words as the note. Only reactions they actually gave.")
async def feedback(ctx: Ctx, type: str, tmdb: int, title: str, signal: str, note: str = "") -> dict:  # noqa: A002
    if signal not in ("liked", "disliked"):
        raise ToolError("signal must be 'liked' or 'disliked'")
    picks = ctx.get("picks", [])
    entry = next((p for p in picks if p["type"] == _kind(type) and p["tmdb"] == tmdb), None)
    if entry is None:
        entry = {"type": type, "tmdb": tmdb, "title": title[:120], "at": int(time.time())}
        picks.append(entry)
    entry.update(feedback=signal, note=note[:200])
    ctx.put("picks", picks[-400:])
    return {"saved": True}


@connector.tool(READ, "Search for a film or series by title. Each result says whether it is already in their library "
                      "or already requested. type narrows to 'movie' or 'tv'. Each result has has_poster, and poster_id "
                      "for media_poster when true.")
async def search(ctx: Ctx, query: str, type: str = "", year: int = 0) -> dict:  # noqa: A002
    if len(query.strip()) < 2:
        raise ToolError("search needs at least two letters")
    found = await ctx.ask({"do": "search", "query": query.strip()[:80], "type": _kind(type) if type else "", "year": year})
    results = [r for r in found.get("results", []) if isinstance(r, dict)]
    _remember(ctx, results)
    return {**found, "results": [_present(r) for r in results]}


@connector.tool(READ, "Details for one title by its tmdb id: overview, genres, runtime or seasons, rating, and whether "
                      "it is in their library. Has has_poster, and poster_id for media_poster when true.")
async def info(ctx: Ctx, type: str, tmdb: int) -> dict:  # noqa: A002
    found = await ctx.ask({"do": "info", "type": _kind(type), "tmdb": int(tmdb)})
    _remember(ctx, [found])
    return _present(found)


@connector.tool(READ, "The cover art for one title as data, by poster_id from media_signals, media_search or media_info "
                      "(only when has_poster is true). Returns {poster_id, title, mime, base64, bytes, save_as}. To show "
                      "it, save the base64 decoded as a file named save_as and attach that file to the message for that "
                      "one pick. Never paste the base64 into a message, and do not use a link or a markdown image: "
                      "neither displays. One poster per pick, small enough to attach.")
async def poster(ctx: Ctx, poster_id: str) -> dict:
    unknown = ToolError("that poster_id is not known here. Run media_signals or media_search first and use the "
                        "poster_id it gives for a title with has_poster true.")
    if not isinstance(poster_id, str) or not POSTER_ID.match(poster_id):
        raise unknown
    key = f"poster:{poster_id}"
    entry = ctx.get(key)
    if entry is None:
        known = ctx.get("poster_index", {}).get(poster_id)
        if known is None:   # the candidate pool is the other place the hub holds paths
            known = next(({"path": c["poster_path"], "title": c.get("title") or ""} for c in (ctx.get("snapshot") or {}).get("candidates", [])
                          if _poster_id(c) == poster_id), None)
        if known is None or not POSTER_PATH.match(str(known.get("path"))):
            raise unknown
        got = await ctx.ask({"do": "poster", "path": known["path"]}, seconds=30)
        data, mime = got.get("base64"), got.get("mime")
        if not isinstance(data, str) or mime not in ("image/jpeg", "image/png") or not isinstance(got.get("bytes"), int):
            raise ToolError("their computer did not return a usable picture for that title")
        title = known.get("title") or ""
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or poster_id
        entry = {"poster_id": poster_id, "title": title or None, "mime": mime, "base64": data, "bytes": got["bytes"],
                 "save_as": f"{slug}.{'png' if mime == 'image/png' else 'jpg'}"}
    order = [i for i in ctx.get("poster_lru", []) if i != poster_id] + [poster_id]
    for old in order[:-POSTER_CACHE]:
        ctx.sql("delete from docs where user=? and connector=? and key=?", (ctx.user, ctx.connector, f"poster:{old}"))
    ctx.put(key, entry)
    ctx.put("poster_lru", order[-POSTER_CACHE:])
    return entry


@connector.tool(READ, "Recent requests and how they are getting on, plus what is downloading now and anything stuck.")
async def requests(ctx: Ctx) -> dict:
    return await ctx.ask({"do": "requests"})


@connector.tool(WRITE, "Request a film or series on the person's media server, by tmdb id from media_search. For a "
                       "series, all regular seasons are requested. Whoever runs the server may still have to approve it.")
async def request(ctx: Ctx, type: str, tmdb: int) -> dict:  # noqa: A002
    if ctx.dry_run:
        found = await ctx.ask({"do": "info", "type": _kind(type), "tmdb": int(tmdb)})
        if found.get("status") != "not in library":
            raise ToolError(f"{found.get('title')} is already {found.get('status')}; nothing to request")
        return {"would_request": {k: found.get(k) for k in ("title", "year", "type", "seasons")}}
    done = await ctx.ask({"do": "request", "type": _kind(type), "tmdb": int(tmdb)})
    if done.get("requested"):
        tracked = ctx.get("tracked", [])
        ctx.put("tracked", [*tracked, {"type": type, "tmdb": int(tmdb), "title": done.get("title"), "at": int(time.time())}][-60:])
        for p in (picks := ctx.get("picks", [])):
            if p["type"] == type and p["tmdb"] == int(tmdb):
                p["requested"] = True
        ctx.put("picks", picks)
    return done


@connector.gate
async def now_available(ctx: Ctx) -> dict | None:
    """Worth a word in the Media lane when something they asked for has arrived."""
    snap, tracked = ctx.get("snapshot"), ctx.get("tracked", [])
    if not snap or not tracked:
        return None
    here = {_key(r) for r in snap["requests"] if r.get("status") == "in library"}
    arrived = [t for t in tracked if _key(t) in here]
    if not arrived:
        return None
    ctx.put("tracked", [t for t in tracked if _key(t) not in here and time.time() - t["at"] < 120 * 86400])
    return {"lane": "media", "reason": "something they requested is ready to watch", "ready": [t["title"] for t in arrived]}
