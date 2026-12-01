# Lanes desktop app

The window people use to set up the companion: pair with a hub, switch sources on, see what would be
sent, and check that syncing works. It is a Vite + React page (`src/`) inside a Tauri 2 shell
(`src-tauri/`). The page drives the companion's local API, whose contract is the docstring at the
top of `companion/lanes_companion/api.py`.

## Run the page in a browser

You don't need Rust for this, and every screen works.

1. Start a companion that accepts the dev page's origin, with its own settings folder so it doesn't
   touch a real install:

   ```
   cd companion
   LANES_COMPANION_HOME=/tmp/lanes-dev LANES_COMPANION_DEV=1 lanes-companion serve-ui
   ```

   It prints one line, `{"port": ..., "token": "..."}`, and keeps running. (Started from a terminal it keeps running until you stop it. Started with its input piped, as the
   shell does, it exits when that pipe closes; `--stay` turns that off.)
2. `cd app && npm install && npm run dev`, open http://localhost:1420 and paste that line into the
   connect panel. Or skip the panel: `VITE_COMPANION_PORT=... VITE_COMPANION_TOKEN=... npm run dev`.

Pairing needs a real hub. To see the paired screens without one, put a `[hub]` table with an
`https://` address, a `token` and a `device` name in `/tmp/lanes-dev/config.toml`; the companion
then treats the computer as paired and reports the hub as unreachable.

Before sending a change: `npm run build` and `npm run design:check` (0 findings; the rules are in
`.agents/rules/design.md`).

## Run the desktop app

Needs Rust and Tauri's system libraries (on Linux: WebKitGTK 4.1, libappindicator, librsvg; see
the Tauri prerequisites page).

```
npm run tauri dev       # the page from the Vite server, with hot reload
npm run tauri build     # an installer for this computer
```

A development build tells the companion to accept http://localhost:1420 by setting
`LANES_COMPANION_DEV=1` for it; a release build doesn't.

### How the companion is found

The shell starts `lanes-companion serve-ui --port 0`, reads the first line it prints, and stops it
when the app quits. The helper also exits by itself if the app dies, since the pipe to it closes. It looks for the program in this order:

1. `LANES_COMPANION_BIN`, a full path.
2. Next to the app's own executable, where Tauri puts a bundled helper.
3. `lanes-companion` on the PATH (after `pip install ./companion`).

For a release, CI builds the companion with PyInstaller and drops it in
`src-tauri/binaries/lanes-companion-<target triple>` (with `.exe` on Windows), for example
`lanes-companion-x86_64-unknown-linux-gnu`, `lanes-companion-aarch64-apple-darwin`,
`lanes-companion-x86_64-apple-darwin` and `lanes-companion-x86_64-pc-windows-msvc.exe`. Then:

```
npx tauri build --config src-tauri/tauri.sidecar.conf.json
```

That extra config adds `bundle.externalBin`. It is kept out of `tauri.conf.json` because Tauri
refuses to build at all when a listed helper is missing, which would stop everyone without a
PyInstaller build from compiling.

If the companion dies, the shell starts it again after 1, 2, 5, 10, 30, then every 60 seconds,
asking for the same port so the page keeps its address. Quitting from the tray stops it (SIGTERM,
then SIGKILL after three seconds). If the app itself is killed outright, Linux stops the companion
too (`PR_SET_PDEATHSIG`); macOS and Windows have no equivalent here, so there it can be left running
on its own.

### How the page talks to the companion

The page asks the shell for the port and token with the `companion_connection` command (never in
the address or a global), then calls `fetch` on `http://127.0.0.1:<port>` directly. The companion
answers only the app's own origins (`tauri://localhost` on macOS and Linux, `http://tauri.localhost`
on Windows), only with the token, and only on 127.0.0.1. Loopback addresses count as secure in
Chromium and WebKit, so an `http://127.0.0.1` request from the app's page isn't blocked as mixed
content. The CSP in `tauri.conf.json` allows connections to 127.0.0.1 on any port, since it is
written before the port is chosen; once the page knows the port it adds a second policy naming
just that port (`narrowConnections` in `src/lib/shell.ts`).

The tray's "Sync now" is the one request the shell makes itself, so it works while the window is
closed.

### What the shell may do

`capabilities/main.json` grants the window exactly: the two app commands, listening for the
shell's events, the folder picker, and start-at-login. `build.rs` limits the app's commands to the
two that exist.

## What has been checked

- The page was driven in headless Chrome against a real companion, in light and dark, at 960x680
  and 720x520: connecting, pairing errors (not a link, an unreachable hub, an http hub), the paired
  screens against a made-up hub, switching a source on with a missing setting, a validation error
  landing on its field, saving, the notes preview, activity, and the unpair dialog.
- The shell compiles with no warnings and builds a `.deb` (`tauri build`) in a Debian container
  with Rust and WebKitGTK. The release build was then run there on a virtual display with the
  companion on the PATH: it started the companion, the page (origin `tauri://localhost`, under the
  CSP above) reached it with `fetch` and showed the pairing screen, and when the companion was
  killed the shell restarted it on the same port and the page reconnected by itself. Killing the
  app outright takes the companion with it on Linux.
- Not checked: macOS and Windows (so neither WebView2 nor WKWebView has made the `fetch`); the
  tray, autostart and single instance on a real desktop; the folder picker; a bundled PyInstaller
  companion.
