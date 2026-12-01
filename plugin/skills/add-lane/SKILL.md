---
name: add-lane
description: Add one more lane (channel) to an existing Lanes setup, either from the catalog or a custom one built from a description. Use when the person says "add a lane", "add a channel for X", "I want one for my garden / job search / kid's school", takes up a lane suggestion, or asks what other lanes exist.
---

# Add a lane

Read the setup record first: the "Lanes setup" note in their notes home (the `notes-home` skill
holds the filing rules for whichever notes home they use: Notion, Evernote, Google Drive,
OneDrive, or a notes folder through the hub), else memory, else the "Lanes settings" channel's
instructions. No record: run `setup` instead.

You can't write another channel's instructions, so you create the channel and hand it a brief;
the new channel sets itself up with the `lane-start` skill and the person approves its
instructions with one press. Duet's tool names may change, so look for each capability by what
it does; names in parentheses are what they were last seen as. Never mention files, briefs or
markers to the person.

## Which lane

`references/catalog.md` lists the packs with their tier; `references/lanes/<id>.md` has each
in full. "What other lanes are there" gets the catalog in plain words, core lanes first, plus
any lines in the record's Suggestions list.

Match what they asked for to a pack. Say in one line what it will do and what it needs. A
missing connector doesn't block it; say what won't work until it's connected.

Extend before adding: if an existing lane could take this job with a sentence added, offer
`tune-lane` on that lane instead, and only build a new one when the job is truly separate.

## A custom lane

When nothing in the catalog fits, build one with the same parts a pack has. Ask at most two
questions: what the lane is for, and anything it must never do. Then draft:

1. **Instructions**, under 1,500 characters so the person's own lines fit later:
   - One sentence: who you are in this channel and what the job is, with its edge ("you do X,
     not Y"). Use `{{user}}`, `{{tasks}}` and `{{notes}}` where a pack would.
   - `Rules:` three to five bullets. Concrete limits beat adjectives.
   - The shared blocks that fit, copied unchanged from `references/blocks.md`. Nearly every
     lane takes `voice` and `lane`. Add `untrusted` when it reads mail, web pages or documents;
     `confirm` when it can change anything outside the chat; `asks` when it will need things
     from them; `capture` when they'll drop fragments into it; `firstline` when it posts on its
     own; `reactions` when a reaction on its posts should mean something: write it as
     `Reactions on <kind of post>: thumbs-up: <meaning>; thumbs-down: <meaning>.` followed on
     the next line by the block's text without its own `Reactions:` label, the way the packs do.
     Name each reaction in words, exactly these: thumbs-up, heart, thumbs-down, question mark,
     double exclamation. Never the emoji itself: the card refuses most emoji.
   - Plain printable ASCII only, as in the packs: letters, digits and ordinary punctuation, no
     emoji, curly quotes or long dashes. The new channel posts this text on its card as written.
   - Last line: `[lanes:custom-<short-name> v1]`. No line may be exactly `Yours:`; that line
     is reserved for the person's own section.
2. **Three interview questions**, each with a default, for what this lane most needs to know
   about them (timing, scope, what to leave out).
3. **Routines** only when the lane has something worth saying unprompted, and each stays silent
   when it doesn't.
4. **A page**, optionally, when a glanceable view would help (what it shows, how often it
   refreshes).
5. **Host names to allow**, if it will read particular sites.

Keep procedures out of the instructions. A long how-to goes in a note in their notes home, and
the instructions point at it. Show the draft in plain words (what it will and won't do) and get
a yes.

### Before it goes in the brief

The new channel posts the custom text on its instructions card exactly as you write it, and the
card refuses some characters, so make it clean here rather than leave the new lane to retry:

1. Read `references/card-rules.md`. It holds the rules the card enforces and the repairs, kept in
   step with the card, so follow it rather than memory.
2. Check the complete text (every paragraph and the last line) against each rule and the
   plain-ASCII rule above, make the repairs without asking, and count the characters last: under
   1,500.
3. Their own words are theirs. When what they said holds an emoji, angle brackets or the like,
   keep the meaning in plain words ("no horror films" for a skull emoji); never drop a preference
   because of how it was typed.

## Create and hand over

1. Create the channel with the tool that creates a channel (`create_project`): name, a
   one-sentence purpose, the default template. Then set group, icon and color with the tool
   that updates a channel (`update_project`), using the exact names the reference file gives.
   Where it says "closest built-in to", or for a custom lane, pick from Duet's icons
   (checklist, calendar, email, dollarSign, chart, globe, mapPin, home, box, slides, folder,
   edit, search, heart, people, briefcase, book, plane, car, food, bag, gift, sprout, music)
   and colors (fig, coral, peach, clay, pencil, matcha, mineral, cloud, sky, heather).
2. Write its brief into the setup record's Lane briefs (a custom lane's text only after
   **Before it goes in the brief**) and add the lane to the Lanes list as `briefed`:

   ```text
   Lanes brief
   Lane: <pack id, or custom-<short-name>>
   Channel: <the channel's name>
   For: start
   Fill: user = <name>; tasks = <task app>; notes = <notes home>
   Hub: <hub host name, or none>
   Learned: <short lines from this conversation that bear on this lane>
   Answered: <its interview questions they already answered, with the answer>
   Custom: <custom lane only: the instructions, three questions with defaults, routines, page, host names>
   ```

3. If they asked for the lane, send the brief to the new channel with the tool that sends
   another channel's Claude a hidden note (`message_project`), and tell them in one line:
   "Open **Garden**: it will set itself up and ask you to press Update." No note tool: "Open
   **Garden** and say *start this lane*."
4. If the record or the setup conversation shows they already allowed the lane's domains, say
   nothing about them; the new lane lists them itself when it finishes.

Don't create its routines or page from here; the lane does that in its own channel. Don't call
it ready until that channel has read back its instructions.

## Rules

- One lane, one job. A lane that needs "and also" twice is two lanes or none.
- Pick a group that already exists when one fits. A new group needs at least a likely second
  channel.
- Never assume a hobby, a pet, a media server, a budget app or technical skill; build from what
  they said.
- A 403 that says "CONNECT tunnel failed" means an address isn't allowed yet: name that host for
  them to add to Allowed Domains, don't retry.
