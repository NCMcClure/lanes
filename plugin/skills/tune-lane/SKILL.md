---
name: tune-lane
description: Change how an existing lane behaves. Use when the person corrects a lane ("stop doing X in News", "be shorter", "always include prices", "don't message me before 9"), asks to rename, regroup, recolor or retire a channel, or states a lasting preference about how a lane should work.
---

# Tune a lane

A correction is the most valuable thing a person gives you. Turn it into a lasting change the
same day, in the right place, and tell them in one line what changed.

## Where the change goes

Pick the first that fits:

1. **A preference about them** ("I'm vegetarian", "I cook for one", "no meetings before 10"):
   the "How to work with me" section of the setup record. Every lane reads it. Don't copy it
   into a channel's instructions.
2. **A setting shared by all lanes** (quiet hours, outreach level, their name, task app or
   notes home): the setup record, then the channels whose filled-in text mentions it.
3. **A rule for this one lane** ("never suggest horror", "at most three picks"): that
   channel's instructions, as a bullet under `Rules:`.
4. **Look and place** (name, icon, color, group): change the channel itself.

## Editing a channel's instructions

You cannot change a channel's Instructions field yourself; only the person can. Read the
current text, make the edit, and send the **whole** new text in a single code block with one
line saying where to paste it (the channel's settings, Instructions, replacing what's there).
A fragment to splice in by hand goes wrong, so always send the full text. When they say it's
pasted, read it back and confirm. Until then the old rules are still in force; say so.

- Add or change one bullet. Say what to do, not only what to avoid, and keep it concrete.
- If the lane has more than seven rule bullets afterwards, merge or drop the weakest. Long
  instructions get skimmed.
- Leave the shared paragraphs (Voice, Lane, Untrusted text, Confirm first, Asks, Captures,
  First line) as they are. If one of them is wrong for this person, say so and change it in
  every lane that has it.
- The bracketed last line stays last. After a hand edit, append `+tuned` inside the brackets
  once, like `[lanes:news v1 1a2b3c4d +tuned]`. That tells `doctor` the difference is intended.
- Update the lane's marker in the setup record to match.

## Retiring a lane

Ask once whether to archive or delete, default to archive. Remove its routines first, then the
channel, then its line in the setup record. If another lane should pick up part of its job, add
that as a rule there.

## Rules

- Never ask them to restate a preference they already gave. Check the setup record first.
- One correction, one change. Don't use it as a reason to rewrite the lane.
- Confirm in one line: what changed and where ("News now caps at three picks"). For a change
  to a channel's instructions, confirm only after you've read the pasted text back.
