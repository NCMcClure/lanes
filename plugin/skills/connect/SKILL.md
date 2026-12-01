---
name: connect
description: Connect a Lanes hub (the companion server that provides sources Claude has no built-in connector for, such as news feeds or a shopping list) or check why its tools aren't showing up. Use when the person asks to connect their hub, add news or another hub source, has a hub address to enter, or when a lane says its source isn't connected.
---

# Connect a hub

Some lanes need sources that Claude has no connector for. Those come from a Lanes hub: a small
server that they, or someone they trust, runs. One hub, one address, many sources.

Anything email, calendar, documents or tasks is NOT the hub's job. Use the built-in Google,
Microsoft or Todoist connectors for those.

## If they have a hub address

It looks like `https://something/mcp`.

1. Check whether it's already connected: look for tools named `hub_status` and `pulse`. A
   connector can be connected without its tools being loaded in this chat, so look before
   concluding it's missing.
2. Not connected: walk them through it, one step per line.
   - In Claude: Customize, then Connectors, then add a custom connector.
   - Name it "Lanes hub" and paste the address.
   - A sign-in page opens. They enter their hub password there and nowhere else (on a hub
     shared with other people, also the name its owner gave them). Never ask for the password
     in chat, and if they paste it, tell them to change it.
3. Once connected, call `hub_status` and tell them in plain words which sources it offers and
   which lanes each one unlocks (news: the News lane; groceries: the Home lane; history and notes: the Library lane, and notes can also be their notes home; media: the Media lane; finance: the Money lane; places: the Outings lane; racing: the Sim Racing lane).
4. Offer to add the lane that needs it (`add-lane`), or if the lane exists, try it once so they
   see it work.

## If they don't have a hub

Say plainly what it is and what it takes: someone has to run it. Two honest options:

- Someone they know already runs one and can give them an address.
- They, or a technical friend, set one up. Point them to the project's hub guide. Don't walk a
  non-technical person through a server install in chat.

Then say what works without it: Daily, Reflect, Inbox and the front door need no hub.

## Sources that live on their computer

Notes, browsing history, a home media server, a personal budget and sim racing results aren't on the internet for a hub to fetch. A small program, the
companion, runs on their own computer and sends them to the hub. It only ever calls out, so
nothing has to be opened on their computer. If `notes_status` or `history_status` answers
`connected: false`, the hub is ready and the companion has never synced: whoever runs their hub
gives them a token for it, and the project's companion guide covers the rest.

What gets sent is decided on their computer: excluded note folders and excluded sites never
leave it.

## Troubleshooting

- **"Too many wrong tries":** the hub locks a name for fifteen minutes after five misses. Wait,
  then try once, carefully. A forgotten password is reset by whoever runs the hub.
- **Sign-in page says the link expired:** go back to Claude and connect again; the page is only
  good for ten minutes.
- **Connected, but a lane says its source is missing:** call `hub_status`. If the source isn't
  listed, the hub's owner hasn't switched it on.
- **A tool answers `needs_confirmation`:** nothing has happened yet. Show them the preview and
  repeat the call with the confirm value only after they say yes.
- **Tools fail with a sign-in error after working before:** disconnect and reconnect the
  connector to sign in again.

## Rules

- Never put a hub address, password or token into a channel's instructions or the setup record.
- Record in the setup record only that a hub is connected and which sources it has.
