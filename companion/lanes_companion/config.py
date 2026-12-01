"""The companion's settings file and its small state file."""
from __future__ import annotations

import json
import os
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
    def load(cls, home: Path | None = None) -> "Config":
        home = home or default_dir()
        path = home / "config.toml"
        if not path.exists():
            raise SystemExit(f"No settings yet. Run `lanes-companion init`, then edit {path}.")
        data = tomllib.loads(path.read_text())
        hub = data.get("hub", {})
        url, token = str(hub.get("url", "")).rstrip("/"), str(hub.get("token", ""))
        if not token or "example.com" in url:
            raise SystemExit(f"Set the hub's url and token in {path} first.")
        if not url.startswith("https://") and not url.startswith(("http://127.0.0.1", "http://localhost")):
            raise SystemExit("The hub url must start with https:// (the token would otherwise travel in the clear).")
        return cls(url=url, token=token, notes=data.get("notes"), history=data.get("history"), media=data.get("media"), finance=data.get("finance"), racing=data.get("racing"), home=home)


class State:
    """What the companion remembers between runs (nothing secret)."""

    def __init__(self, home: Path):
        self.path = home / "state.json"
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data))
        tmp.replace(self.path)
