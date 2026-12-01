# Lanes

Lanes turns Claude Duet into a handful of channels that each do one job. A Daily channel plans
your day, an Inbox channel sorts your mail, a News channel brings a few stories worth reading,
and anything you drop in the main chat gets filed in the right place with one line saying where
it went. You set it up by saying "set up Lanes" and answering a few questions.

## What's in the plugin

Only instructions: lane packs (a voice, rules and a playbook for each channel) and the skills
that set lanes up, adjust them and check on them. Daily, Reflect, Inbox, Library, News and
Shopping are the core lanes. Home, Money, Media, Outings, Pet and Sim Racing are there for
people who want them, and you can describe a lane of your own.

## What it runs

One hook, at the start of a session. It prints a single fixed line of text telling Claude that
Lanes is installed and where its settings note lives. It reads nothing, sends nothing and runs
no other command.

## Where your data goes

- The plugin itself stores nothing. Lanes read your tasks, calendar, mail and notes through the
  connectors you have already approved in Claude, and those stay in the apps they are in.
- A small settings note (which lanes you have, your quiet hours, the name you go by) is kept in
  your own notes home, or in Claude's memory if you have no notes home.
- Some lanes learn your preferences from what you tell them and how you react. Those are kept
  the same way, and you can ask any lane what it has noted and have it changed.
- A few lanes need a Lanes hub, a small server that you or someone you trust runs. It is
  optional, it is added as a custom connector by you, and the plugin never connects to
  anything on its own. What a hub stores is described in the project's guides.
- The Home and Library lanes can use Duet's own browser at a site you sign in to yourself (your
  grocery store, and Reddit if you opt in). They never ask for or keep your password, and the
  Home lane never checks out.
- Nothing is sent, bought or changed outside Claude without showing you first and waiting for a
  yes.

## Installing

In Claude, open Customize, then Plugins, and add it from the directory or upload the plugin file.
In Claude Code:

```
/plugin install lanes --marketplace NCMcClure/lanes
```

Then say "set up Lanes".

The Lanes app, for sources on your own computer, is on the releases page:
https://github.com/NCMcClure/lanes/releases/latest.

## More

The user guide, the hub guide and the source are at https://github.com/NCMcClure/lanes.
Licensed under MIT.
