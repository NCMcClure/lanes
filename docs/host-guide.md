# Hosting a Lanes hub

This guide is for the person who runs a hub, for themselves or for a few people they know. It
assumes you're comfortable with a command line and have a machine that stays on. `hub/README.md`
is the reference (every setting, what's tested and what isn't); this is the path through it.

## What you're taking on

A hub is one small Python process with a SQLite file (or a Postgres database, for a bigger
group). It needs very little: it runs happily on a home server, a spare mini PC or the smallest
cloud instance. What it does need is an HTTPS address Claude can reach from the internet, and
someone who keeps it updated, backed up, and holds on to its encryption key.

If you host for other people, you can read what the hub stores for them. The hub encrypts what
it keeps, but you hold the key, and synced notes and browsing history have to stay searchable, so
they sit in the database as plain text. Tell people that before you invite them. I'd keep a
shared hub to a household or a few friends, since shared mode has only been run in tests so
far.

## 1. Install it

With [uv](https://docs.astral.sh/uv/):

```
git clone <this repository> lanes && cd lanes/hub
uv sync
export LANES_HUB_URL=https://hub.example.com
uv run lanes-hub init        # choose the hub password, 12 characters or more
uv run lanes-hub serve       # listens on 127.0.0.1:8765
```

Or with Docker, which keeps the data in a named volume and runs the hub read-only as an
unprivileged user:

```
cd lanes/hub
cp .env.example .env         # set LANES_HUB_URL
docker compose run --rm hub lanes-hub init
docker compose up -d
```

`LANES_HUB_URL` has to be the exact public address, with no trailing slash and no `/mcp`. The
sign-in is built from it, and tokens are bound to it, so changing it later means everyone
connects again.

`lanes-hub init` also makes the hub's encryption key. Before you go further, read
[Keep the encryption key](#8-keep-the-encryption-key): where the key lives by default is fine
for trying the hub out, and not where I'd leave it.

To keep the uv install running on Linux, a systemd user service is enough:

```
[Unit]
Description=Lanes hub
After=network-online.target

[Service]
WorkingDirectory=%h/lanes/hub
EnvironmentFile=%h/.config/lanes-hub.env
ExecStart=%h/lanes/hub/.venv/bin/lanes-hub serve
Restart=on-failure

[Install]
WantedBy=default.target
```

Put the settings in that environment file, make it readable only by you (`chmod 600`), and run
`loginctl enable-linger $USER` so the service starts without you logging in.

## 2. Give it an HTTPS address

The hub only listens on the machine it runs on. Something in front of it has to terminate HTTPS
and forward to `127.0.0.1:8765`. Whatever you choose, **use the standard HTTPS port**. Claude
refused to connect to an address on port 10000 when I tried, and no request ever reached the
hub.

1. **Cloudflare Tunnel.** No open ports and no public IP needed, which is why I use it. You
   need a domain on Cloudflare.

   ```
   cloudflared tunnel login
   cloudflared tunnel create lanes-hub
   cloudflared tunnel route dns lanes-hub hub.example.com
   ```

   Then in `~/.cloudflared/config.yml`:

   ```
   tunnel: lanes-hub
   credentials-file: /path/to/the/file/the/create/step/printed.json
   ingress:
     - hostname: hub.example.com
       service: http://127.0.0.1:8765
     - service: http_status:404
   ```

   and `sudo cloudflared service install` to keep it running. Only the hub's hostname is routed;
   nothing else on the machine becomes reachable.
2. **A reverse proxy on a public host.** With Caddy this is two lines, and it gets the
   certificate for you: `hub.example.com { reverse_proxy 127.0.0.1:8765 }`.
3. **Tailscale Funnel.** Works only if port 443 on that machine is free for Funnel, since the
   other Funnel ports are not standard.
4. **Claude's MCP tunnels.** I haven't tried these with the hub.

Check it from outside your network: `https://hub.example.com/healthz` should answer
`{"ok": true, ...}`.

## 3. Connect it in Claude

In Claude, open Customize, then Connectors, add a custom connector, and enter
`https://hub.example.com/mcp`. Claude registers itself, a sign-in page from your hub opens, and
you type the hub password there. After that, "connect my hub" in Duet lists the sources it
found and the lanes each one unlocks.

## 4. Choose the sources

`LANES_HUB_CONNECTORS` is a comma-separated list of the sources the hub offers. With one owner,
everything offered is on; on a shared hub each person switches on what they want (see
[Sharing it](#6-sharing-it)). Restart the hub after changing it.

| Source | Lane | What you have to provide |
|---|---|---|
| `news` | News | Nothing |
| `groceries` | Home | Nothing for the list. Prices and cart need a free Kroger developer app |
| `places` | Outings | A Google Maps Platform key with the Places API (New). Google bills lookups to it, so each person is capped at 60 a day. A Reddit app is optional |
| `notes` | Library, or a notes home | The Lanes app on the person's computer |
| `history` | Library | The Lanes app for browser history and a YouTube Takeout file. Linking YouTube or Reddit accounts needs an app at each service (below) |
| `media` | Media | The Lanes app, and Overseerr or Jellyseerr on their network |
| `finance` | Money | The Lanes app, and an Actual Budget server |
| `racing` | Sim Racing | The Lanes app on a computer where they're logged in to iRacing. Experimental |
| `countdown` | (adds to Daily) | Nothing. It's the small example from the connector guide |

Keys go in the environment as `LANES_<NAME>`; `hub/.env.example` lists them. A key you set is
shared by everyone on the hub.

### YouTube and Reddit for `history`

Once you set these up, each person can link their own YouTube or Reddit account from their
account page, and the hub fetches what they liked, saved and subscribed to. Both are optional,
and `history` works without them.

**YouTube.** In Google Cloud, enable the YouTube Data API v3, configure the OAuth consent screen
with the `youtube.readonly` scope, and create an OAuth client of type "Web application" with
`<hub url>/link/history/youtube` as an authorized redirect URI. Put its ID and secret in
`LANES_GOOGLE_CLIENT_ID` and `LANES_GOOGLE_CLIENT_SECRET`. One honest caveat: while the consent
screen is in "Testing", only the test users you list can link, and Google ends their sign-in
after 7 days, so they'd have to link again every week.

**Reddit.** Make an app of type "web app" at reddit.com/prefs/apps with
`<hub url>/link/history/reddit` as its redirect address, and put its ID and secret in
`LANES_REDDIT_CLIENT_ID` and `LANES_REDDIT_CLIENT_SECRET`, plus your Reddit username in
`LANES_REDDIT_USERNAME` (Reddit wants it in the User-Agent). The hub asks for the `history` and
`identity` scopes. The same app serves `places`, where a "script" app is enough on its own. The
caveat here is bigger: press reports (which I haven't confirmed against Reddit's own
announcement) say Reddit stopped approving new API apps on 2026-10-31 and ends its public data
API in March 2027. So only a host who already has an approved Reddit app can use this part, and
it may stop working.

## 5. The Lanes app on people's computers

Sources that live on someone's computer arrive through the Lanes app (the companion, underneath),
which calls out to the hub and never the other way round. Each computer is paired with a link:

```
lanes-hub device pair laptop             # a link that works once, for 15 minutes
lanes-hub device list                    # paired computers, and links still waiting
lanes-hub device remove laptop           # that computer stops syncing straight away
```

On a shared hub, add `--user sam` so the hub knows whose computer it is. Send the link over a
channel you trust; the person pastes the whole thing into the app, which trades it for that
computer's own token, so no token is ever copied by hand. The code sits after the `#`, so a
browser that opens the link by mistake never sends it to the hub, and only shows a page saying
to paste it into the app.

`lanes-hub device add laptop` still prints a token for someone running the companion from the
command line, with a pairing link beside it. The rest happens on their side:
`companion/README.md`.

## 6. Sharing it

Set `LANES_HUB_MODE=multi` before the first `lanes-hub init` (a hub that already has an owner's
data is not converted for you). Then:

```
lanes-hub user add sam       # prints a link: good once, for 7 days
lanes-hub user invite sam    # a fresh link, when sam forgets the password
lanes-hub user list
lanes-hub user remove sam    # ends sam's access and deletes everything kept for sam
```

Send the link over a channel you trust. The person chooses their own password on that page; you
never see or set it. Point them at `docs/user-guide.md` for the rest.

**Each person chooses their own sources.** `LANES_HUB_CONNECTORS` is what the hub offers;
`LANES_HUB_DEFAULT_CONNECTORS` is what a new person has on until they choose for themselves
(`news` unless you set it, and it can only name sources the hub offers). People switch sources on
and off at the hub's `/account` page, where they also link store, YouTube or Reddit accounts and
can delete what the hub keeps for one source. A switched-off source's tools aren't shown to them,
calls to it are refused, and their computer's syncs for it are turned away. Switching off keeps
the data; the delete link removes it. You can do the same from the command line:

```
lanes-hub user sources sam                          # what sam has on, and which are defaults
lanes-hub user sources sam --on places --off news   # as sam could at /account
```

I'd keep the default small. A source that needs a computer, an outside sign-in or your paid keys
is better as a choice each person makes, and every source on adds tools to their Claude's
context.

One thing shared mode does not do yet: the only per-person limit is the daily one on place
lookups.

## 7. Postgres, for a bigger hub

SQLite, one file in the data folder, suits one person or a household, and it's what I'd use
until it isn't. Postgres is for a hub shared widely enough that one file on one disk is the
wrong home. Set `LANES_HUB_DATABASE_URL` to a `postgresql://` address; the audit log stays a file
in the data folder either way.

With Docker, the Compose file has a `postgres` profile that starts a database next to the hub.
Switch it on with three lines in `.env`:

```
COMPOSE_PROFILES=postgres
POSTGRES_PASSWORD=<a new password, letters and digits>
LANES_HUB_DATABASE_URL=postgresql://lanes:<the same password>@db:5432/lanes
```

then `docker compose run --rm hub lanes-hub init` and `docker compose up -d` as before. With uv,
install the driver with `uv sync --extra postgres` and point the setting at your own server.

Decide before people start using the hub: there's no tool that moves an existing SQLite hub's
data to Postgres.

## 8. Keep the encryption key

The hub encrypts what it keeps for people (linked sign-ins, preferences and lists, work queued
for their computers) so that a copy of the database without the key gives none of it away. It
doesn't protect anything from you, since you hold the key.

The key is 32 random bytes in base64. The hub looks for it in this order:

1. `LANES_HUB_KEY`, the key itself.
2. `LANES_HUB_KEY_FILE`, a file holding it.
3. `hub.key` in the data folder, which the hub makes (readable only by its account) the first
   time it starts.

That third one is the catch: a key sitting next to a SQLite file does little against someone
who copies the whole folder. So once the hub is running, I'd move the key somewhere else: into
your secret store as `LANES_HUB_KEY`, or a file on another disk named by `LANES_HUB_KEY_FILE`.
`lanes-hub key new` prints a fresh key if you'd rather set one before the first start; it
changes nothing by itself. On Postgres the database already lives apart from the data folder, so
the default file is a reasonable home there.

**Back the key up separately from the database.** Without it, what the hub has encrypted can't
be read by anyone, you included: people would lose their lists and preferences and have to link
their accounts again. The hub knows this, so if its database holds encrypted values and the key
is missing or wrong, it refuses to start rather than make a new key. There's no key rotation
yet.

A hub that ran before encryption existed seals each old value the next time it's written.
`lanes-hub encrypt` seals them all at once. Backups made before that still hold them in the clear,
so replace or delete those.

## 9. Look after it

- **Back it up.** With SQLite, everything is in the data folder (`~/.local/share/lanes-hub` by
  default, the `hub-data` volume with Docker): `hub.db`, `audit.jsonl` and, unless you moved it,
  `hub.key`. Copy the folder while the hub is stopped, or use `sqlite3 hub.db ".backup copy.db"`
  while it runs. With Postgres, back up the database with your usual tools and the data folder
  for the audit log. Keep the key's copy apart from these backups, since the two together give
  everything away. Backups still hold synced notes and history as plain text.
- **Update it.** `git pull`, then `uv sync` and restart (or `docker compose up -d --build`).
  After a plugin update, people run "check my lanes" in Duet to see which channels have newer
  instructions.
- **Watch it.** `audit.jsonl` has one line per tool call: who, which tool, the names of the
  arguments (never their values) and how it ended. A line with `"outcome": "crash"` is a bug
  worth reporting.
- **Forgotten password.** Single mode: run `lanes-hub init` again. Shared mode: `lanes-hub user
  invite <name>`.

## What the hub protects, and what it doesn't

The short version, with the detail in `hub/README.md`:

- Passwords and tokens are stored hashed, tokens only work at this hub's address, and five wrong
  passwords in fifteen minutes lock that name for fifteen. Someone who knows the address can
  keep a person locked out by guessing, but can't guess their way in.
- A tool that changes something outside the hub does nothing on its first call. It returns a
  preview and a one-time value, and only a second call with that value does the work. That value
  goes to the model, so it's a speed bump with an audit trail, not proof a person agreed. No
  tool spends money.
- Feed addresses that lead to your own network are refused, and the hub connects to the exact
  address it checked.
- Linked sign-ins, each person's preferences and lists, and work queued for their computers are
  encrypted at rest, tied to the person and source they belong to. That protects a copied
  database or backup, as long as the key isn't copied with it. It doesn't protect anything from
  you.
- Notes' text and browsing history addresses and titles are not encrypted, since the hub has to
  search them. They're as private as the database, and the data folder is created so only your
  account can read it.

## When something's off

- **Claude says it couldn't reach the address:** check `/healthz` from outside your network,
  and that the address is on port 443.
- **The sign-in page loads but connecting fails afterwards:** `LANES_HUB_URL` doesn't match the
  address Claude was given. They have to be identical.
- **"Invalid host" or a 421 from the hub:** the proxy is rewriting the Host header. The hub only
  answers for its public host name and for localhost.
- **The hub won't start and talks about its encryption key:** the key it found isn't the one the
  database was written with, or it found none. Put back the original (`LANES_HUB_KEY`,
  `LANES_HUB_KEY_FILE` or `hub.key`); nothing has been changed in the meantime.
- **A pairing link says expired or already used:** each link works once, for fifteen minutes.
  Run `lanes-hub device pair` again.
- **The Lanes app says the hub doesn't know this computer:** the device was removed. Make a new
  pairing link.
- **A source answers that it's switched off:** on a shared hub, that person hasn't switched it
  on. They can at `/account`, or you can with `lanes-hub user sources`.
- **A companion source answers `connected: false`:** the source is on, but that computer has
  never synced. Check the app's activity screen there, or run `lanes-companion sync` and read
  what it says.
- **Places lookups fail:** the Maps key is missing, or the Places API (New) isn't enabled on its
  project.
