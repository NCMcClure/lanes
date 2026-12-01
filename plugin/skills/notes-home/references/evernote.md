# Notes home: Evernote

Nothing in Evernote enforces the conventions: its connector can usually delete notes, move them
between notebooks and rewrite a note's body. You hold every rule yourself, and the read-back
after each write is the only check.

First see what the connected Evernote connector offers in this chat. Look for: search notes
(by words, and perhaps by meaning), get a note, create a note in a notebook, edit a note, list
notebooks, and tags. Read the edit tool's description carefully: whether it can add to the end
of a note, or only replaces the whole title and body, decides how appends work (below).

## How the conventions map

| Convention | In Evernote |
|---|---|
| The home | A stack (a group of notebooks) they choose, e.g. "Notes". If they don't use stacks, a set of notebooks they name. |
| Conventions note | A note called "conventions" in the home's first notebook, or in its "inbox" notebook. |
| Areas | One notebook per area inside the stack. |
| Index | A note called "index" in each area notebook, one line per note (its name and summary, with a link if the connector can make one). |
| Inbox | A notebook called "inbox" in the stack. Captures go there when they chose an inbox. |
| Names | The note title, lowercase with hyphens, e.g. `sourdough-starter`. |
| Tags | Optional. Only use tags they already have. Don't create new tags unless their conventions say to, since tags pile up quickly. |
| Header | The first lines of the note body: created, updated, summary, source. Evernote keeps its own dates too, but the header is what travels if they ever move apps. |
| Quoted source text | A quoted block under a "From: ..." line. |

## Doing each job

- **Find:** search with a few words; if there is a search by meaning, try it when the words
  don't match. Get the note before deciding it's the right home.
- **New note:** create it in the area notebook with the header first. Then add its line to that
  notebook's index note (see append).
- **Append:** only if the connector can add to the end of a note without rewriting it. If its
  only edit tool replaces the whole body, **don't append through it**: rewriting the body can
  lose formatting, checklists, attachments and anything you didn't read. Instead, give the person
  the text to paste at the end of the note, and say so in one line. For the index line, do the
  same: create the new note, then hand them the index line.
- **New area:** create the notebook only if they agree (a new notebook shows up everywhere in
  their app), then its index note.

## Never

- Never delete, move between notebooks, rename, or merge notes or notebooks, even when a tool
  offers it. A deleted note sits in the trash for a while, but don't count on that.
- Never rewrite a note's body to add one line.
- Never touch tasks, reminders or shared spaces in Evernote unless the person asks; those belong
  to the task app and to other people.

## Read-back

Get the note you wrote and check the new text is there and the old text is still there. Report
in one line: `Filed under Notes > cooking > sourdough-starter`.
