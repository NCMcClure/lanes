# Building the companion as one program

The desktop app starts the companion as a helper program, so people who install the app should not
need Python. `lanes-companion.spec` freezes the companion with [PyInstaller](https://pyinstaller.org)
into a single executable, `lanes-companion` (`lanes-companion.exe` on Windows), that starts from
`lanes_companion/__main__.py`.

The optional parts are bundled, so every source works out of the box: `actualpy` (the budget),
`numpy` (racing telemetry), `cryptography` and, on Linux only, `secretstorage` (racing through
Chrome, Chromium or Brave). The companion reports this to the app (`bundled` in each extra), which
then says a missing part "is not included in this version" instead of offering an install command.

## Build it locally

From the repository root, with Python 3.11 or newer:

```
python3 -m venv .build-venv && . .build-venv/bin/activate     # Windows: .build-venv\Scripts\activate
pip install pyinstaller "./companion[finance,racing,racing-chrome]"
pyinstaller --noconfirm --clean --distpath companion/packaging/dist --workpath companion/packaging/build companion/packaging/lanes-companion.spec
```

The program is `companion/packaging/dist/lanes-companion`, about 35 MB on Linux. Check it the way
the app uses it:

```
LANES_COMPANION_HOME=/tmp/lanes-try companion/packaging/dist/lanes-companion serve-ui --port 0
```

It prints one line, `{"port": ..., "token": "..."}`, and stops when its standard input closes (add
`--stay` to keep it running from a terminal where input is redirected).

To use it in the desktop app, copy it into `app/src-tauri/binaries/` under the name Tauri expects,
`lanes-companion-<target triple>` (for example `lanes-companion-x86_64-unknown-linux-gnu`; add `.exe`
on Windows), then build with `npx tauri build --config src-tauri/tauri.sidecar.conf.json`. The
`.github/workflows/app.yml` workflow does exactly this for each system. A frozen program only runs on
the system it was built on, so build on each system you want to ship for.

The build leaves `dist/` and `build/` in this folder and a `.build-venv/` at the root, none of which
are committed.
