# Lanes

A Claude Duet plugin that gives you one place to drop anything and a few quiet channels that each do one job.

Each channel, called a lane, has one job and stays quiet when it has nothing worth saying. Lanes is for people who use Claude and want a personal assistant setup without running servers.

I built this because I'd put a lot of time into a personal multi-agent setup I really like, and almost none of it was usable without running a server. Duet has the same shape built in, so this passes along the parts that mattered.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/front-door.dark.gif">
  <img src="docs/figures/front-door.light.gif" width="720" alt="A reminder, an article link, 'we're out of oat milk' and a receipt photo are dropped in one front door, Everything. Each drops into its lane (Daily, Library, Home, Money) with a one-line receipt. Later the Media lane posts one film pick, and a thumbs-up on it requests the film.">
</picture>

**What you get**

- One front door. Drop anything in the main chat; the reply names where it went, so one word fixes a wrong guess.
- Lanes that set themselves up: you approve their instructions with one press and answer a few questions.
- One item per message, so a reaction is enough: a thumbs-up requests a film or marks a task done.
- Nothing is sent, bought or changed outside Claude without showing you first and waiting for a yes.

## Install

On claude.ai, open Customize > Plugins, choose Add, then Add marketplace, and enter `NCMcClure/lanes`. Or upload the plugin file, which `python3 tools/lanes.py zip` makes in `dist/`.

In Claude Code:

```
/plugin marketplace add NCMcClure/lanes
/plugin install lanes@lanes
```

## Usage

1. Open Duet, say **"set up Lanes"** and answer a few questions; it proposes two to four lanes.
2. Open each new lane, press **Update** on the card it posts, and answer its questions.
3. Then drop things in the main chat, answer check-ins with a word or a reaction, and correct lanes in plain words ("be shorter in News").

## The lanes

Core:

- **Everything**: the front door; files what you drop.
- **Daily**: a morning kickoff and an evening wrap.
- **Inbox**: sorts your mail and drafts replies. Never sends.
- **Library**: finds what you wrote down, read or watched.
- **News**: a short daily pick from feeds and topics you follow.
- **Reflect**: a weekly review ending with next week's top three.
- **Shopping**: researches a purchase and fills a cart for you to check.

Extras: **Home** (a grocery list that learns your staples and fills a cart at your own store's site for you to check out), **Media** (film picks, and requests to your own media server), **Money** (answers about your Actual Budget, never stored), **Outings** (places near you, each checked first), **Pet** (your pet's health record) and **Sim Racing** (iRacing results and coaching; experimental).

## How it fits together

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/pieces.dark.gif">
  <img src="docs/figures/pieces.light.gif" width="720" alt="Claude Duet with the Lanes plugin asks your mail, calendar, tasks and notes, and optionally a Lanes hub someone runs. The Lanes app on your computer sends the hub only what you picked from your notes folder and browser history; it only calls out.">
</picture>

The plugin is only instructions and stores nothing; most lanes use the apps you've already connected to Claude, so your mail stays in your mail.

For what Claude can't connect to (a household shopping list, your own feeds, a notes folder on your laptop) there are two optional pieces. The **hub** is a small server that you, or someone you trust, runs; one hub can serve a household. The **Lanes app** shows what it would send, sends the hub only the sources you switch on, and only ever calls out, so nothing can reach into your computer. Its installers for Windows, Mac and Linux are on the [releases page](https://github.com/NCMcClure/lanes/releases/latest).

The catch, plainly: News, Outings, Media, Money and Sim Racing need a hub, and someone has to run it. Home works without one, keeping its list in your notes, though staples need the hub.

## Read next

- [User guide](docs/user-guide.md): using Lanes day to day.
- [Host guide](docs/host-guide.md): running a hub.
- [Connector guide](docs/connector-guide.md): adding a source to the hub.
- [Design](docs/design.md): why it's built this way.
- [Publishing](docs/publishing.md): getting listed in Claude's directory.

## State of things

I use the hub every day, for one person. Daily, Reflect, Inbox, News, Home, Library, Media and Money have run in Duet; Outings, Pet, Shopping and Sim Racing haven't. Lanes setting themselves up is new, and the one-press approval it relies on has only been tried in a test channel.

Tested but never run for real: a shared hub, YouTube history, and media requests. Filling a grocery cart at your own store and reading your Reddit saves both happen in Duet's own browser, signed in by you; they're new and I haven't run either end to end yet. I've installed and opened the Apple silicon Mac app; the Windows and Intel Mac builds have been built but never opened. The hub and companion READMEs have details.

## Contributing

Render the lane packs and run the checks CI runs:

```
python3 tools/lanes.py build
python3 tools/lanes.py lint && python3 tools/lanes.py check
python3 -m unittest discover -s tests
python3 tools/privacy_scan.py
cd hub && uv run pytest
```

Lanes came from one person's setup, so the privacy scan fails on names, private host names, home folders and keys; `python3 tools/privacy_scan.py add <word>` adds yours.

## License

MIT; see [LICENSE](LICENSE).
