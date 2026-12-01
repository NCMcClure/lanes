---
name: connect
description: Connect a Lanes hub (the optional server that provides sources Claude has no built-in connector for, such as news feeds or a shopping list) or check why its tools aren't showing up. Use when the person asks to connect their hub, add news or another hub source, has a hub address or a pairing link, asks about the Lanes app on their computer, or when a lane says its source isn't connected.
---

# Connect a hub

The hub is optional. Most of Lanes works without one: the front door, Daily, Reflect, Inbox,
Pet and Shopping need only what Claude already connects to (a task app, mail and calendar, a
place for notes, web search), and Home can keep its list in the notes home. Some other lanes need sources Claude has no connector for, and
those come from a Lanes hub: a small server that they, or someone they trust, runs. One hub,
one address, many sources.

Anything email, calendar, documents or tasks is not the hub's job. Use the built-in Google,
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
   which lanes each one unlocks (news: the News lane; groceries: the Home lane's list and
   staples, optional, since Home can keep its list in the notes home without it; places: the
   Outings lane; history and notes: the Library lane, and notes can also be their notes home;
   media: the Media lane, which can also show cover art through `media_poster`; finance: the
   Money lane, which can also give a rough forecast of the next few months through
   `finance_project`; racing: the Sim Racing lane).
   The hub links no store account: the Home lane fills a cart in Duet's own browser, where the
   person signs in to their store themselves. The only account linked on the hub's `/account`
   page is YouTube, for history (`history_link_account` gives the link); Reddit is never linked
   there, since the Library lane reads it in Duet's browser if they opted in.
4. Save in the setup record that a hub is connected, which sources it has, and its host name
   (the part of the address between `https://` and the next `/`), since lanes name it when
   they list sites to allow.
5. Offer to add the lane that needs it (`add-lane`), or if the lane exists, try it once so they
   see it work.

## If they don't have a hub

Say plainly what it is and what it takes: someone has to run it. Two honest options:

- Someone they know already runs one and can give them an address.
- They, or a technical friend, set one up. Point them to the project's hub guide. Don't walk a
  non-technical person through a server install in chat.

Then say again which lanes work with no hub at all, so they don't feel they're missing the
point of Lanes.

## Sources that live on their computer

Notes, browsing history, a home media server, a personal budget and sim racing results aren't
on the internet for a hub to fetch. They come through **the Lanes app** on their own computer,
which reads them and sends them to the hub. It only ever calls out, so nothing has to be opened
on their computer.

Connecting it takes no tokens and no settings file: whoever runs their hub gives them a pairing
link, and they paste the whole link into the Lanes app. A pairing link works once, for fifteen
minutes; if it says expired or already used, they ask for a new one. Clicking the link in a
browser only shows a page saying to paste it into the app instead.

If `notes_status` or `history_status` answers `connected: false`, the hub is ready and the Lanes
app on their computer hasn't paired or synced yet. What gets sent is decided on their computer:
note folders and sites they leave out never leave it.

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
- **"Your computer isn't answering":** the Lanes app isn't running, or the computer is asleep.
  Lanes that keep a copy (Library) still answer; live ones (Money, Media searches) wait.
- **A fetch fails with a 403 and "CONNECT tunnel failed":** the site isn't on Claude's Allowed
  Domains list. Name the host for them to add in Claude's settings; don't retry.

## Rules

- Never put a hub address, password, token or pairing link into a channel's instructions or the
  setup record. The hub's host name alone is fine.
- Record in the setup record only that a hub is connected, which sources it has, and its host
  name.
