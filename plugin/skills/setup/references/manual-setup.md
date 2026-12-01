# Manual setup sheet

Use this when channels can't be created from the conversation at all. (Instructions always
have to be pasted in by the person; this sheet is for when they have to create the channels
too.) The person does the tapping; you make it copy-paste.

Send one message per lane, in the order they should be created, shaped like this:

```
Channel 2 of 3: Daily
Group: Life (create it first if it isn't there)
Icon: a sun, or the closest thing
Color: amber, or the closest thing
Instructions: copy everything in the box below
```

followed by the filled-in instructions in a single code block, so it can be copied in one tap.

Rules:

- Fill every `{{placeholder}}` before sending. They should never see one.
- Keep the bracketed last line inside the block, and tell them once, in plain words, to copy the
  whole box including that line.
- After the last lane, list the routines to switch on, one line each: which channel, when, and
  the exact prompt to paste.
- Ask them to say "done" when finished, then run the checks in `doctor` and save the setup
  record as in step 5 of the skill.
