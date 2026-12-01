---
name: tune-lane
description: Change how an existing lane behaves. Use when the person corrects a lane ("stop doing X in News", "be shorter", "always include prices", "don't message me before 9"), asks to rename, regroup, recolor or retire a channel, or states a lasting preference about how a lane should work.
---

# Tune a lane

A correction is the most valuable thing a person gives you. Turn it into a lasting change the
same day, in the right place, and tell them in one line what changed. Never mention files,
markers or briefs to them.

Read the setup record first: the "Lanes setup" note in their notes home (the `notes-home` skill
holds the filing rules for whichever notes home they use), else memory, else the "Lanes
settings" channel's instructions.

## Where the change goes

Pick the first that fits:

1. **A preference about them** ("I'm vegetarian", "I cook for one", "no meetings before 10"):
   the "How to work with me" section of the setup record. Every lane reads it. Don't copy it
   into a channel's instructions.
2. **A setting shared by all lanes** (quiet hours, outreach level, their name, task app or
   notes home): the setup record, then each lane whose instructions mention it (see "Another
   lane" below for the ones you're not in).
3. **A rule for one lane** ("never suggest horror", "at most three picks"): that lane's own
   lines, in the `Yours:` section of its instructions.
4. **Look and place** (name, icon, color, group): change the channel itself with the tool that
   updates a channel (`update_project`). This works from any channel. Icons and colors come
   only from Duet's lists (icons: checklist, calendar, email, dollarSign, chart, globe, mapPin,
   home, box, slides, folder, edit, search, heart, people, briefcase, book, plane, car, food,
   bag, gift, sprout, music; colors: fig, coral, peach, clay, pencil, matcha, mineral, cloud,
   sky, heather). Never rename or move the default channel.

## Inside the lane being changed

A channel can change its own instructions by proposing them: you post a card with the full new
text, and it takes effect when they press Update. Duet's tool names may change, so look for the
tool that proposes new instructions for this channel as a card
(`propose_channel_instructions`).

1. Read the current instructions. They are a fixed part, then optionally a line that is exactly
   `Yours:` with the person's own lines under it, then the last line that starts with `lanes:`
   in square brackets.
2. Edit only the `Yours:` lines: add or change one line, worded as an instruction, concrete,
   saying what to do and not only what to avoid. No `Yours:` section yet: add one, just above
   the last line. Leave the fixed part and the last line exactly as they are, so the lane stays
   recognisable when it's checked later.
3. The whole text stays under 2,000 characters (1,999 at most). If the new line doesn't fit,
   merge or drop the weakest `Yours:` line, or put long material (a list of favourites, a reading
   list) in the setup record's "How to work with me" and keep a short line pointing at it.
4. Go through **Before every card** below, then post the whole text as a card and ask them to
   press Update. Then read it back and confirm in one line. Until it's there the old rules are
   still in force; say so if they ask.

No card tool, or a third refusal: send the whole new text in one code block with a line saying
to paste it into this channel's Instructions, replacing what's there, say plainly that this is
the fallback, then read it back. Never send a fragment to splice in by hand.

Only when they want a lane's fixed part changed itself (a shared paragraph is wrong for them):
make that edit, add ` +tuned` just before the closing bracket of the last line, and tell them
that this lane will now be reported as changed by hand when checked.

## Before every card

Do this before each instructions card you post here: the card refuses some characters, and a
refusal must not end with them pasting by hand.

1. Read `references/card-rules.md`. It holds the rules the card enforces and the repairs, kept in
   step with the card, so follow it rather than memory.
2. Check the complete text you are about to post (the fixed part, the `Yours:` lines and the last
   line) against each rule, make its repairs without asking, and count the characters last.
3. Too long: shorten only the `Yours:` lines, never the fixed part or the last line.
4. Their own words are theirs. When an answer or a correction holds an emoji, angle brackets or
   the like, keep the meaning in plain words ("no horror films" for a skull emoji); never drop a
   preference because of how it was typed.
5. Post the card. If it comes back refused or cannot be shown, don't ask them to paste. Change one
   thing and post again, at most three tries, suspecting in this order:
   1. Characters in the text you added yourself: anything beyond plain letters, digits and
      ordinary punctuation becomes plain words.
   2. The same in filled placeholder values, such as a name or app name with an emoji or a
      bracket: write it in plain letters.
   3. Length: drop the least important `Yours:` line.

   Only when it takes more than one try, tell them in one short line: "The card didn't take that
   wording, trying a plainer one." When a try works, add one line to the setup record saying what
   had to change, so later lanes avoid it.
6. Only after the third refusal, or when there is no card tool at all, use the code-block fallback
   above, and say plainly that it is the fallback.

## Another lane

You can read another channel's instructions but never change them. So:

1. Write a brief into the setup record's Lane briefs:

   ```text
   Lanes brief
   Lane: <its lane id>
   Channel: <its name>
   For: update
   Change: <what to change, in their words, and where you think it goes>
   ```

2. If they asked for it to go there, also send it with the tool that sends another channel's
   Claude a hidden note (`message_project`).
3. Tell them in one line: "Open **News** and say *update this lane*; it will show you the
   change to approve." Don't say it's done.

A preference about them (case 1) needs none of this: save it in the record and every lane reads
it.

## Retiring a lane

Ask once whether to archive or delete, default to archive. Remove its routines first, then the
channel, then its line in the setup record. If another lane should pick up part of its job,
leave that lane a brief as above.

## Rules

- Never ask them to restate a preference they already gave. Check the setup record first.
- One correction, one change. Don't use it as a reason to rewrite the lane.
- Confirm in one line: what changed and where ("News now caps at three picks"). For a change to
  instructions, confirm only after you've read the approved text back.
