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
| Pairing links for the Lanes app (`lanes-hub device pair`, a one-time code traded for the device token) | Tested in the suite with the hub in-process and the companion's local API on a real loopback socket. **Not yet paired from the desktop app against a real hub** |
| `media` source (taste signals, search, requests through Overseerr or Jellyseerr) | Tested with stand-in services, and read paths run against a real Jellyseerr, Tautulli, Radarr and Sonarr. **A real request has not been placed** |
| `media_poster` (cover art handed to the model as data, fetched by the companion) | Tested in the suite against stand-ins only |
| `finance` source (Actual Budget: accounts, transactions, a month, two optional changes) | Read paths checked against a real budget and matched an existing tool to the cent. **The two changes have only run against a stand-in** |
| `finance_project` (a rough forecast for the next few months, worked out on the person's computer) | Tested in the suite against an invented budget with round numbers |
| `history` from linked YouTube and Reddit accounts | Tested against one stand-in for Google and Reddit behind the hub's real requests. **Never run against YouTube or Reddit** |
| `history` from a Google Takeout file (YouTube watch history, read by the companion) | Tested in the suite with a made-up file |
| `pulse` (lets a scheduled check stay silent unless something is worth saying) | Working, tested |
| Docker image and Compose file | Built and started once; sign-in metadata and the health check answered |
| `places` source (Google Places lookups with travel time, a shortlist, feedback) | Lookups run against the real Places API. The optional Reddit part is **tested against a stand-in only** |
| `racing` source (iRacing results, ratings, schedule, telemetry takeaways). Experimental | Run end to end against a real iRacing account from a Chrome sign-in on Linux. **The Firefox path has only read a test profile** |
| Single-owner mode | Working, in daily use |
| Shared mode (several people, invitations, per-person data) | Tested in the suite, including two people who cannot see each other's data. **Never run for real people** |
| Per-person sources (each person switches their own on at `/account`; tool lists, calls, `pulse` and companion syncs follow it) | Tested in the suite. **Never run for real people** |
| Encryption at rest (AES-256-GCM for stored sign-ins, per-person documents and queued work) | Tested in the suite, including a wrong key, a missing key and a value moved to another person's row |
| Postgres as well as SQLite (`LANES_HUB_DATABASE_URL`) | The whole suite run against a real Postgres 17 container as well as SQLite, and CI runs both |
| Connected from Claude as a custom connector (registration, sign-in, tool calls) | Working, in daily use |
| Rate limits per person beyond place lookups, key rotation, a SQLite to Postgres migration tool | Not started |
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

The first `init` makes an encryption key at `hub.key` in the data folder unless `LANES_HUB_KEY` or
`LANES_HUB_KEY_FILE` says otherwise. Move it somewhere apart from the database and keep a copy:
without it, nothing the hub encrypted can be read again. `docs/host-guide.md` goes through the
key, Postgres and sharing step by step.

| Setting | Default | Meaning |
|---|---|---|
| `LANES_HUB_URL` | `http://127.0.0.1:8765` | Public address. Must be https unless loopback |
| `LANES_HUB_DATA` | `~/.local/share/lanes-hub` | SQLite database (if used), audit log and default key file (folder is created 0700) |
| `LANES_HUB_HOST`, `LANES_HUB_PORT` | `127.0.0.1`, `8765` | Where it listens |
| `LANES_HUB_CONNECTORS` | `news,groceries` | Comma-separated sources the hub offers. Also available: `places`, `countdown` (the small example from the connector guide), and with a companion `notes`, `history`, `media`, `finance`, `racing`. With one owner every offered source is on |
| `LANES_HUB_DEFAULT_CONNECTORS` | `news` | Shared hubs: what a person has on until they choose at `/account`. Must be sources the hub offers |
| `LANES_HUB_MODE` | `single` | `multi` shares the hub between several people (below) |
| `LANES_HUB_AUTH` | `oauth` | `none` is for local development and is refused off loopback, and in shared mode |
| `LANES_HUB_ALLOW_PRIVATE_URLS` | off | `1` lets feeds point at your own network. Refused in shared mode |
| `LANES_HUB_DATABASE_URL` | unset (SQLite) | A `postgresql://` address to keep the rows in Postgres. Needs the `postgres` extra (`uv sync --extra postgres`; the Docker image has it) |
| `LANES_HUB_KEY` | unset | The encryption key: 32 random bytes in base64 (`lanes-hub key new` prints one) |
| `LANES_HUB_KEY_FILE` | `<LANES_HUB_DATA>/hub.key` | A file holding the key, used when `LANES_HUB_KEY` is unset. Made on first start if missing and the database holds nothing encrypted |
| `LANES_KROGER_CLIENT_ID`, `LANES_KROGER_CLIENT_SECRET` | unset | Switch on store lookup and the cart for `groceries` |
| `LANES_GOOGLE_MAPS_KEY` | unset | Needed by `places`: a Google Maps Platform key with the Places API (New) enabled. Google bills lookups to it, so each person gets 60 a day |
| `LANES_REDDIT_CLIENT_ID`, `LANES_REDDIT_CLIENT_SECRET` | unset | Optional. For `places` a "script" app from reddit.com/prefs/apps is enough; for linking Reddit in `history` it has to be a "web app" with `<LANES_HUB_URL>/link/history/reddit` as its redirect address |
| `LANES_REDDIT_USERNAME` | unset | The Reddit username of whoever registered the app, for the User-Agent Reddit asks for |
| `LANES_GOOGLE_CLIENT_ID`, `LANES_GOOGLE_CLIENT_SECRET` | unset | Optional for `history`: an OAuth client of type "Web application" with `<LANES_HUB_URL>/link/history/youtube` as a redirect URI, the YouTube Data API v3 enabled and the `youtube.readonly` scope on the consent screen |

In Docker's `.env` there are also `COMPOSE_PROFILES=postgres` and `POSTGRES_PASSWORD`, which start
a Postgres 17 container next to the hub (see `.env.example` and `compose.yaml`).

### Commands

```
lanes-hub init [--password-stdin]        # data folder and key; in single mode, the owner's password
lanes-hub serve                          # run the hub
lanes-hub device pair <name> [--user u]  # a pairing link for the Lanes app: once, for 15 minutes
lanes-hub device add <name> [--user u]   # a device token for a command-line companion, plus a pairing link
lanes-hub device list | remove <name> [--user u]
lanes-hub user add | invite | remove <name>    # shared mode only
lanes-hub user list
lanes-hub user sources <name> [--on a,b] [--off c]   # show or switch one person's sources
lanes-hub encrypt                        # seal every value still kept in the clear from before encryption
lanes-hub key new                        # print a fresh key for LANES_HUB_KEY; changes nothing
```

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
lanes-hub device pair laptop --user sam   # a pairing link for sam's computer
```

The person opens their link, chooses a password, and the page gives them the address to add in
Claude. From then on they sign in with their name and that password. You never see or set it.

Everything a source keeps is filed under the person it belongs to, and every tool call runs as
the person whose sign-in it carries. Each person chooses their own sources at `/account`, out of
the ones in `LANES_HUB_CONNECTORS`; until they do, `LANES_HUB_DEFAULT_CONNECTORS` decides. A
switched-off source's tools are not listed to them, calls to it are refused, `pulse` skips its
gates and their companion's syncs for it are refused. The same page links outside accounts
(a store, YouTube, Reddit) and deletes what the hub keeps for one source. `lanes-hub user sources`
does the switching from the command line. What's shared is the hub itself and any keys you gave
it (the store lookup, the maps key), which everyone's lookups are billed to.

If you host for other people, they are trusting you with whatever they sync. You hold the
encryption key, so you can read everything the hub keeps; their synced notes and browsing
history are in the database as plain text, and their budget answers pass through the hub's
memory on the way to Claude. Say so before you invite anyone, and suggest the app's exclude lists
for anything they'd rather you never held.

SQLite suits a household or a small group. For more people than that, use Postgres
(`LANES_HUB_DATABASE_URL`, or the Compose `postgres` profile). Choose before people start: there
is no tool that moves a SQLite hub's data across.

### Sources that live on someone's computer

`notes`, `history`, `media`, `finance` and `racing` work through the companion (see
`companion/README.md`), which runs on the person's own computer, usually inside the Lanes desktop
app, and only ever calls out to the hub. It holds a request open, so a lookup or an addition
reaches it within a second or two and the tool call waits for the real result. Switch the sources
on, then pair that computer:

```
lanes-hub device pair laptop     # a link to paste into the Lanes app: once, for 15 minutes
lanes-hub device list
lanes-hub device remove laptop   # stops that computer syncing straight away
```

The app trades the link's code for that computer's own token, so nobody copies a token by hand.
The code sits after `#`, so a browser that opens the link never sends it to the hub.

What the hub keeps differs by source:

- **Notes and history:** a copy (the notes' text; visited addresses and titles, including
  YouTube watches from a Takeout file), so they can be searched while the computer is off. History
  is kept for about 400 days. The copy is not encrypted, because the database has to search it.
- **YouTube and Reddit, if linked:** liked videos, playlists and subscriptions (titles, channel
  names, addresses); saved and upvoted posts and comments (titles, subreddit, address, never
  authors or text). The sign-in tokens are encrypted. Unlinking forgets them and asks the service
  to revoke them; what was fetched stays until the person deletes the source's data at
  `/account`.
- **Media:** a snapshot of what was watched and a pool of candidates, plus which titles were
  suggested and how they landed, and up to 60 recently used posters. Searches and requests are
  relayed live.
- **Finance:** nothing. Every answer, the forecast included, is worked out on the person's
  computer and passes through without being stored; the audit log records that a tool was called,
  never a figure.
- **Racing:** a snapshot of their own last 40 races, ratings and schedule, and one takeaway per
  telemetry file. Other drivers' names never leave the person's computer, and neither does the
  iRacing sign-in.

`places` needs no companion. It keeps a home base (as vague as the person likes: a neighbourhood
is enough), their preferences, and which places were suggested, saved, visited or disliked.

### YouTube and Reddit in history (optional)

Each person links their own accounts from `/account`, once the host has set up an app at each
service (the settings above; `.env.example` has the steps). Two caveats. A Google app whose
consent screen is left in "Testing" only lets the test users you list link, and Google ends their
sign-in after 7 days. And press reports, which I haven't confirmed against Reddit's own
announcement, say Reddit stopped approving new API apps on 2026-10-31 and ends its public data
API in March 2027, so only a host who already has an approved Reddit app can use that part, and
it may stop working.

### Store lookup for groceries (optional)

The shopping list and staples need nothing. Prices, aisles and the cart work for Kroger-family
stores in the US (Kroger, Ralphs, Fred Meyer, King Soopers, Smith's and the rest), and need a
free developer app: create one at developer.kroger.com with the Products and Cart APIs, register
`<LANES_HUB_URL>/link/groceries/callback` as its redirect address, and put its ID and secret in
the two settings above. Each person links their store account from `/account`. Kroger's public
API can add to a cart and nothing else, so the hub can't read a cart, remove from it or check
out.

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
- Values that have to be usable again (linked sign-ins, each person's preferences, lists and
  snapshots, work queued for their companion) are encrypted with AES-256-GCM, each bound to the
  person, source and field it belongs to, so a value copied onto another row fails to open. A key
  that doesn't match the database stops the hub at startup, and a missing key is never replaced
  by a new one while encrypted values exist.
- Pairing links work once, for fifteen minutes, and repeated wrong codes from one address are
  locked out like passwords.

Three honest limits. Encryption protects a copy of the database (a backup, a disk image, a dump)
from someone without the key; it does not protect anything from the host, who holds the key, and
a key left in the data folder next to a SQLite file does little against someone who copies the
folder. Columns the database has to search or match stay readable: a note's title and body,
history's addresses and titles, and ids, times and names. And the confirm value goes to the
model, so it is a speed bump with an audit trail, not proof that a person agreed; nothing that
spends money should rely on it.

## Writing a source

`docs/connector-guide.md` walks through it, using `lanes_hub/connectors/countdown.py` as the
worked example: the three kinds of tool, tables and search that run on both databases,
encryption, gates for `pulse`, outside sign-ins and the `/account` page, sources fed by the
companion, and tests on both backends.
