"""lanes-companion init | sync | run | status | serve-ui"""
from __future__ import annotations

import argparse
import itertools
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import finance, history, media, notes, racing
from .client import Hub, HubError
from .config import TEMPLATE, Config, SettingsError, State, default_dir, read_settings

SOURCES = {"notes": (notes.sync, 60), "history": (history.sync, 900), "media": (media.sync, 1800), "finance": (finance.sync, 900),
           "racing": (racing.sync, 3600)}   # seconds between syncs
# Sources the hub can hand work to at any moment: an addition to write, a lookup to relay.
LIVE = {"notes": lambda hub, settings, ops: notes.sync(hub, settings, log, ops=ops),
        "media": lambda hub, settings, ops: media.live(hub, settings, ops, log),
        "finance": lambda hub, settings, ops: finance.live(hub, settings, ops, log)}
LOCK = threading.Lock()   # one thing at a time touches the notes folder and the state file
# The last 500 log lines, numbered, so the desktop app can show what happened (`serve-ui`, GET /v1/log).
LOG: deque[tuple[int, str]] = deque(maxlen=500)
_lines = itertools.count(1)
_log_to_stderr = False   # serve-ui keeps stdout for its one line of JSON


def log(text: str) -> None:
    line = f"{datetime.now():%H:%M:%S} {text}"
    LOG.append((next(_lines), line))
    print(line, flush=True, file=sys.stderr if _log_to_stderr else sys.stdout)


# What the most recent call to the hub showed, for /v1/status: "ok", "unreachable", "unknown_device"
# or "unknown" (None until there has been a call), and when. Set by `note_hub`.
HUB_CALL: dict = {"state": None, "at": None}
_HUB_STATES = {"unreachable": "unreachable", "unknown_device": "unknown_device", "source_off": "ok"}   # else "unknown"


def note_hub(outcome: HubError | None) -> None:
    """Remember how a call to the hub went: None for a call that worked, else the HubError it raised."""
    state = "ok" if outcome is None else _HUB_STATES.get(getattr(outcome, "kind", "unknown"), "unknown")
    HUB_CALL.update(state=state, at=time.time())


# How each source is named inside a sentence, and the setting a missing folder is blamed on. The
# names match the desktop app's cards (api.CATALOGUE; a test keeps the two together).
PLAIN_NAMES = {"notes": "Notes folder", "history": "Browser history", "media": "Media server", "finance": "Budget",
               "racing": "Sim racing"}
FOLDER_SETTINGS = {"notes": "Notes folder", "racing": "Telemetry folder (optional)"}
EXTRA_FOR = {"finance": "finance", "racing": "racing"}


def bundled() -> bool:
    """True when running as the frozen desktop-app build (PyInstaller), which carries its optional parts."""
    return bool(getattr(sys, "frozen", False))


def _missing_part(name: str, technical: str) -> str:
    if bundled():
        return f"{PLAIN_NAMES[name]} needs a part that is not included in this version of the app."
    extra = "racing-chrome" if "racing-chrome" in technical else EXTRA_FOR.get(name, name)
    return (f"{PLAIN_NAMES[name]} needs an extra part that is not installed on this computer. "
            f"Install it with: pip install 'lanes-companion[{extra}]'.")


def plain_error(name: str, e: BaseException, url: str = "") -> str:
    """One plain sentence for a person about why a source failed. The technical text (exception
    names, errno, paths) is never part of it: the caller logs that instead."""
    label, technical = PLAIN_NAMES.get(name, name), str(e)
    if isinstance(e, HubError):
        host = urlsplit(url).netloc or "your hub"
        if e.kind == "unreachable":
            return f"Lanes can't reach your hub ({host}). Check this computer's internet connection."
        if e.kind == "unknown_device":
            return "Your hub doesn't know this computer. Pair it again with a new link from whoever runs your hub."
        if e.kind == "source_off":
            return f"Your hub doesn't have {label} switched on. Ask whoever runs it to switch it on."
    elif isinstance(e, ImportError) or (isinstance(e, (SystemExit, racing.AuthError)) and "pip install" in technical):
        return _missing_part(name, technical)
    elif name in FOLDER_SETTINGS and (isinstance(e, (FileNotFoundError, NotADirectoryError))
                                      or (isinstance(e, SystemExit) and "does not exist" in technical)):
        return f"The folder in the \"{FOLDER_SETTINGS[name]}\" setting doesn't exist on this computer. Choose a folder that does."
    elif isinstance(e, SystemExit):
        return f"{label} is missing a setting it needs. Open its settings and fill in what is marked required."
    elif isinstance(e, racing.AuthError):
        return technical[:1].upper() + technical[1:].rstrip(".") + "."
    elif isinstance(e, media.ServiceError):
        return f"{label} couldn't get an answer from the server it talks to. Check its address and key in the settings, and that it is running."
    return f"Something went wrong reading {label}. The details are in the activity log."


def listen(hub: Hub, name: str, settings: dict, stop: threading.Event | None = None) -> None:
    """Hold a request open to the hub so queued work for this source arrives within a second or two."""
    stop = stop or threading.Event()
    while not stop.is_set():
        try:
            ops = hub.post(name, {"action": "hello", "wait": 25}).get("ops", [])
            note_hub(None)
            if ops and not stop.is_set():   # after a settings change, leave them queued for the new listener
                with LOCK:
                    LIVE[name](hub, settings, ops)
        except HubError as e:
            note_hub(e)
            stop.wait(15)
        except Exception as e:  # noqa: BLE001  (a bad op must not end the listener)
            log(f"{name}: {type(e).__name__}: {e}")
            stop.wait(5)


def sync_once(config: Config, state: State, only_due: bool = False, only: str | None = None, hub=None) -> bool:
    hub, ok = hub or Hub(config.url, config.token), True
    for name, (run, every) in SOURCES.items():
        settings = getattr(config, name)
        if settings is None or (only and name != only) or (only_due and time.time() - state.data.get(name, {}).get("at", 0) < every):
            continue
        try:
            result = run(hub, settings, log)
            note_hub(None)
            if not only_due or (name in ("notes", "history") and any(v for k, v in result.items() if k != "notes")):
                log(f"{name}: " + ", ".join(f"{k} {v}" for k, v in result.items()))
            now = time.time()
            state.data[name] = {"at": now, "ok": True, "last_ok": now, **result}
        except (Exception, SystemExit) as e:  # noqa: BLE001  (one broken source must not stop the others, or the loop)
            ok = False
            if isinstance(e, HubError):
                note_hub(e)
            error, detail = plain_error(name, e, config.url), f"{type(e).__name__}: {e}"
            previous = state.data.get(name, {})
            if previous.get("detail") != detail:   # say it once, not every minute
                log(f"{name}: {error} ({detail})")
            state.data[name] = {**previous, "at": time.time(), "ok": False, "error": error, "detail": detail}
        state.save()
    return ok


class Runner:
    """The scheduled syncs and the live listeners, shared by `run` and `serve-ui`.

    `reload` re-reads the settings file and restarts the listeners with what it now says, so the
    desktop app can pair, unpair or change a source without restarting the companion. Until the
    settings name a hub and a token, the loop simply waits."""

    def __init__(self, home: Path, make_hub=Hub):
        self.home, self.make_hub = home, make_hub
        self.state = State(home)
        self.config: Config | None = None
        self._listeners = threading.Event()
        self.done = threading.Event()
        HUB_CALL.update(state=None, at=None)

    def hub(self):
        return self.make_hub(self.config.url, self.config.token) if self.config else None

    def reload(self) -> Config | None:
        self._listeners.set()
        self._listeners = threading.Event()
        try:
            self.config = Config.parse(read_settings(self.home), self.home)
        except (SettingsError, OSError, ValueError):
            self.config = None
        if self.config:
            hub = self.hub()
            for name in LIVE:
                if getattr(self.config, name) is not None:
                    threading.Thread(target=listen, args=(hub, name, getattr(self.config, name), self._listeners), daemon=True).start()
        return self.config

    def loop(self) -> None:
        while not self.done.is_set():
            config = self.config
            if config is not None:
                with LOCK:
                    sync_once(config, self.state, only_due=True, hub=self.make_hub(config.url, config.token))
            self.done.wait(15)

    def stop(self) -> None:
        self._listeners.set()
        self.done.set()


def _stdin_is_a_pipe() -> bool:
    """True when standard input is a real, readable stream that is not a terminal."""
    try:
        sys.stdin.fileno()
        return not sys.stdin.isatty()
    except (AttributeError, OSError, ValueError):   # no stdin at all, or one a test harness has replaced
        return False


def main(argv: list[str] | None = None) -> int:
    global _log_to_stderr
    parser = argparse.ArgumentParser(prog="lanes-companion", description="Syncs sources on this computer to your Lanes hub.")
    parser.add_argument("command", choices=["init", "sync", "run", "status", "serve-ui"])
    parser.add_argument("--port", type=int, default=0, help="serve-ui: the local port (0 picks a free one)")
    parser.add_argument("--stay", action="store_true",
                        help="serve-ui: keep running when standard input closes (by default a pipe from the app that "
                             "closes ends it; a terminal is never watched)")
    args = parser.parse_args(argv)
    home = default_dir()

    if args.command == "init":
        home.mkdir(parents=True, exist_ok=True)
        home.chmod(0o700)
        path = home / "config.toml"
        if path.exists():
            print(f"{path} already exists; edit it.")
            return 0
        path.write_text(TEMPLATE)
        path.chmod(0o600)   # it will hold the hub token
        print(f"Wrote {path}. Fill in the hub's url and token, set your notes folder, then run `lanes-companion sync`.")
        return 0

    if args.command == "serve-ui":
        from .api import serve
        _log_to_stderr = True
        home.mkdir(parents=True, exist_ok=True)
        home.chmod(0o700)
        return serve(home, args.port, watch_input=not args.stay and _stdin_is_a_pipe())

    config = Config.load(home)
    state = State(home)
    if args.command == "status":
        for name in SOURCES:
            s = state.data.get(name)
            if getattr(config, name) is None:
                print(f"{name}: off")
            elif not s:
                print(f"{name}: never synced")
            else:
                when = f"{datetime.fromtimestamp(s['at']):%Y-%m-%d %H:%M}"
                print(f"{name}: last synced {when}" if s.get("ok") else f"{name}: failing since {when} ({s.get('error')})")
        return 0
    if args.command == "sync":
        return 0 if sync_once(config, state) else 1
    log(f"syncing to {config.url}; stop with Ctrl+C")
    runner = Runner(home)
    runner.reload()
    try:
        runner.loop()
    except KeyboardInterrupt:
        runner.stop()
    return 0


if __name__ == "__main__":
    # Started with `python -m lanes_companion.cli`: this file is `__main__` and, once api.py imports
    # it, also `lanes_companion.cli`, with separate state (the log sink among it). Run the importable copy.
    from lanes_companion.cli import main as _main
    sys.exit(_main())
