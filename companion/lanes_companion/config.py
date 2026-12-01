"""The companion's settings file and its small state file."""
from __future__ import annotations

import json
import math
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

TEMPLATE = '''# Lanes companion settings.

[hub]
url = "https://hub.example.com"     # your hub's address, without /mcp
token = ""                          # from `lanes-hub device add <name>` on the hub

# A folder of markdown notes (an Obsidian vault works as it is). Remove this section to leave notes out.
[notes]
path = "~/Notes"
capture_folder = "Inbox"            # where quick captures from Claude are written
allow_additions = true              # false: Claude can search and read your notes but never add to them
exclude = ["Private/**", "Journal/**"]   # folders or files that never leave this computer

# Optional: if your notes folder has its own rules, say so here and additions will follow them.
# conventions = "README.md"           # under [notes]: a note that explains how the folder is organized; Claude reads it first
# [notes.filing]
# captures = "by-subject"             # no inbox: every addition is filed straight to its home
# write_under = ["knowledge"]         # additions only inside these folders
# name_style = "kebab"                # new folders and notes: lowercase-words-with-hyphens
# may_update = ["updated", "summary"] # header fields that may be set when a note is appended to
# check = ["python3", "scripts/check.py"]   # your folder's own checker, run from the folder after each addition
# check_ok_up_to = 0                  # exit codes up to this pass; anything higher undoes the addition

# Browser history. Remove this section to leave it out.
[history]
browsers = ["chrome", "firefox"]    # any of: chrome, chromium, brave, edge, firefox
exclude_sites = []                  # e.g. ["mybank.com", "health.example.org"]; subdomains are covered
# On these exact sites the video id or search words are kept (?v=, ?q=). Everywhere else, and for
# every other part, whatever follows "?" in an address is dropped before it leaves this computer.
keep_query_for = ["youtube.com", "google.com"]
# Optional: a YouTube watch history from takeout.google.com (choose only YouTube, history in JSON
# format). Give watch-history.json or the unpacked folder it is in; only new watches are sent.
# takeout_file = "~/Downloads/Takeout"

# A media server on your network. Remove the comment marks to use it. The keys stay on this computer.
# [media]
# seerr_url = "http://localhost:5055"     # Overseerr or Jellyseerr: search and requests
# seerr_key = ""
# tautulli_url = "http://localhost:8181"  # optional: what you actually watched
# tautulli_key = ""
# radarr_url = "http://localhost:7878"    # optional: what is downloading
# radarr_key = ""
# sonarr_url = "http://localhost:8989"
# sonarr_key = ""

# A budget in Actual Budget (actualbudget.org). Needs: pip install 'lanes-companion[finance]'.
# Nothing about your money is stored on the hub; each question is answered from here when asked.
# [finance]
# server_url = "http://localhost:5006"
# password = ""
# budget = "My Finances"                  # the budget's name, or its sync id
# allow_changes = false                   # true lets Claude set a budget amount or categorize a transaction, after you say yes

# iRacing results and telemetry (experimental, read-only). It uses the sign-in from the browser on
# this computer where you are logged in to members-ng.iracing.com; that sign-in never leaves here.
# [racing]
# browser = "firefox"                     # firefox works everywhere; chrome, chromium and brave only on Linux
# cookie = ""                             # or paste the Cookie header from the browser's developer tools
# telemetry_dir = "~/Documents/iRacing/telemetry"   # optional: .ibt files to analyse; needs 'lanes-companion[racing]'
'''


def default_dir() -> Path:
    if os.environ.get("LANES_COMPANION_HOME"):
        return Path(os.environ["LANES_COMPANION_HOME"])
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "lanes-companion"


SOURCE_NAMES = ("notes", "history", "media", "finance", "racing")


class SettingsError(ValueError):
    pass


def settings_path(home: Path | None = None) -> Path:
    return (home or default_dir()) / "config.toml"


def read_settings(home: Path | None = None) -> dict:
    """The whole settings file as data; empty when there is none yet."""
    path = settings_path(home)
    return tomllib.loads(path.read_text()) if path.exists() else {}


def source_on(data: dict, name: str) -> bool:
    """A source is on when its table exists, unless it says enabled = false (switched off, settings kept)."""
    table = data.get(name)
    return isinstance(table, dict) and table.get("enabled", True) is not False


def hub_problem(data: dict) -> str | None:
    """Why these settings cannot reach a hub yet, in words for the person; None when they can."""
    hub = data.get("hub", {})
    url, token = str(hub.get("url", "")).rstrip("/"), str(hub.get("token", ""))
    if not token or not url or "example.com" in url:
        return "Set the hub's url and token first."
    if not url.startswith("https://") and not url.startswith(("http://127.0.0.1", "http://localhost")):
        return "The hub url must start with https:// (the token would otherwise travel in the clear)."
    return None


@dataclass
class Config:
    url: str
    token: str
    notes: dict | None = None
    history: dict | None = None
    media: dict | None = None
    finance: dict | None = None
    racing: dict | None = None
    home: Path = field(default_factory=default_dir)

    @classmethod
    def parse(cls, data: dict, home: Path | None = None) -> "Config":
        if problem := hub_problem(data):
            raise SettingsError(problem)
        hub = data["hub"]
        on = {n: {k: v for k, v in data[n].items() if k != "enabled"} if source_on(data, n) else None for n in SOURCE_NAMES}
        return cls(url=str(hub["url"]).rstrip("/"), token=str(hub["token"]), home=home or default_dir(), **on)

    @classmethod
    def load(cls, home: Path | None = None) -> "Config":
        home = home or default_dir()
        path = settings_path(home)
        if not path.exists():
            raise SystemExit(f"No settings yet. Run `lanes-companion init`, then edit {path}.")
        try:
            return cls.parse(tomllib.loads(path.read_text()), home)
        except SettingsError as e:
            raise SystemExit(f"{e} ({path})") from None


# Writing settings. The standard library reads TOML but cannot write it, so this emits the few shapes
# the settings file uses: strings, booleans, numbers, lists of those, and tables inside tables
# (such as [notes.filing]). Comments in a hand-edited file do not survive a rewrite.
BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}


def _key(key: str) -> str:
    return key if BARE_KEY.fullmatch(key) else _string(key)


def _string(text: str) -> str:
    return '"' + "".join(ESCAPES.get(c) or (f"\\u{ord(c):04x}" if ord(c) < 32 or ord(c) == 127 else c) for c in text) + '"'


def _value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list) and not any(isinstance(v, (list, dict)) for v in value):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    raise SettingsError(f"cannot write a setting of type {type(value).__name__}")


def dumps(data: dict) -> str:
    lines: list[str] = []

    def table(path: list[str], body: dict) -> None:
        if path:
            lines.extend(([""] if lines else []) + ["[" + ".".join(_key(k) for k in path) + "]"])
        lines.extend(f"{_key(k)} = {_value(v)}" for k, v in body.items() if not isinstance(v, dict))
        for k, v in body.items():
            if isinstance(v, dict):
                table(path + [k], v)

    table([], data)
    return "\n".join(lines) + "\n"


def write_settings(data: dict, home: Path | None = None) -> None:
    """Replace the settings file, only ever with text that reads back as exactly this data."""
    text = dumps(data)
    if tomllib.loads(text) != data:
        raise SettingsError("these settings would not read back the same, so the file was left as it was")
    path = settings_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    tmp = path.with_suffix(".toml.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # it holds the hub token
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


class State:
    """What the companion remembers between runs (nothing secret)."""

    def __init__(self, home: Path):
        self.path = home / "state.json"
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data))
        tmp.replace(self.path)
