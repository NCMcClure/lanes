---
name: probe
description: Reports which plugin features this app loads. Use when the person says "run the lanes probe".
---

# Lanes probe

Answer every item from what you can actually observe. "Can't tell" is a valid answer; a guess is
not. Reply with one line per item, numbered, in this order:

1. **Skill loaded:** yes (you are reading this).
2. **Reference file:** read `references/token.md` in this skill's folder and quote its line, or
   say you couldn't open it and what happened when you tried.
3. **Hooks:** quote every line in your context that starts with `LANES_PROBE hook fired:`.
   None: say "no hook lines in context".
4. **Where you run:** what kind of environment you're in (cloud computer, their machine, plain
   chat), and whether you can run a shell command. If you can, run `echo ok` and report it.
5. **Channels:** can you list this account's groups and channels? Can you read the custom
   instructions of the channel you're in, and of another channel? Don't create anything.
6. **Channel instructions:** if you can read this channel's instructions, how many characters
   are they, and do they end with a line in square brackets?
7. **Routines:** can you list scheduled routines? Can you create one from here? Don't create one.
8. **Connectors:** list the connectors you can see, marking any custom (non-directory) ones.
9. **Reactions:** can you see emoji reactions on messages in this conversation?
10. **Memory:** can you read and write memory from here, and is it shared across channels?
11. **Hook input:** quote the lines in your context that start with `LANES_PROBE2`, in full. Then
    say whether the hook input names the channel or conversation it ran in.
