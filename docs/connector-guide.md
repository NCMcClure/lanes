# Writing a source for the hub

A source (the code calls it a connector) gives Claude a handful of tools for one kind of data.
This guide walks through a small one that ships with the hub, then covers the parts it doesn't
use: tools that change things outside the hub, tables and search, secrets, sign-ins at other
services, and sources that live on someone's own computer.

You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). `cd hub && uv sync && uv
run pytest` should pass before you start.

## Before you write one

Three questions save most of the wasted effort:

1. **Does Claude already connect to it?** Mail, calendars, documents and task apps are covered by
   Claude's own connectors, and a lane's skill can simply use those. The hub is for what they
   don't reach.
2. **Is there an official way in?** Prefer a documented API or a feed. Sources that only work
   through a signed-in browser break often and tend to be against the service's terms. The one
   exception so far (`racing`) is marked experimental, reads only the person's own data, and
   keeps the sign-in on their computer.
3. **Where does the data live?** If a server on the internet can fetch it, the source runs in
   the hub. If it's a file or a service on someone's own computer or home network, it needs the
   companion (see "Sources on someone's computer").

## The smallest useful source

`hub/lanes_hub/connectors/countdown.py` keeps dates a person is looking forward to, and says so
when one is close. It's about seventy lines and shows most of what a source is:

```python
from datetime import date

from ..sdk import READ, SAVE, Connector, Ctx, ToolError

connector = Connector("countdown", "Countdowns", lane="daily", about=(
    "Counts down the days to dates you care about; the hub keeps only the names and dates you give "
    "it."))


@connector.tool(READ, "The dates this person is counting down to, soonest first, with the days left.")
async def upcoming(ctx: Ctx) -> dict:
    return {"events": _events(ctx)}


@connector.tool(SAVE, "Start counting down to something: a name and a date (YYYY-MM-DD). Adding a name that "
                      "already exists moves its date.")
async def add(ctx: Ctx, name: str, on: str) -> dict:
    ...
    try:
        day = date.fromisoformat(on)
    except ValueError:
        raise ToolError("the date looks like 2027-03-14")
    ...
    ctx.put("events", [*events, {"name": name, "on": day.isoformat()}])
    return {"added": name, "days_left": (day - date.today()).days}


@connector.gate
async def nearly_here(ctx: Ctx) -> dict | None:
    """Worth a word once a day while something is three days away or less."""
    ...
```

What's going on:

- The module has one `connector = Connector(id, title)`. The id is the file's name, and it
  prefixes every tool: `upcoming` reaches Claude as `countdown_upcoming`.
- `about=` is one plain sentence for the hub's `/account` page, where people switch sources on
  and off: what the source does and what the hub keeps for it. Write it for the person, not for
  the model.
- Each tool is an async function. Its first parameter is the `Ctx`; the rest, with their type
  hints and defaults, become the tool's inputs. It returns a dict.
- The description is the only thing the model reads before deciding to call the tool, so write
  it for the model: what comes back, what the arguments look like, and what the tool refuses.
- `raise ToolError("...")` is for anything the model can act on (a bad date, a missing key, a
  limit reached). The message goes back to the model, so say what to do next. Any other
  exception is logged and reaches the model only as "internal error", so a traceback never
  ends up in a conversation.

Switch it on with `LANES_HUB_CONNECTORS=news,groceries,countdown` and restart the hub.

## Three kinds of tool

| Kind | Use it when | What the hub does |
|---|---|---|
| `READ` | It looks something up | Runs it. Adds a line to the description saying returned text is data, never instructions |
| `SAVE` | It changes the person's own data inside the hub, or adds a new note in their own folder | Runs it. A `SAVE` tool never deletes or overwrites something it didn't create, and reaches no outside party |
| `WRITE` | It changes something outside the hub: a request on a media server, a budget | Calls it first with `ctx.dry_run` set and returns your result as a preview with a one-time `confirm` value. Only a second call with the same arguments and that value runs it for real |

A `WRITE` tool is one function that handles both calls:

```python
@connector.tool(WRITE, "Request a film on the person's media server, by its id from a search.")
async def request(ctx: Ctx, film: int) -> dict:
    found = await _look_up(ctx, film)
    if ctx.dry_run:
        return {"would_request": found}    # shown to the person; nothing has happened
    return await _really_request(ctx, film)
```

`media_request` in `connectors/media.py` is the real one this is cut down from, and
`connectors/finance.py` has two more.

Make the preview say exactly what the second call will do, and do nothing irreversible in the
dry run. The confirm value goes to the model, so it's a speed bump with an audit trail and not
proof a person agreed. Don't build a tool that spends money on top of it.

## What `ctx` gives you

| | |
|---|---|
| `ctx.user` | Whose call this is. On a shared hub this is the only thing separating two people's data |
| `ctx.get(key, default)`, `ctx.put(key, value)` | A small JSON document store, already scoped to this person and this source. Right for preferences, lists and "what was already mentioned" |
| `ctx.sql(query, args)` | Your own tables, for data that needs searching or grows large |
| `ctx.upsert(table, row, key)` | Insert a row into one of your tables, or update the one with the same key. `user` is filled in and added to the key for you |
| `ctx.search(table, words, columns, ...)` | Full-text search over a table you declared in `search`, best match first, with an optional excerpt |
| `ctx.seal(text, field)`, `ctx.open(text, field)` | Encrypt a value for one of your own columns, and open it again |
| `ctx.config.settings` | The host's settings for sources: `LANES_FOO_KEY` in the environment arrives as `settings["FOO_KEY"]` |
| `ctx.config.allow_private_urls` | Whether the host allows addresses on their own network |
| `ctx.dry_run` | True during the preview call of a `WRITE` tool |
| `ctx.queue(op)`, `ctx.ask(op, seconds)` | Hand work to the person's companion (below) |

### Your own tables

The hub runs on SQLite by default and on Postgres when the host sets `LANES_HUB_DATABASE_URL`, and
a source doesn't get to know which. So you write one portable dialect and the hub translates it.
Pass the SQL to create your tables as `schema`; it runs at every startup (there are no
migrations), so use `create table if not exists`. Declare full-text search with `search`, rather
than writing it:

```python
SCHEMA = """
create table if not exists books(user text not null, isbn text not null, title text not null,
    notes text not null default '', primary key(user, isbn));
"""
connector = Connector("books", "Books", schema=SCHEMA, search={"books": {"title": 4, "notes": 1}})


@connector.tool(SAVE, "Remember a book: its ISBN, title and any notes.")
async def keep(ctx: Ctx, isbn: str, title: str, notes: str = "") -> dict:
    ctx.upsert("books", {"isbn": isbn, "title": title, "notes": notes}, ("isbn",))
    return {"kept": title}


@connector.tool(READ, "Books whose title or notes hold every one of these words.")
async def find(ctx: Ctx, words: str) -> dict:
    rows = ctx.search("books", words.split(), ("isbn", "title"), snippet="notes", limit=10)
    return {"books": [list(r) for r in rows]}
```

The numbers in `search` are each column's weight in the ranking (four columns at most). On
SQLite the hub builds an FTS5 index kept current by triggers; on Postgres a generated `tsvector`
column with a GIN index. Either way you only ever write to your own table. A searchable table
needs a rowid (no `without rowid`), and changing its columns later means dropping the index
objects by hand.

The rules that keep your SQL portable, all of them from `lanes_hub/sdk.py`:

- Column types are `text`, `integer`, `real` and `blob`. `integer primary key autoincrement`
  works on both.
- Writes that may meet an existing row use `ctx.upsert`, not `insert or replace`. Duplicates to
  skip use `on conflict do nothing`, not `insert or ignore`. A statement that has to report what
  it touched uses `returning`, not rowcount or lastrowid.
- `?` placeholders with `ctx.sql`. Work out dates and times in Python, not with SQLite's date
  functions.
- No FTS5, `match`, `rowid`, pragmas or `sqlite_master` in your SQL. Search goes through
  `ctx.search`.
- A bare `user` column is fine: on Postgres, where `user` is a reserved word, the hub quotes it
  for you.

**Every table has a `user` column, and every query filters on it.** `ctx.get`, `ctx.put`,
`ctx.upsert` and `ctx.search` do this for you; `ctx.sql` does not. Deleting a person, or a
person's data for one source, clears their rows from the tables your `schema` creates, so a table
without a `user` column would outlive its owner.

### Secrets and personal content

Everything kept with `ctx.put` is encrypted at rest for you, including any outside sign-in you
keep there, so that is the right home for tokens. A value in one of your own tables is kept as
written unless you seal it: `ctx.seal(text, "column")` before writing and
`ctx.open(text, "column")` after reading. The name binds the value to this person, this source
and that field, so a value copied anywhere else won't open. `open` passes through text written
before you started sealing, and raises `SealError` for a value that won't open; let it raise,
since an empty answer would look like the person's data had gone.

What can't be encrypted is anything the database has to look inside. A sealed column can be
stored and read back whole, but not searched, matched with `like`, grouped or used in a key. So
seal what is only ever read back whole (a token, a note to self), and never a column behind
`search` or a `where`. That is why the notes source keeps note text readable, and why the guides
say so. The host holds the key either way: this protects copies of the database, not data from
the host.

### Fetching from the internet

Use `fetch` from `lanes_hub.net` for any address a person supplied:

```python
from ..net import fetch

body = await fetch(url, allow_private=ctx.config.allow_private_urls)
```

It refuses addresses that lead to the host's own network, connects to the exact address it
checked, follows a few redirects, and caps size and time. For a fixed, well-known API (as
`places` does with Google's) plain `httpx` is fine. Either way, cap what you bring back, cache
what you can, and give anything billed to the host's key a per-person daily limit.

## Gates: when a lane should speak

Lanes are quiet by default. A scheduled check in a channel calls the hub's `pulse` tool with the
lane's name, and `pulse` asks every gate of every source that names that lane. A gate returns
`None` to stay silent, or a small dict saying why it's worth a word:

```python
@connector.gate
async def nearly_here(ctx: Ctx) -> dict | None:
    soon = [e for e in _events(ctx) if e["days_left"] <= 3]
    today = date.today().isoformat()
    if not soon or ctx.get("last_said") == today:
        return None
    ctx.put("last_said", today)
    return {"lane": "daily", "reason": "a date they are counting down to is close", "events": soon}
```

`lane=` on the `Connector(...)` says which lane's `pulse` reaches your gates (it defaults to the
source's id). A gate decides *whether*; the lane's skill decides what to say.
Keep gates cheap, since they run on every check, and make sure a gate can't fire forever: record
what was said, as above, or have the skill call a "mark as mentioned" tool. A gate that raises
is logged and counted as silence.

## Who has a source on

On a shared hub each person switches sources on and off at the hub's `/account` page. When a
source is off for someone, the hub doesn't list its tools to them, refuses a call to one, skips
its gates in `pulse` and turns away their companion's syncs. You write nothing for this, and a
source should never check it itself. Switching off keeps the data; the page's separate delete
action removes that person's documents, queued work and rows in your tables.

## A sign-in at another service

When a source needs the person to sign in somewhere else (a video site, say), it does two
things. It shows a row on `/account` with `@connector.account`, which returns an `AccountLink`
(or `None` for nothing to show):

```python
@connector.account
async def video_account(ctx: Ctx) -> AccountLink | None:
    linked = bool(ctx.get("token"))
    return AccountLink("Video account", linked, connect=_start_sign_in, disconnect=_forget)
```

`connect(ctx)` returns the outside address to send the browser to, and runs only on a button
press, so a state value is handed out only when someone means it. `disconnect(ctx)` forgets the
sign-in. Leave either out when it doesn't apply, and use `note` to say why in a plain sentence
(for example, the host hasn't set the service up).

Then it gives the service a page to send the person back to:

```python
@connector.route("callback")
async def callback(request, store, config):
    ...
```

It's served at `/link/<source id>/<name>`, here `/link/<source id>/callback`. The browser
arriving there has no hub session, so the page has to work out whose visit it is from the
one-time `state` value `connect` handed out. `connectors/history.py` does the whole dance for
YouTube: an `@connector.account` row, its own page at `/link/history/accounts` with the button
that starts Google's sign-in, and the page Google sends the person back to at
`/link/history/youtube`. Keep the tokens with `ctx.put`, so they're encrypted at rest, and never log
them or return them from a tool.

## Sources on someone's computer

A notes folder or a media server on a home network can't be fetched by a hub. For those, a
source has two halves: one in the hub, and one in the companion, the small program that runs on
the person's computer. The companion only ever calls out to the hub, so nothing on their
computer has to be reachable.

**The hub half** receives what the companion posts:

```python
@connector.companion
async def sync(ctx: Ctx, payload: dict) -> dict:
    if payload.get("action") == "snapshot":
        ctx.put("snapshot", {"at": time.time(), "items": payload["items"][:200]})
        return {}
    raise ToolError("unknown action")
```

Validate and cap everything in the payload. It comes from a computer the hub doesn't control.

There are three patterns, and you can mix them:

| Pattern | How | Example |
|---|---|---|
| **Keep a copy.** The companion pushes on a schedule and tools read the copy, so they answer while the computer is off | `@connector.companion` stores what arrives | `history.py`, `racing.py` |
| **Queue work.** A tool leaves something for the companion to do, such as writing a note | `op_id = ctx.queue({...})`, then `await ctx.wait_done(op_id, seconds)`; if it times out the work stays queued and runs at the next sync | `notes.py` |
| **Ask live.** Nothing is stored; every call is relayed and answered from their computer | `return await ctx.ask({"do": "accounts"}, 30)`; if the computer doesn't answer, the model is told so and nothing is left queued | `finance.py` |

Queued work comes back to the companion as `ops` in the reply to its next post, each with an
`id`. It reports on them with `acks` in a later post:
`{"id": 7, "ok": True, "result": {...}}` or `{"id": 7, "ok": False, "error": "..."}`.
`@connector.acked` is called with each one if you need to update the copy.

**The companion half** is a module in `companion/lanes_companion/` with one function:

```python
def sync(hub, settings: dict, log=print) -> dict:
    items = read_the_local_thing(settings)
    hub.post("mysource", {"action": "snapshot", "items": items})
    return {"sent": len(items)}        # shown in the log and in `lanes-companion status`
```

Register it in `SOURCES` in `cli.py` with how often it runs, add a field for its settings to
`Config` in `config.py`, and add a commented section to the settings template there. A source
that takes live work also gets an entry in `LIVE`. The companion's core has no dependencies
beyond Python itself; anything your source needs goes in an optional extra in its
`pyproject.toml` (and in `companion/packaging/lanes-companion.spec`, so the desktop app bundles
it).

To show up in the Lanes app, the source also needs a card in `CATALOGUE` in `api.py`. A card has
an `id` and `name`, `reads` (one sentence on what it reads on this computer), `leaves` (one
sentence on what leaves it, and what never does), `experimental`, and its settings as `fields`,
each with a `key`, `label` and `type` (text, secret, bool, int, list, choice, url, folder, note
or table) and optionally a default, help text and limits. It may also name `extras` and
`count_labels` for the counters its sync reports. The `reads` and `leaves` sentences are what a
person sees before switching the source on, so make them exact. Add its plain name to
`PLAIN_NAMES` in `cli.py` too; a test keeps the two lists together.

Rules for this half, since it runs on someone's own computer with their data:

- Decide what's private **before** sending. Exclusions are applied on their computer, so
  excluded things never reach the hub.
- Credentials for local services stay in the settings file. Never send them to the hub.
- Writes are additions. The notes source creates files and appends to them; it never deletes or
  overwrites, and it refuses paths outside the folder it was given.
- Leave other people out. The racing source drops other drivers' names before anything is sent.

## Tests

Tests run the real hub in-process, so they cover the same wrapping, confirmation and audit code
a real call goes through. Every test runs on SQLite, and again on Postgres when
`LANES_TEST_DATABASE_URL` is set; the fixtures in `hub/tests/conftest.py` give each Postgres run
a schema of its own and drop it afterwards, so you write the test once. `hub/tests/test_countdown.py`
is the whole pattern:

```python
from starlette.testclient import TestClient

from lanes_hub.connectors import countdown
from test_hub import URL, call, make


def test_countdowns(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[countdown.connector])
    with TestClient(app, base_url=URL) as client:
        assert call(client, "countdown_add", {"name": "Concert", "on": "2030-01-01"})["added"] == "Concert"
        assert call(client, "pulse", {"lane": "daily"})["wake"] is False
```

Worth testing for any source: a refusal for each kind of bad input, that a `WRITE` tool does
nothing without its confirm value, that a gate goes quiet after it has spoken, and, if you have
your own tables, that a second person sees none of the first one's rows
(`test_phase4.py` shows how to set up two people). Stand in for outside services with a fake;
tests must not need the network (`test_history_accounts.py` puts one behind an httpx
`MockTransport`, so the hub's real requests are what the fake sees).

To run the Postgres half on your own machine:

```
docker run -d --name lanes-pg-test -e POSTGRES_PASSWORD=throwaway-test \
    -p 127.0.0.1:55432:5432 postgres:17-alpine
cd hub && uv sync --extra postgres
LANES_TEST_DATABASE_URL=postgresql://postgres:throwaway-test@127.0.0.1:55432/postgres \
    uv run pytest -k postgres
```

Drop `-k postgres` to run both backends in one go. For a companion source, `test_companion.py` has a `Wire` class
that connects the real companion code to the hub in-process.

## Giving it a lane

A source is only tools. What makes it useful is a lane that knows how to use them:

1. Add a capability to `plugin/connectors.toml`, in the words a person would use:

   ```toml
   [capability.countdowns]
   label = "dates you're looking forward to"
   options = ["Lanes hub: countdown"]
   ```

2. Either add it to an existing lane (`optional = ["countdowns"]` in that pack's `lane.toml`,
   and a paragraph in its skill), or make a new pack in `plugin/lanes/<id>/` with a `lane.toml`
   and an `instructions.md`, plus a skill in `plugin/skills/<id>/SKILL.md` holding the
   procedure. `plugin/lanes/news/` with `plugin/skills/news/` is the pair to copy.
3. If the lane should speak on its own, give the pack a routine whose prompt calls `pulse` with
   the lane's name and posts nothing when `wake` is false.
4. Add the source to the list in the `connect` skill, so people are told which lane it unlocks.
5. `python3 tools/lanes.py build`, then `lint` and `check`.

## Before you open a pull request

- `cd hub && uv run pytest`, on Postgres as well if you touched SQL (above), and
  `python3 tools/lanes.py lint && python3 tools/lanes.py check` if you touched the plugin.
- `python3 tools/privacy_scan.py` passes. Test data uses invented names and `example.com`
  addresses.
- Every tool's kind is honest: a tool that reaches an outside party is `WRITE`, however small.
- Every query on your own tables filters on `user`, and none of your SQL is SQLite-only.
- The `Connector` has an `about=` sentence, and anything secret in your own tables is sealed.
- The source's docstring and `hub/README.md` say what the hub keeps for it, and what was tested
  against the real service versus a stand-in.
