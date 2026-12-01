# Using Lanes

This guide is for the person who will use Lanes day to day. You don't need to be technical to
follow it. The only part that takes a technical person is running a hub, and you may not need
one at all.

## What you get

Lanes turns Claude Duet into a handful of channels that each do one job. The Daily channel
plans your day, the Inbox channel sorts your mail, the News channel brings you a few stories
worth reading, and none of them wander into each other's work. Each channel is called a lane.

Three things are true of every lane:

- You can drop anything in your default channel and it gets filed in the right place, with one
  line telling you where it went. If it guessed wrong, a one-word correction fixes it.
- A lane with nothing worth saying stays quiet.
- Nothing is sent, bought or changed outside Claude without showing you first and waiting for
  a yes.

## What you need

- Claude with Duet, and plugins available on your account.
- The apps you already use, connected in Claude: a task app (Todoist, Microsoft To Do or Google
  Tasks), and whichever of calendar, email and a notes or documents home you want lanes to use.
- **Search and reference chats** switched on in Claude's settings (under Capabilities on most
  accounts). Lanes use it to find what other channels said, and a new lane uses it to find the
  note setup left for it.
- **Allowed Domains**, for lanes that reach outside sites. Duet blocks every outside address
  until you allow it in Claude's settings, and Claude can't change that list for you. When a lane
  needs one, it tells you the exact name to add.
- For some lanes, a Lanes hub. More on that below; most lanes work without one.

## Installing it

1. Get the plugin file, `lanes-plugin.zip`, from whoever shared Lanes with you, or from the
   project's releases page, https://github.com/NCMcClure/lanes/releases/latest.
2. In Claude, open Customize, then Plugins, and upload the file.
3. Open Duet and say **"set up Lanes"**.

## The setup conversation

Setup asks a few questions: what to call you, what you most want help with, which apps hold your
tasks, calendar, mail and notes, and how much you want to hear from it unprompted. Every question
comes with a default, so "yes" is a full answer.

After your first answer it offers, once, to look through your connected accounts and suggest
lanes that fit how you actually live. If you say yes, it reads email subjects and senders, event
titles, task list names and document names, not what's inside them, and only opens one when a
title alone can't say what it is. It keeps nothing but the suggestions, never quotes amounts,
health details or message contents back to you, and acts on nothing it sees. Say no, or anything
short of yes, and it skips this without asking again.

It then proposes a small set of lanes, usually two to four. Start small; adding a lane later
takes one sentence. Your default channel (called Everything or Claude, depending on your
account) becomes the **front door**: the place to drop anything.

There's no pasting. Setup creates the channels and leaves each one a note. When you open a new
channel, it proposes its own instructions on a card and you press **Update**. Then it asks a few
quick questions (when you'd like the morning kickoff, say) and shows you one more card with your
answers added. If a new channel just sits there when you open it, say **"start this lane"**.

At the end, setup lists any sites to add to Allowed Domains in one line.

## The lanes

The core lanes need only what Claude already connects to, apart from News:

| Lane | What it does | What it needs |
|---|---|---|
| Everything | The front door: drop anything and it's filed, or handed to the lane it belongs to, with a one-line receipt | A task app |
| Daily | A morning kickoff and an evening wrap you can answer with one word or a reaction | A task app |
| Reflect | A weekly review, one step per message, ending with next week's top three | A task app |
| Inbox | Sorts your mail into what needs you and what doesn't, and drafts replies. It never sends | Email |
| Library | Finds things you wrote down, read or watched, and sends a short weekly look back | A notes home. Browsing history needs a hub and the Lanes app |
| News | A short daily pick from the feeds and topics you follow, one story per message | A hub |
| Shopping | Researches a purchase as far as its price deserves, watches prices, keeps your wishlist and fills a cart for you to check | Nothing |

The extras are for particular interests, and setup only brings one up when you mention it:

| Lane | What it does | What it needs |
|---|---|---|
| Home | One grocery list that learns your staples and the products you buy, and fills a cart at your own store's website when you ask. You always check out yourself | A hub, or just a notes home (staples need the hub) |
| Media | Film and series picks with cover art, based on what you actually watch, and requests to your own media server | A hub, the Lanes app, and Overseerr or Jellyseerr at home |
| Money | Answers questions about a budget kept in Actual Budget, and a weekly check on the month | A hub and the Lanes app |
| Outings | A few places to eat and things to do near you each week, each one checked first | A hub with a Google Maps key |
| Pet | Your pet's health record: daily notes, vet visits, lab results, questions for the next visit. Record-keeping, not veterinary advice | A notes home |
| Sim Racing | Your iRacing results and one coaching point from your own laps. Experimental | A hub and the Lanes app |

You can also ask for a lane that isn't in either list ("add a lane for my garden") and one is
built from your description, with the same rules as the others.

## Day to day

- **Drop things in the front door.** "Remind me to call the dentist", a link, a photo of a
  receipt, a half-formed idea. It's filed by best guess and you get one line back saying where.
- **Answer in a word, or a reaction.** The morning kickoff and evening wrap take "done", "later",
  "skip" or "move". Lanes that post one item per message also understand reactions (below).
- **Correct a lane in plain words.** "Be shorter in News", "don't message me before 9", "stop
  suggesting chains in Outings". The lane adds it to its own instructions and shows you a card to
  approve with Update.
- **Add or retire lanes.** "Add a lane for X", "what other lanes are there", "retire the Pet
  channel".
- **Check on things.** "Check my lanes" compares every channel against how it was set up and
  tells you if one lost its instructions or is out of date. Run it after updating the plugin.

Lines that start with **For you:** are things only you can do (a decision, a phone call). They
become tasks in your task app, so they don't get lost in a channel.

### Reactions

These lanes post one item per message, so a reaction on that message means something:

| Lane | Reacting to | 👍 | ❤️ | 👎 | ❓ | ‼️ |
|---|---|---|---|---|---|---|
| Daily | A kickoff item or nudge | Done | | Skip today | | Today's must-do |
| News | A story | More like this | Save it to my notes | Less of this | Dig into it | |
| Home | A staple | Add it | | Never suggest it | | |
| Media | A pick | Request it | Loved it | Not for me | Tell me more | |
| Outings | A place | Shortlist it | Been, liked | Not for me | Details | |

You just click the emoji as usual. Inside a lane's own instructions they're spelled out as words
(thumbs-up, heart, thumbs-down, question mark, double exclamation), since the instructions card
refuses emoji.

A reaction is never enough to spend money: Shopping always asks for a yes in words, and a
reaction never fills a grocery cart.

### Your notes home

Lanes keep notes in one place you choose: Notion, Evernote, Google Drive, OneDrive, or a notes
folder on your own computer through the hub. The setup record, the Library lane's saves, the
Shopping wishlist and anything you ask to remember all go there, filed the same way whichever app
it is.

The promise is additions only. Lanes add new notes and append to existing ones, but never
delete, overwrite, rename or move anything that's already there. Ask it to "clean up my notes"
and it will write you a plan to carry out yourself, rather than doing it. With the hub's notes
folder the tool itself enforces this; in Notion, Evernote, Google Drive and OneDrive the lanes
follow the rule and read back every save to check it landed.

### Pages

Some lanes offer a page, such as Daily's Today page or the front door's Lanes page, that shows
their state at a glance and is refreshed on a schedule. A lane asks before making one, so you
only get the ones you want.

### Shopping

The Shopping lane researches a purchase (one good option for a cable, a proper comparison for a
laptop), watches prices, keeps your wishlist in your notes home, and fills a cart at a shop with
pictures for you to check. It never asks for, types or keeps a card number. Paying only ever
happens through a wallet you've connected (Stripe Link or Shop Pay), where you approve every
purchase on your own phone, and only after it has read back the item, price, delivery and total
and you've said yes in words. Without a wallet, it stops at checkout and you place the order.

### Groceries at your own store

When you set up the Home lane, it asks which store you shop at online. Any store with a website
works: Kroger, Target, Walmart, Instacart or a local chain. If you'd like it to fill your cart
there, it opens the store's site in Duet's own browser and you sign in yourself. It never asks
for, types or keeps your password, and if the site texts a code to your phone, you type it in.
The store's site has to be on Allowed Domains first, and the lane tells you the exact name.

Then it walks the site once with one harmless test item (a single banana, say), takes it out
again, and writes down what it learned: one short line in the channel's own instructions, and
the detail in a "store notes" note in your notes home. From then on, say "fill my cart" and it
adds what's on your list, one item at a time, using the product you usually buy, and finishes
with pictures of the cart and the total. It never checks out, never books a time slot that costs
money, never accepts a membership or a free trial, and a reaction or a routine never fills a
cart. You look the cart over and pay on the store's site yourself.

With a hub, the list lives on the hub, which also learns your staples. Without one, the list
lives in a note in your notes home, and there are no staples nudges.

This is new, and to be honest I haven't run it end to end in Duet yet. It's also not known yet
whether a sign-in in Duet's browser lasts into the next conversation, so you may be asked to
sign in again.

### Reddit, if you want it

When the Library lane starts, it asks once whether the Reddit posts you saved and upvoted should
count in recall and the weekly look back. The answer is no unless you say yes. If you do, you add
`reddit.com` and `www.reddit.com` to Allowed Domains, and sign in to Reddit yourself in Duet's
browser; the lane never asks for your password.

After that it reads your saved and upvoted pages and keeps only each post's title, its address
and the subreddit, never who posted it or what anyone wrote. With a hub's history source, those
go to the hub so recall finds them later; without one, it mentions new ones in the look back and
can keep them in a "Reddit saves" note. It only reads: it never votes, saves, comments or changes
anything on Reddit. If it finds you signed out, it says so in one line and carries on without
Reddit.

This is new too, and I haven't run it end to end in Duet yet.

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

On a hub shared with other people, you choose your own sources. The hub's account page (its
address followed by `/account`) has a switch for each source it offers, and that's also where you
link a YouTube account if the hub supports it. Each source has a delete link
there that removes everything kept for it.

Once it's connected, say "connect my hub" in Duet and it tells you which lanes are now possible.

### The Lanes app

Notes, browser history, a home media server, a budget and sim racing results aren't on the
internet for a hub to fetch. The Lanes app runs on your own computer, reads the ones you switch
on, and sends them to your hub. It only ever calls out, so nothing is opened on your computer.

1. Install it (below).
2. Ask whoever runs your hub for a pairing link, and paste the whole link into the app. A link
   works once, for fifteen minutes; if it says expired or already used, ask for a new one.
3. Switch on the sources you want to share. Each one says what it reads and what leaves your
   computer, and has lists of folders or sites to leave out.
4. Before anything is sent, use the preview to see exactly which notes or pages would go.

The installers are on the project's releases page,
https://github.com/NCMcClure/lanes/releases/latest. Pick the file for your computer:

- **Windows:** the `.exe` (or the `.msi`).
- **Mac:** the `.dmg` with `aarch64` in its name for Apple silicon (M1 and later), or the one
  with `x64` for an older Intel Mac.
- **Linux:** the `.deb`, the `.rpm` or the `.AppImage`.

None of them are signed yet, so your computer will be wary the first time:

- **Windows:** run the installer. If SmartScreen warns you, choose More info, then Run anyway.
- **macOS:** open the `.dmg` and drag Lanes to Applications. The first time, right-click the app
  and choose Open (or allow it under System Settings, Privacy & Security).
- **Linux:** install the `.deb` or `.rpm`, or make the `.AppImage` executable and run it.

To be honest about where this stands: I've installed and opened the Apple silicon build on a
real Mac, and the Linux build has been run in a test setup. The Windows and Intel Mac builds
have been built but nobody has opened them yet. If you're on one of those and something looks
off, tell whoever gave you Lanes.

## What happens to your data

I'd rather you hear this plainly than find out later.

- **Without a hub,** Lanes is only instructions for Claude. Your tasks, mail and notes stay in
  the apps they're in, and Claude reads them through the connectors you already approved.
- **With a hub,** whoever runs it can read what it stores for you. Depending on which sources
  are on, that's your feeds and shopping list, the places you saved, a copy of your synced
  notes, the addresses and titles of pages you visited, what you watched, items from a linked
  YouTube account, the Reddit posts the Library lane filed for you if you said yes to that (title,
  address and subreddit only), and your own race results. Budget figures are never stored; they
  pass through on the way to Claude.
- **Encryption helps against a copied database, not against the person running the hub.** The
  hub encrypts stored sign-ins, your preferences and lists, and work waiting for your computer, so
  a stolen backup without the key gives those away. Whoever runs the hub holds the key. Your
  notes' text and the addresses and titles of pages you visited stay unencrypted, since the hub
  has to search them.
- **You decide what leaves your computer.** The Lanes app has lists of note folders and websites
  to leave out, and those never reach the hub.
- **Leaving is clean.** When the person running a shared hub removes you, everything kept for
  you is deleted with your account. You can also delete what's kept for one source yourself, on
  the account page.

If you wouldn't hand a folder to the person running your hub, leave it out in the Lanes app.

## When something's off

- **A new channel acts like a blank chat:** say "start this lane" in it.
- **A lane seems out of date, or forgot a rule:** say "update this lane" in it. "Check my lanes"
  checks them all at once and tells you which ones to open.
- **A lane says an address was blocked (a 403, "CONNECT tunnel failed"):** add the site it names
  to Allowed Domains in Claude's settings, then ask again.
- **A lane says its source is missing:** the hub isn't connected, or that source isn't switched
  on. Say "connect my hub" and it will tell you which. On a shared hub you can switch it on
  yourself on the account page.
- **The sign-in page says too many wrong tries:** wait fifteen minutes and try once, carefully.
  A forgotten password is reset by whoever runs the hub, who sends you a new link.
- **It worked yesterday and now gets sign-in errors:** in Claude's connector settings,
  disconnect the Lanes hub and connect it again.
- **A lane says your computer isn't answering:** the Lanes app isn't running, or the computer is
  asleep. Lanes that keep a copy (Library) still answer; ones that ask live (Money, Media
  searches) wait until it's back.
- **You're hearing from it too much, or too little:** say so. "Fewer check-ins" and "nothing
  after 8pm" are both understood.
