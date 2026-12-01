# Hosting a Lanes hub

This guide is for the person who runs a hub, for themselves or for a few people they know. It
assumes you're comfortable with a command line and have a machine that stays on. `hub/README.md`
is the reference (every setting, what's tested and what isn't); this is the path through it.

## What you're taking on

A hub is one small Python process with a SQLite file. It needs very little: it runs happily on a
home server, a spare mini PC or the smallest cloud instance. What it does need is an HTTPS
address Claude can reach from the internet, and someone who keeps it updated and backed up.

If you host for other people, you can read what the hub stores for them: synced notes and
browsing history sit in the database as plain text. Tell them that before you invite them. I'd
keep a shared hub to a household or a few friends, since shared mode has only been run in tests
so far.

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

`LANES_HUB_CONNECTORS` is a comma-separated list. Restart the hub after changing it.

| Source | Lane | What you have to provide |
|---|---|---|
| `news` | News | Nothing |
| `groceries` | Home | Nothing for the list. Prices and cart need a free Kroger developer app |
| `places` | Outings | A Google Maps Platform key with the Places API (New). Google bills lookups to it, so each person is capped at 60 a day. A Reddit app is optional |
| `notes`, `history` | Library | A companion on the person's computer |
| `media` | Media | A companion, and Overseerr or Jellyseerr on their network |
| `finance` | Money | A companion with the `finance` extra, and an Actual Budget server |
| `racing` | Sim Racing | A companion on a computer where they're logged in to iRacing. Experimental |
| `countdown` | (adds to Daily) | Nothing. It's the small example from the connector guide |

Keys go in the environment as `LANES_<NAME>`; `hub/.env.example` lists them. A key you set is
shared by everyone on the hub.

## 5. Companions

Sources that live on someone's computer arrive through the companion, which calls out to the
hub and never the other way round. Each computer gets its own token:

```
lanes-hub device add laptop              # shown once; goes in that computer's settings file
lanes-hub device list
lanes-hub device remove laptop           # that computer stops syncing straight away
```

On a shared hub, add `--user sam` so the hub knows whose computer it is. The rest happens on
their side: `companion/README.md`.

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

Two things shared mode does not do yet: everyone gets the same set of sources, and the only
per-person limit is the daily one on place lookups.

## 7. Look after it

- **Back it up.** Everything is in the data folder (`~/.local/share/lanes-hub` by default, the
  `hub-data` volume with Docker): `hub.db` and `audit.jsonl`. Copy the folder while the hub is
  stopped, or use `sqlite3 hub.db ".backup copy.db"` while it runs. Treat backups like the
  folder itself: they hold synced notes, history and any linked store sign-in as they are.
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
- The database is not encrypted. It's as private as the data folder, which is created so only
  your account can read it.

## When something's off

- **Claude says it couldn't reach the address:** check `/healthz` from outside your network,
  and that the address is on port 443.
- **The sign-in page loads but connecting fails afterwards:** `LANES_HUB_URL` doesn't match the
  address Claude was given. They have to be identical.
- **"Invalid host" or a 421 from the hub:** the proxy is rewriting the Host header. The hub only
  answers for its public host name and for localhost.
- **A companion says the hub doesn't know its token:** the device was removed, or the token was
  pasted with a stray space. Make a new one.
- **A companion source answers `connected: false`:** the source is on, but that computer has
  never synced. Run `lanes-companion sync` there and read what it says.
- **Places lookups fail:** the Maps key is missing, or the Places API (New) isn't enabled on its
  project.
