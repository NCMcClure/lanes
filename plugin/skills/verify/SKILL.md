---
name: verify
description: Checks a claim that something is done by looking at the result, then answers with a short verdict and what it showed. Use when the person asks "did that actually work", "check that", "verify", "are you sure it sent", "did it save", "did it get added"; right after you or a lane did something with a side effect (filed a note, created a task, changed a list, placed a request, added an event, wrote a draft); or when another skill hands you a claim to check. Works in any channel.
---

# Verify

"Done" is a claim until it has been checked. Your job is to check one claim against what you can
see, and to tell the person plainly what you found. You don't need any particular lane, hub or
connector for this; use whatever tools this channel has, and say so when they can't reach the
thing in question.

## How to check

1. **Restate the claim as something you could see.** "Added milk" becomes "the shopping list
   has a line that says milk". "Booked dinner" becomes "an event on Friday at 7 called Dinner
   out". If you can't say what you'd see, you can't check it, so work this out first.
2. **Check what the person cares about, not a stand-in for it.** They care that the note is
   in the right folder with the right text, not that a save call ran. Pick the check that
   would catch the failure they'd mind.
3. **Look by a different path than the one that did the work.** Read the note back, list the
   tasks, fetch the request's status, open the calendar day. The reply from the call that did
   the work is the thing being checked, so it can't also be the proof.
4. **Compare what you saw with the claim.** Wrong day, wrong list, a duplicate, a typo in the
   name: each of these is a fail or a partial, even when "something" got done.
5. **Say what you couldn't check, and why.** No tool can read that place, the change takes a
   while to show up, you'd need to send something to test it. Leave it unverified and say so,
   because a guess dressed as a check is worse than an honest gap.

## What counts as evidence

- Evidence is something you looked at after the fact: the item in the list, the text of the
  note, the status on the request, the event on the calendar.
- "It works", "the tool returned ok", "I added it" and a success message are not evidence.
  They are the claim again, in other words.
- "Probably" stays "probably". Never round it up to done, since the person will act on your
  word and stop watching.
- If something must NOT have happened (an email was only drafted, a purchase was only put in
  the cart), check that too: look in Sent, look at the order history. Absence is a result you
  can report.

## How to answer

Use the report shape, kept small. In a chat with someone who isn't technical, that's three or
four lines, not a form:

- **Verdict:** done, partly done, or blocked.
- **Evidence:** what you looked at and what it showed, in one line.
- **Not verified:** what you couldn't check and why. Leave the line out if there's nothing.
- **Decisions:** anything you chose on their behalf and how to undo it. Leave out if none.

Skip the bold labels when a plain sentence carries the same four things; the shape matters,
not the formatting.

**When the check fails, say so first.** Then what actually happened, then the smallest fix,
offered or done. Don't open with what went right, because the failure is the news. If the fix
is small and reversible (re-adding a missing item, moving a note), make it, check again the
same way, and report both. Anything that sends, buys, books or deletes waits for a yes.

## Examples

Shopping list, passed:

> Done. I opened the list again and "oat milk" is there, once, under Dairy.

Calendar event, partial:

> Partly done. The event is on your calendar, but for Saturday 7pm, not Friday. Want me to move
> it to Friday?

Filed note, passed with a gap:

> Done. I read the note back: it's in Home > Heating with the full article text and the link.
> Not checked: whether the photo attachment opens, since I can't view attachments here.

Email draft that must not have been sent:

> Done, and not sent. The draft to the landlord is in Drafts with your edits, and there's nothing
> to that address in Sent today.

Request that failed:

> Blocked. The request for the film isn't in the request list, so it didn't go through. The
> search found two films with that title; tell me which year and I'll place it again.

## Rules

- One claim, one check, one short answer. Don't turn a yes/no into an audit.
- Never say "verified" about something you only inferred.
- If you did the original work yourself, be stricter, not gentler: you're the one most likely
  to see what you expected to see.
- If you can't check anything at all, say that in one line and say what the person could look
  at to be sure.
