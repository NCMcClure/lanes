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
| A single front-door channel | Duet's main thread, driven by the `front-door` skill |
| Shared persona sections reused across agents | `plugin/blocks/`, composed into each lane's instructions, with a version marker so drift can be detected |
| A per-channel "load this playbook" prompt | The last lines of a channel's instructions name its skill |
| Playbooks with reference files | Plugin skills, with the lane catalog rendered into each skill's own `references/` |
| Scheduled scripts that decide whether to wake an agent | Duet routines that call the hub's `pulse` tool. The hub decides whether; the lane decides what to say; silence is the default |
| A task board for hand-offs between agents | Mostly unnecessary with one assistant. What's kept: the hand-off brief, the evidence report, and "For you:" asks that become tasks |
| Reactions as feedback | One-word replies, recorded through a source's feedback tool |
| Per-agent tool access | The hub exposes only the sources its host switched on, and every tool is READ, SAVE or WRITE |

## Three pieces

- **The plugin** (`plugin/`) is instructions only: lane packs, shared blocks and skills. It runs
  no code on anyone's machine except one generic `SessionStart` hook. A lane pack is a
  `lane.toml` (name, group, color, what it needs, its routines) and an `instructions.md`.
- **The hub** (`hub/`) is a remote MCP server for sources Claude has no connector for. It is its
  own sign-in server, so the only credential a person types is the hub password on the hub's own
  page. One codebase runs for one owner or for several people.
- **The companion** (`companion/`) runs on a person's own computer for sources that aren't on
  the internet. It only calls out to the hub, so no ports are opened.

Mail, calendar, documents and tasks are deliberately absent from the hub. Claude's own
connectors cover them, and lanes that need them (Daily, Reflect, Inbox) use those.

## Decisions worth knowing

- **Safety lives in the hub, not in hooks or prompts.** Confirmation of writes, the audit log
  and per-person separation are enforced server-side, so they hold whether or not the plugin is
  installed and whatever the model does.
- **Duet can't write a channel's Instructions field.** Every skill that creates or changes a
  lane hands the text to the person to paste, then reads it back to check. A lane isn't reported
  as ready until its marker line is there. `docs/duet-capabilities.md` has the tests behind this
  and the other platform facts.
- **Hooks stay generic.** A hook isn't told which channel it runs in, so there are no per-lane
  hooks.
- **Nothing spends money.** A WRITE tool's confirm value goes to the model, which makes it a
  speed bump with an audit trail and nothing stronger. Shopping is research only, and the
  grocery cart tool can add to a cart but never check out.
- **Official ways in first.** Sources that needed a signed-in browser in the original setup were
  dropped or moved to official APIs. The one exception, sim racing, is marked experimental and
  keeps the sign-in on the person's computer.
- **The budget is never stored.** Finance answers are relayed live from the person's computer.

## Where it departs from the first plan

- Shared mode uses the same SQLite file as single mode. Postgres, a per-person choice of
  sources and per-person rate limits were planned and not built, which is why the host guide
  suggests keeping a shared hub small.
- There is no SPEND kind of tool, because there is no tool that spends.
- The hooks that would have tagged captures and guarded writes were dropped once it was clear
  what a hook can and can't see in Duet.
- There is no installer for the companion yet, so sources that need it still take a technical
  person to set up.
