# Notes home: Notion

Nothing in Notion enforces the conventions: its connector can usually replace page content,
move pages and send them to the trash. You hold every rule yourself, and the read-back after
each write is the only check.

First see what the connected Notion connector offers in this chat. Tools differ by connection,
plan and version, and some connectors include a tool that lists what you're allowed to use. Look
for: search, fetch a page, create pages (under a page or in a database), a way to change a page's
content, a way to change database properties, and a way to suggest an edit or comment. If one of
these is missing, say so plainly when the person asks for something that needs it.

## How the conventions map

| Convention | In Notion |
|---|---|
| The home | One top-level page they choose, e.g. "Notes". Everything Lanes adds goes under it. |
| Conventions note | A page called "conventions" directly under the home. |
| Areas | Either child pages of the home (one per area), or one database under the home with an **Area** property. Follow what they already have; for a new home, child pages are simpler to read. |
| Index | With area pages: the area page itself is the index, and each new note gets one line at the end of it (a link to the new page and its summary). With a database: the database view is the index, so no extra line is needed, as long as the new row has its Area set. |
| Inbox | A child page "inbox" under the home (or an Area value "inbox" in a database). |
| Names | The page title, lowercase with hyphens, e.g. `sourdough-starter`. |
| Header | In a database: properties named created, updated, summary, source (create them only if the person agrees; adding a property changes their database). On a plain page: the first block, a short list of the four lines. |
| Quoted source text | A quote block under a "From: ..." line. |

## Doing each job

- **Find:** search with a few words, then fetch the page. Fetch the area page or database too,
  so you know what already exists before creating anything.
- **New note:** create a page under the area page (or a row in the database with Area set),
  with the header first and the body after.
- **Index line:** add one line at the end of the area page. Do it right after creating the note.
- **Append:** add new blocks at the end of the existing page. Prefer a tool that inserts or
  appends content. Some Notion connectors only offer search-and-replace on page content: there,
  append by matching the page's last line exactly and replacing it with that same line followed
  by the new text, so nothing existing changes. If the last line isn't unique, or the only option
  is to replace the whole page, don't append: give them the text to paste instead.
- **Update `updated`:** in a database, set the property. On a plain page, only if you can change
  that one line without touching the rest; otherwise leave it.
- **Propose a change:** if the connector can create a suggested edit or a comment, use that for
  any change to existing text, so the person accepts it with a click. Otherwise write the change
  out in chat.

## Never

- Never use a "replace page content" mode on a page that already has content. It can wipe the
  page, and child pages or databases inside it can go with it.
- Never move, duplicate over, archive, trash or delete pages or databases, even when a tool
  offers it and even when asked to "tidy". Offer a list of proposed moves instead.
- Never add, rename or delete database properties without asking: other views and filters may
  depend on them.
- Never change who a page is shared with. Moving a page changes who can see it, which is one
  more reason not to move anything.

## Read-back

Fetch the page you wrote (and the area page, for the index line) and check the new text is
there and the old text is still there. Report in one line: `Filed under Notes > cooking > sourdough-starter`.
Large pages may not load in full; if you can't see the end of a page, don't append to it, and say why.
