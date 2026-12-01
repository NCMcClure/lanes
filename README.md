# Lanes

Lanes turns Claude Duet into a set of single-purpose channels. Each channel (a "lane") has one
job, its own voice and rules, and a playbook behind it, so the Daily channel plans your day, the
Inbox channel sorts your mail, and neither one wanders into the other's work. You set it up by
having a short conversation, and the only manual step is pasting each channel's instructions in.

I built this because I'd put a lot of time into a personal multi-agent setup that I really like, and
almost none of it was usable by anyone who didn't want to run a server. Duet has the same shape
built in (groups, channels, per-channel instructions, plugins, connectors), so this is my attempt
to pass along the parts that mattered.

## The ideas behind it

- **One front door.** You drop anything in the main thread and it gets filed. You never have to
  decide where something goes.
- **Captures are never questioned.** A fragment is filed by best guess, and the reply names where
  it went, so a one-word correction fixes it.
- **One home per truth.** Tasks live in your task app, notes in your notes home, preferences in
  one setup record. No second lists.
- **Quiet by default.** Lanes that have nothing worth saying post nothing, and check-ins back off
  when you don't answer.
- **"Done" is a claim until it's checked.** Finished work is reported with what was verified and
  what wasn't.

## What's here

| Folder | What it is | State |
|---|---|---|
| `plugin/` | The plugin: twelve lane packs, shared instruction blocks, and the skills | Built. The first eight lanes have been run in Duet; Outings, Sim Racing, Pet and Shopping have not yet |
| `hub/` | The connector hub: sign-in for one person or several, the connector SDK, and the `news`, `groceries`, `places`, `notes`, `history`, `media`, `finance` and `racing` sources | Built and tested; in daily use for one person. Sharing it between people is tested but has never been run for real |
| `companion/` | The local agent for sources that live on your machine or network: notes, browser history, a media server, a budget, sim racing | Built and running on Linux; never run on macOS or Windows |
| `tools/` | `lanes.py` builds and lints the packs; `privacy_scan.py` fails on anything personal or secret | Working, run in CI |
| `docs/` | The guides below, the design notes, and what's known about Duet's capabilities | Written |
| `spike/probe-plugin/` | A throwaway plugin that reports which plugin features Duet loads | Used for `docs/duet-capabilities.md` |

Where to read next:

- **You want to use it:** `docs/user-guide.md`.
- **You'll run a hub, for yourself or a few people:** `docs/host-guide.md`.
- **You want to add a data source:** `docs/connector-guide.md`.
- **You want to know why it's built this way:** `docs/design.md`.

Lanes so far: **Daily** (morning kickoff and evening wrap), **Reflect** (weekly review),
**Inbox** (email triage and drafts, never sends), **News** (a short daily pick from your own
feeds), **Home** (one shopping list that learns your staples), **Library** (finds what you
read, watched or wrote down), **Media** (picks from what you actually watch, and requests to
your own server), **Money** (where your budget stands, read live and never stored),
**Outings** (places to eat and things to do near you, each checked first), **Sim Racing**
(your iRacing results and one coaching point from your own laps; experimental), **Pet** (a
health record for your pet, kept in your notes) and **Shopping** (purchase research that never
buys). Daily, Reflect, Inbox, Pet and Shopping only need what Duet already has (a task app,
mail and calendar, a place for notes, web search); News, Home and Outings need a hub, which
`hub/README.md` covers, and Library, Media, Money and Sim Racing also need the companion on
your computer (`companion/README.md`). The main thread is handled by
the `front-door` skill, and `nudges` adds optional check-ins through the day.

## Trying it

1. Make the plugin file with `python3 tools/lanes.py zip` (it lands in `dist/lanes-plugin.zip`),
   or take it from a CI run's artifacts, and upload it in Claude under Customize > Plugins.
2. Open Duet and say "set up Lanes". It creates the channels, then gives you each one's
   instructions to paste into that channel's Instructions field, since Duet can't fill that
   field in itself.
3. Later: "add a lane for X", "check my lanes", or just correct a lane in plain words and it
   will save the change.

In Claude Code, the repository is also a plugin marketplace:

```
/plugin marketplace add NCMcClure/lanes
/plugin install lanes@lanes
```

or `claude --plugin-dir plugin` to load it for one session from a checkout.

## Working on it

Lane packs live in `plugin/lanes/<id>/` (a `lane.toml` and an `instructions.md`), and the shared
paragraphs every lane reuses live in `plugin/blocks/`. A skill can only count on reading files in
its own folder, so the build step renders each pack into the skills that need it:

```
python3 tools/lanes.py build     # render packs into the skills
python3 tools/lanes.py lint      # broken packs, over-budget instructions, personal data
python3 tools/lanes.py check     # generated files stale or hand-edited
python3 -m unittest discover -s tests
python3 tools/privacy_scan.py    # the whole repository: names, hosts, home folders, keys
cd hub && uv run pytest          # the hub and the companion
```

Every channel's instructions end with a marker like `[lanes:daily v1 4c1f0a9e]`. The hash comes
from the instruction text, which is how the `doctor` skill can tell an up-to-date lane from one
that drifted or was cut off.

## Keeping personal things out

This was generalized from one person's own setup, so the risk of a name, a host name or a key
riding along with the code is real. `tools/privacy_scan.py` runs in CI on every file git would
publish. It looks for shapes that are never right in a public repository (workspace IDs, private
network names, home folders, real email addresses, API keys) and for a list of specific words
kept as hashes in `tools/private-terms.sha256`, so the list itself doesn't publish them. If you
contribute, add your own with `python3 tools/privacy_scan.py add <word>`.

## Open questions

Duet's plugin behaviour isn't documented yet, so it gets tested instead. Still open: how long
channel instructions can be, whether reactions are readable, and how a plugin update reaches
channels that already exist. `docs/duet-capabilities.md` lists each one with how to test it and
what depends on the answer.

## License

MIT; see `LICENSE`. The copyright line and the marketplace entry's owner both say "Lanes
contributors" for now.
