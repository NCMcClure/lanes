"""lanes-hub init | serve | device | user | encrypt | key"""
from __future__ import annotations

import argparse
import getpass
import sys
import time

from .auth import NAME, OWNER, HubAuth
from .config import Config
from .store import Store, new_key

PAIR_TTL = 900


def pair_link(config: Config, store: Store, user: str, name: str) -> str:
    """A link the Lanes app takes as pasted text. The code sits after #, so a browser that opens the
    link never sends it to the hub (or to a proxy's access log)."""
    return f"{config.public_url}/pair#{store.new_pair_code(user, name, PAIR_TTL)}"


def user_sources(config: Config, store: Store, name: str, on: str, off: str) -> int:
    """Show one person's sources, or switch some on or off for them (as they could at /account)."""
    from .sdk import switched_on
    if not store.has_user(name):
        print("Nobody by that name.", file=sys.stderr)
        return 1
    turn_on, turn_off = [c for c in on.split(",") if c], [c for c in off.split(",") if c]
    unknown = sorted(set(turn_on + turn_off) - set(config.connectors))
    if unknown:
        print(f"This hub does not offer {', '.join(unknown)}. It offers: {', '.join(config.connectors)}.", file=sys.stderr)
        return 1
    if set(turn_on) & set(turn_off):
        print("A source cannot be both --on and --off.", file=sys.stderr)
        return 1
    for c in turn_on + turn_off:
        store.set_source(name, c, c in turn_on)
        store.audit(event="source_on" if c in turn_on else "source_off", user=name, source=c, by="host")
    current, chosen = switched_on(config, store, name, list(config.connectors)), store.source_choices(name)
    for c in config.connectors:
        print(f"{c}: {'on' if c in current else 'off'}{'' if c in chosen else ' (the default)'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lanes-hub", description="Connector hub for Lanes.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init", help="create the hub's data folder and set the owner's password")
    init.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    sub.add_parser("serve", help="run the hub")
    device = sub.add_parser("device", help="tokens for companions (the sync agent on your own computer)")
    device.add_argument("action", choices=["add", "pair", "list", "remove"])
    device.add_argument("name", nargs="?", help="a name for the computer, e.g. laptop")
    device.add_argument("--user", default="", help="whose computer it is (multi mode)")
    user = sub.add_parser("user", help="people on a shared hub (LANES_HUB_MODE=multi)")
    user.add_argument("action", choices=["add", "invite", "list", "remove", "sources"])
    user.add_argument("name", nargs="?", help="a short lowercase name, e.g. sam")
    user.add_argument("--on", default="", help="with sources: switch these on for them, e.g. news,groceries")
    user.add_argument("--off", default="", help="with sources: switch these off for them (what is kept stays)")
    sub.add_parser("encrypt", help="encrypt every stored value still kept in the clear (from before encryption)")
    key = sub.add_parser("key", help="the hub's encryption key")
    key.add_argument("action", choices=["new"], help="new: print a fresh key for LANES_HUB_KEY (changes nothing)")
    args = parser.parse_args(argv)
    if args.cmd == "key":
        print(new_key())
        return 0
    config = Config.from_env()

    if args.cmd == "encrypt":
        store = Store(config.data_dir, config.database_url)
        count = store.encrypt_all()
        store.compact()
        print(f"Encrypted {count} stored value{'s' if count != 1 else ''} that were still in the clear. Backups made "
              "before now still hold them as they were, so replace or delete those.")
        return 0

    if args.cmd == "init":
        if config.mode == "multi":
            Store(config.data_dir, config.database_url)
            print(f"Hub data is in {config.data_dir}. Add people with `lanes-hub user add <name>`; each gets a "
                  "link to choose their own password.")
            return 0
        password = sys.stdin.readline().rstrip("\n") if args.password_stdin else getpass.getpass("Choose a hub password: ")
        if len(password) < 12:
            print("Use at least 12 characters: this password guards everything the hub can reach.", file=sys.stderr)
            return 1
        Store(config.data_dir, config.database_url).set_user(OWNER, password)
        print(f"Hub data is in {config.data_dir}. Add {config.public_url}/mcp as a custom connector in Claude.")
        return 0

    if args.cmd == "user":
        if config.mode != "multi" and args.action == "sources":
            print(f"This hub has one owner, who has every source it offers on: {', '.join(config.connectors)}. "
                  "LANES_HUB_CONNECTORS decides which.")
            return 0
        if config.mode != "multi":
            print("This hub is in single mode, with one owner. Set LANES_HUB_MODE=multi to share it.", file=sys.stderr)
            return 1
        store = Store(config.data_dir, config.database_url)
        if args.action == "list":
            print("\n".join(store.users()) or "Nobody yet.")
            return 0
        name = (args.name or "").lower()
        if not NAME.fullmatch(name):
            print("Give a short lowercase name: letters, digits, dots, dashes; 2 to 32 characters.", file=sys.stderr)
            return 1
        if args.action == "remove":
            print(f"Removed {name} and everything the hub kept for them." if store.remove_user(name) else "Nobody by that name.")
            return 0
        if args.action == "sources":
            return user_sources(config, store, name, args.on, args.off)
        if args.action == "add" and not store.add_user(name):
            print(f"{name} already exists. `lanes-hub user invite {name}` makes a link to choose a new password.", file=sys.stderr)
            return 1
        if args.action == "invite" and not store.has_user(name):
            print("Nobody by that name.", file=sys.stderr)
            return 1
        print(f"Send {name} this link (works once, for 7 days). They choose their own password there:\n"
              f"{HubAuth(store, config).invite(name)}")
        return 0

    if args.cmd == "device":
        store = Store(config.data_dir, config.database_url)
        owner = args.user.lower() or OWNER
        if config.mode == "multi" and not args.user:
            print("Say whose computer it is: `lanes-hub device add laptop --user sam`.", file=sys.stderr)
            return 1
        if not store.has_user(owner):
            print("Nobody by that name.", file=sys.stderr)
            return 1
        if args.action == "list":
            waiting = [f"{name} (waiting to be paired; the link works until {time.strftime('%H:%M', time.localtime(until))})"
                       for name, until in store.pending_pairs(owner)]
            print("\n".join(store.devices(owner) + waiting) or "No devices yet.")
            return 0
        if not args.name:
            print("Give the device a name, e.g. `lanes-hub device add laptop`.", file=sys.stderr)
            return 1
        if args.action == "remove":
            print("Removed." if store.remove_device(owner, args.name) else "No device by that name.")
            return 0
        if args.action == "pair":
            print(f"Paste this link into the Lanes app on {args.name} (works once, for 15 minutes):\n"
                  f"{pair_link(config, store, owner, args.name)}")
            return 0
        print(f"Token for {args.name} (shown once; put it in that computer's companion config):\n{store.add_device(owner, args.name)}\n"
              f"Or paste this link into the Lanes app on {args.name} instead (works once, for 15 minutes; "
              f"pairing replaces the token above):\n{pair_link(config, store, owner, args.name)}")
        return 0

    if config.auth == "oauth" and not Store(config.data_dir, config.database_url).users():
        print("No password set yet. Run `lanes-hub init` first.", file=sys.stderr)
        return 1
    import uvicorn
    from .server import build
    uvicorn.run(build(config), host=config.host, port=config.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
