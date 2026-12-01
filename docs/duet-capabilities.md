# Duet capabilities

Anthropic's public docs confirm that Duet has channels, plugins and account-level connectors,
but say nothing about how plugins load there. Everything below was either seen first-hand or is
still open. The rest of the project adapts to this page, so update it when a test is run.

## Known so far

| Capability | Status | Source |
|---|---|---|
| Plugin skills load | Yes | Seen first-hand |
| Duet creates channels on request (name, group, icon, color) | Yes | Seen first-hand |
| An agent can change its own channel's instructions | **By proposal**: it posts a card with the new text, and the change happens when the person presses Update. It has no tool for another channel's instructions | Probe 0.3.0, 2026-12-01 |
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
| Reactions reach the agent | Yes: the emoji, a count, who reacted, and the id of the message reacted to. **Not the message's words**, so the agent matches the id to what it posted | Probe 0.3.0 |

## Probe 0.3.0 (2026-12-01)

Run in a throwaway channel. What it settled:

| Question | Answer | What it means for Lanes |
|---|---|---|
| Can a lane write its own instructions? | Through a card the person approves with one press. The card tool says instructions hold up to 2,000 characters | The paste step becomes "press Update". The budget (`INSTRUCTION_LIMIT`, 1,999 so the text stays under 2,000) now has to hold the personal part too |
| Another channel's instructions? | Readable, never writable | A new lane has to set its own, so the creating agent hands it a brief |
| Posting into another channel | `message_project` sends that channel's Claude a hidden note, when the person asked for it | The creating agent can hand the brief over directly; the person only opens the channel |
| Creating a channel | `create_project` takes a name, a purpose and a template. Group, icon and color are set afterwards with `update_project` | `setup` and `add-lane` create, then update |
| Icons | checklist, calendar, email, dollarSign, chart, globe, mapPin, home, box, slides, folder, edit, search, heart, people, briefcase, book, plane, car, food, bag, gift, sprout, music | Packs name icons from this list, and `lint` checks them. Reflect uses `sprout` |
| Colors | fig, coral, peach, clay, pencil, matcha, mineral, cloud, sky, heather | Same. Reflect uses `matcha` |
| The front door | This account has no "Everything" channel. The default is the main chat, called "Claude", and it has an instructions field other channels can read | Skills say "the main chat (Everything, or Claude on some accounts)" and find it by being the default, not by name |
| Reactions | See the table above. A reaction carries a message id and no text | One item per message, and the lane looks the message up by id |
| An image in a message | **Markdown images are refused** ("text must not contain script-scheme links, markdown images, or HTML resource-fetch tags"). A file saved in the channel's files can be attached | Cover art has to arrive as a file, so the hub hands the picture over as data from a tool, not as an address |
| Outside addresses | Everything is blocked until allowed: both test fetches failed with "CONNECT tunnel failed, response 403". The agent cannot see or change the allowed list | Lanes name the exact domains to allow, and treat that 403 as "ask the person to allow this domain" |
| Pages | Can be created, pinned, and republished by a routine. A page blocks outside images, and what it shows is fixed when it is published | Pages embed pictures as data, and a routine republishes them. Whether a routine's run has connector tools is not yet seen |
| Chat search | Works across channels and older chats when "Search and reference chats" is on | The lane brief can also be found this way |
| Notion and Evernote | Both can be connected (neither is, on the tested account) | The notes home can live in either |
| Shopping without a plugin | Browses shops and fills carts in a cloud browser, watches prices with routines, pays only through Stripe Link or Shop Pay | The Shopping lane uses these and adds nothing of its own |

Still open: whether a routine's run can call connector tools when it republishes a page, whether a
picture returned by a hub tool can be saved and attached to a message, and whether the main chat
can change its own instructions the same way a channel can.

## The instructions card's rules (seen 2026-12-01)

In a real run, the instructions card refused text that broke any of these five rules:

1. No `<` right before a letter or `/`, so a placeholder like `<what to do>` breaks it.
2. No emoji, or other characters with invisible code points (variation selectors, zero-width
   joiners and spaces, direction marks, soft hyphens). Most emoji carry one of these.
3. No tabs.
4. No `]` right before `[` or `:`.
5. Under 2,000 characters in all.

What Lanes does about them: `card_problems` in `tools/lanes.py` checks the five rules and
`card_safe` makes the mechanical repairs. `lint` fails any pack that breaks a rule, checked with
its placeholders filled in as well as unfilled, and `generated_problems` holds everything a pack
contributes to plain printable ASCII, so reactions are written as words in the channel text
(thumbs-up, heart, thumbs-down, question mark, double exclamation). `INSTRUCTION_LIMIT` is 1,999,
counted in UTF-16 units to be safe. The skills that post a card (`lane-start`, `tune-lane`,
`add-lane` and `doctor`) check the text against `references/card-rules.md` first and, if the
card still refuses it, change one thing and try again, up to three times, before handing the
text over to paste.

Still open about the card and Duet's browser:

| Question | How to test | What depends on it |
|---|---|---|
| Does a plain emoji with no invisible parts (one code point, no variation selector) pass the card? | Post a card whose text holds one such emoji, then the same text with the emoji plus U+FE0F | Whether a person's `Yours:` lines could keep an emoji; packs stay ASCII either way |
| Does the card count characters or UTF-16 units? | Post texts of exactly 1,999 and 2,000 units where several characters are emoji outside the Basic Multilingual Plane, and see which is refused | `size()` in `tools/lanes.py` counts UTF-16 units, the stricter guess |
| Does a sign-in in Duet's browser survive into a later conversation, and into a routine's run? | Sign in to a site in Duet's browser, start a new conversation in the same channel and open the site again; then let a routine open it | Whether the Home lane's cart and the Library lane's Reddit read need a fresh sign-in each time; both treat being signed out as normal for now |
| Do store sites and Reddit accept Duet's cloud browser? | Open a grocery store's site and reddit.com in Duet's browser, sign in, search, and add one item to a cart | Whether store setup and the Reddit read work at all, or meet a "prove you're human" wall |
| Can the person type a password or a phone code into that browser themselves? | Open a sign-in page in Duet's browser and ask the person to sign in, including a code sent to their phone | The whole "you sign in yourself" approach; the lanes never type a password |

## To test

Tests 1 to 4 use the throwaway plugin in `spike/probe-plugin/`. Zip that folder, upload it under
Customize > Plugins, open Duet, and say "run the lanes probe". Paste the ten-line report here.

| # | Question | How to test | Result | What depends on it |
|---|---|---|---|---|
| 1 | Do hooks fire, and which events? | Probe line 3 | Yes: all three events fired; `PreToolUse` fires before every tool call | Whether `plugin/hooks/` ships for Duet at all |
| 2 | Can a skill read its own `references/` files? | Probe line 2 | Yes | The whole catalog design (`tools/lanes.py build`) |
| 3 | Where does Duet run, and is there a shell? | Probe line 4 | Cloud computer, shell works | Whether hook commands could ever run |
| 4 | Can Duet read channel instructions back? | Probe lines 5 and 6 | Yes, this channel's and another's | `doctor`'s marker check (fallback: person pastes the last line) |
| 5 | Length limit for channel instructions | Paste 2,000, 4,000 and 8,000 characters into a test channel and see where it cuts off | The instructions card says 2,000 characters (Probe 0.3.0) and refuses longer text (see the card's rules below); longer pastes not tried | `INSTRUCTION_LIMIT` in `tools/lanes.py` (1,999) |
| 6 | Nested groups, icon and color by request | Ask Duet: "create a group Test, a group Inner inside it, and a channel Probe in Inner with a sun icon in amber" | Groups nest. Icon and color come from fixed lists (no sun, no amber) and are set with `update_project` after `create_project` (Probe 0.3.0) | `setup` step 3 |
| 7 | Routines: created by request? per channel? | Probe line 7, then ask Duet to create one in the test channel | | The `[[routine]]` entries in each `lane.toml` |
| 8 | Does the main thread take custom instructions? | Look in the app | The main chat has an instructions field (Probe 0.3.0). Whether it can change its own, as a channel can, is still open | How `front-door` gets triggered (fallback: its skill description plus a memory entry) |
| 9 | Are reactions readable? | Probe line 9 | Can't tell in 0.1.0. Yes in Probe 0.3.0: emoji, count, who, and the message id, not its words | Feedback by reaction vs. one-word replies |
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
- Duet can't write another channel's instructions, but Probe 0.3.0 showed a channel can propose its own on a card the person approves with Update. So `setup` and `add-lane` create the channel and hand it a brief, and the lane itself (`lane-start`) posts the card and reads it back. Pasting a code block is only the fallback when the card tool is missing. A lane isn't reported as ready until its marker line is there.
