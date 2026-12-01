# Using Lanes

This guide is for the person who will use Lanes day to day. You don't need to be technical to
follow it. The only part that takes a technical person is running a hub, and you may not need
one at all.

## What you get

Lanes turns Claude Duet into a handful of channels that each do one job. The Daily channel
plans your day, the Inbox channel sorts your mail, the News channel brings you a few stories
worth reading, and none of them wander into each other's work. Each channel is called a lane.

Three things are true of every lane:

- You can drop anything in Duet's main thread and it gets filed in the right place, with one
  line telling you where it went. If it guessed wrong, a one-word correction fixes it.
- A lane with nothing worth saying stays quiet.
- Nothing is sent, bought or changed outside Claude without showing you first and waiting for
  a yes.

## What you need

- Claude with Duet, and plugins available on your account.
- The apps you already use, connected in Claude: a task app (Todoist, Microsoft To Do or Google
  Tasks), and whichever of calendar, email and a notes or documents home you want lanes to use.
- For some lanes, a Lanes hub. More on that below; several lanes work without one.

## Installing it

1. Get the plugin file, `lanes-plugin.zip`, from whoever shared Lanes with you, or from the
   project's releases.
2. In Claude, open Customize, then Plugins, and upload the file.
3. Open Duet and say **"set up Lanes"**.

## The setup conversation

Setup asks a few questions: what to call you, what you most want help with, which apps hold your
tasks, calendar, mail and notes, and how much you want to hear from it unprompted. Every question
comes with a default, so "yes" is a full answer.

It then proposes a small set of channels, usually two to four. Start small; adding a lane later
takes one sentence.

**One step is yours.** Duet can create the channels, but it can't fill in a channel's
Instructions field. For each channel it sends you a box of text. Open that channel's settings,
paste the whole box into Instructions (including the odd-looking last line in square brackets),
and save. Then tell it you're done and it checks each one. A channel without its instructions is
an ordinary empty channel, so this step is the one that matters.

## The lanes

| Lane | What it does | What it needs |
|---|---|---|
| Daily | A morning kickoff and an evening wrap you can answer in one word | A task app |
| Reflect | A weekly review, one step per message, ending with next week's top three | A task app |
| Inbox | Sorts your mail into what needs you and what doesn't, and drafts replies. It never sends | Email |
| Pet | Your pet's health record: daily notes, vet visits, lab results, questions for the next visit | A place for notes |
| Shopping | Researches a purchase and gives you a short, honest shortlist. It never buys | Nothing |
| News | A short daily pick from the feeds and topics you follow | A hub |
| Home | One shopping list that learns your staples, with optional prices and cart at Kroger-family stores | A hub |
| Outings | A few places to eat and things to do near you each week, each one checked first | A hub |
| Library | Finds things you read, watched or wrote down, and a weekly look back | A hub and the companion |
| Media | Picks based on what you actually watch, and requests to your own media server | A hub and the companion |
| Money | Answers questions about your budget, and a weekly check on the month | A hub and the companion |
| Sim Racing | Your iRacing results and one coaching point from your own laps. Experimental | A hub and the companion |

You can also ask for a lane that isn't in the list ("add a lane for my garden") and one is built
from your description, with the same rules as the others.

## Day to day

- **Drop things in the main thread.** "Remind me to call the dentist", a link, a photo of a
  receipt, a half-formed idea. It's filed by best guess and you get one line back saying where.
- **Answer in a word.** The morning kickoff and evening wrap take "done", "later", "skip" or
  "move".
- **Correct a lane in plain words.** "Be shorter in News", "don't message me before 9", "stop
  suggesting chains in Outings". The change is saved. When it changes the channel's
  instructions, you get a new box to paste.
- **Add or retire lanes.** "Add a lane for X", "what other lanes are there", "retire the Pet
  channel".
- **Check on things.** "Check my lanes" compares every channel against how it was set up and
  tells you if one lost its instructions or is out of date. Run it after updating the plugin.

Lines that start with **For you:** are things only you can do (a decision, a phone call). They
become tasks in your task app, so they don't get lost in a channel.

## The hub, in plain words

Claude already connects to mail, calendars, documents and task apps. A hub covers what it
doesn't: news feeds, a shopping list, places near you, and things that live on your own
computer. It's a small server, and somebody has to run it.

- **If someone runs one for you,** they send you a link. Open it, choose a password, and the
  page shows you an address. In Claude, open Customize, then Connectors, add a custom connector,
  name it "Lanes hub" and paste the address. A sign-in page opens; type your name and password
  there. Never type your hub password into a chat.
- **If you want your own,** hand `docs/host-guide.md` to a technical friend, or follow it
  yourself if you're comfortable with a command line.

Once it's connected, say "connect my hub" in Duet and it tells you which lanes are now possible.

### The companion

Notes, browser history, a home media server, a budget and sim racing results aren't on the
internet for a hub to fetch. The companion is a small program on your own computer that reads
them and sends them to your hub. It only ever calls out, so nothing is opened on your computer.
It needs Python and a few lines in a settings file, so it's a job for the same technical friend
for now: `companion/README.md` has the steps.

## What happens to your data

I'd rather you hear this plainly than find out later.

- **Without a hub,** Lanes is only instructions for Claude. Your tasks, mail and notes stay in
  the apps they're in, and Claude reads them through the connectors you already approved.
- **With a hub,** whoever runs it can read what it stores for you. Depending on which sources
  are on, that's your feeds and shopping list, the places you saved, a copy of your synced
  notes, the addresses and titles of pages you visited, what you watched, and your own race
  results. Budget figures are never stored; they pass through on the way to Claude.
- **You decide what leaves your computer.** The companion's settings have lists of note folders
  and websites to leave out, and those never reach the hub.
- **Leaving is clean.** When the person running a shared hub removes you, everything kept for
  you is deleted with your account.

If you wouldn't hand a folder to the person running your hub, leave it out of the companion's
settings.

## When something's off

- **A channel acts like a blank chat:** its instructions are missing. Say "check my lanes" and
  paste the box it gives you.
- **A lane says its source is missing:** the hub isn't connected, or that source isn't switched
  on. Say "connect my hub" and it will tell you which.
- **The sign-in page says too many wrong tries:** wait fifteen minutes and try once, carefully.
  A forgotten password is reset by whoever runs the hub, who sends you a new link.
- **It worked yesterday and now gets sign-in errors:** in Claude's connector settings,
  disconnect the Lanes hub and connect it again.
- **A lane says your computer isn't answering:** the companion isn't running, or the computer is
  asleep. Lanes that keep a copy (Library) still answer; ones that ask live (Money, Media
  searches) wait until it's back.
- **You're hearing from it too much, or too little:** say so. "Fewer check-ins" and "nothing
  after 8pm" are both understood.
