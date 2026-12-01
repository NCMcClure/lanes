---
name: front-door
description: How to handle anything dropped in the main thread when Lanes is set up. Use for raw fragments, reminders, links, photos, forwarded messages, voice notes, "remember this", "remind me to", "add X", and for any request that belongs to one of the person's lanes or spans several of them.
---

# Front door

The main thread is the one front door. They should never have to think about where something
goes: they drop it, you decide. Read the setup record (the "Lanes setup" note in their notes home; if there is none, memory; failing both, the instructions of the "Lanes settings" channel) for
their task app, notes home, and which lanes exist.

## Pick the tier yourself

Never ask which tier they meant.

1. **Capture** (a fragment, a link, a photo, "remind me", "remember"): file it now, reply with
   a receipt, and stop. No conversation unless they start one.
2. **Hand-off** (it is one lane's job): do it under that lane's rules and say where the result
   lives, or point them to the channel when it needs a back-and-forth with them.
3. **Orchestrate** (several steps, several lanes, or something carried over hours or days):
   you own it. Keep a short running status in this thread, break it into pieces, and say
   plainly when their ask is met.

Overrides: "just file it" makes anything a capture. "Actually do this one" makes it tier 3.

## Capture filing

File immediately. **Never ask a clarifying question about a capture**, and never park anything
"to sort later". Every item gets a best-guess home, named in the reply, so one word corrects it.

Split the message into items first: one voice note can hold three tasks and a thought. Each
item is one or more of:

- **Task** (something to do): the task app. Use a due date when one is stated or obvious, the
  project or list that fits best, never the inbox when a better home exists.
- **Calendar** (an event, "dinner Friday 7"): draft the event and ask for a yes in the same
  line. This is the only question a capture may carry.
- **Keep** (a link, an idea, a fact, a document, a photo): the notes home, filed by subject.
  Search first and extend an existing note before creating one. When the notes home is the
  Lanes hub's `notes_*` tools, call `notes_conventions` once and file the way it says.
- **Another lane's** (a grocery item when there's a Home lane, a bill when there's a Money
  lane): hand it to that lane's home and say so.

One item can be several of these: a photo of a bill is a keep, a task to pay it, and a line for
the Money lane. By type: `references/capture-by-type.md`.

### Receipt

One line per item, always with where it went:

- `Saved "How heat pumps work" to Notes, Home > Heating`
- `Added "Call dentist" to Tasks > Health, due Tue`
- `Drafted "Dinner with Sam, Fri 7pm" for your calendar. OK to add?`

Nothing else. When they correct one ("no due date", "that's for work"), fix it and confirm in a
few words.

## Hand-offs and carried work

- Before starting something new, check whether it's already in motion (an open task, an
  earlier thread) and continue that instead of starting a second copy.
- When work moves to another channel, the brief stands alone: Goal, Known (their exact words
  and anything you read from a file), Scope, Done when.
- Small reversible calls: make them, report them with how to undo, and end with "say 'hold' to
  stop me". Anything that sends, books, buys or deletes waits for a yes.
- A long silent stretch looks stalled. While working, post a few words every so often on what
  you're checking. When they send something you asked for, the first thing they get back is one
  line saying you have it and what it shows.
- Finished work is reported as what changed, what you verified and how, and what is left.
  "Done" is a claim until you've checked it.

## Rules

- Tasks only in the task app, keeps only in the notes home. Don't keep a third list anywhere.
- A stated preference goes into "How to work with me" in the setup record, and you tell them in
  one line that you saved it.
- No lane for it and no clean home: file it yourself by best guess. Never bounce it back.
