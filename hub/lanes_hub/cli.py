"""lanes-hub init | serve | device | user"""
from __future__ import annotations

import argparse
import getpass
import sys

from .auth import NAME, OWNER, HubAuth
from .config import Config
from .store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lanes-hub", description="Connector hub for Lanes.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init", help="create the hub's data folder and set the owner's password")
    init.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    sub.add_parser("serve", help="run the hub")
    device = sub.add_parser("device", help="tokens for companions (the sync agent on your own computer)")
    device.add_argument("action", choices=["add", "list", "remove"])
    device.add_argument("name", nargs="?", help="a name for the computer, e.g. laptop")
    device.add_argument("--user", default="", help="whose computer it is (multi mode)")
    user = sub.add_parser("user", help="people on a shared hub (LANES_HUB_MODE=multi)")
    user.add_argument("action", choices=["add", "invite", "list", "remove"])
    user.add_argument("name", nargs="?", help="a short lowercase name, e.g. sam")
    args = parser.parse_args(argv)
    config = Config.from_env()

    if args.cmd == "init":
        if config.mode == "multi":
            Store(config.data_dir)
            print(f"Hub data is in {config.data_dir}. Add people with `lanes-hub user add <name>`; each gets a "
                  "link to choose their own password.")
            return 0
        password = sys.stdin.readline().rstrip("\n") if args.password_stdin else getpass.getpass("Choose a hub password: ")
        if len(password) < 12:
            print("Use at least 12 characters: this password guards everything the hub can reach.", file=sys.stderr)
            return 1
        Store(config.data_dir).set_user(OWNER, password)
        print(f"Hub data is in {config.data_dir}. Add {config.public_url}/mcp as a custom connector in Claude.")
        return 0

    if args.cmd == "user":
        if config.mode != "multi":
            print("This hub is in single mode, with one owner. Set LANES_HUB_MODE=multi to share it.", file=sys.stderr)
            return 1
        store = Store(config.data_dir)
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
        store = Store(config.data_dir)
        owner = args.user.lower() or OWNER
        if config.mode == "multi" and not args.user:
            print("Say whose computer it is: `lanes-hub device add laptop --user sam`.", file=sys.stderr)
            return 1
        if not store.has_user(owner):
            print("Nobody by that name.", file=sys.stderr)
            return 1
        if args.action == "list":
            print("\n".join(store.devices(owner)) or "No devices yet.")
            return 0
        if not args.name:
            print("Give the device a name, e.g. `lanes-hub device add laptop`.", file=sys.stderr)
            return 1
        if args.action == "remove":
            print("Removed." if store.remove_device(owner, args.name) else "No device by that name.")
            return 0
        print(f"Token for {args.name} (shown once; put it in that computer's companion config):\n{store.add_device(owner, args.name)}")
        return 0

    if config.auth == "oauth" and not Store(config.data_dir).users():
        print("No password set yet. Run `lanes-hub init` first.", file=sys.stderr)
        return 1
    import uvicorn
    from .server import build
    uvicorn.run(build(config), host=config.host, port=config.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
