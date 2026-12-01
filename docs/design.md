# How Lanes is put together, and why

Lanes started as a personal setup: about twenty single-purpose agents in a chat workspace, each
with a persona, a playbook, scheduled jobs and its own data access. It worked well and was
usable by exactly one person. Claude Duet has the same shape built in (groups, channels with
their own instructions, plugins, routines, custom connectors), so this project repackages the
ideas for people who don't want to run any of that.

Most of the value turned out to be in a few rules, not in the machinery: one front door, captures
that are never questioned, one home per truth, quiet by default, and "done" as a claim until it's
checked. The rest of this page is how each old mechanism was carried over.

## What became what

| In the original setup | In Lanes |
|---|---|
| One agent per job, each with a persona file | A channel. Its Instructions field holds the persona: voice, lane boundary, hard rules |
| A single front-door channel | Duet's default channel (Everything or Claude, depending on the account), driven by the `front-door` skill |
| Shared persona sections reused across agents | `plugin/blocks/`, composed into each lane's instructions, with a version marker so drift can be detected |
| A per-channel "load this playbook" prompt | The last lines of a channel's instructions name its skill |
| Playbooks with reference files | Plugin skills, with the lane catalog rendered into each skill's own `references/` |
| Scheduled scripts that decide whether to wake an agent | Duet routines that call the hub's `pulse` tool. The hub decides whether; the lane decides what to say; silence is the default |
| A task board for hand-offs between agents | Mostly unnecessary with one assistant. What's kept: the hand-off brief, the evidence report, and "For you:" asks that become tasks |
| Reactions as feedback | Reactions on lanes that post one item per message (Duet hands over the message id, not its words), plus one-word replies, recorded through a source's feedback tool |
| Per-agent tool access | The hub exposes only the sources its host offers and each person switched on, and every tool is READ, SAVE or WRITE |

## Three pieces

- **The plugin** (`plugin/`) is instructions only: lane packs, shared blocks and skills. It runs
  no code on anyone's machine except one generic `SessionStart` hook. A lane pack is a
  `lane.toml` (name, tier, group, icon, color, what it needs, its interview, reactions, page,
  routines and the domains it reaches) and an `instructions.md`.
- **The hub** (`hub/`) is a remote MCP server for sources Claude has no connector for. It is its
  own sign-in server, so the only credential a person types is the hub password on the hub's own
  page. One codebase runs for one owner or for several people, on SQLite or Postgres, and each
  person chooses their own sources at its `/account` page.
- **The Lanes app** (`app/`, with the companion in `companion/` inside it) runs on a person's own
  computer for sources that aren't on the internet. It is a Tauri window over the companion's
  local API: pair by pasting a link, a card per source, a preview of what would be sent. It only
  calls out to the hub, so no ports are opened. The companion still runs on its own from the
  command line.

Mail, calendar, documents and tasks are deliberately absent from the hub. Claude's own
connectors cover them, and lanes that need them (Daily, Reflect, Inbox) use those.

## Decisions worth knowing

- **Safety lives in the hub, not in hooks or prompts.** Confirmation of writes, the audit log,
  per-person separation and per-person source switches are enforced server-side, so they hold
  whether or not the plugin is installed and whatever the model does.
- **Lanes write their own instructions, through a card.** Duet can't write another channel's
  Instructions field, but a channel can propose its own on a card the person approves with one
  press of Update. So setup creates each channel and hands it a brief, and the lane sets itself
  up (`lane-start`): the fixed text first, then a short interview whose answers go in a `Yours:`
  section above the marker line. The marker's hash covers only the fixed part, so a lane's
  personal lines never make it look stale. A lane isn't reported as ready until a read-back shows
  its marker. Pasting is the fallback when the card tool is missing. `docs/duet-capabilities.md`
  has the probes behind this and the other platform facts.
- **One item per message, so reactions mean something.** Duet tells the agent which message was
  reacted to but not what it said, so lanes that take reactions (Daily, News, Home, Media,
  Outings) post one item per message and look the message up by id. Each pack declares what each
  emoji means. A reaction never places an order.
- **Pictures arrive as files.** Duet refuses Markdown images, and pages block outside images. So
  the hub hands cover art to the model as data from a tool (`media_poster`), the lane attaches it
  as a file, and pages embed pictures as data.
- **Outside addresses are named, not retried.** Duet blocks every outside address until the
  person allows it, and the agent can't see or change that list. Each pack lists the domains it
  reaches, setup ends with one list to add to Allowed Domains, and a "CONNECT tunnel failed" 403
  means "ask the person to allow this host", never a retry.
- **Hooks stay generic.** A hook isn't told which channel it runs in, so there are no per-lane
  hooks.
- **Nothing spends money on its own.** A WRITE tool's confirm value goes to the model, which
  makes it a speed bump with an audit trail and nothing stronger, so no hub tool spends. Shopping
  uses Duet's own shopping features and pays only through a wallet (Stripe Link or Shop Pay)
  where the person approves each purchase on their phone, after a read-back and a yes in words.
  The grocery cart tool can add to a cart but never check out.
- **Official ways in first.** Sources that needed a signed-in browser in the original setup were
  dropped or moved to official APIs (YouTube and Reddit history use each service's own sign-in).
  The one exception, sim racing, is marked experimental and keeps the sign-in on the person's
  computer.
- **The budget is never stored.** Finance answers, the forecast included, are worked out on the
  person's computer and relayed live.
- **Encryption at rest protects copies, not data from the host.** Stored sign-ins, per-person
  documents and queued work are sealed with a key the host holds. Columns the database has to
  search (note text, history addresses and titles) stay readable, and the guides say so.

## Where it stands

What the first plan left out and has since been built: Postgres alongside SQLite, a per-person
choice of sources, encryption at rest, pairing by link instead of copied tokens, and a desktop
app so the companion no longer needs a technical person to set up.

What is still not done:

- An all-in-one hosted option, so nobody has to run a hub of their own.
- Signed installers. The app's installers are built for Linux, macOS and Windows but unsigned,
  and the macOS and Windows builds have never been run.
- Key rotation for the hub's encryption key.
- A tool that moves an existing SQLite hub's data to Postgres.
- Notes that are both searchable and encrypted. Today a note's text stays readable so the
  database can search it.
- Per-person rate limits beyond the daily cap on place lookups.

Two things from the first plan were dropped on purpose. There is no SPEND kind of tool, because
no hub tool spends. And the hooks that would have tagged captures and guarded writes went once it
was clear what a hook can and can't see in Duet.
