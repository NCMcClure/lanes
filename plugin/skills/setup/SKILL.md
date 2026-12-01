---
name: setup
description: First-time setup of Lanes. Use when the person asks to set up Lanes, get started with it, organize their channels, or says they just installed the plugin. Interviews them briefly, proposes groups and channels, creates them with icons and colors, hands over each channel's instructions to paste in, and saves a setup record.
---

# Lanes setup

A lane is one channel with one job: its own voice, rules and playbook. Your job here is to get
the person from "just installed" to a few working lanes in one short conversation. They may not
be technical. Never mention files, markers, TOML or this skill's internals unless they ask.

Read `references/catalog.md` now. It lists every lane pack; each pack's full text is in
`references/lanes/<id>.md`.

## 1. Interview (short)

Ask these in at most two messages, with sensible defaults offered so "yes" is a full answer:

1. What should they be called, and what do they most want help with? (Offer the catalog as
   plain-language options, not as a table of ids.)
2. Which apps hold their tasks, calendar, email and notes? Check which connectors are already
   connected before asking, and only ask about the gaps. A connector can be connected without
   its tools being loaded in this chat, so look for it before calling it missing.
3. How much should you reach out on your own: quiet (kickoff and wrap only), normal (plus up
   to 3 check-ins a day), or active (up to 6)? And the hours they never want to hear from you.

Do not ask anything a default can cover. Defaults: tone warm and brief, quiet hours 9pm to 8am,
outreach normal, groups as the catalog suggests.

## 2. Propose

Reply with the plan in one message:

- The groups, and the channels under each, one line per channel saying what it does for them.
- Anything a chosen lane needs that isn't connected yet, with the one step to connect it.
  A lane whose need is missing is still created; say what it can't do until the connector is on.
- Start small. Suggest 2 to 4 lanes even when they asked for everything, and say the rest can
  be added any time with "add a lane".

Wait for a yes or edits. Regrouping, renaming and nesting groups are all fine. Channels cannot
be nested inside channels.

## 3. Create

For each lane, from its `references/lanes/<id>.md`:

1. Create the group if it doesn't exist, then the channel inside it.
2. Icon: the closest built-in icon to the pack's icon words. Color: the closest to the pack's
   color. If two lanes in one group would share a color, shift one.
3. Routines: create each routine the pack lists, in that channel, at a time that fits what they
   told you, and outside their quiet hours. If routines can't be created from here, list them
   at the end as things they can switch on.

If you can't create channels at all, don't stall: read `references/manual-setup.md` and hand
over the copy-paste sheet instead.

## 4. Hand over the instructions

**You cannot fill in a channel's Instructions field. Only the person can**, so a channel you
created has no persona or rules until they paste them in. This step is not optional, and a
lane is not set up until it is done.

For each channel, send its own message:

- One line: `Daily: open the channel's settings, paste this into Instructions, and save.`
- Then the pack's Instructions text in a single code block, with `{{user}}`, `{{tasks}}` and
  `{{notes}}` filled in. Keep every other character, including the last line in square
  brackets. That line is how drift is detected later, so tell them once, in plain words, to
  copy the whole box.

Nothing else goes in the code block, and they should never see a `{{placeholder}}`. One
channel per message, so each box is one tap to copy.

When they say they've pasted them, read each channel's instructions back and compare the last
line with the pack's. Say which are in place and which are empty or cut short; don't take
"done" on trust, and don't claim a lane works before its instructions are there.

## 5. Record and close

Save a setup record so every lane and every later session agrees on the basics. It has one
home, the first of these that is available:

1. **Their notes home:** a note titled "Lanes setup".
2. **Memory**, if they have no notes home and memory is switched on for their account.
3. **A "Lanes settings" channel**, if neither exists: create it, give them the record in a code
   block to paste into that channel's Instructions, and tell them a notes home would be a
   better place for it.

Don't assume memory works; check that a save actually lands. The record holds: their name, task
app, notes home, outreach level, quiet hours, the list of lanes with each one's bracketed marker
line, and a "How to work with me" section seeded with anything they told you about how they
like to be helped. Lanes update that section when they state a preference.

Then one closing message: what now exists, one thing to try in each lane, and that the main
thread is their front door (drop anything there and it gets filed). Three or four lines.

## Rules

- One home per truth: tasks only in the task app, keeps only in the notes home, preferences
  only in the setup record. Never start a second list of something that already has a home.
- Never invent a connector, icon or color name. Use what is actually offered.
- Changing an existing lane's wording is `tune-lane`; adding one later is `add-lane`; checking
  that everything is still in shape is `doctor`.
