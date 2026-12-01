"""History: what the person has read and watched, from their browser, their YouTube account if
they link it, and the Reddit posts the Library lane reads for them.

Browser visits are pushed by the companion, which decides what leaves the computer (it drops
excluded sites and strips the part of an address after '?' for most sites). The companion can also
read a Google Takeout file of the person's YouTube watch history and push it the same way, tagged
with the source "takeout:youtube"; those rows are watches, not browser visits. The hub keeps
visits for about 400 days.

YouTube is fetched by the hub itself, through Google's sign-in, once the person links it on the
hub's /account page (the row there leads to /link/history/accounts). Exactly what is fetched and
kept (scope youtube.readonly, read only):
    - videos the person liked: title, channel name, address
    - their own playlists: each playlist's title, and the titles, channel names and addresses
      of up to 50 videos in each of up to 25 playlists, with when each was added
    - the channels they subscribe to: channel name, address, when they subscribed
YouTube's API has no watch history; that only comes from a Takeout file, through the companion.
YouTube does not say when something was liked. Likes found on later syncs are dated when the hub
first saw them; the backlog found on the first syncs after linking is dated when the video was
published, and each item says which kind of date it has.

Reddit is not fetched by the hub. The person signs in to Reddit themselves in Duet's own browser,
the Library lane reads their saved and upvoted pages there, and files what it read with
history_add_items (kinds in BROWSER_KINDS). Because that text comes from a model reading a web
page, the tool keeps only a title, an address it rebuilds from the post or comment id, and the
subreddit taken from that address; an author's name, a post's text or a comment's text has no
field to land in. Items filed this way, and those kept by the Reddit sign-in the hub used to have,
are found by the same recall tools. A Reddit sign-in stored by that older version (the
"reddit_token" doc, and the "reddit" part of the "accounts" doc) is never read again; the
/account page's delete action removes it with everything else.

The YouTube sign-in tokens are kept with ctx.put, so they are encrypted at rest, and are never
logged or returned by a tool. Unlinking forgets them and asks Google to revoke them; what was
fetched stays until the person uses the /account page's delete action for this source (which
removes visits, these items and the tokens together).

Hosts set LANES_GOOGLE_CLIENT_ID / LANES_GOOGLE_CLIENT_SECRET (a Google Cloud OAuth client of type
"Web application" with <hub address>/link/history/youtube as an authorized redirect address and the
YouTube Data API v3 enabled). Nothing needs setting for Reddit.

There is no scheduler: YouTube syncs when a history tool is called and the last sync is older than
its `every` in SERVICES, or on history_sync_accounts. One sync per person at a time, each bounded in time and
in pages; whatever is left is picked up next time. A failure never stops recall of what is kept.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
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
    "if you link YouTube, the hub also keeps the titles and addresses of videos you liked, your playlists and "
    "subscriptions; and the Library lane can file the titles, addresses and subreddits of Reddit posts you saved or "
    "upvoted, read in Claude's browser, without anyone's username or what the posts say."))
KEEP_DAYS = 400
DAY = 86400
TAKEOUT_PREFIX = "takeout:"


# ---------------------------------------------------------------- items a lane reads in Duet's browser
class _Refused(Exception):
    """One item a lane sent is not kept; the message says why, in plain words."""


REDDIT_HOSTS = ("reddit.com", "www.reddit.com", "old.reddit.com")
_SUB = r"[A-Za-z0-9_]{2,21}"
_ID = r"[A-Za-z0-9]{1,12}"
# /r/<sub>/comments/<post>[/<slug>[/<comment>]] (new Reddit's /comment/<comment> fits the same shape), the
# same without /r/<sub>, and /user/<name>/comments/<post>/... (a post on a profile), which loses the name.
_REDDIT_PATH = re.compile(rf"/(?:r/(?P<sub>{_SUB})/|(?:user|u)/[\w-]{{1,40}}/)?comments/(?P<post>{_ID})"
                          rf"(?:/(?P<slug>[^/]{{0,300}})(?:/(?P<comment>{_ID}))?)?/?")


def _reddit_address(url: str, context: str) -> tuple[str, str, str]:
    """(item key, canonical address, subreddit) for a post or comment on Reddit, or _Refused.

    One post read from www, old or the bare domain, with or without its slug, query or fragment,
    comes out as one key and one address, so reading it twice files it once. The keys are Reddit's
    own ids (t3_ for a post, t1_ for a comment), the same ones the hub's older Reddit sign-in kept,
    so those rows are recognised too. The address is rebuilt from the ids alone, so nothing else
    in what was sent reaches the database, and a post on someone's profile is filed under
    /comments/<id>/ (Reddit finds it from that), which names no one."""
    if not url.lower().startswith("https://"):
        raise _Refused("not an https address")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise _Refused("not a valid address") from None
    host = (parts.hostname or "").lower()
    if host not in REDDIT_HOSTS or parts.username or parts.password or port not in (None, 443):
        raise _Refused("not on reddit.com")
    m = _REDDIT_PATH.fullmatch(parts.path)
    if not m:
        raise _Refused("not the address of a Reddit post or comment")
    sub, post, comment = m.group("sub") or "", m.group("post").lower(), (m.group("comment") or "").lower()
    if sub.lower().startswith("u_"):          # a profile's own subreddit is named after the person
        sub = ""
    if not sub:                               # none in the address: a plain subreddit name from the caller will do
        given = context.strip().removeprefix("/").removeprefix("r/")
        sub = given if re.fullmatch(_SUB, given) and not given.lower().startswith("u_") else ""
    base = f"https://www.reddit.com/r/{sub}/comments/{post}/" if sub else f"https://www.reddit.com/comments/{post}/"
    where = f"r/{sub}" if sub else ""
    if comment:
        return f"t1_{comment}", f"{base}comment/{comment}/", where
    return f"t3_{post}", base, where


# kind: (how it is described, address check). Another kind a lane reads in Duet's browser is one more line here.
BROWSER_KINDS = {
    "reddit-saved": ("saved on Reddit", _reddit_address),
    "reddit-upvoted": ("upvoted on Reddit", _reddit_address),
}
ADD_MAX = 100            # items in one history_add_items call
KIND_MAX = 2000          # items of one browser-read kind kept per person; past it, the oldest-dated go
TITLE_MAX = 200
EARLIEST = datetime(2005, 1, 1, tzinfo=timezone.utc).timestamp()   # a `when` before this is a mistake

# ---------------------------------------------------------------- kinds
KINDS = {
    "browser": "visited in a browser",
    "youtube-watch": "watched on YouTube (from their Google Takeout file)",
    "youtube-like": "liked on YouTube",
    "youtube-playlist": "in one of their YouTube playlists",
    "youtube-subscription": "a YouTube channel they subscribe to",
    **{kind: how for kind, (how, _check) in BROWSER_KINDS.items()},
}
VISIT_KINDS = ("browser", "youtube-watch")      # rows of the visits table; the rest live in activity
DATED = {"posted": "when it was posted (Reddit does not say when they saved or upvoted it)",
         "published": "when the video was published (YouTube does not say when they liked it)",
         "seen": "when the hub first noticed it: within a few hours for YouTube, and for Reddit when the Library "
                 "lane read it in their browser"}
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
}
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
YOUTUBE_API = "https://www.googleapis.com/youtube/v3"

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
TRANSPORT: httpx.AsyncBaseTransport | None = None   # tests put a fake service here
LAZY_BUDGET = 6.0         # seconds a history tool may spend syncing before it answers
NOW_BUDGET = 20.0         # and history_sync_accounts
MAX_PAGES = 5             # pages per list per sync (50 items a page)
MAX_BACKLOG = 1000        # YouTube lists no further back than this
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


AGENT = "lanes-hub-history/0.2 (self-hosted connector hub)"


async def _send(config, method: str, url: str, *, token: str = "", basic: tuple[str, str] | None = None,
                data: dict | None = None, params: dict | None = None) -> httpx.Response:
    """One request to a fixed service address. Redirects are never followed, so the bearer token
    cannot be carried to another host."""
    headers = {"User-Agent": AGENT, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, transport=TRANSPORT) as client:
        return await client.request(method, url, headers=headers, data=data, params=params, auth=basic)


async def _token_request(service: str, config, form: dict) -> dict:
    """The service's token endpoint: a new code or a refresh. _Revoked when the grant is refused."""
    cid, secret = (config.settings[k] for k in SERVICES[service]["keys"])
    try:
        r = await _send(config, "POST", GOOGLE_TOKEN, data={**form, "client_id": cid, "client_secret": secret})
    except httpx.HTTPError as e:
        raise ToolError(f"could not reach {SERVICES[service]['title']} ({type(e).__name__})") from None
    if r.status_code in (400, 401):
        raise _Revoked()
    if r.status_code != 200:
        raise ToolError(f"{SERVICES[service]['title']} answered {r.status_code}")
    d = r.json()
    if "error" in d or not d.get("access_token"):
        raise _Revoked()
    return d


async def _revoke(service: str, config, tok: dict) -> None:
    """Ask the service to end the sign-in. Best effort: forgetting the tokens is what matters."""
    try:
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
    if r.status_code == 429:
        _pause[(ctx.user, service)] = time.time() + 60
        raise _Later()
    if r.status_code == 403 and service == "youtube" and "quota" in r.text.lower():
        _pause[(ctx.user, service)] = time.time() + 6 * 3600
        raise _Later()
    if r.status_code != 200:
        raise ToolError(f"{SERVICES[service]['title']} answered {r.status_code}")
    return r.json()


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


SYNCERS = {"youtube": _sync_youtube}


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


def _reddit_status(ctx: Ctx, kinds: dict) -> dict:
    added = ctx.get("browser_added") or {}
    last = max((added.get(k, 0) for k in BROWSER_KINDS if k.startswith("reddit-")), default=0)
    return {"saved": kinds.get("reddit-saved", 0), "upvoted": kinds.get("reddit-upvoted", 0),
            "last_added": _when(last) if last else None,
            "note": "Reddit items arrive when the Library lane reads the person's saved and upvoted pages in Duet's "
                    "browser and files them with history_add_items; the hub does not fetch Reddit itself."}


# ---------------------------------------------------------------- tools
@connector.tool(READ, "Whether history is connected: the person's computer (browsers, and a YouTube watch-history file "
                      "from Google Takeout if they added one), their linked YouTube account, and the Reddit posts the "
                      "Library lane has filed. Gives how many items the hub holds of each kind, when each last synced "
                      "or was added, and anything that needs the person's attention, such as YouTube to link again.")
async def status(ctx: Ctx) -> dict:
    await _lazy(ctx)
    rows = ctx.sql("select source, count(*), min(ts), max(ts) from visits where user=? group by source", (ctx.user,))
    sync_info = ctx.get("sync")
    kinds = dict(ctx.sql(ITEMS + "select kind, count(*) from items group by kind", (ctx.user, ctx.user)))
    return {"connected": bool(sync_info), "last_sync": _when(sync_info["at"]) if sync_info else None,
            "sources": [{"source": s, "visits": n, "from": _when(a), "to": _when(b)} for s, n, a, b in rows],
            "kinds": {k: kinds[k] for k in KINDS if k in kinds}, "accounts": _accounts_status(ctx),
            "reddit": _reddit_status(ctx, kinds), "link_page": _link_page(ctx.config)}


def _plain(value, cap: int) -> str:
    """Text with control and formatting characters taken out and whitespace folded, cut to `cap`."""
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in str(value)
                   if unicodedata.category(c) not in ("Cf", "Cs", "Co", "Cn"))
    return re.sub(r"\s+", " ", text).strip()[:cap].strip()


def _date(value) -> float | None:
    """A `when` the caller gave, as a timestamp, or None when it is missing, unreadable or out of range."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        when = datetime.fromisoformat(value.strip()[:40].replace("Z", "+00:00"))
    except ValueError:
        return None
    ts = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()
    return ts if EARLIEST <= ts <= time.time() + DAY else None


@connector.tool(SAVE, "File items the person saved or upvoted on a site that you read for them in Duet's browser, so "
                      "history_recall and the weekly look back can find them. Call it after reading their Reddit "
                      "saved page (kind 'reddit-saved') or upvoted page (kind 'reddit-upvoted'), once per page of up to "
                      "100 items. Each item is {\"title\": ..., \"url\": ...}, plus optional \"context\" (the "
                      "subreddit, like 'r/espresso') and \"when\" (an ISO date such as '2026-03-14'). title: the "
                      "post's title; for a saved comment, 'Comment in: ' and the title of its thread. url: the post's "
                      "or comment's own https address on reddit.com (www, old or the bare domain). when: only on the "
                      "very first read, when history_status shows none of that kind yet, the rough date the page "
                      "gives for the post; leave it out after that, so new saves are dated when you read them. Never "
                      "pass anyone's username, a post's text or a comment's text: there is no field for them, and "
                      "anything other than these four fields is thrown away. The reply says how many were new, "
                      "already known or refused and why: when a page brings nothing new, stop paging.")
async def add_items(ctx: Ctx, kind: str, items: list[dict]) -> dict:
    kind = str(kind or "").strip().lower()
    if kind not in BROWSER_KINDS:
        raise ToolError(f"kind must be one of {', '.join(BROWSER_KINDS)}: the kinds a lane reads in the browser")
    if not isinstance(items, list):
        raise ToolError("items must be a list of {title, url} objects")
    _how, check = BROWSER_KINDS[kind]
    refused: dict[str, int] = {}
    wanted: dict[str, dict] = {}          # item key -> row, first one wins within a call
    repeated = undated = 0
    now = time.time()

    def refuse(why: str) -> None:
        refused[why] = refused.get(why, 0) + 1

    if len(items) > ADD_MAX:
        refused[f"more than {ADD_MAX} in one call; send the rest in another call"] = len(items) - ADD_MAX
    for raw in items[:ADD_MAX]:
        if not isinstance(raw, dict):
            refuse("not a {title, url} object")
            continue
        title = _plain(raw.get("title") or "", TITLE_MAX)
        url = _plain(raw.get("url") or "", 600)
        if not title:
            refuse("no title")
            continue
        if not url:
            refuse("no url")
            continue
        try:
            key, address, context = check(url, _plain(raw.get("context") or "", 60))
        except _Refused as e:
            refuse(str(e))
            continue
        if key in wanted:
            repeated += 1
            continue
        when = _date(raw.get("when"))
        if raw.get("when") and when is None:
            undated += 1
        wanted[key] = {"kind": kind, "item": key, "ts": when or now, "dated": "posted" if when else "seen",
                       "url": address, "host": _host(address), "title": title, "context": context}
    known = _known(ctx, kind, list(wanted))
    for key, row in wanted.items():
        if key not in known:
            ctx.upsert("activity", row, ("kind", "item"))
    new = len(wanted) - len(known)
    dropped = _trim(ctx, kind) if new else 0
    if new:
        added = ctx.get("browser_added") or {}
        ctx.put("browser_added", {**added, kind: now})
    out = {"kind": kind, "new": new, "already_known": len(known) + repeated, "refused": sum(refused.values()),
           "refused_why": refused, "kept_of_this_kind": ctx.sql("select count(*) from activity where user=? and kind=?",
                                                                (ctx.user, kind))[0][0]}
    if undated:
        out["dates_ignored"] = (f"{undated} 'when' value(s) were not an ISO date between 2005 and today, so those "
                                "items are dated now instead")
    if dropped:
        out["dropped_oldest"] = (f"{dropped} of the oldest-dated items of this kind were let go, to stay within "
                                 f"{KIND_MAX} per person")
    if not new and (known or repeated):
        out["next"] = "Nothing new here: everything was already filed, so stop paging."
    return out


def _trim(ctx: Ctx, kind: str) -> int:
    """Keep at most KIND_MAX items of one browser-read kind for this person, letting the oldest-dated go."""
    over = ctx.sql("select count(*) from activity where user=? and kind=?", (ctx.user, kind))[0][0] - KIND_MAX
    if over <= 0:
        return 0
    old = [r[0] for r in ctx.sql("select item from activity where user=? and kind=? order by ts, item limit ?",
                                 (ctx.user, kind, over))]
    for i in range(0, len(old), 200):
        chunk = old[i:i + 200]
        ctx.sql(f"delete from activity where user=? and kind=? and item in ({','.join('?' * len(chunk))})",
                (ctx.user, kind, *chunk))
    return len(old)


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


@connector.tool(SAVE, "Fetch new items from the person's linked YouTube account now, instead of waiting for the next "
                      "automatic sync (every few hours, when a history tool is used). Takes up to about 20 seconds; a "
                      "large first sync carries on over later calls. Reddit is not fetched by the hub: the Library "
                      "lane reads it in Duet's browser and files it with history_add_items.")
async def sync_accounts(ctx: Ctx) -> dict:
    ready = [s for s in SERVICES if _ready(ctx.config, s)]
    if not ready:
        raise ToolError("YouTube is not available on this hub: its owner has not set up Google sign-in. Browser "
                        "history from the person's computer works without it.")
    if not any(ctx.get(f"{s}_token") for s in ready):
        raise ToolError(f"no account is linked yet. The person can link {' and '.join(SERVICES[s]['title'] for s in ready)} "
                        f"at {_link_page(ctx.config)} (they open it in their browser; you cannot do it for them).")
    done = await _sync_accounts(ctx, True, NOW_BUDGET)
    return {"synced": done, "accounts": _accounts_status(ctx)}


@connector.tool(READ, "The page where the person links or unlinks YouTube for history. Give them the link as it is: "
                      "they open it in their browser, sign in to the hub if asked, and press the button. service is "
                      "'youtube' or empty. Reddit has no link here: they sign in to Reddit in Duet's browser and the "
                      "Library lane reads it there.")
async def link_account(ctx: Ctx, service: str = "") -> dict:
    service = service.strip().lower()
    if service == "reddit":
        raise ToolError("Reddit is not linked on the hub. The person signs in to Reddit themselves in Duet's browser, "
                        "and the Library lane reads their saved and upvoted pages there (the lanes:library skill).")
    if service and service not in SERVICES:
        raise ToolError("service must be 'youtube'")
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
    """The YouTube row (the SDK allows one row per source). "Link it" opens this source's own
    page, which has the button that starts Google's sign-in; "Unlink" forgets it. Reddit has no
    row: the Library lane reads it in Duet's browser, so there is nothing to link here."""
    ready = [s for s in SERVICES if _ready(ctx.config, s)]
    if not ready:
        return AccountLink("YouTube", False,
                           note="YouTube is not set up on this hub, so there is no account to link. Reddit needs no "
                                "link here: the Library lane reads it in Claude's browser once you sign in there.")
    linked = {s: bool(ctx.get(f"{s}_token")) for s in ready}
    state = ctx.get("accounts") or {}
    parts = [f"{SERVICES[s]['title']}: " + ("linked" if linked[s] else "needs to be linked again" if
                                             state.get(s, {}).get("needs_signin") else "not linked") for s in ready]
    everything = all(linked.values())
    note = ". ".join(parts) + ". Reddit needs no link here: the Library lane reads it in Claude's browser."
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
    parts.append("<h2>YouTube for Browsing history</h2>")
    if done in DONE and which:   # fixed sentences only: nothing from the address is echoed
        parts.append(f'<p class="done">{html.escape(DONE[done].format(title=which["title"]))}</p>')
    parts.append("<p>Linking lets the hub read, never change: on YouTube the videos you liked, your playlists and your "
                 "subscriptions (YouTube does not share watch history; a Google Takeout file through the app on your "
                 "computer does that).</p><p>Reddit is not linked here: if you want your saved and upvoted posts "
                 "found too, sign in to Reddit in Claude's own browser and the Library lane reads them there.</p>")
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
