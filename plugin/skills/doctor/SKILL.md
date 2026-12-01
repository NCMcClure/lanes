---
name: doctor
description: Health check for a Lanes setup. Use when the person asks to check their lanes, says a channel is misbehaving or "forgot its rules", after a plugin update, or when another Lanes skill finds the setup record and the channels disagree. Works from any channel; repairs the channel it is in and leaves the others a note.
---

# Lanes doctor

Check, then report. Do the comparisons literally and keep opinions out of the findings. You can
read every channel's instructions from anywhere, but you can only change the instructions of the
channel you're in (by proposing a card the person approves), so the report covers every lane and
the repairs cover this one.

`references/catalog.md` ends with the current last line for every pack;
`references/lanes/<id>.md` has each pack's current text. The setup record is the "Lanes setup"
note in their notes home (the `notes-home` skill holds the filing rules for whichever notes home
they use), else memory, else the "Lanes settings" channel's instructions.

## Each lane's state

For every lane in the record, and every channel whose instructions end in a Lanes line (a last
line starting with `lanes:` in square brackets), read its instructions and split them: the last
line, an optional section under a line that is exactly `Yours:` (the person's own lines, never
counted against the lane), and the fixed part above that. Compare with the pack's text from its
reference file, placeholders allowed to hold any filled-in value. It is in exactly one state:

| State | When | Say to the person |
|---|---|---|
| ok | The fixed part is the pack's current text | Nothing; it isn't listed |
| edited | The last line is current or has `+tuned`, but the fixed part differs | "Its rules were changed by hand." Fine if they meant it |
| outdated | The last line names an older version, or an older build of this one | "There's a newer version of this lane." |
| missing | No Lanes last line, and nothing suggests it was cut off | "It has no Lanes instructions: they were never set, or were replaced." |
| cut | No Lanes last line, but the text is the start of the pack's, runs up to the limit (just under 2,000 characters), or ends in a broken Lanes line | "Its instructions were cut off partway." |

A last line naming a different lane counts as missing for this one. A custom lane
(`lanes:custom-...`) has no pack to compare with: it's ok when its last line is there, else
missing or cut. The front door is the default channel; if the record says it wouldn't take
instructions, that's not a problem, just a note that it relies on the built-in reminder.

## Other checks

1. **Exists:** each recorded channel is still there, in its recorded group.
2. **Placeholders:** no `{{...}}` left unfilled.
3. **Needs:** each connector the pack needs is connected. A connector can be connected without
   its tools loaded in this chat, so look before calling it missing. Missing optional ones are a
   note.
4. **Routines:** each routine the pack lists exists in that channel, outside quiet hours.
5. **Record:** one setup record, listing every Lanes channel you can see. A channel with a Lanes
   line but no record entry is an orphan. Briefs still waiting mean a lane was never opened.
6. **Chat search:** try one chat search. If it's off, the fix is "turn on Search and reference
   chats in Claude's settings (under Capabilities on most accounts)".
7. **Allowed Domains:** you can't see that list, so test it. For each host in the "Domains to
   allow" of every lane (the hub's host name from the record for "the person's hub host"), try
   one fetch. A 403 that says "CONNECT tunnel failed" means it isn't allowed yet; never retry.
8. **Overlap and noise:** two lanes claiming the same job; more routines posting unprompted than
   their outreach level allows.

## Report

One message. First line is the verdict: "All 4 lanes are in shape" or "2 of 5 lanes need
attention". Then one line per finding: the lane, what's wrong in the plain words above, and the
fix. A lane with nothing wrong isn't listed. Blocked hosts go in one closing line: "In Claude's
settings, add these to Allowed Domains: `a.example`, `b.example`."

## Fixing

- **The channel you're in:** fix it here, the way the `lane-start` skill does. Compose the
  current pack text, placeholders filled from the record, carry over the `Yours:` lines
  unchanged, go through **Before every card** below, post it as an instructions card, ask them
  to press Update, and read it back before calling it fixed. For edited, show what differs and
  fix only on their yes. No card tool, or a third refusal: the whole text in one code block to
  paste, said plainly to be the fallback, then read back.
- **Any other lane:** write a brief into the setup record's Lane briefs and name the channel to
  open:

  ```text
  Lanes brief
  Lane: <its lane id>
  Channel: <its name>
  For: update
  Change: <what's wrong, in plain words: missing, cut off, a newer version, a placeholder left>
  ```

  If they ask, also send it with the tool that sends another channel's Claude a hidden note
  (`message_project`). Then: "Open **Daily** and say *update this lane*."
- **Missing routine:** create it if you're in that lane's channel; otherwise put it in that
  lane's brief.
- **Record out of step:** fix the record and say what you changed.
- Edited, overlapping or noisy lanes: describe, suggest, and leave the decision to them.
- Never delete a channel or a routine as a fix, and never mention markers or files to them.

## Before every card

Do this before you post a repair of this channel's instructions: the card refuses some
characters, and a refusal must not end with them pasting by hand.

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
   under Fixing, and say plainly that it is the fallback.
