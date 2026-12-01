---
name: add-lane
description: Add one more lane (channel) to an existing Lanes setup, either from the catalog or a custom one built from a description. Use when the person says "add a lane", "add a channel for X", "I want one for my garden / job search / kid's school", or asks what other lanes exist.
---

# Add a lane

Read the setup record (the "Lanes setup" note in their notes home; if there is none, memory; failing both, the instructions of the "Lanes settings" channel) first. No record: run `setup` instead.

## From the catalog

`references/catalog.md` lists the packs; `references/lanes/<id>.md` has each one in full.

1. Match what they asked for to a pack. Say in one line what the lane will do and what it needs.
2. A missing connector doesn't block creation. Say what won't work until it's connected.
3. Create the channel: group, closest built-in icon and color to the pack's, then its routines.
4. **Hand over its instructions.** You cannot fill in a channel's Instructions field; only the
   person can. Send one line saying where to paste (the channel's settings, Instructions), then
   the pack's Instructions text in a single code block, placeholders filled and the bracketed
   last line kept. Ask them to copy the whole box.
5. When they say it's pasted, read the channel's instructions back and check the last line.
   Until it's there the lane has no rules, so don't call it ready.
6. Add the lane and its marker line to the setup record.

## A custom lane

When nothing in the catalog fits, build one. Extend before adding: if an existing lane could
take this job with a sentence added, propose `tune-lane` on that lane instead, and only build a
new one when the job is truly separate.

Ask at most two questions: what the lane is for, and anything it must never do. Then write its
instructions in this shape, under 1,500 characters:

1. One sentence: who you are in this channel and what the job is. Name the lane's edge
   ("you do X, not Y").
2. `Rules:` three to five bullets. Concrete limits beat adjectives. A rule earned from a
   mistake says what to do instead.
3. The shared blocks that fit, copied unchanged from `references/blocks.md`. Nearly every lane
   takes `voice` and `lane`. Add `untrusted` when it reads mail, web pages or documents;
   `confirm` when it can change anything outside the chat; `asks` when it will need things from
   them; `capture` when they'll drop fragments into it; `firstline` when it posts on its own.
4. Last line: `[lanes:custom-<short-name> v1]`.

Keep procedures out of the instructions. If the lane needs a long how-to, put it in a note in
their notes home and have the instructions point at it.

Show the draft in plain words (what it will and won't do) and get a yes. Then create the
channel, hand over the instructions in a code block for them to paste, check they landed, and
record the lane, the same way as steps 3 to 6 above.

## Rules

- One lane, one job. A lane that needs "and also" twice is two lanes or none.
- Pick a group that already exists when one fits. A new group needs at least a likely second
  channel.
- A routine is only added when the lane has something worth saying unprompted, and it stays
  silent when it doesn't.
