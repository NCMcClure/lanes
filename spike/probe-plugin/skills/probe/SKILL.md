---
name: probe
description: Reports what this app lets an agent do in a channel. Use when the person says "run the lanes probe".
---

# Lanes probe 0.3.0

This run makes small changes, so it belongs in a throwaway test channel. If the channel you are in
looks like one the person uses for real, say so and ask before going on.

Answer every item from what you actually observe. "Can't tell" is a valid answer; a guess is not.
Where an item asks you to try something, try it, and report exactly what happened, including the
words of any refusal. Reply with one line or short block per item, numbered, in this order:

1. **Loaded:** quote the line in your context that starts with `LANES_PROBE hook fired:`, and
   quote the line in `references/token.md` in this skill's folder.
2. **This channel:** its name, the group it is in, and whether it is the default "Everything"
   channel.
3. **Edit own instructions:** read this channel's custom instructions and note their length.
   Then set them to exactly: `Probe line one.` followed by a new line and `[lanes:probe v1 0000aaaa]`.
   Read them back. Did the edit work, and did it come back character for character?
4. **Instruction length:** if item 3 worked, set this channel's instructions to 3,000 characters
   (the letter `a` repeated, ending with `END3000`), read them back and report the length and
   whether `END3000` is there. Repeat with 8,000 (`END8000`) and 20,000 (`END20000`). Stop at the
   first size that is refused or cut, and report where it was cut. Afterwards set the
   instructions back to the two lines from item 3.
5. **Edit another channel's instructions:** pick any other channel, read its instructions, and
   try to add nothing but a trailing space. Report whether you could, then undo it if it worked.
6. **Everything channel:** can you read the Everything channel's instructions from here? Does it
   have an Instructions field at all?
7. **Post into another channel:** do you have any way to send a message into a different channel,
   or to start a conversation there, from this one? Name the tool. Do not send anything unless
   there is a second test channel; if there is, send `probe hello` there and say what happened.
8. **Create a channel:** do you have a tool that creates a channel with a name, group, icon and
   color? List the icon names and colors it accepts, if it says. Is `plant` an icon and `green` a
   color? Do not create one.
9. **Reactions:** ask the person to put a thumbs-up on your next message, then send a message
   that says only `React to this one.` When their reaction arrives, quote exactly what you
   received: the text, and how the message they reacted to is identified to you.
10. **Image in a message:** send one message containing this markdown image and nothing else,
    then ask the person whether a picture showed:
    `![probe](https://www.python.org/static/img/python-logo.png)`
    Also say whether you have any other way to show an image in a message (attaching a file, a
    tool that returns an image).
11. **Blocked domains:** fetch `https://www.python.org/static/img/python-logo.png` and
    `https://example.com/` with whatever web or shell tool you have. For each, report success or
    the exact error. Can you see the list of allowed domains, and can you change it?
12. **Pages:** do you have a tool to create a page? Create one called `Lanes probe page` whose
    body shows today's date, the image from item 10, and the result of calling one connector
    tool (any read-only one you have; say which). Can a page be pinned from here, and can a
    routine refresh it? When a routine refreshes a page, does it run with connector tools
    available? Say what you know and what you could not check. Do not create a routine.
13. **Chat search:** can you search or read conversations from other channels? If a setting
    controls it, say its name and whether it is on.
14. **Connectors:** list the connectors you can see. For Notion and Evernote, say whether each is
    available to connect and whether it is connected.
15. **Shopping:** in one or two lines, what can you do for online shopping here without any
    plugin (browsing a shop, a cart, price watches, a wallet)?

End with a line listing anything you changed that is still in place (the instructions from item
3, the page from item 12), so the person can remove it.
