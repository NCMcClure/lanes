"""lanes-companion init | sync | run | status"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime

import threading

from . import finance, history, media, notes, racing
from .client import Hub, HubError
from .config import TEMPLATE, Config, State, default_dir

SOURCES = {"notes": (notes.sync, 60), "history": (history.sync, 900), "media": (media.sync, 1800), "finance": (finance.sync, 900),
           "racing": (racing.sync, 3600)}   # seconds between syncs
# Sources the hub can hand work to at any moment: an addition to write, a lookup to relay.
LIVE = {"notes": lambda hub, settings, ops: notes.sync(hub, settings, log, ops=ops),
        "media": lambda hub, settings, ops: media.live(hub, settings, ops, log),
        "finance": lambda hub, settings, ops: finance.live(hub, settings, ops, log)}
LOCK = threading.Lock()   # one thing at a time touches the notes folder and the state file


def listen(hub: Hub, name: str, settings: dict) -> None:
    """Hold a request open to the hub so queued work for this source arrives within a second or two."""
    while True:
        try:
            ops = hub.post(name, {"action": "hello", "wait": 25}).get("ops", [])
            if ops:
                with LOCK:
                    LIVE[name](hub, settings, ops)
        except HubError:
            time.sleep(15)
        except Exception as e:  # noqa: BLE001  (a bad op must not end the listener)
            log(f"{name}: {type(e).__name__}: {e}")
            time.sleep(5)


def log(text: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {text}", flush=True)


def sync_once(config: Config, state: State, only_due: bool = False) -> bool:
    hub, ok = Hub(config.url, config.token), True
    for name, (run, every) in SOURCES.items():
        settings = getattr(config, name)
        if settings is None or (only_due and time.time() - state.data.get(name, {}).get("at", 0) < every):
            continue
        try:
            result = run(hub, settings, log)
            if not only_due or (name in ("notes", "history") and any(v for k, v in result.items() if k != "notes")):
                log(f"{name}: " + ", ".join(f"{k} {v}" for k, v in result.items()))
            state.data[name] = {"at": time.time(), "ok": True, **result}
        except (HubError, media.ServiceError, racing.AuthError) as e:
            ok = False
            if state.data.get(name, {}).get("error") != str(e):   # say it once, not every minute
                log(f"{name}: {e}")
            state.data[name] = {**state.data.get(name, {}), "at": time.time(), "ok": False, "error": str(e)}
        state.save()
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lanes-companion", description="Syncs sources on this computer to your Lanes hub.")
    parser.add_argument("command", choices=["init", "sync", "run", "status"])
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
    hub = Hub(config.url, config.token)
    for name in LIVE:
        if getattr(config, name) is not None:
            threading.Thread(target=listen, args=(hub, name, getattr(config, name)), daemon=True).start()
    try:
        while True:
            with LOCK:
                sync_once(config, state, only_due=True)
            time.sleep(15)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
