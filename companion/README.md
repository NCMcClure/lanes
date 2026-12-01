# Lanes companion

Some of the most useful sources aren't on the internet for a hub to fetch: a folder of notes,
your browser history, a media server on your home network, your budget, your sim racing results. The companion is a small program that runs on your own computer, reads
those, and sends them to your Lanes hub so Claude can search them, even while that computer is
asleep.

It only ever calls out to the hub. Nothing is opened on your computer, and nothing on the
internet can reach into it.

## What it sends, and what it never does

- **Notes:** the markdown and text files in the one folder you name, minus anything matching
  `exclude`. Hidden folders (such as `.obsidian`) and files over 400 KB are skipped.
- **Browser history:** the address, title and time of pages you visited, from the browsers you
  list. Sites in `exclude_sites` are dropped. The part of an address after `?` is cut off
  before sending, since that's where sign-in tokens and personal details tend to sit. The one
  exception is the sites in `keep_query_for`, where only the video id, search words or playlist
  are kept, and only on that exact site (so `google.com` does not cover `accounts.google.com`). Addresses on your own network are dropped too.
- **It writes only additions.** When Claude saves a capture or adds to a note, the companion
  creates a new file or appends to the end of one. It never deletes, never overwrites, and
  refuses any path outside the notes folder or inside an excluded one.

- **Media server:** what you watched (from Tautulli, if you have it) and a pool of titles you
  might like are sent as a snapshot. Searches and requests are passed along when Claude asks.
  The services' API keys stay in your settings file.
- **Budget:** nothing is sent ahead of time and the hub stores none of it. When Claude asks a
  question, the companion reads your Actual Budget and answers. Changes are off unless you set
  `allow_changes = true`, and even then only two exist: set a category's budget for a month,
  and put a transaction in a category.
- **Sim racing (experimental):** your own last 40 iRacing races with pace and consistency
  numbers, your ratings and licences, the coming race weeks for the series you run, and one
  takeaway per telemetry file. Other drivers' names are left out. It is read-only: nothing can
  enter a race or change your account.

## How the racing source signs in

iRacing isn't handing out API access to new apps, so the companion reads your results the way
the members site does: with the sign-in from a browser on this computer where you're logged in
to members-ng.iracing.com. That sign-in is only ever sent to iracing.com. It never goes to the
hub, it's never logged, and the companion keeps its copy in its own folder, readable only by
you. When it expires, Claude tells you to log in again in that browser, and the next sync picks
it up.

| Setting under `[racing]` | When to use it |
|---|---|
| `browser = "firefox"` | Any system. Firefox keeps cookies where the companion can read them |
| `browser = "chrome"` (or `chromium`, `brave`) | Linux only, and needs `pip install 'lanes-companion[racing-chrome]'` |
| `cookie = "..."` | Anywhere else: paste the Cookie header for members-ng.iracing.com from the browser's developer tools. It will need pasting again when it expires |
| `telemetry_dir = "~/Documents/iRacing/telemetry"` | Optional. `.ibt` files from the last two weeks are analysed on this computer; only the short summary is sent. Needs `pip install 'lanes-companion[racing]'` |

The first sync walks every season since you joined, so it takes a minute or two.

## A notes folder with its own rules

By default a quick capture lands in an inbox folder and notes can be added anywhere. If your
folder is organized more strictly, describe that under `[notes.filing]` and additions follow it:

| Setting | What it does |
|---|---|
| `conventions = "README.md"` (under `[notes]`) | A note that explains how the folder is organized. Claude is told to read it before adding anything |
| `captures = "by-subject"` | No inbox. Every addition has to be filed to its home |
| `write_under = ["knowledge"]` | Additions only inside these folders |
| `name_style = "kebab"` | New folders and notes are named `lowercase-with-hyphens`, and a taken name is refused instead of getting a "2" |
| `may_update = ["updated", "summary"]` | Header fields that may be set when a note is appended to. `updated` is set to today's date on every append |
| `check = ["python3", "scripts/check.py"]` | Your folder's own checker, run from the folder after each addition |
| `check_ok_up_to = 0` | Exit codes up to this pass. Anything higher undoes the addition and sends the checker's words back to Claude |

Several additions can be made as one, so a note in a new folder and that folder's line in an
index note land together or not at all. If the checker rejects the result, every file created
is removed and every note appended to gets its old content back.

If you'd rather Claude never add anything, set `allow_additions = false` under `[notes]`.

Private browsing windows aren't recorded by the browser, so they never reach the companion.

## Setting it up

You need Python 3.11 or newer, and a hub with the `notes` and/or `history` sources switched on.

1. On the hub, whoever runs it makes a token for your computer:
   `lanes-hub device add laptop`. It's shown once.
2. On your computer:

   ```
   pip install ./companion          # from a copy of this repository; add [finance] for the budget source
   lanes-companion init             # writes the settings file and says where
   ```

3. Open the settings file, fill in the hub's address and the token, point `path` at your notes
   folder, and list anything that should stay private under `exclude` and `exclude_sites`.
4. `lanes-companion sync` runs once and says what it sent. `lanes-companion run` keeps going:
   notes every minute, history every fifteen, racing every hour, and it stays connected so anything Claude asks
   for is handled within a second or two. `lanes-companion status` shows the last sync.

To keep it running, start `lanes-companion run` when you sign in (a systemd user service on
Linux, a Login Item on a Mac, Task Scheduler on Windows).

## State of things

| Piece | State |
|---|---|
| Notes sync, and additions written back | Tested end to end against a real folder |
| Folder rules and the checker with undo | Tested, and run against a real vault with a real validator: bad additions were refused and nothing was left behind. **A good addition has not yet been made to that vault** |
| Media | Read paths run against real services; a real request has not been placed |
| Budget | Read paths matched an existing tool to the cent on a real budget; the two changes have only run against a stand-in |
| Sim racing | Run against a real iRacing account from a Chrome sign-in on Linux, and the telemetry analysis matched an existing tool on real files. **Firefox has only read a test profile; the pasted-cookie path and Windows have not been run** |
| History from Chrome-family browsers and Firefox | Tested against history files built for the tests; **not yet against a real browser profile** |
| Linux | Run for real |
| macOS and Windows | Paths are written from documentation; **never run there** |
| An installer for non-technical people | Not started |

The first history sync sends the last 90 days (`first_sync_days` under `[history]` changes
that). The hub keeps 400 days.
