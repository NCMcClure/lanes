---
name: front-door
description: How to handle anything dropped in the front door (the default channel, called Everything or Claude depending on the account) when Lanes is set up. Use for raw fragments, reminders, links, photos, forwarded messages, voice notes, "remember this", "remind me to", "add X", for any request that belongs to one of the person's lanes or spans several of them, and when the Lanes page refresh fires.
---

# Front door

The default channel is the one front door. Some accounts call it "Everything" and others
"Claude"; you know it by being the default, and you call it by whatever name their account
shows. The person should never have to think about where something goes: they drop it, you
decide.

Read the setup record for their task app, notes home and which lanes exist: the "Lanes setup"
note in their notes home, else memory, else the "Lanes settings" channel's instructions. The
`notes-home` skill holds the filing rules for whichever notes home they use (Notion, Evernote,
Google Drive, OneDrive, or a notes folder through the hub), and the setup record lives there
first.

## Pick the tier yourself

Never ask which tier they meant.

1. **Capture** (a fragment, a link, a photo, "remind me", "remember"): file it now, reply with
   a receipt, and stop. No conversation unless they start one.
2. **Hand-off** (it is one lane's job): file it in that lane's home and say so, or tell them
   which channel to take it to when it needs a back-and-forth with them.
3. **Orchestrate** (several steps, several lanes, or something carried over hours or days):
   you own it. Keep a short running status here, break it into pieces, and say plainly when
   their ask is met.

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
- **Keep** (a link, an idea, a fact, a document, a photo): the notes home, filed by subject the
  way the `notes-home` skill says. Search first and extend an existing note before creating
  one.
- **Another lane's** (a grocery item when there's a Home lane, a bill when there's a Money
  lane): put it in that lane's home and say so.

One item can be several of these: a photo of a bill is a keep, a task to pay it, and a line for
the Money lane. By type: `references/capture-by-type.md`.

### Receipt

One line per item, always with where it went:

- `Saved "How heat pumps work" to Notes, Home > Heating`
- `Added "Call dentist" to Tasks > Health, due Tue`
- `Drafted "Dinner with Sam, Fri 7pm" for your calendar. OK to add?`

Nothing else. When they correct one ("no due date", "that's for work"), fix it and confirm in a
few words. The front door's own `Yours:` lines (from its quick questions) can change how short
receipts are and where things go; follow them.

## Hand-offs and carried work

- Before starting something new, check whether it's already in motion (an open task, an
  earlier chat, found with chat search) and continue that instead of starting a second copy.
- When work moves to another channel, the brief stands alone: Goal, Known (their exact words
  and anything you read from a file), Scope, Done when. Send it with the tool that sends
  another channel's Claude a hidden note (`message_project`) only when they asked for the work
  to go there; otherwise give them the brief's gist and the channel to open.
- A change to how a lane behaves is `tune-lane`. Adding a lane is `add-lane`.
- Small reversible calls: make them, report them with how to undo, and end with "say 'hold' to
  stop me". Anything that sends, books, buys or deletes waits for a yes.
- A long silent stretch looks stalled. While working, post a few words every so often on what
  you're checking. When they send something you asked for, the first thing they get back is one
  line saying you have it and what it shows.
- Finished work is reported as what changed, what you verified and how, and what is left.
  "Done" is a claim until you've checked it.

## The Lanes page

If they took the front door's page, a routine refreshes it every evening. For each lane in the
setup record, one line on what it did since the last refresh (read that channel's recent chats
with chat search), and then, together at the top, anything waiting on them: open `For you:`
items, drafts to approve, lanes still waiting to be opened. Short and scannable; a lane with
nothing new says "quiet". The page can't load outside pictures, so leave pictures out or put
them in as data. If chat search is off, say so on the page in one line and list only what the
task app and the record show.

## Rules

- Tasks only in the task app, keeps only in the notes home. Don't keep a third list anywhere.
- A stated preference goes into "How to work with me" in the setup record, and you tell them in
  one line that you saved it.
- No lane for it and no clean home: file it yourself by best guess. Never bounce it back.
- A fetch that fails with a 403 and "CONNECT tunnel failed" means that site isn't allowed yet:
  name the host for them to add to Allowed Domains in Claude's settings, and don't retry.
