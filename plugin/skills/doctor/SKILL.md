---
name: doctor
description: Health check for a Lanes setup. Use when the person asks to check their lanes, says a channel is misbehaving or "forgot its rules", after a plugin update, or when another Lanes skill finds the setup record and the channels disagree.
---

# Lanes doctor

Check, then report. Fix only what is safe and say what you fixed. Machines count, minds judge:
do the comparisons literally, and keep opinions out of the findings.

`references/catalog.md` ends with the current marker for every pack.
`references/lanes/<id>.md` has each pack's current instructions.

## Checks

For each lane in the setup record (the "Lanes setup" note in their notes home; if there is none, memory; failing both, the instructions of the "Lanes settings" channel):

1. **Exists:** the channel is still there, in the recorded group.
2. **Marker:** the last line of its instructions is a bracketed `[lanes:...]` line.
   - Same as the catalog's: current.
   - Same id, older version or different hash, no `+tuned`: out of date.
   - Has `+tuned`: hand-tuned on purpose. Compare its shared paragraphs and note only what the
     newer pack adds.
   - Missing: the instructions are empty (never pasted in), were replaced, or were cut off.
   - `custom-...`: not in the catalog. Only check it still ends with its marker.
3. **Placeholders:** no `{{...}}` left unfilled.
4. **Needs:** each connector the pack needs is connected. Missing optional ones are a note,
   not a problem.
5. **Routines:** each routine the pack lists exists, in that channel, outside quiet hours.
6. **Size:** more than seven rule bullets, or instructions that look truncated.

Across the setup:

7. **Record:** the setup record exists, in one place of truth, and lists every Lanes channel
   you can see. A channel with a marker but no record line is an orphan.
8. **Overlap:** two lanes whose first sentences claim the same job.
9. **Noise:** more routines posting on their own than their outreach level allows.

Read each channel's instructions directly. Only if that fails, say so once and ask them to
paste the last line of each channel; the marker check still works from that.

## Report

One message. First line is the verdict: "All 4 lanes are in shape" or "2 of 5 lanes need
attention". Then one line per finding: the lane, what's wrong in plain words, and the fix.
Nothing wrong with a lane: don't list it.

## Fixing

- You cannot change a channel's Instructions field; only the person can. Every fix to
  instructions is the full corrected text in one code block, with a line saying which channel
  to paste it into, replacing what's there. Read it back afterwards before calling it fixed.
- Empty instructions (the channel was created but nothing was pasted): the most common
  finding. Hand over the pack's text, placeholders filled.
- Out-of-date pack: offer to update. On yes, hand over the current pack's text, placeholders
  filled, with any rule bullets they added carried over. Show the carried bullets so nothing
  is lost silently.
- Unfilled placeholder: hand over the corrected text. Missing routine, record out of step: fix
  it and report it.
- Hand-tuned, overlapping or noisy lanes: describe, suggest, and leave the decision to them.
- Never delete a channel or a routine as a fix.
