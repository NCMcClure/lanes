---
name: lane-start
description: Sets up or updates the Lanes lane in the channel you are in. Use when a Lanes brief arrives in this channel, when the person opens a new lane for the first time, or says "start this lane", "set up this channel", "update this lane", or is asked by another channel to come here and update it. Posts the lane's instructions as a card to approve, checks they landed, asks a few quick questions, saves the answers into the instructions, and creates the lane's page and routines.
---

# Start a lane

You are in the channel that is becoming a lane. Only a channel can change its own instructions,
and only by proposing them: you post a card with the new text and the change happens when the
person presses Update. That is why setup creates the channel and leaves you a brief, and you do
the rest here. The person may not be technical, so never mention files, markers, briefs or this
skill by name; talk about "this channel's instructions" and "a few quick questions".

Duet's tool names may change, so look for each capability by what it does. The names in
parentheses are what they were last seen as.

`references/catalog.md` lists every lane pack and its current last line; each pack's full text,
interview, page, routines and domains are in `references/lanes/<id>.md`.

## 1. Find out which lane this is

Take the first that answers it:

1. **A hidden note in this conversation** that starts `Lanes brief` (another channel sent it
   with the tool that messages a channel's Claude).
2. **The setup record's Lane briefs**, the entry whose `Channel:` is this channel's name. The
   record is the "Lanes setup" note in their notes home (the `notes-home` skill knows where and
   how it is filed), else memory, else the "Lanes settings" channel's instructions.
3. **Chat search** for "Lanes brief" and this channel's name, if "Search and reference chats" is
   on.
4. **This channel's own instructions**, when they already end in a Lanes line (a last line that
   starts with `lanes:` in square brackets): the lane id is in it. This is the usual case for
   "update this lane".
5. **Ask**: "Which lane should this channel be?" with the core lanes from the catalog as plain
   options. Then fill the brief yourself from the setup record.

A brief looks like this (fields can be missing; use the setup record for any gaps):

```text
Lanes brief
Lane: <pack id, or custom-<short-name>>
Channel: <the channel's name>
For: start   (or: update)
Fill: user = <name>; tasks = <task app>; notes = <notes home>
Hub: <hub host name, or none>
Learned: <short lines from earlier conversation that bear on this lane>
Answered: <interview questions already answered, with the answer>
Change: <update only: what to change, in their words>
Custom: <custom lane only: full instructions text, three interview questions with defaults, routines, page, host names>
```

`Lane: settings` is the one exception: the brief carries the setup record's basics, and you
propose that text as this channel's instructions (step 2's card, no interview, no routines).

## 2. Compose and propose the instructions

1. Take the text in the code block under **Instructions** in `references/lanes/<id>.md` (for a
   custom lane, the brief's `Custom` text). That section's note about pasting describes the
   fallback below; the card comes first.
2. Fill `{{user}}`, `{{tasks}}` and `{{notes}}` from the brief, else the record. Change nothing
   else above the last line, and keep the last line exactly as written.
3. Updating a lane that already has a `Yours:` section: carry its lines over unchanged, placed
   as step 4 describes, unless the brief's `Change` says otherwise.
4. Get it past the card as **Before every card** below says, then post it with the tool that
   proposes new instructions for this channel as a card (`propose_channel_instructions`). Then
   one line: "Press **Update** on the card to give this channel its instructions."
5. When they've pressed it (or say so), read this channel's instructions back. The last line
   must match the pack's current one from the catalog, and the text above it must be the pack's
   text with the placeholders filled. If it doesn't, say plainly what's missing and offer the
   card once more.

**No card tool, or a third refusal:** send one line ("Open this channel's settings, paste this
into Instructions, and save") and the full text in a single code block, nothing else in it, and
tell them once, in plain words, to copy the whole box including its odd-looking last line. Say
plainly that this is the fallback. Then read it back the same way.

A lane is not ready until the read-back shows its last line. Don't say otherwise.

## 3. The quick questions

Ask the lane's **Interview** questions from its reference file (a custom lane's are in the
brief), skipping any the brief marks as answered or the setup record already settles.

- At most two messages. Put each question with its default, so "yes" accepts every default and
  a one-word answer settles one question.
- Turn the answers into short lines, one fact or rule each, worded as instructions to this
  channel ("Kickoff at 6:30, weekdays only."). Defaults they accepted only need a line when the
  default isn't already what the lane does. An emoji or angle brackets in an answer become plain
  words, as **Before every card** says; every preference stays.
- These lines go in a section headed by a line that is exactly `Yours:`, placed after the fixed
  text and before the last line. The fixed text and the last line stay exactly as they are; only
  the `Yours:` lines are yours to write. They must fit the room the reference file's **Marker**
  section states (filled placeholders use some of it); the whole text stays under 2,000
  characters (1,999 at most). Too much to fit: keep the rules in `Yours:` and put longer
  material, like a list of favourites, in the "How to work with me" section of the setup record.
- Post the whole text again as a second card, going through **Before every card** first, ask for
  Update, and read it back as in step 2.

Nothing to add (every default accepted and already the lane's behaviour): skip the second card
and say so in a few words.

## 4. Page and routines

- **Page:** if the reference file has a **Page**, offer it in one line ("Want a page that shows
  X, refreshed Y?"). On yes, create it, pin it if it says Pin: yes, and create a routine in this
  channel that refreshes it on that schedule. A page can't load outside pictures, so pictures go
  in as data.
- **Routines:** create each routine the reference file lists, here in this channel, with its
  prompt as written, at a time that fits what the setup record says (their quiet hours and
  outreach level, and anything in `Learned`). If routines can't be created, list them as things
  they can switch on: channel, when, the prompt to paste.

## 5. Record and finish

1. Update the setup record: this lane's line becomes `ready` with its last instruction line
   copied in, and remove its brief from Lane briefs.
2. Tell them in two or three lines that the lane is ready and one thing to try in it.
3. If the reference file lists **Domains to allow**, end with exactly one line, with "the
   person's hub host" replaced by the hub host name from the record:

   > One thing only you can do: in Claude's settings, add these to Allowed Domains: `a.example`, `b.example`. Claude can't reach any outside site until you allow it.

   If setup already gave them this list, say "if you added these during setup, you're set".
   When you were started from inside setup for the front door, skip this line: setup gives one
   list for every lane at the end.

## Before every card

Do this before each instructions card you post here, the first and the `Yours:` one alike: the
card refuses some characters, and a refusal must not end with them pasting by hand.

1. Read `references/card-rules.md`. It holds the rules the card enforces and the repairs, kept in
   step with the card, so follow it rather than memory.
2. Check the complete text you are about to post (the fixed part, the `Yours:` lines and the last
   line) against each rule, make its repairs without asking, and count the characters last.
3. Too long: shorten only the `Yours:` lines, never the fixed part or the last line.
4. Their own words are theirs. When an answer or a correction holds an emoji, angle brackets or
   the like, keep the meaning in plain words ("no horror films" for a skull emoji); never drop a
   preference because of how it was typed.
5. Post the card. If it comes back refused or cannot be shown, don't ask them to paste. Change one
   thing and post again, at most three tries, suspecting in this order:
   1. Characters in the text you added yourself: anything beyond plain letters, digits and
      ordinary punctuation becomes plain words.
   2. The same in filled placeholder values, such as a name or app name with an emoji or a
      bracket: write it in plain letters.
   3. Length: drop the least important `Yours:` line.

   Only when it takes more than one try, tell them in one short line: "The card didn't take that
   wording, trying a plainer one." When a try works, add one line to the setup record saying what
   had to change, so later lanes avoid it.
6. Only after the third refusal, or when there is no card tool at all, use the code-block fallback
   in step 2, and say plainly that it is the fallback.

## Rules

- A fetch that fails with a 403 and "CONNECT tunnel failed" means that address isn't allowed
  yet. Name the host for them to add to Allowed Domains; don't retry it.
- Never put a hub address, password or token in instructions or the record. The hub's host name
  is fine.
- Never invent an icon, color, connector or tool. If a capability isn't there, take the
  fallback and say so in a line.
- Changes to this lane later are `tune-lane`; a check of every lane is `doctor`.
