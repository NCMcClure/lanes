"""News: the person's own feeds and topics, collected, de-duplicated, and tuned by their feedback.

Sources are RSS/Atom feeds and topic searches (served as feeds by Google News). The hub only
gathers and remembers; choosing what is worth posting and how to say it is the lane's job.
"""
from __future__ import annotations

import hashlib
import html
import re
import time
from email.utils import parsedate_to_datetime
from datetime import datetime
from urllib.parse import quote_plus
from xml.etree import ElementTree

from ..net import fetch
from ..sdk import READ, SAVE, Connector, Ctx, ToolError

connector = Connector("news", "News", about=(
    "Picks stories from the feeds and topics you follow; the hub keeps your list of feeds and topics,"
    " what you said you like, and which stories it already showed you."))

ATOM = "{http://www.w3.org/2005/Atom}"
MAX_SOURCES = 40
CACHE_SECONDS = 900
_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}


def _id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def _clean(text: str | None, limit: int = 300) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _when(text: str | None) -> float | None:
    if not text:
        return None
    try:
        return parsedate_to_datetime(text).timestamp()
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None


def parse_feed(body: bytes) -> list[dict]:
    """Entries of an RSS 2.0 or Atom document: title, url, published (epoch or None), summary."""
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        raise ToolError("that address is not a feed (RSS or Atom)")
    out = []
    for item in root.iter("item"):
        out.append({"title": _clean(item.findtext("title")), "url": (item.findtext("link") or "").strip(),
                    "published": _when(item.findtext("pubDate")), "summary": _clean(item.findtext("description"))})
    for entry in root.iter(f"{ATOM}entry"):
        links = entry.findall(f"{ATOM}link")
        link = next((l for l in links if l.get("rel", "alternate") == "alternate"), links[0] if links else None)
        out.append({"title": _clean(entry.findtext(f"{ATOM}title")), "url": link.get("href", "") if link is not None else "",
                    "published": _when(entry.findtext(f"{ATOM}updated") or entry.findtext(f"{ATOM}published")),
                    "summary": _clean(entry.findtext(f"{ATOM}summary") or entry.findtext(f"{ATOM}content"))})
    return [e for e in out if e["title"] and e["url"].startswith("http")]


def _source_url(source: dict) -> str:
    if source["kind"] == "topic":
        return f"https://news.google.com/rss/search?q={quote_plus(source['query'])}"
    return source["url"]


async def _entries(ctx: Ctx, source: dict) -> list[dict]:
    key = (ctx.user, source["id"])
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    entries = parse_feed(await fetch(_source_url(source), allow_private=ctx.config.allow_private_urls))
    _cache[key] = (time.time(), entries)
    return entries


async def _gather(ctx: Ctx, hours: int, include_posted: bool) -> tuple[list[dict], list[str]]:
    posted = set() if include_posted else set(ctx.get("posted", {}))
    cutoff = time.time() - hours * 3600
    items, failed, seen = [], [], set()
    for source in ctx.get("sources", []):
        try:
            entries = await _entries(ctx, source)
        except ToolError as e:
            failed.append(f"{source['name']}: {e}")
            continue
        for e in entries:
            item_id = _id(e["url"])
            if item_id in seen or item_id in posted or (e["published"] and e["published"] < cutoff):
                continue
            seen.add(item_id)
            items.append({"id": item_id, "title": e["title"], "url": e["url"], "summary": e["summary"],
                          "source": source["name"], "topic": source.get("topic", ""),
                          "published": datetime.fromtimestamp(e["published"]).isoformat(timespec="minutes")
                          if e["published"] else None})
    items.sort(key=lambda i: i["published"] or "", reverse=True)
    return items, failed


def _add(ctx: Ctx, source: dict) -> dict:
    sources = ctx.get("sources", [])
    if any(s["id"] == source["id"] for s in sources):
        raise ToolError(f"{source['name']} is already a source")
    if len(sources) >= MAX_SOURCES:
        raise ToolError(f"that would be more than {MAX_SOURCES} sources; remove one first")
    ctx.put("sources", [*sources, source])
    return {"added": source, "undo": f"news_remove_source('{source['id']}')"}


@connector.tool(READ, "List the news sources this person follows: feeds and topic searches, each with an id.")
async def sources(ctx: Ctx) -> dict:
    return {"sources": ctx.get("sources", [])}


@connector.tool(SAVE, "Follow an RSS or Atom feed. The address is checked before it is saved. "
                      "topic is an optional label such as 'local' or 'tech'.")
async def add_feed(ctx: Ctx, url: str, name: str = "", topic: str = "") -> dict:
    entries = parse_feed(await fetch(url, allow_private=ctx.config.allow_private_urls))
    source = {"id": _id(url), "kind": "feed", "url": url, "name": name or re.sub(r"^www\.", "", url.split("/")[2]),
              "topic": topic}
    return {**_add(ctx, source), "entries_right_now": len(entries)}


@connector.tool(SAVE, "Follow a topic as a news search, e.g. 'heat pump rebates' or a team, company or town.")
async def add_topic(ctx: Ctx, query: str) -> dict:
    query = query.strip()
    if not query:
        raise ToolError("the topic is empty")
    return _add(ctx, {"id": _id("topic:" + query.lower()), "kind": "topic", "query": query, "name": query, "topic": query})


@connector.tool(SAVE, "Stop following a source, by its id from news_sources.")
async def remove_source(ctx: Ctx, source_id: str) -> dict:
    sources = ctx.get("sources", [])
    kept = [s for s in sources if s["id"] != source_id]
    if len(kept) == len(sources):
        raise ToolError("no source has that id")
    ctx.put("sources", kept)
    return {"removed": source_id, "sources_left": len(kept)}


@connector.tool(READ, "Gather recent items from every source, newest first, leaving out what was already "
                      "posted. Returns id, title, url, summary, source, topic and published time for each, plus "
                      "any sources that failed. Pick from these; do not post them all.")
async def collect(ctx: Ctx, hours: int = 24, limit: int = 40, include_posted: bool = False) -> dict:
    if not ctx.get("sources", []):
        raise ToolError("no sources yet: add one with news_add_feed or news_add_topic")
    items, failed = await _gather(ctx, max(1, min(hours, 168)), include_posted)
    limit = max(1, min(limit, 100))
    return {"items": items[:limit], "more": max(0, len(items) - limit), "failed_sources": failed}


@connector.tool(SAVE, "Record that these item ids were shown to the person, so they are not offered again.")
async def mark_posted(ctx: Ctx, ids: list[str]) -> dict:
    now = time.time()
    posted = {k: v for k, v in ctx.get("posted", {}).items() if now - v < 30 * 86400}  # forget after a month
    posted.update({i: now for i in ids})
    ctx.put("posted", posted)
    ctx.put("last_batch", now)
    return {"marked": len(ids)}


@connector.tool(SAVE, "Record the person's reaction to an item: signal is 'more' or 'less', with their words "
                      "as the note if they gave any. Only for reactions they actually expressed.")
async def feedback(ctx: Ctx, title: str, source: str, signal: str, note: str = "") -> dict:
    if signal not in ("more", "less"):
        raise ToolError("signal must be 'more' or 'less'")
    log = ctx.get("feedback", [])
    log.append({"at": time.time(), "title": title[:200], "source": source[:80], "signal": signal, "note": note[:300]})
    ctx.put("feedback", log[-200:])
    return {"recorded": signal}


@connector.tool(READ, "What this person wants from their news: their stated preferences, how each source has "
                      "landed (more/less counts), and their latest reactions. Read before choosing what to post.")
async def prefs(ctx: Ctx) -> dict:
    log = ctx.get("feedback", [])
    by_source: dict[str, dict[str, int]] = {}
    for f in log:
        by_source.setdefault(f["source"], {"more": 0, "less": 0})[f["signal"]] += 1
    return {"stated": ctx.get("prefs", ""), "by_source": by_source,
            "recent": [{k: f[k] for k in ("title", "source", "signal", "note")} for f in log[-15:]]}


@connector.tool(SAVE, "Replace the person's stated news preferences (plain text: topics, tone, how many items, "
                      "what to skip). Read news_prefs first and keep what still holds.")
async def set_prefs(ctx: Ctx, text: str) -> dict:
    previous = ctx.get("prefs", "")
    ctx.put("prefs", text[:2000])
    return {"saved": True, "previous": previous}


@connector.gate
async def fresh_batch(ctx: Ctx) -> dict | None:
    """Worth waking the News lane when a handful of unseen items exist and no batch went out lately."""
    if not ctx.get("sources", []) or time.time() - ctx.get("last_batch", 0) < 20 * 3600:
        return None
    items, _ = await _gather(ctx, 24, include_posted=False)
    if len(items) < 3:
        return None
    return {"lane": "news", "reason": f"{len(items)} new items since the last batch", "new_items": len(items)}
