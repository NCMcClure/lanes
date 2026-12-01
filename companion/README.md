# Lanes companion

Some of the most useful sources aren't on the internet for a hub to fetch: a folder of notes,
your browser history, a media server on your home network, your budget, your sim racing results.
The companion is a small program that runs on your own computer, reads those, and sends them to
your Lanes hub so Claude can search them, even while that computer is asleep.

Most people never see it directly: it runs inside **the Lanes app**, a desktop window where you
pair with your hub, switch sources on, and see what would be sent. The command line is still here
for anyone who'd rather edit a settings file.

It only ever calls out to the hub. Nothing is opened on your computer, and nothing on the
internet can reach into it.

## The Lanes app

1. Install it from the project's releases page,
   https://github.com/NCMcClure/lanes/releases/latest: the `.exe` (or `.msi`) on Windows, the
   `aarch64` `.dmg` on an Apple silicon Mac or the `x64` `.dmg` on an Intel one, and a `.deb`,
   `.rpm` or `.AppImage` on Linux. The installers aren't
   signed yet, so Windows SmartScreen and macOS will warn the first time; `docs/user-guide.md`
   says how to get past each.
2. Ask whoever runs your hub for a pairing link (`lanes-hub device pair <name>` on their side) and
   paste the whole link into the app. It works once, for fifteen minutes, and the app trades it
   for this computer's own token, so nobody copies a token by hand.
3. Switch on the sources you want. Each card says what it reads on this computer and what leaves
   it, and holds that source's settings, including the folders and sites to leave out.
4. For notes and browser history, the preview shows exactly what would be sent with your
   settings, without sending anything. The activity screen shows each sync and what it said.

The app ships with the companion built in, so it needs no Python. How that build is made is in
`packaging/README.md`; the app itself is described in `app/README.md`.

## What it sends, and what it never does

- **Notes:** the markdown and text files in the one folder you name, minus anything matching
  `exclude`. Hidden folders (such as `.obsidian`) and files over 400 KB are skipped.
- **Browser history:** the address, title and time of pages you visited, from the browsers you
  list. Sites in `exclude_sites` are dropped. The part of an address after `?` is cut off
  before sending, since that's where sign-in tokens and personal details tend to sit. The one
  exception is the sites in `keep_query_for`, where only the video id, search words or playlist
  are kept, and only on that exact site (so `google.com` does not cover `accounts.google.com`).
  Addresses on your own network are dropped too.
- **YouTube watch history (optional):** YouTube's own API has no watch history, so it comes from
  a Google Takeout file instead. At takeout.google.com, choose only YouTube and set the history
  format to JSON, download and unpack it, and point `takeout_file` under `[history]` (or the
  matching field in the app) at `watch-history.json` or the folder it's in. Each watch goes
  through the same exclusions and trimming as a browser visit. Only watches newer than what the
  hub already holds are sent, so a fresh export each month adds just the new part.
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

## From the command line

You need Python 3.11 or newer, and a hub with the `notes` and/or `history` sources switched on.

1. On the hub, whoever runs it makes a token for your computer:
   `lanes-hub device add laptop`. It's shown once, with a pairing link beside it for the app.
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

`lanes-companion serve-ui` is what the app starts: the same syncs as `run`, plus a small API on
127.0.0.1 only, guarded by a token it prints as its one line of output. Its contract is the
docstring at the top of `lanes_companion/api.py`. You'd only run it by hand to work on the app.

## State of things

| Piece | State |
|---|---|
| Notes sync, and additions written back | Tested end to end against a real folder |
| Folder rules and the checker with undo | Tested, and run against a real vault with a real validator: bad additions were refused and nothing was left behind. **A good addition has not yet been made to that vault** |
| Media | Read paths run against real services; a real request has not been placed |
| Budget | Read paths matched an existing tool to the cent on a real budget; the two changes have only run against a stand-in |
| Sim racing | Run against a real iRacing account from a Chrome sign-in on Linux, and the telemetry analysis matched an existing tool on real files. **Firefox has only read a test profile; the pasted-cookie path and Windows have not been run** |
| History from Chrome-family browsers and Firefox | Tested against history files built for the tests; **not yet against a real browser profile** |
| YouTube watch history from a Takeout file | Tested with a made-up file in the suite; **not yet with a real export** |
| Pairing by link, the local API and `serve-ui` | Tested in the suite against the hub in-process, on a real loopback socket |
| The Lanes app on Linux | The frozen companion was built and run on Linux, and the app shell was built and run in a Linux container, where it started the companion and the page reached it. The two have not been run together as one bundled install |
| macOS and Windows | Paths are written from documentation, and the installers come from CI. The Apple silicon build has been installed and opened on a real Mac; **the Windows and Intel Mac builds have never been opened** |
| Installers | Built by `.github/workflows/app.yml` for Linux, macOS (Apple silicon and Intel) and Windows; a `v` tag such as `v0.3.0` attaches them to a draft release. **Unsigned** |

The first history sync sends the last 90 days (`first_sync_days` under `[history]` changes
that). The hub keeps 400 days.
