# Lanes hub

The hub is a small server that gives Claude access to sources it has no built-in connector for.
It speaks MCP over HTTPS, so it's added in Claude as a custom connector, and it's its own sign-in
server, so the only credential a person ever types is the hub password on the hub's own page.

Mail, calendar, documents and tasks are deliberately not here: Claude's Google, Microsoft and
Todoist connectors already cover those.

## State of things

| Piece | State |
|---|---|
| Sign-in (OAuth 2.1 with PKCE, dynamic client registration, rotating refresh tokens) | Working, tested |
| Connector SDK (READ / SAVE / WRITE tools, previews with one-time confirm values, audit log) | Working, tested |
| `news` source (RSS/Atom feeds and topic searches, de-duplication, feedback, preferences) | Working, tested |
| `groceries` source: one shopping list, staples learned from what gets bought | Working, tested |
| `groceries` store lookup and cart (Kroger-family stores) | Tested against a stand-in for Kroger's API only, **never against the real one** |
| Companion sync (device tokens, queued additions, live relay) with the `notes` and `history` sources | Working, tested end to end with the real companion |
| `media` source (taste signals, search, requests through Overseerr or Jellyseerr) | Tested with stand-in services, and read paths run against a real Jellyseerr, Tautulli, Radarr and Sonarr. **A real request has not been placed** |
| `finance` source (Actual Budget: accounts, transactions, a month, two optional changes) | Read paths checked against a real budget and matched an existing tool to the cent. **The two changes have only run against a stand-in** |
| `pulse` (lets a scheduled check stay silent unless something is worth saying) | Working, tested |
| Docker image and Compose file | Built and started once; sign-in metadata and the health check answered |
| `places` source (Google Places lookups with travel time, a shortlist, feedback) | Lookups run against the real Places API. The optional Reddit part is **tested against a stand-in only** |
| `racing` source (iRacing results, ratings, schedule, telemetry takeaways). Experimental | Run end to end against a real iRacing account from a Chrome sign-in on Linux. **The Firefox path has only read a test profile** |
| Single-owner mode | Working, in daily use |
| Shared mode (several people, invitations, per-person data) | Tested in the suite, including two people who cannot see each other's data. **Never run for real people**, and it uses the same SQLite file as single mode, which suits a household or a small group, not a public service |
| Connected from Claude as a custom connector (registration, sign-in, tool calls) | Working, in daily use |
| Postgres, per-person choice of sources, rate limits per person | Not started |
| Client ID metadata documents | Not needed so far: Claude registers itself |

## Running it

```
cd hub
uv sync
export LANES_HUB_URL=https://hub.example.com   # the address Claude will reach it at
uv run lanes-hub init                          # choose the hub password (12+ characters)
uv run lanes-hub serve                         # listens on 127.0.0.1:8765
```

Or with Docker, which keeps the data in a named volume and runs the hub read-only as an
unprivileged user:

```
cd hub
cp .env.example .env                           # set LANES_HUB_URL
docker compose run --rm hub lanes-hub init
docker compose up -d
```

Put it behind something that terminates HTTPS and forwards to `127.0.0.1:8765`, and that Claude
can reach from the internet (a reverse proxy on a public host, Cloudflare Tunnel, Tailscale
Funnel, or Claude's MCP tunnels). Use the standard HTTPS port: Claude would not connect to an
address on port 10000 when I tried, which rules out Tailscale Funnel on a machine whose 443 is
taken. Then add `https://hub.example.com/mcp` as a custom connector.

| Setting | Default | Meaning |
|---|---|---|
| `LANES_HUB_URL` | `http://127.0.0.1:8765` | Public address. Must be https unless loopback |
| `LANES_HUB_DATA` | `~/.local/share/lanes-hub` | Database and audit log (folder is created 0700) |
| `LANES_HUB_HOST`, `LANES_HUB_PORT` | `127.0.0.1`, `8765` | Where it listens |
| `LANES_HUB_CONNECTORS` | `news,groceries` | Comma-separated sources to switch on. Also available: `places`, `countdown` (the small example from the connector guide), and with a companion `notes`, `history`, `media`, `finance`, `racing` |
| `LANES_HUB_MODE` | `single` | `multi` shares the hub between several people (below) |
| `LANES_HUB_AUTH` | `oauth` | `none` is for local development and is refused off loopback |
| `LANES_HUB_ALLOW_PRIVATE_URLS` | off | `1` lets feeds point at your own network. Refused in shared mode |
| `LANES_KROGER_CLIENT_ID`, `LANES_KROGER_CLIENT_SECRET` | unset | Switch on store lookup and the cart for `groceries` |
| `LANES_GOOGLE_MAPS_KEY` | unset | Needed by `places`: a Google Maps Platform key with the Places API (New) enabled. Google bills lookups to it, so each person gets 60 a day |
| `LANES_REDDIT_CLIENT_ID`, `LANES_REDDIT_CLIENT_SECRET` | unset | Optional for `places`: a "script" app from reddit.com/prefs/apps, so leads and local talk can come from subreddits |

### Sharing a hub

By default a hub has one owner. With `LANES_HUB_MODE=multi` it serves several people, each with
their own sign-in and their own data:

```
export LANES_HUB_MODE=multi
lanes-hub init                       # creates the data folder; no password to choose
lanes-hub user add sam               # prints a link, good once, for 7 days
lanes-hub user invite sam            # a new link, when sam forgets the password
lanes-hub user list
lanes-hub user remove sam            # ends sam's access and deletes everything kept for sam
lanes-hub device add laptop --user sam
```

The person opens their link, chooses a password, and the page gives them the address to add in
Claude. From then on they sign in with their name and that password. You never see or set it.

Everything a source keeps is filed under the person it belongs to, and every tool call runs as
the person whose sign-in it carries. What's shared is the hub itself: the sources switched on,
and any keys you gave it (the store lookup, the maps key), which everyone's lookups are billed
to.

If you host for other people, they are trusting you with whatever they sync. You can read the
hub's database, which holds their synced notes and browsing history as plain text, and their
budget answers pass through the hub's memory on the way to Claude. Say so before you invite
anyone, and suggest the companion's exclude lists for anything they'd rather you never held.

### Sources that live on someone's computer

`notes`, `history`, `media`, `finance` and `racing` work through the companion (see `companion/README.md`),
which runs on the person's own computer and only ever calls out to the hub. It holds a request
open, so a lookup or an addition reaches it within a second or two and the tool call waits for
the real result. Switch the sources on, then make a
token for that computer:

```
lanes-hub device add laptop      # shown once; goes into the companion's settings
lanes-hub device list
lanes-hub device remove laptop   # stops that computer syncing straight away
```

What the hub keeps differs by source:

- **Notes and history:** a copy (the notes' text; visited addresses and titles), so they can be
  searched while the computer is off. The copy is not encrypted: it is as private as the hub's
  data folder.
- **Media:** a snapshot of what was watched and a pool of candidates, plus which titles were
  suggested and how they landed. Searches and requests are relayed live.
- **Finance:** nothing. Every answer is relayed live from the person's computer and passes
  through without being stored; the audit log records that a tool was called, never a figure.
- **Racing:** a snapshot of their own last 40 races, ratings and schedule, and one takeaway per
  telemetry file. Other drivers' names never leave the person's computer, and neither does the
  iRacing sign-in.

`places` needs no companion. It keeps a home base (as vague as the person likes: a neighbourhood
is enough), their preferences, and which places were suggested, saved, visited or disliked.

### Store lookup for groceries (optional)

The shopping list and staples need nothing. Prices, aisles and the cart work for Kroger-family
stores in the US (Kroger, Ralphs, Fred Meyer, King Soopers, Smith's and the rest), and need a
free developer app: create one at developer.kroger.com with the Products and Cart APIs, register
`<LANES_HUB_URL>/link/groceries/callback` as its redirect address, and put its ID and secret in
the two settings above. Kroger's public API can add to a cart and nothing else, so the hub can't
read a cart, remove from it or check out.

## What it protects, and what it doesn't

- The hub's own passwords, access tokens, refresh tokens and authorization codes are stored hashed.
- Tokens are bound to this hub's address; one issued for another server is refused.
- Five wrong passwords end a sign-in attempt, and five misses in fifteen minutes lock that name
  for fifteen. (The lock is the trade-off: someone who knows the hub's address can keep its owner
  locked out by guessing, but cannot guess their way in.)
- The sign-in page gives the same answer for a wrong name and a wrong password.
- Every tool call is written to `audit.jsonl` with argument names, never values.
- Feed addresses that resolve to private or loopback addresses are refused, and the hub connects
  to the exact address it checked, so a name can't answer "public" once and "private" a moment
  later.
- A WRITE tool does nothing on its first call: it returns a preview and a one-time confirm value
  tied to the exact arguments.

Two honest limits. Sign-ins at outside services (today: a linked store account) have to be
usable again, so those tokens sit in the database as they are, and so do synced notes and
history; all of it is protected only by the data folder's permissions, so treat that folder like
a password file. The confirm value goes to the model, so it is a speed bump with an audit
trail, not proof that a person agreed; nothing that spends money should rely on it.

## Writing a source

`docs/connector-guide.md` walks through it, using `lanes_hub/connectors/countdown.py` as the
worked example: the three kinds of tool, storage, gates for `pulse`, outside sign-ins, sources
fed by the companion, and tests.
