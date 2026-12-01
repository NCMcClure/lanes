"""History: what the person has read and watched, from their browser and (if they link them) their
YouTube and Reddit accounts.

Browser visits are pushed by the companion, which decides what leaves the computer (it drops
excluded sites and strips the part of an address after '?' for most sites). The companion can also
read a Google Takeout file of the person's YouTube watch history and push it the same way, tagged
with the source "takeout:youtube"; those rows are watches, not browser visits. The hub keeps
visits for about 400 days.

YouTube and Reddit are fetched by the hub itself, through each service's own sign-in, once the
person links them on the hub's /account page (the row there leads to /link/history/accounts,
which has a button per service). Exactly what is fetched and kept:

    YouTube (Google sign-in, scope youtube.readonly, read only):
        - videos the person liked: title, channel name, address
        - their own playlists: each playlist's title, and the titles, channel names and addresses
          of up to 50 videos in each of up to 25 playlists, with when each was added
        - the channels they subscribe to: channel name, address, when they subscribed
      YouTube's API has no watch history; that only comes from a Takeout file, through the companion.
    Reddit (Reddit sign-in, scopes `history identity`):
        - posts and comments the person saved, and posts they upvoted: the title (for a comment,
          the title of the thread it is in), the subreddit and the address. Authors' usernames and
          the text of posts and comments are not kept. The person's own username is kept with the
          sign-in, since Reddit's addresses for these lists need it.

Neither service says when something was liked, saved or upvoted. Items found on later syncs are
dated when the hub first saw them; the backlog found on the first syncs after linking is dated
when the video or post was published, and each item says which kind of date it has.

The sign-in tokens are kept with ctx.put, so they are encrypted at rest, and are never logged or
returned by a tool. Unlinking forgets them and asks the service to revoke them; what was fetched
stays until the person uses the /account page's delete action for this source (which removes
visits, these items and the tokens together).

Hosts set LANES_GOOGLE_CLIENT_ID / LANES_GOOGLE_CLIENT_SECRET (a Google Cloud OAuth client of type
"Web application" with <hub address>/link/history/youtube as an authorized redirect address and the
YouTube Data API v3 enabled) and LANES_REDDIT_CLIENT_ID / LANES_REDDIT_CLIENT_SECRET (a Reddit app
of type "web app" with <hub address>/link/history/reddit as its redirect address; the places source
uses the same app). LANES_REDDIT_USERNAME, the username of whoever registered the Reddit app, goes
into the User-Agent Reddit asks for.

There is no scheduler: accounts sync when a history tool is called and the last sync is older than
SYNC_EVERY, or on history_sync_accounts. One sync per person at a time, each bounded in time and
in pages; whatever is left is picked up next time. A failure never stops recall of what is kept.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import time
from datetime import datetime
from urllib.parse import quote, urlencode, urlsplit

import httpx
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from ..auth import OWNER, AccountPages
from ..sdk import READ, SAVE, AccountLink, Connector, Ctx, ToolError, switched_on

SCHEMA = """
create table if not exists visits(user text not null, source text not null, ts real not null, url text not null,
    host text not null, title text not null, primary key(user, source, ts, url));
create index if not exists visits_by_time on visits(user, ts);
create table if not exists activity(user text not null, kind text not null, item text not null, ts real not null,
    dated text not null, url text not null, host text not null, title text not null, context text not null,
    primary key(user, kind, item));
create index if not exists activity_by_time on activity(user, ts);
"""
connector = Connector("history", "Browsing history", lane="library", schema=SCHEMA, about=(
    "Helps you find pages you read or watched: the app on your computer sends the hub the addresses, titles and times "
    "from your browser (and, if you add one, a YouTube watch-history file from Google Takeout), kept for about a year; "
    "if you link YouTube or Reddit, the hub also keeps the titles and addresses of videos you liked, your playlists and "
    "subscriptions, and the posts you saved or upvoted, without other people's usernames."))
KEEP_DAYS = 400
DAY = 86400
TAKEOUT_PREFIX = "takeout:"

# ---------------------------------------------------------------- kinds
KINDS = {
    "browser": "visited in a browser",
    "youtube-watch": "watched on YouTube (from their Google Takeout file)",
    "youtube-like": "liked on YouTube",
    "youtube-playlist": "in one of their YouTube playlists",
    "youtube-subscription": "a YouTube channel they subscribe to",
    "reddit-saved": "saved on Reddit",
    "reddit-upvoted": "upvoted on Reddit",
}
VISIT_KINDS = ("browser", "youtube-watch")      # rows of the visits table; the rest live in activity
DATED = {"posted": "when it was posted (Reddit does not say when they saved or upvoted it)",
         "published": "when the video was published (YouTube does not say when they liked it)",
         "seen": "when the hub first noticed it, within a few hours of it happening"}
# Every item, from either table, with its kind. Both branches filter on user.
ITEMS = ("with items(kind, url, host, title, context, ts, dated) as ("
         f"select case when source like '{TAKEOUT_PREFIX}%' then 'youtube-watch' else 'browser' end, url, host, title, '', "
         "ts, 'activity' from visits where user=? "
         "union all select kind, url, host, title, context, ts, dated from activity where user=?) ")


def _kind_filter(kind: str) -> tuple[str, tuple]:
    """SQL (on the items view) and args for a kind filter: one kind, or 'youtube' / 'reddit' for all of one service."""
    kind = kind.strip().lower()
    if not kind:
        return "", ()
    if kind in KINDS:
        return " and kind=?", (kind,)
    if kind in ("youtube", "reddit"):
        return " and kind like ?", (kind + "-%",)
    raise ToolError(f"kind must be one of {', '.join(KINDS)}, or 'youtube' or 'reddit' for everything from one service")


def _item(kind, url, title, context, n, ts, dated) -> dict:
    out = {"title": title, "url": url, "kind": kind, "how": KINDS.get(kind, kind), "last_visited": _when(ts)}
    if kind in VISIT_KINDS:
        out["visits"] = n
    if context:
        out["context"] = context
    if dated in DATED:
        out["time_is"] = DATED[dated]
    return out


def _host(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


# ---------------------------------------------------------------- the companion's half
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
        ctx.store.run_many("insert into visits(user, source, ts, url, host, title) values(?,?,?,?,?,?) "
                           "on conflict do nothing", rows)
        ctx.sql("delete from visits where user=? and ts<?", (ctx.user, now - KEEP_DAYS * DAY))
        ctx.put("sync", {"at": now})
        return {"stored": len(rows), "latest": latest()}
    raise ToolError("unknown action")


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _days(days: int, top: int = KEEP_DAYS) -> float:
    return time.time() - max(1, min(days, top)) * DAY


# ---------------------------------------------------------------- the services
SERVICES = {
    "youtube": {"title": "YouTube", "keys": ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"), "every": 6 * 3600,
                "kinds": ("youtube-like", "youtube-playlist", "youtube-subscription"),
                "missing": "the hub's owner has not set up Google sign-in (LANES_GOOGLE_CLIENT_ID and LANES_GOOGLE_CLIENT_SECRET)"},
    "reddit": {"title": "Reddit", "keys": ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"), "every": 3 * 3600,
               "kinds": ("reddit-saved", "reddit-upvoted"),
               "missing": "the hub's owner has not set up a Reddit app (LANES_REDDIT_CLIENT_ID and LANES_REDDIT_CLIENT_SECRET)"},
}
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
REDDIT_AUTH = "https://www.reddit.com/api/v1/authorize"
REDDIT_TOKEN = "https://www.reddit.com/api/v1/access_token"
REDDIT_REVOKE = "https://www.reddit.com/api/v1/revoke_token"
REDDIT_API = "https://oauth.reddit.com"
REDDIT_SCOPE = "history identity"

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
TRANSPORT: httpx.AsyncBaseTransport | None = None   # tests put a fake service here
LAZY_BUDGET = 6.0         # seconds a history tool may spend syncing before it answers
NOW_BUDGET = 20.0         # and history_sync_accounts
MAX_PAGES = 5             # pages per list per sync (Reddit 100 an item, YouTube 50)
MAX_BACKLOG = 1000        # neither service lists further back than this
MAX_PLAYLISTS = 25
MAX_SUB_PAGES = 4
RETRY_PARTIAL = 300       # a sync cut short by its time budget carries on after this long
_busy: set[str] = set()   # people with a sync running, so two tool calls never sync twice
_pause: dict[tuple[str, str], float] = {}   # (user, service) -> time a rate limit or quota lifts


class _Revoked(Exception):
    """The sign-in no longer works: the person has to link the account again."""


class _Later(Exception):
    """The service asked the hub to slow down, or its daily allowance is used: carry on next time."""


def _ready(config, service: str) -> bool:
    return all(config.settings.get(k) for k in SERVICES[service]["keys"])


def _redirect(config, service: str) -> str:
    return f"{config.public_url}/link/history/{service}"


def _agent(config) -> str:
    """The User-Agent Reddit asks for: <platform>:<app ID>:<version> (by /u/<developer>)."""
    who = re.sub(r"[^\w-]", "", config.settings.get("REDDIT_USERNAME", ""))[:40]
    return f"web:lanes-hub-history:0.1 (by /u/{who})" if who else "web:lanes-hub-history:0.1 (self-hosted connector hub)"


async def _send(config, method: str, url: str, *, token: str = "", basic: tuple[str, str] | None = None,
                data: dict | None = None, params: dict | None = None) -> httpx.Response:
    """One request to a fixed service address. Redirects are never followed, so the bearer token
    cannot be carried to another host."""
    headers = {"User-Agent": _agent(config), "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, transport=TRANSPORT) as client:
        return await client.request(method, url, headers=headers, data=data, params=params, auth=basic)


async def _token_request(service: str, config, form: dict) -> dict:
    """The service's token endpoint: a new code or a refresh. _Revoked when the grant is refused."""
    cid, secret = (config.settings[k] for k in SERVICES[service]["keys"])
    try:
        if service == "reddit":
            r = await _send(config, "POST", REDDIT_TOKEN, basic=(cid, secret), data=form)
        else:
            r = await _send(config, "POST", GOOGLE_TOKEN, data={**form, "client_id": cid, "client_secret": secret})
    except httpx.HTTPError as e:
        raise ToolError(f"could not reach {SERVICES[service]['title']} ({type(e).__name__})") from None
    if r.status_code in (400, 401):
        raise _Revoked()
    if r.status_code != 200:
        raise ToolError(f"{SERVICES[service]['title']} answered {r.status_code}")
    d = r.json()
    if "error" in d or not d.get("access_token"):   # Reddit can answer 200 with {"error": "invalid_grant"}
        raise _Revoked()
    return d


async def _revoke(service: str, config, tok: dict) -> None:
    """Ask the service to end the sign-in. Best effort: forgetting the tokens is what matters."""
    try:
        if service == "reddit":
            cid, secret = (config.settings[k] for k in SERVICES[service]["keys"])
            await _send(config, "POST", REDDIT_REVOKE, basic=(cid, secret),
                        data={"token": tok.get("refresh", ""), "token_type_hint": "refresh_token"})
        else:
            await _send(config, "POST", GOOGLE_REVOKE, data={"token": tok.get("refresh") or tok.get("access", "")})
    except (httpx.HTTPError, KeyError):
        pass


async def _access(ctx: Ctx, service: str, force: bool = False) -> str:
    tok = ctx.get(f"{service}_token")
    if not tok:
        raise _Revoked()
    if not force and tok["expires"] > time.time() + 60:
        return tok["access"]
    if not tok.get("refresh"):
        raise _Revoked()
    d = await _token_request(service, ctx.config, {"grant_type": "refresh_token", "refresh_token": tok["refresh"]})
    tok = {**tok, "access": d["access_token"], "refresh": d.get("refresh_token") or tok["refresh"],
           "expires": time.time() + int(d.get("expires_in", 3600))}
    ctx.put(f"{service}_token", tok)
    return tok["access"]


async def _get(ctx: Ctx, service: str, url: str, params: dict) -> dict:
    """GET from the service's API as the person, refreshing the sign-in once if it has run out."""
    if _pause.get((ctx.user, service), 0) > time.time():
        raise _Later()
    for attempt in (0, 1):
        r = await _send(ctx.config, "GET", url, token=await _access(ctx, service, force=attempt == 1), params=params)
        if r.status_code == 401 and attempt == 0:
            continue
        break
    if r.status_code == 401:
        raise _Revoked()
    remaining, reset = r.headers.get("x-ratelimit-remaining"), r.headers.get("x-ratelimit-reset")
    if r.status_code == 429 or (remaining is not None and _num(remaining) < 5):
        _pause[(ctx.user, service)] = time.time() + max(60.0, _num(reset or "60"))
        if r.status_code == 429:
            raise _Later()
    if r.status_code == 403 and service == "youtube" and "quota" in r.text.lower():
        _pause[(ctx.user, service)] = time.time() + 6 * 3600
        raise _Later()
    if r.status_code != 200:
        raise ToolError(f"{SERVICES[service]['title']} answered {r.status_code}")
    return r.json()


def _num(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return 0.0


def _iso(text: str) -> float:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:300]


# ---------------------------------------------------------------- syncing
def _known(ctx: Ctx, kind: str, items: list[str]) -> set[str]:
    if not items:
        return set()
    marks = ",".join("?" * len(items))
    return {r[0] for r in ctx.sql(f"select item from activity where user=? and kind=? and item in ({marks})",
                                  (ctx.user, kind, *items))}


def _keep(ctx: Ctx, kind: str, row: dict) -> None:
    ctx.upsert("activity", {"kind": kind, "item": row["item"], "ts": row["ts"], "dated": row["dated"], "url": row["url"][:600],
                            "host": _host(row["url"]), "title": _clean(row["title"]), "context": _clean(row["context"])[:120]},
               ("kind", "item"))


async def _listing(ctx: Ctx, state: dict, kind: str, fetch, deadline: float, backlog_date: str) -> int:
    """One newest-first list (saved, upvoted, liked). Until the backlog is done, walk it from where
    the last sync stopped, dating items by when they were published. After that, read from the
    top only until an item already kept turns up, dating new ones by when the hub saw them."""
    cur = state.setdefault("cursors", {}).setdefault(kind, {})
    added = 0
    if not cur.get("done"):
        cursor = cur.get("after")
        for _ in range(MAX_PAGES):
            if time.monotonic() > deadline:
                break
            rows, nxt = await fetch(cursor)
            known = _known(ctx, kind, [r["item"] for r in rows])
            fresh = [r for r in rows if r["item"] not in known]
            for r in fresh:
                _keep(ctx, kind, {**r, "ts": r["posted"], "dated": backlog_date})
            added += len(fresh)
            cur["seen"] = cur.get("seen", 0) + len(rows)
            cursor = nxt
            if not nxt or cur["seen"] >= MAX_BACKLOG:
                cur.update(done=True, after=None)
                break
            cur["after"] = nxt
        return added
    cursor, now = None, time.time()
    for _ in range(MAX_PAGES):
        if time.monotonic() > deadline:
            break
        rows, nxt = await fetch(cursor)
        known = _known(ctx, kind, [r["item"] for r in rows])
        fresh = [r for r in rows if r["item"] not in known]
        for r in fresh:
            _keep(ctx, kind, {**r, "ts": now, "dated": "seen"})
        added += len(fresh)
        if known or not nxt:
            break
        cursor = nxt
    return added


def _reddit_row(child: dict) -> dict | None:
    d = child.get("data") or {}
    if child.get("kind") not in ("t1", "t3") or not d.get("name") or not str(d.get("permalink", "")).startswith("/"):
        return None
    title = d.get("title") if child["kind"] == "t3" else f"Comment in: {d.get('link_title', '')}"
    # The author, the post's text and the comment's text are left behind on purpose.
    return {"item": d["name"], "url": "https://www.reddit.com" + d["permalink"], "title": title,
            "context": f"r/{d.get('subreddit', '')}", "posted": float(d.get("created_utc") or time.time())}


async def _sync_reddit(ctx: Ctx, state: dict, deadline: float) -> dict:
    name = quote((ctx.get("reddit_token") or {}).get("name", ""))
    if not name:
        raise _Revoked()
    out = {}
    for kind, path in (("reddit-saved", "saved"), ("reddit-upvoted", "upvoted")):
        async def fetch(after, path=path):
            d = await _get(ctx, "reddit", f"{REDDIT_API}/user/{name}/{path}",
                           {"limit": 100, "raw_json": 1, **({"after": after} if after else {})})
            data = d.get("data") or {}
            return [r for c in data.get("children", []) if (r := _reddit_row(c))], data.get("after")
        out[kind] = await _listing(ctx, state, kind, fetch, deadline, "posted")
    return out


def _video(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={quote(video_id)}"


async def _sync_youtube(ctx: Ctx, state: dict, deadline: float) -> dict:
    out = {}

    async def likes(token):
        d = await _get(ctx, "youtube", f"{YOUTUBE_API}/videos", {"part": "snippet", "myRating": "like", "maxResults": 50,
                                                                  **({"pageToken": token} if token else {})})
        return [{"item": v["id"], "url": _video(v["id"]), "title": (v.get("snippet") or {}).get("title", ""),
                 "context": (v.get("snippet") or {}).get("channelTitle", ""),
                 "posted": _iso((v.get("snippet") or {}).get("publishedAt", ""))}
                for v in d.get("items", []) if v.get("id")], d.get("nextPageToken")
    out["youtube-like"] = await _listing(ctx, state, "youtube-like", likes, deadline, "published")

    # Playlists and subscriptions carry real dates (added, subscribed), so they are simply kept current.
    n = 0
    lists = await _get(ctx, "youtube", f"{YOUTUBE_API}/playlists", {"part": "snippet", "mine": "true", "maxResults": 50})
    for pl in lists.get("items", [])[:MAX_PLAYLISTS]:
        if time.monotonic() > deadline:
            break
        name = (pl.get("snippet") or {}).get("title", "")
        d = await _get(ctx, "youtube", f"{YOUTUBE_API}/playlistItems", {"part": "snippet", "playlistId": pl["id"], "maxResults": 50})
        for it in d.get("items", []):
            sn = it.get("snippet") or {}
            vid = (sn.get("resourceId") or {}).get("videoId")
            if not vid or sn.get("title") in ("Deleted video", "Private video"):
                continue
            _keep(ctx, "youtube-playlist", {"item": f"{pl['id']}:{vid}", "url": _video(vid), "title": sn.get("title", ""),
                                            "context": f"playlist: {name}" + (f" / {sn['videoOwnerChannelTitle']}"
                                                                              if sn.get("videoOwnerChannelTitle") else ""),
                                            "ts": _iso(sn.get("publishedAt", "")), "dated": "activity"})
            n += 1
    out["youtube-playlist"] = n

    n, token = 0, None
    for _ in range(MAX_SUB_PAGES):
        if time.monotonic() > deadline:
            break
        d = await _get(ctx, "youtube", f"{YOUTUBE_API}/subscriptions", {"part": "snippet", "mine": "true", "maxResults": 50,
                                                                         **({"pageToken": token} if token else {})})
        for s in d.get("items", []):
            sn = s.get("snippet") or {}
            channel = (sn.get("resourceId") or {}).get("channelId")
            if channel:
                _keep(ctx, "youtube-subscription", {"item": channel, "url": f"https://www.youtube.com/channel/{quote(channel)}",
                                                    "title": sn.get("title", ""), "context": "",
                                                    "ts": _iso(sn.get("publishedAt", "")), "dated": "activity"})
                n += 1
        token = d.get("nextPageToken")
        if not token:
            break
    out["youtube-subscription"] = n
    return out


SYNCERS = {"youtube": _sync_youtube, "reddit": _sync_reddit}


async def _sync_accounts(ctx: Ctx, force: bool, budget: float) -> dict:
    """Sync whichever linked accounts are due (all of them when forced), within `budget` seconds."""
    if ctx.user in _busy:
        return {"skipped": "a sync for this person is already running"}
    _busy.add(ctx.user)
    try:
        state, out = ctx.get("accounts") or {}, {}
        deadline = time.monotonic() + budget
        for service, spec in SERVICES.items():
            if not _ready(ctx.config, service) or not ctx.get(f"{service}_token"):
                continue
            s = state.setdefault(service, {})
            if not force and time.time() - s.get("last_try", 0) < spec["every"]:
                continue
            left = deadline - time.monotonic()
            if left <= 0.2:
                out[service] = {"partial": True, "note": "no time left in this call; it carries on next time"}
                continue
            s["last_try"] = time.time()
            try:
                new = await asyncio.wait_for(SYNCERS[service](ctx, s, deadline), left)
                s.update(last_sync=time.time(), error=None, needs_signin=False)
                out[service] = {"new": new}
                if time.monotonic() > deadline:   # pages were left for next time
                    s["last_try"] = time.time() - spec["every"] + RETRY_PARTIAL
            except _Revoked:
                ctx.put(f"{service}_token", None)
                s.update(needs_signin=True, error=None)
                out[service] = {"needs_signin": True}
            except (_Later, asyncio.TimeoutError):
                s["last_try"] = time.time() - spec["every"] + RETRY_PARTIAL
                out[service] = {"partial": True, "note": "stopped early (time budget or the service asked to slow "
                                                         "down); it carries on next time"}
            except (ToolError, httpx.HTTPError, KeyError, TypeError, ValueError) as e:
                s["error"] = str(e)[:200] if isinstance(e, ToolError) else f"{spec['title']} could not be read ({type(e).__name__})"
                out[service] = {"error": s["error"]}
            ctx.put("accounts", state)
        return out
    finally:
        _busy.discard(ctx.user)


async def _lazy(ctx: Ctx) -> None:
    """Called by every reading tool: sync what is due, briefly, and never let it get in the way."""
    try:
        await _sync_accounts(ctx, False, LAZY_BUDGET)
    except Exception as e:   # noqa: BLE001  (recall of what is kept must keep working whatever went wrong)
        ctx.store.audit(user=ctx.user, tool="history_account_sync", outcome="crash", error=type(e).__name__)


def _accounts_status(ctx: Ctx) -> dict:
    state, out = ctx.get("accounts") or {}, {}
    for service, spec in SERVICES.items():
        s, linked = state.get(service, {}), bool(ctx.get(f"{service}_token"))
        if not _ready(ctx.config, service):
            out[service] = {"available": False, "note": f"{spec['title']} is not available on this hub: {spec['missing']}."}
            continue
        entry = {"available": True, "linked": linked, "last_sync": _when(s["last_sync"]) if s.get("last_sync") else None}
        if s.get("needs_signin"):
            entry["needs_attention"] = (f"The {spec['title']} sign-in stopped working (it was revoked or ran out), so "
                                        f"nothing new is coming in. The person needs to link {spec['title']} again at "
                                        f"{_link_page(ctx.config)}. What was already fetched is still here.")
        elif s.get("error"):
            entry["needs_attention"] = f"The last {spec['title']} sync failed: {s['error']}. It is tried again later."
        elif linked and any(not c.get("done") for k, c in s.get("cursors", {}).items() if k in spec["kinds"]):
            entry["note"] = "Still fetching older items; each sync brings in more."
        out[service] = entry
    return out


# ---------------------------------------------------------------- tools
@connector.tool(READ, "Whether history is connected: the person's computer (browsers, and a YouTube watch-history file "
                      "from Google Takeout if they added one) and their linked YouTube and Reddit accounts. Gives how "
                      "many items the hub holds of each kind, when each last synced, and anything that needs the "
                      "person's attention, such as an account to link again.")
async def status(ctx: Ctx) -> dict:
    await _lazy(ctx)
    rows = ctx.sql("select source, count(*), min(ts), max(ts) from visits where user=? group by source", (ctx.user,))
    sync_info = ctx.get("sync")
    kinds = dict(ctx.sql(ITEMS + "select kind, count(*) from items group by kind", (ctx.user, ctx.user)))
    return {"connected": bool(sync_info), "last_sync": _when(sync_info["at"]) if sync_info else None,
            "sources": [{"source": s, "visits": n, "from": _when(a), "to": _when(b)} for s, n, a, b in rows],
            "kinds": {k: kinds[k] for k in KINDS if k in kinds}, "accounts": _accounts_status(ctx),
            "link_page": _link_page(ctx.config)}


@connector.tool(READ, "Find things the person visited, watched, liked, saved or upvoted, by words in the title, address "
                      "or where it was (a subreddit, a channel, a playlist), e.g. 'heat pump' or 'youtube espresso'. "
                      "Every word must match. Each item comes back once with its kind and 'how' (e.g. 'saved on "
                      "Reddit' versus 'visited in a browser'), so say which it was. kind narrows it: browser, "
                      "youtube-watch, youtube-like, youtube-playlist, youtube-subscription, reddit-saved, "
                      "reddit-upvoted, or 'youtube' / 'reddit' for one service. days limits browser visits and "
                      "watches; liked, saved, playlist and subscription items match whatever their age.")
async def recall(ctx: Ctx, query: str, days: int = 90, limit: int = 20, kind: str = "") -> dict:
    words = re.findall(r"[\w.-]+", query.lower())[:8]
    if not words:
        raise ToolError("recall needs at least one word")
    narrow, kind_args = _kind_filter(kind)
    await _lazy(ctx)
    where = " and ".join("(lower(title) like ? or lower(url) like ? or lower(context) like ?)" for _ in words)
    args = [a for w in words for a in (f"%{w}%",) * 3]
    rows = ctx.sql(ITEMS + "select kind, url, max(title), max(context), count(*), max(ts), max(dated) from items "
                   f"where (ts>? or kind not in ('browser', 'youtube-watch')){narrow} and {where} "
                   "group by kind, url order by max(ts) desc limit ?",
                   (ctx.user, ctx.user, _days(days), *kind_args, *args, max(1, min(limit, 50))))
    return {"pages": [_item(*r) for r in rows], **_unavailable_note(ctx, kind)}


@connector.tool(READ, "What the person looked at, watched, liked or saved lately, newest first, each item once with its "
                      "kind. host narrows it to one site, e.g. 'youtube.com'; kind to one kind (see history_recall) "
                      "or 'youtube' / 'reddit'.")
async def recent(ctx: Ctx, hours: int = 24, limit: int = 50, host: str = "", kind: str = "") -> dict:
    host = _host("https://" + host.strip().lower().removeprefix("https://").removeprefix("http://")) if host.strip() else ""
    narrow, kind_args = _kind_filter(kind)
    await _lazy(ctx)
    rows = ctx.sql(ITEMS + "select kind, url, max(title), max(context), count(*), max(ts), max(dated) from items "
                   f"where ts>? and (?='' or host=? or host like ?){narrow} "
                   "group by kind, url order by max(ts) desc limit ?",
                   (ctx.user, ctx.user, time.time() - max(1, min(hours, 24 * 60)) * 3600, host, host, "%." + host,
                    *kind_args, max(1, min(limit, 100))))
    return {"pages": [_item(*r) for r in rows], **_unavailable_note(ctx, kind)}


@connector.tool(READ, "A summary of a stretch of time: the sites visited most and how many visits per day (browser "
                      "visits and YouTube watches), and how many items of each kind fall in it (by_kind).")
async def rollup(ctx: Ctx, days: int = 7) -> dict:
    await _lazy(ctx)
    since = _days(days, 90)
    hosts = ctx.sql("select host, count(*), count(distinct url) from visits where user=? and ts>? group by host "
                    "order by count(*) desc limit 25", (ctx.user, since))
    # Counted in quarter hours by the database, then into the hub's local days here, so the same
    # answer comes from either database (every real time zone is a whole number of quarter hours
    # off UTC). The cast truncates on SQLite and rounds on Postgres, which can move a visit in the
    # last half second of a quarter hour into the next one.
    per_day: dict[str, int] = {}
    for quarter, n in ctx.sql("select cast(ts as bigint) / 900, count(*) from visits where user=? and ts>? group by 1",
                              (ctx.user, since)):
        day = datetime.fromtimestamp(quarter * 900).strftime("%Y-%m-%d")
        per_day[day] = per_day.get(day, 0) + n
    by_kind = dict(ctx.sql(ITEMS + "select kind, count(*) from items where ts>? group by kind", (ctx.user, ctx.user, since)))
    return {"days": max(1, min(days, 90)), "top_sites": [{"site": h, "visits": n, "pages": p} for h, n, p in hosts],
            "per_day": [{"day": d, "visits": n} for d, n in sorted(per_day.items())],
            "by_kind": [{"kind": k, "how": KINDS[k], "items": by_kind[k]} for k in KINDS if k in by_kind]}


@connector.tool(SAVE, "Fetch new items from the person's linked YouTube and Reddit accounts now, instead of waiting for "
                      "the next automatic sync (every few hours, when a history tool is used). Takes up to about 20 "
                      "seconds; a large first sync carries on over later calls.")
async def sync_accounts(ctx: Ctx) -> dict:
    ready = [s for s in SERVICES if _ready(ctx.config, s)]
    if not ready:
        raise ToolError("neither YouTube nor Reddit is available on this hub: its owner has not set either sign-in up. "
                        "Browser history from the person's computer works without them.")
    if not any(ctx.get(f"{s}_token") for s in ready):
        raise ToolError(f"no account is linked yet. The person can link {' and '.join(SERVICES[s]['title'] for s in ready)} "
                        f"at {_link_page(ctx.config)} (they open it in their browser; you cannot do it for them).")
    done = await _sync_accounts(ctx, True, NOW_BUDGET)
    return {"synced": done, "accounts": _accounts_status(ctx)}


@connector.tool(READ, "The page where the person links or unlinks YouTube or Reddit for history. Give them the link as "
                      "it is: they open it in their browser, sign in to the hub if asked, and press the button for the "
                      "service. service is 'youtube' or 'reddit', or empty for both.")
async def link_account(ctx: Ctx, service: str = "") -> dict:
    service = service.strip().lower()
    if service and service not in SERVICES:
        raise ToolError("service must be 'youtube' or 'reddit'")
    wanted = [service] if service else list(SERVICES)
    ready = [s for s in wanted if _ready(ctx.config, s)]
    if not ready:
        raise ToolError(" ".join(f"{SERVICES[s]['title']} is not available on this hub: {SERVICES[s]['missing']}." for s in wanted))
    return {"open_this_link": _link_page(ctx.config), "services": [SERVICES[s]["title"] for s in ready],
            "linked": {SERVICES[s]["title"]: bool(ctx.get(f"{s}_token")) for s in ready}}


def _unavailable_note(ctx: Ctx, kind: str) -> dict:
    service = kind.strip().lower().split("-")[0]
    if service in SERVICES and kind.strip().lower() != "youtube-watch" and not _ready(ctx.config, service):
        return {"note": f"{SERVICES[service]['title']} is not available on this hub: {SERVICES[service]['missing']}."}
    return {}


# ---------------------------------------------------------------- linking (the /account row and its page)
def _link_page(config) -> str:
    return f"{config.public_url}/link/history/accounts"


async def _go_to_link_page(ctx: Ctx) -> str:
    return _link_page(ctx.config)


async def _unlink(store, config, user: str, service: str) -> None:
    tok = store.get_doc(user, "history", f"{service}_token")
    if tok:
        await _revoke(service, config, tok)
    store.put_doc(user, "history", f"{service}_token", None)
    state = store.get_doc(user, "history", "accounts") or {}
    state[service] = {}
    store.put_doc(user, "history", "accounts", state)
    store.audit(user=user, tool=f"history_{service}", outcome="unlinked")


async def _unlink_all(ctx: Ctx) -> None:
    for service in SERVICES:
        if ctx.get(f"{service}_token"):
            await _unlink(ctx.store, ctx.config, ctx.user, service)


@connector.account
async def accounts_row(ctx: Ctx) -> AccountLink | None:
    """One row for both services (the SDK allows one row per source). "Link it" opens this
    source's own page, which has a button per service; "Unlink" forgets both."""
    ready = [s for s in SERVICES if _ready(ctx.config, s)]
    if not ready:
        return AccountLink("YouTube and Reddit", False,
                           note="Neither is set up on this hub, so there is no YouTube or Reddit account to link.")
    linked = {s: bool(ctx.get(f"{s}_token")) for s in ready}
    state = ctx.get("accounts") or {}
    parts = [f"{SERVICES[s]['title']}: " + ("linked" if linked[s] else "needs to be linked again" if
                                             state.get(s, {}).get("needs_signin") else "not linked") for s in ready]
    everything = all(linked.values())
    note = ". ".join(parts) + "."
    if everything and len(ready) > 1:
        note += f" To unlink just one, use {_link_page(ctx.config)}."
    return AccountLink(" and ".join(SERVICES[s]["title"] for s in ready), everything, note=note,
                       connect=_go_to_link_page, disconnect=_unlink_all)


def _signed_in(request: Request, store, config) -> str | None:
    """Whose browser this is: the /account session's person, or the owner on a hub without sign-in."""
    if config.auth != "oauth":
        return OWNER
    session = AccountPages(store, config, [], lambda _user: set())._session(request)
    return session[0] if session else None


def _page(store, config, body: str, status: int = 200) -> Response:
    return AccountPages(store, config, [], lambda _user: set())._page(body, status)


DONE = {"unlinked": "{title} is unlinked and its sign-in forgotten. What was fetched from it is still kept; the delete "
                    "link on your account page removes it."}


async def accounts_page(request: Request, store, config) -> Response:
    """/link/history/accounts: a link or unlink button per service, for the person signed in at /account."""
    pages = AccountPages(store, config, [], lambda _user: set())
    if request.method == "POST" and not pages._same_origin(request):
        return _page(store, config, "<p>That request came from another site, so it was ignored.</p>", 403)
    user = _signed_in(request, store, config)
    if user is None:
        return RedirectResponse("/account/login", status_code=303, headers={"Cache-Control": "no-store"})
    if "history" not in switched_on(config, store, user, ["history"]):
        return _page(store, config, '<p>Browsing history is not switched on for you. <a href="/account">Back to your '
                                    'account</a></p>', 400)
    if request.method == "POST":
        form = await request.form()
        nonce = str(form.get("nonce") or "")
        raw = store.get_pending(nonce) if nonce else None
        pending = json.loads(raw) if raw else {}
        if pending.get("for") != "history:form" or pending.get("user") != user:
            return _page(store, config, '<p>That form had expired. <a href="/link/history/accounts">Open it again</a>.</p>', 403)
        store.drop_pending(nonce)
        service, action = str(form.get("service") or ""), str(form.get("action") or "")
        if service not in SERVICES or not _ready(config, service) or action not in ("link", "unlink"):
            return _page(store, config, '<p>That service is not available here. <a href="/link/history/accounts">Back</a></p>', 400)
        if action == "unlink":
            await _unlink(store, config, user, service)
            return RedirectResponse(f"/link/history/accounts?done=unlinked&service={service}", status_code=303,
                                    headers={"Cache-Control": "no-store"})
        state = store.put_pending(json.dumps({"user": user, "for": f"history:{service}"}))
        store.audit(user=user, tool=f"history_{service}", outcome="link_started")
        return RedirectResponse(_authorize_url(config, service, state), status_code=303, headers={"Cache-Control": "no-store"})

    accounts, parts = store.get_doc(user, "history", "accounts") or {}, []
    done, which = request.query_params.get("done", ""), SERVICES.get(request.query_params.get("service", ""))
    parts.append("<h2>YouTube and Reddit for Browsing history</h2>")
    if done in DONE and which:   # fixed sentences only: nothing from the address is echoed
        parts.append(f'<p class="done">{html.escape(DONE[done].format(title=which["title"]))}</p>')
    parts.append("<p>Linking lets the hub read, never change: on YouTube the videos you liked, your playlists and your "
                 "subscriptions (YouTube does not share watch history; a Google Takeout file through the app on your "
                 "computer does that); on Reddit the posts and comments you saved and the posts you upvoted, with "
                 "their titles and subreddits but not who wrote them.</p>")
    for service, spec in SERVICES.items():
        title = html.escape(spec["title"])
        if not _ready(config, service):
            parts.append(f'<div class="row"><strong>{title}</strong>: not available on this hub</div>')
            continue
        linked = bool(store.get_doc(user, "history", f"{service}_token"))
        again = accounts.get(service, {}).get("needs_signin")
        nonce = store.put_pending(json.dumps({"user": user, "for": "history:form"}), 1800)
        action = "unlink" if linked else "link"
        label = "Unlink" if linked else ("Link it again" if again else "Link it")
        parts.append(f'<div class="row"><strong>{title}</strong>: '
                     f'{"Linked" if linked else "Needs to be linked again" if again else "Not linked"}'
                     f'<form class="inline" method="post" action="/link/history/accounts">'
                     f'<input type="hidden" name="nonce" value="{html.escape(nonce)}">'
                     f'<input type="hidden" name="service" value="{service}"><input type="hidden" name="action" value="{action}">'
                     f'<button{" class=quiet" if linked else ""}>{label}</button></form></div>')
    parts.append('<p><a href="/account">Back to your account</a></p>')
    return _page(store, config, "".join(parts))


connector.route("accounts", ("GET", "POST"))(accounts_page)


def _authorize_url(config, service: str, state: str) -> str:
    cid = config.settings[SERVICES[service]["keys"][0]]
    if service == "reddit":
        return REDDIT_AUTH + "?" + urlencode({"client_id": cid, "response_type": "code", "state": state,
                                              "redirect_uri": _redirect(config, service), "duration": "permanent",
                                              "scope": REDDIT_SCOPE}, quote_via=quote)
    return GOOGLE_AUTH + "?" + urlencode({"client_id": cid, "response_type": "code", "state": state,
                                          "redirect_uri": _redirect(config, service), "scope": YOUTUBE_SCOPE,
                                          "access_type": "offline", "prompt": "consent"}, quote_via=quote)


def _callback(service: str):
    title = SERVICES[service]["title"]

    async def callback(request: Request, store, config) -> Response:
        """Where the service sends the person back after they sign in there."""
        def say(text: str, status: int = 200) -> Response:
            return _page(store, config, f'<p>{html.escape(text)}</p><p><a href="/link/history/accounts">Back</a></p>', status)

        q = request.query_params
        state = q.get("state", "")
        raw = store.get_pending(state) if 0 < len(state) <= 200 else None
        pending = json.loads(raw) if raw else {}
        if pending.get("for") != f"history:{service}":
            return say("This link has expired or was already used. Start again from the hub's account page.", 400)
        store.drop_pending(state)   # one use, whatever happens next
        user = pending["user"]
        # The state names whose link this is; the browser must belong to that same person, so a
        # sign-in link started by someone else cannot attach this person's account to theirs.
        if _signed_in(request, store, config) != user:
            store.audit(user=user, tool=f"history_{service}", outcome="refused", error="callback from another session")
            return say(f"This {title} sign-in was started by a different hub account, or this browser is not signed in "
                       "to the hub's account page, so nothing was linked. Sign in at the account page and start again.", 403)
        if q.get("error") or not q.get("code"):
            return say(f"{title} did not confirm the sign-in, so nothing was linked.", 400)
        try:
            d = await _token_request(service, config, {"grant_type": "authorization_code", "code": q["code"],
                                                       "redirect_uri": _redirect(config, service)})
            tok = {"access": d["access_token"], "refresh": d.get("refresh_token", ""),
                   "expires": time.time() + int(d.get("expires_in", 3600))}
            if not tok["refresh"]:
                raise _Revoked()
            if service == "youtube" and YOUTUBE_SCOPE not in str(d.get("scope", YOUTUBE_SCOPE)).split():
                return say("Google was not given permission to read YouTube, so nothing was linked. Try again and leave "
                           "that permission ticked.", 400)
            if service == "reddit":
                me = await _send(config, "GET", f"{REDDIT_API}/api/v1/me", token=tok["access"])
                name = me.json().get("name", "") if me.status_code == 200 else ""
                if not re.fullmatch(r"[\w-]{1,40}", name):
                    raise _Revoked()
                tok["name"] = name
        except (_Revoked, ToolError, httpx.HTTPError, ValueError, KeyError):
            store.audit(user=user, tool=f"history_{service}", outcome="refused")
            return say(f"{title} did not accept the sign-in, so nothing was linked. Start again from the account page.", 502)
        store.put_doc(user, "history", f"{service}_token", tok)
        state_doc = store.get_doc(user, "history", "accounts") or {}
        state_doc[service] = {}
        store.put_doc(user, "history", "accounts", state_doc)
        store.audit(user=user, tool=f"history_{service}", outcome="linked")
        return say(f"Your {title} account is linked. The hub fetches from it the next time Claude looks at your history. "
                   "You can close this tab.")
    return callback


for _service in SERVICES:
    connector.route(_service)(_callback(_service))
