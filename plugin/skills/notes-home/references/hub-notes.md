# Notes home: the Lanes hub's notes folder

The hub's `notes_*` tools reach a folder of notes on the person's own computer, synced by the
companion. This is the one home where the conventions are enforced by the tool: the folder's
settings can limit where additions go, how they are named and which header fields may change,
and the person can run their own checker after every addition, which undoes anything it rejects.
The tools only add. There is no delete, rename, move or overwrite to reach for.

## Start of every conversation that adds

Call `notes_conventions` once, before the first addition. It returns:

- `rules`: plain sentences about this folder (read-only, no inbox, only under certain folders,
  name style, header fields that may be set, whether a checker runs).
- `written_conventions`: the person's own conventions note, if they pointed the companion at
  one. This is rule 1's note; you don't need to search for it.

What it says beats the defaults in SKILL.md. If `written_conventions` is empty, rule 1 applies:
offer to create a conventions note from `default-conventions.md` with `notes_new`.

If it says read-only (or `notes_status` shows `read_only: true`), don't try to save. Give them
the text to add themselves.

## Which tool for which job

| Job | Tool |
|---|---|
| Find a note | `notes_search` (two or three words; all must match), then `notes_read` |
| See an area or the top level | `notes_browse` (empty folder for the top level) |
| What changed lately | `notes_recent` |
| Quick capture to the inbox | `notes_capture`, only when the folder has an inbox and no name style (see below) |
| New note in an area | `notes_new` with the full path, e.g. `cooking/sourdough-starter` |
| Add to an existing note | `notes_append`, with `set_fields` for header fields the rules allow (`updated` is set for you when allowed) |
| A note plus its index line, or a new area plus its index | `notes_add` with both changes: all land or none do |
| Is the companion syncing, did an addition land | `notes_status` |

Paths are folders and a name, with no file extension needed. Areas are top-level folders, and an
area's index is a note inside it (follow whatever name their conventions use, `index` by default).

## Pitfalls

- **`notes_capture` names the note itself** (date, time and title, with spaces). In a folder with
  a lowercase-hyphen name style that name is refused. There, capture with `notes_new` at
  `<inbox>/<date>-<short-name>` instead. When the rules say there is no inbox, `notes_capture`
  is unavailable: file by subject.
- **Write the header yourself.** The tool doesn't add one. Put it at the top of the text you send
  for a new note, in the form their existing notes use (look at one with `notes_read`; most use a
  block between two `---` lines).
- **"Saved here, but their computer is not syncing right now"** means the addition is queued, not
  written. Tell them it will appear when their computer next syncs, and check `notes_status`
  later before calling it done.
- **A refusal is the folder's own rules speaking**, often in the words of the person's checker.
  Relay the reason in plain words, fix exactly what it names, and try once more. Don't retry
  blindly, don't try a different path to slip past a `write_under` limit, and don't rename to
  dodge a taken name: a taken name means the subject already has a home, so append there.
- `notes_read` on a just-added note may say it hasn't reached the folder yet. That is the queued
  state above, not an error.

## Read-back

`notes_new`, `notes_append` and `notes_add` answer with the paths once the companion has really
written them. Use those paths in your one-line report, e.g. `Filed under cooking/sourdough-starter`.
