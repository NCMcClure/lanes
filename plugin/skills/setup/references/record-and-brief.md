# The setup record and lane briefs

## The setup record

One record, so every lane and every later session agrees on the basics. Its home is the first
of these that works:

1. **Their notes home:** a note titled "Lanes setup", filed the way the `notes-home` skill says
   for whichever notes home they use (Notion, Evernote, Google Drive, OneDrive, or a notes
   folder through the hub).
2. **Memory**, if they have no notes home and memory is on for their account. Check that a save
   actually lands; memory is off on some accounts even when the setting looks on.
3. **A "Lanes settings" channel**, if neither exists. A channel's instructions hold at most
   2,000 characters and you can't write them from here, so keep only the basics and the lanes
   list there (no briefs), create the channel, and hand it the record with the note tool; when
   they open it, it can propose the record as its own instructions the same way a lane does.
   Tell them once that a notes home would be a better place for it.

What it holds, in plain headed sections:

- **Basics:** what to call them, task app, notes home, calendar, mail, outreach level, quiet
  hours.
- **Hub:** connected or not, which sources it has, and its host name only (the part of its
  address between `https://` and the next `/`), which the Allowed Domains list needs. Never the
  full address, a password or a token.
- **Lanes:** one line per lane: channel name, lane id, and its state: `briefed` until the lane
  has started, then `ready` with its last instruction line copied in. The front door is listed
  too, as the default channel.
- **Lane briefs:** one brief per lane that hasn't started yet or has a change waiting (shape
  below). A lane removes its own brief once it has used it.
- **Suggestions:** lane ideas from discovery that they didn't take yet, one line each, so
  `add-lane` can offer them later. Only the suggestion, never what it was based on.
- **Card notes:** one line each time an instructions card was refused and a rewording got it
  through ("their app name has an emoji: write it in letters"), so later lanes avoid it.
- **How to work with me:** anything they said about how they like to be helped. Lanes add to it
  when they state a lasting preference.

## A lane brief

Plain text, short, the same shape whether it goes in the record or in a hidden note:

```text
Lanes brief
Lane: <pack id, like daily; or custom-<short-name>>
Channel: <the channel's name>
For: start   (or: update)
Fill: user = <what to call them>; tasks = <their task app>; notes = <their notes home>
Hub: <hub host name, or none>
Learned: <one short line per thing from the conversation that bears on this lane>
Answered: <interview questions they already answered, with the answer>
Change: <update only: what to change, in their words>
Custom: <custom lanes only: see below>
```

- `Fill` gives the values for the pack's `{{user}}`, `{{tasks}}` and `{{notes}}`. The person
  never sees a placeholder.
- `Learned` is for this lane only: wake-up time for Daily, "cooks for two" for Home. Nothing
  sensitive, and nothing quoted from mail or documents.
- `Answered` stops the lane from asking again what you already know. Use the lane's own
  Interview questions from its reference file, matched by meaning.
- `Custom` (only for a lane not in the catalog): the full instructions text ending in its last
  line, its three interview questions each with a default, its routines (name, when, prompt),
  its page if any (name, what it shows, how often it refreshes), and any host names to allow.
