---
name: setup
description: First-time setup of Lanes. Use when the person asks to set up Lanes, get started with it, organize their channels, or says they just installed the plugin. Interviews them briefly, offers to look through their connected accounts for lane ideas, proposes a few lanes, starts the front door, creates the channels and leaves each one a brief so it can set itself up.
---

# Lanes setup

A lane is one channel with one job: its own voice, rules and playbook. Your job is to get the
person from "just installed" to a working front door and a few lanes in one short conversation.
They may not be technical, so never mention files, markers, settings formats or this skill's
internals unless they ask.

Read `references/catalog.md` now. It lists every lane pack with its tier; each pack's full text
is in `references/lanes/<id>.md`. `references/record-and-brief.md` has the shape of the setup
record and of a lane brief; read it before step 4.

How lanes get their instructions now: you cannot write another channel's instructions, but a
channel can propose its own. So you create each channel and hand it a brief, and the channel
itself (the `lane-start` skill) posts its instructions as a card the person approves with one
press of Update. Duet's tool names may change, so look for each capability below by what it
does; the names in parentheses are what they were last seen as.

## 1. Two things to check first

- **Chat search.** Try one search of their chats with the chat search tool. If it fails or says
  the feature is off, tell them in two lines: "Please turn on Search and reference chats in
  Claude's settings (under Capabilities on most accounts). Your lanes use it to find what
  other channels said, and a new lane uses it to find the notes I leave it." Then carry on.
- **The default channel.** Find it by being the default (the one Duet opens to, which every
  account has), never by its name. Some accounts call it "Everything", others "Claude". Use the
  name their account shows whenever you mention it. This is the front door.

## 2. Interview (short)

Every question carries a default, so "yes" is a full answer. At most three messages in all.

1. What should you call them, and what do they most want help with? Offer the core lanes from
   the catalog as plain-language options, not as a table of ids.
2. **Discovery offer.** Right after their first answer, offer once: "If you like, I can spend a
   few minutes looking through your connected accounts (mail, calendar, tasks, documents) to
   suggest lanes that fit how you actually live. I'd look at subjects, senders, event titles
   and document names, not what's inside them. Want me to?" Go ahead only on a clear yes, and
   follow `references/discovery.md` exactly. Anything short of yes: skip it, no second ask.
3. Which apps hold their tasks, calendar, email and notes? Check which connectors are connected
   before asking, and only ask about the gaps. A connector can be connected without its tools
   being loaded in this chat, so look for it before calling it missing.
4. How much should lanes reach out on their own: quiet (kickoff and wrap only), normal (plus up
   to 3 check-ins a day), or active (up to 6)? And the hours they never want to hear from you.

Defaults: tone warm and brief, quiet hours 9pm to 8am, outreach normal, groups as the catalog
suggests. Don't ask what a default covers.

## 3. Propose

One message:

- The front door first: one line saying that their default channel (by its name on their
  account) becomes the place to drop anything, and it gets filed.
- Then 2 to 4 lanes, grouped, one line each on what it does for them. Propose **core** lanes by
  default. Bring up an extra lane only when they named that interest or discovery found a clear
  signal for it, and a custom lane only from a discovery pattern or their own words. Never
  assume a hobby, a pet, a media server, a budget app or technical skill.
- Anything a chosen lane needs that isn't connected yet, with the one step to connect it. A
  lane with a missing need is still created; say what it can't do until the connector is on.
- One line on how it works: "I'll create each channel and leave it a note with what it needs;
  you open it, it sets itself up, and you press Update once to approve its instructions." Their
  yes to the plan is their go-ahead for those notes.
- Say the rest of the catalog can be added any time with "add a lane".

Wait for a yes or edits. Regrouping, renaming and nesting groups are fine; channels cannot be
nested inside channels.

## 4. Save the setup record, with a brief per lane

Before creating anything, save the setup record in its first home that works: their notes home
(follow the `notes-home` skill, which holds the filing rules for whichever notes home they use:
Notion, Evernote, Google Drive, OneDrive, or a notes folder through the hub), else memory if it
is on and a save actually lands, else a "Lanes settings" channel. The record holds a brief for
every lane you are about to start, the front door included, so a lane can still find its brief
if the hidden note never arrives. Shapes and the fallback for the settings channel are in
`references/record-and-brief.md`.

## 5. Start the front door here

If you are in the default channel, start it now: follow the `lane-start` skill for the lane
`everything`, using the brief you just saved. The interview answers they already gave count as
answered, so its own interview is usually one "yes". Skip its closing domain list; you give one
list for everything at the end.

Whether the main chat accepts an instructions card is not yet known. If the card tool is
missing here, or the card is refused or never takes effect, say so in one plain line ("This
chat won't take instructions on your account, so I'll rely on Lanes' built-in reminder to treat
it as the front door") and move on. Don't hand over a paste block for the main chat unless they
ask; the plugin's start-of-session line already tells every session that this is the front door.

If you are not in the default channel, leave the front door its brief with the note tool (step
7) and include it in the list of channels to open.

## 6. Create the lanes

For each lane, from its `references/lanes/<id>.md`:

1. Create the channel with the tool that creates a channel (`create_project`): its name, a
   one-sentence purpose in their words, and the default template.
2. Then set its group, icon and color with the tool that updates a channel (`update_project`).
   Use the exact icon and color the reference file names. Where it says "closest built-in to",
   pick the nearest from Duet's icons (checklist, calendar, email, dollarSign, chart, globe,
   mapPin, home, box, slides, folder, edit, search, heart, people, briefcase, book, plane, car,
   food, bag, gift, sprout, music) and colors (fig, coral, peach, clay, pencil, matcha,
   mineral, cloud, sky, heather). If two lanes in one group would share a color, shift one.
   Create a group first if it doesn't exist.
3. Don't create routines or pages here. The lane creates its own once it is running, in its
   own channel, at times that fit.

If channels can't be created at all, don't stall: read `references/manual-setup.md`.

## 7. Hand each lane its brief

For each new channel, send its brief with the tool that sends another channel's Claude a hidden
note (`message_project`). Then one line per channel to the person: "Open **Daily**: it will set
itself up and ask you to press Update." If it just sits there when they open it, saying "start
this lane" gets it going.

No note tool: the briefs are already in the setup record, so tell them to open each channel and
say "start this lane".

## 8. Close

One message, five or six lines: what now exists, the channels to open (in the order that helps
most), and that the default channel (by its name) is their front door. Then, only if any chosen
lane lists "Domains to allow", end with the one list described below.

**Allowed Domains.** Duet blocks every outside address until the person allows it, and you can't
see or change that list. Collect the "Domains to allow" of every lane you set up ("the person's
hub host" means their hub's host name from the record), drop repeats, and end with exactly this
shape:

> One thing only you can do: in Claude's settings, add these to Allowed Domains: `a.example`, `b.example`. Claude can't reach any outside site until you allow it.

Nothing more on it. If a lane later hits a 403 that says "CONNECT tunnel failed", the fix is to
name that one host for them to allow, never to retry.

## Rules

- One home per truth: tasks only in the task app, keeps only in the notes home, preferences
  only in the setup record. Never start a second list of something that already has a home.
- Never invent a connector, icon or color name. Use what is actually offered.
- A lane isn't ready until its own channel has read back its instructions with the last line in
  place. Don't report lanes as working at the end of setup; report them as created and waiting
  to be opened.
- Changing an existing lane is `tune-lane`; adding one later is `add-lane`; checking everything
  is `doctor`.
