# Duet capabilities

Anthropic's public docs confirm that Duet has channels, plugins and account-level connectors,
but say nothing about how plugins load there. Everything below was either seen first-hand or is
still open. The rest of the project adapts to this page, so update it when a test is run.

## Known so far

| Capability | Status | Source |
|---|---|---|
| Plugin skills load | Yes | Seen first-hand |
| Duet creates channels on request (name, group, icon, color) | Yes | Seen first-hand |
| Duet can set or edit a channel's custom instructions | **No**: it can read them, but only the person can fill in the Instructions field | Seen first-hand, 2026-11-30 |
| Custom (remote MCP) connectors work, including from scheduled runs | Yes | Seen first-hand |
| Groups nest; channels do not | Yes | Seen first-hand |
| Per-channel icon, color and custom instructions | Yes | Seen first-hand |
| Plugin hooks fire: `SessionStart`, `UserPromptSubmit`, `PreToolUse` | Yes | Probe, 2026-11-30 |
| A skill can read its own `references/` files | Yes | Probe |
| Duet runs on a cloud computer with a shell | Yes | Probe (`echo ok` ran) |
| Duet lists groups and channels, and reads any channel's instructions | Yes | Probe |
| Duet lists routines and has a tool to create them | Yes (creation not exercised) | Probe |
| Memory | **Off on the tested account**. The channel's own settings list it as on, and describe it as per channel: each channel writes its own part and can read every other channel's | Probe |
| The hub connects as a custom connector using dynamic client registration alone (no client ID metadata document needed) | Yes | Connected 2026-11-30; hub log shows `/register`, sign-in, `/token`, then tool calls |
| A connector address on a non-standard port (`:10000`) | **Refused**: "Couldn't reach this address", and no request reached the hub, though the address answered from the public internet | Tried 2026-11-30 |
| A hook can find the plugin's own files (`CLAUDE_PLUGIN_ROOT` is set) | Yes | Probe 0.2.0 |
| A hook is told which channel it runs in | **No**: only a session id, the transcript path, the working folder and the event name | Probe 0.2.0 |
| Reactions readable | **Unknown**: none seen, no way found to read them | Probe |

## To test

Tests 1 to 4 use the throwaway plugin in `spike/probe-plugin/`. Zip that folder, upload it under
Customize > Plugins, open Duet, and say "run the lanes probe". Paste the ten-line report here.

| # | Question | How to test | Result | What depends on it |
|---|---|---|---|---|
| 1 | Do hooks fire, and which events? | Probe line 3 | Yes: all three events fired; `PreToolUse` fires before every tool call | Whether `plugin/hooks/` ships for Duet at all |
| 2 | Can a skill read its own `references/` files? | Probe line 2 | Yes | The whole catalog design (`tools/lanes.py build`) |
| 3 | Where does Duet run, and is there a shell? | Probe line 4 | Cloud computer, shell works | Whether hook commands could ever run |
| 4 | Can Duet read channel instructions back? | Probe lines 5 and 6 | Yes, this channel's and another's | `doctor`'s marker check (fallback: person pastes the last line) |
| 5 | Length limit for channel instructions | Paste 2,000, 4,000 and 8,000 characters into a test channel and see where it cuts off | | `INSTRUCTION_LIMIT` in `tools/lanes.py` (2,000 for now) |
| 6 | Nested groups, icon and color by request | Ask Duet: "create a group Test, a group Inner inside it, and a channel Probe in Inner with a sun icon in amber" | | `setup` step 3 |
| 7 | Routines: created by request? per channel? | Probe line 7, then ask Duet to create one in the test channel | | The `[[routine]]` entries in each `lane.toml` |
| 8 | Does the main thread take custom instructions? | Look in the app | | How `front-door` gets triggered (fallback: its skill description plus a memory entry) |
| 9 | Are reactions readable? | Probe line 9 | Can't tell | Feedback by reaction vs. one-word replies |
| 10 | MCP elicitation in custom connectors | Not tried yet | | Confirmation flow for WRITE tools |
| 12 | What does a hook receive? | Probe 0.2.0, line 11: the hook's input and whether `CLAUDE_PLUGIN_ROOT` is set | `CLAUDE_PLUGIN_ROOT` is set. The input names no channel or conversation | Whether a hook can know which channel it is in, and whether hooks can run scripts shipped in the plugin |
| 13 | Is memory usable once switched on, and shared across channels? | Turn memory on for the account, rerun probe line 10 | | Where the setup record lives (today: the notes home first) |
| 11 | How do plugin updates reach existing channels? | Bump a pack version, reinstall, run `doctor` | | The drift and update story |

## Probe report

Run on 2026-11-30 with probe 0.1.0, and again with 0.2.0 for line 11.

1. Skill loaded: yes.
2. Reference file: opened, line read back correctly.
3. Hooks: `SessionStart`, `UserPromptSubmit` and `PreToolUse` (once before each tool call) all fired.
4. Where it runs: a cloud computer, not the person's machine. Shell works.
5. Channels: can list groups and channels, and read the instructions of the current channel and of another.
6. Channel instructions: read back with an exact character count (154 on the test channel).
7. Routines: can list them (Morning brief, Heartbeat). Has a tool to create one; not used.
8. Connectors: Context7, fal, Gmail (not connected), Google Calendar, Google Drive (not connected), Todoist. Only Context7's tools were loaded in that chat.
9. Reactions: can't tell.
10. Memory: not on for the account, so not readable or writable. The channel's own settings list memory as on, set up so each channel writes its own part and can read every other channel's.
11. Hook input (`SessionStart`): `session_id`, `transcript_path`, `cwd`, `scratchpad_dir`, `hook_event_name` and `source`. Nothing names the channel. `CLAUDE_PLUGIN_ROOT` points at the plugin's synced folder.

## What changed because of it

- The plugin now ships `hooks/hooks.json` with a `SessionStart` hook that tells every session Lanes is installed, that the main thread is the front door, and where the setup record lives.
- The setup record's first home is the notes home, not memory, since memory can be off.
- `doctor` reads channel instructions directly; asking the person to paste a marker is only a fallback.
- Connector tools may not all be loaded in a chat, so skills say to look for the connector before concluding it is missing.
- Hooks stay generic. A hook can't tell which channel it is in, so there is no per-lane hook: the one `SessionStart` line tells the model how to work that out from the channel's own instructions. The planned capture-tagging hook is dropped for the same reason (it would fire in every lane, not just the front door).
- No hook guards the hub's WRITE tools. The hub already refuses a write without its confirm value, and a second gate in the plugin would only cover people who installed the plugin.
- Hooks could run scripts shipped in the plugin, since `CLAUDE_PLUGIN_ROOT` is set. Nothing needs that yet.
- If memory is switched on it is shared across channels, which is what the setup record needs. It stays second choice after the notes home until that has been seen working.
- Duet can't write a channel's instructions, so `setup`, `add-lane`, `tune-lane` and `doctor` hand the full text over in a code block for the person to paste, then read it back to check it landed. A lane isn't reported as ready until its marker line is there.
