# Manual setup sheet

Use this when channels can't be created from the conversation at all. The person does the
tapping; you make it copy-paste. Their lanes still set themselves up once the channels exist,
because each brief is already in the setup record.

Send one message per lane, in the order they should be created, shaped like this:

```
Channel 2 of 3: Daily
Group: Life (create it first if it isn't there)
Icon: calendar
Color: peach
Then open it and say: start this lane
```

Use the icon and color names from the lane's reference file; they are the names Duet's own
pickers use. Where the file says "closest built-in to", pick the nearest one from Duet's list.

Rules:

- Don't send instructions to paste here. The lane posts its own as a card when it starts, and
  only falls back to a paste block if that card can't be offered.
- Leave routines and pages out; each lane creates its own once it's running.
- Ask them to say "done" when the channels exist. Then check each one is there with the right
  group, update the record's Lanes list, and close as in step 8 of the skill, including the
  Allowed Domains line if any lane needs it.
