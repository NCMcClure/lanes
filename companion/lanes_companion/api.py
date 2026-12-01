"""A local API for the Lanes desktop app: `lanes-companion serve-ui [--port 0]`.

The app starts the companion as a helper program and drives it over HTTP on this computer only.
On start the companion prints exactly one line to standard output and keeps running:

    {"port": 51234, "token": "<random>"}

Nothing else is ever written to standard output; log lines go to standard error. The companion
stops by itself when its standard input closes (the app holds the other end of that pipe, so a
killed app cannot leave it running). That is only done when standard input is not a terminal;
`--stay` turns it off, for running it by hand with input redirected from /dev/null. The scheduled syncs and live listeners run in the background as
they do under `lanes-companion run`; before the computer is paired they wait, and they start by
themselves once it is.

Rules for every request
- Bound to 127.0.0.1 only. The Host header must be `127.0.0.1:<port>` or `localhost:<port>`
  (anything else is refused, which stops a web page from reaching this through DNS tricks).
- `Authorization: Bearer <token>` with the token from the first line. Without it: 401.
- A request that carries an Origin header is refused unless the origin is the app's own:
  `tauri://localhost` or `http://tauri.localhost` (plus `http://localhost:1420` when the
  environment has LANES_COMPANION_DEV=1). Only those origins get CORS headers; OPTIONS
  preflights from them are answered without the token, as browsers send none.
- JSON in, JSON out. Every failure is `{"error": "<a plain sentence saying what to do>"}`, and a
  failure about one setting adds `"field": "<key>"`. Neither the hub token nor this API's token
  ever appears in a response.

Endpoints
GET  /v1/status
     {"version": "0.1.0", "paired": bool, "hub": "https://..." | null, "device": str | null,
      "user": str | null,
      "hub_state": "ok" | "unreachable" | "unknown_device" | "not_paired" | "unknown",
      "hub_checked": epoch seconds | null,
      "sources": [{"id": "notes", "on": bool, "last_sync": epoch seconds | null, "last_ok": epoch seconds | null,
                   "ok": bool | null, "error": str | null, "counts": {"notes": 12, "sent": 0, ...}}, ...]}
     last_sync is the last attempt, whatever its result; last_ok is the last successful sync (null
     if there has been none), kept across restarts. hub_state is how the most recent call to the hub
     went: "ok", "unreachable" (no answer), "unknown_device" (the hub no longer knows this
     computer, so pair again), "not_paired" (no hub is set up), or "unknown" (not called yet since
     the companion started, or an answer that fits none of these); hub_checked is when that call
     was made. `error` is always one plain sentence for a person, never a Python exception name or
     system error text; the technical detail goes to the log (GET /v1/log), once per change.
POST /v1/pair       {"link": "<pasted text>"}
     Accepts `https://hub.example.com/pair#<code>` or `lanes://pair?hub=<url>&code=<code>`, alone
     or inside other pasted text. Trades the code with the hub, saves the hub address and token,
     and starts syncing whatever is switched on.
     -> {"paired": true, "hub": url, "device": str, "user": str, "offered": ["notes", ...]}
     Errors: 400 not a link, or a used/expired link; 429 too many tries; 502 hub unreachable.
POST /v1/unpair     {} -> {"paired": false}
     Forgets the token on this computer and stops syncing. The hub still knows the device until
     whoever runs it removes it (`lanes-hub device remove <name>`).
GET  /v1/sources
     {"sources": [card, ...]} in a fixed order, one card per source:
     {"id": "finance", "name": "Budget", "reads": "<one sentence>", "leaves": "<one sentence>",
      "experimental": bool, "offered": bool | null (null until paired), "on": bool,
      "extras": [{"package": "finance", "for": "<what it adds>", "required": bool, "installed": bool,
                  "bundled": bool (true in the packaged desktop app: a missing part is then not
                  included in this version, rather than something to install)}],
      "count_labels": {"<counter key in status counts>": "<short plain label>", ...},
      "fields": [{"key", "label", "type", "required"?, "default"?, "choices"?, "min"?, "max"?,
                  "help"?, "fields"? (for type "table")}],
      "settings": {current values; secrets are "********" when set, "" when not}}
     Field types: text, secret, bool, int, list (of text), choice, url, folder (must exist on this
     computer), note (a path inside the notes folder), table (settings nested one level down).
PUT  /v1/sources/<id>   {"on": bool (optional), "settings": {key: value, ...} (optional)}
     Changes only the keys given. null removes a key; "" clears an optional text, url or folder;
     a secret sent back as "********" stays as it was. Switching on fills in defaults and needs
     the required fields. -> the updated card. Errors: 400 with "field", 404 no such source.
POST /v1/sync       {"source": "notes" | null}
     Runs a sync now (every switched-on source when null) and waits for it.
     -> {"ok": bool, "sources": [status entries as in /v1/status]}. 409 when not paired.
GET  /v1/preview/notes   -> {"source": "notes", "count": n, "excluded": n, "sample": [first 20 paths]}
GET  /v1/preview/history -> {"source": "history", "count": n, "dropped": n, "browsers": ["firefox:abc.default", ...],
                             "sample": [{"at": epoch, "url": str, "title": str}, 20 most recent]}
     What would be sent with the saved settings, without sending anything.
GET  /v1/log?after=<n>   -> {"lines": [{"n": int, "text": str}], "last": int}
     Log lines numbered after n (the last 500 are kept). Pass the "last" you got back next time.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__, history, notes
from .cli import HUB_CALL, LOCK, LOG, SOURCES, Runner, bundled, log, note_hub, sync_once
from .config import SettingsError, hub_problem, read_settings, source_on, write_settings

MASK = "********"
MAX_BODY = 1_000_000
SECRET_WORDS = re.compile(r"key|password|cookie|token|secret", re.I)
CODE = re.compile(r"[A-Za-z0-9_-]{20,200}")
LINK = re.compile(r"(?:https?|lanes)://\S+")
BROWSERS = ["chrome", "chromium", "brave", "edge", "firefox"]

# What each source is, in words for someone who has never heard of it. Every card is an equal
# opt-in: nothing here assumes the person has a media server, a budget tool or a racing sim.
CATALOGUE = [
    {"id": "notes", "name": "Notes folder", "experimental": False,
     "reads": "The notes and text files in one folder you choose, such as an Obsidian vault.",
     "leaves": "A copy of each note's text, except the folders and files you exclude, so Claude can search your notes "
               "while this computer is off.",
     "count_labels": {"notes": "notes found", "sent": "sent", "removed": "removed", "written": "added by Claude"},
     "extras": [],
     "fields": [
         {"key": "path", "label": "Notes folder", "type": "folder", "required": True},
         {"key": "capture_folder", "label": "Folder for quick notes from Claude", "type": "text", "default": "Inbox"},
         {"key": "allow_additions", "label": "Let Claude add notes", "type": "bool", "default": True,
          "help": "Claude only ever adds new notes or adds to the end of one; it never deletes or overwrites."},
         {"key": "exclude", "label": "Never send these folders or files", "type": "list", "default": ["Private/**", "Journal/**"],
          "help": "For example Private/** leaves out everything in the Private folder."},
         {"key": "conventions", "label": "A note that explains how the folder is organized", "type": "note"},
         {"key": "filing", "label": "Rules for where new notes go", "type": "table", "fields": [
             {"key": "captures", "label": "File every new note straight to its home (no inbox)", "type": "choice", "choices": ["by-subject"]},
             {"key": "write_under", "label": "Only add notes inside these folders", "type": "list"},
             {"key": "name_style", "label": "Name new notes and folders like-this", "type": "choice", "choices": ["kebab"]},
             {"key": "may_update", "label": "Header fields that may be updated", "type": "list"},
             {"key": "check", "label": "A checking command to run after each addition", "type": "list"},
             {"key": "check_ok_up_to", "label": "Highest exit code that counts as a pass", "type": "int", "min": 0, "max": 255},
         ]},
     ]},
    {"id": "history", "name": "Browser history", "experimental": False,
     "reads": "The list of pages you visited in the browsers you pick.",
     "leaves": "The address, title and time of each visit. Sites you exclude are left out, and the part of an address "
               "after the question mark is cut off. If you add a YouTube watch-history file, the same for each video "
               "you watched.",
     "count_labels": {"visits": "visits sent"},
     "extras": [],
     "fields": [
         {"key": "browsers", "label": "Browsers", "type": "list", "choices": BROWSERS, "default": ["chrome", "firefox"]},
         {"key": "exclude_sites", "label": "Never send these sites", "type": "list", "default": [],
          "help": "For example mybank.com; its subdomains are left out too."},
         {"key": "keep_query_for", "label": "Sites where the video or search words are kept", "type": "list",
          "default": ["youtube.com", "google.com"]},
         {"key": "first_sync_days", "label": "How many days back the first sync reaches", "type": "int", "min": 1, "max": 3650},
         {"key": "takeout_file", "label": "YouTube watch history file (optional)", "type": "text",
          "help": "Get it at takeout.google.com: choose only YouTube, set history to JSON format, then give the location "
                  "of watch-history.json or the unpacked folder it is in."},
     ]},
    {"id": "media", "name": "Media server", "experimental": False,
     "reads": "Your own Overseerr or Jellyseerr on your network, and if you have them Tautulli, Radarr and Sonarr.",
     "leaves": "What you watched and a list of titles you might like. Searches and requests are passed along when you "
               "ask; the server keys stay on this computer.",
     "count_labels": {"watched": "watched titles", "candidates": "suggestions"},
     "extras": [],
     "fields": [
         {"key": "seerr_url", "label": "Overseerr or Jellyseerr address", "type": "url", "required": True},
         {"key": "seerr_key", "label": "Overseerr or Jellyseerr API key", "type": "secret", "required": True},
         {"key": "tautulli_url", "label": "Tautulli address (optional)", "type": "url"},
         {"key": "tautulli_key", "label": "Tautulli API key", "type": "secret"},
         {"key": "radarr_url", "label": "Radarr address (optional)", "type": "url"},
         {"key": "radarr_key", "label": "Radarr API key", "type": "secret"},
         {"key": "sonarr_url", "label": "Sonarr address (optional)", "type": "url"},
         {"key": "sonarr_key", "label": "Sonarr API key", "type": "secret"},
     ]},
    {"id": "finance", "name": "Budget", "experimental": False,
     "reads": "Your budget in Actual Budget (actualbudget.org).",
     "leaves": "Nothing ahead of time. When you ask Claude about money, only the answer to that question is passed "
               "along, and the hub keeps none of it.",
     "count_labels": {"present": "budget found"},
     "extras": [{"package": "finance", "module": "actual", "for": "reading an Actual Budget", "required": True}],
     "fields": [
         {"key": "server_url", "label": "Actual Budget address", "type": "url", "required": True},
         {"key": "password", "label": "Actual Budget password", "type": "secret", "required": True},
         {"key": "budget", "label": "Budget name", "type": "text", "required": True},
         {"key": "allow_changes", "label": "Let Claude change the budget after you say yes", "type": "bool", "default": False},
     ]},
    {"id": "racing", "name": "Sim racing", "experimental": True,
     "reads": "Your iRacing results, using the iRacing sign-in from a browser on this computer, and any telemetry files "
              "you point it at.",
     "leaves": "Your own recent races, ratings and coming race weeks, and a short summary of each telemetry file. "
               "Your sign-in and other drivers' names stay here.",
     "count_labels": {"new": "new races", "telemetry": "telemetry files"},
     "extras": [{"package": "racing", "module": "numpy", "for": "reading telemetry files", "required": False},
                {"package": "racing-chrome", "module": "cryptography",
                 "for": "using the sign-in from Chrome, Chromium or Brave (Linux only)", "required": False}],
     "fields": [
         {"key": "browser", "label": "Browser you are signed in to iRacing with", "type": "choice",
          "choices": ["firefox", "chrome", "chromium", "brave"], "default": "firefox"},
         {"key": "cookie", "label": "Or paste the sign-in cookie", "type": "secret"},
         {"key": "telemetry_dir", "label": "Telemetry folder (optional)", "type": "folder"},
     ]},
]
BY_ID = {c["id"]: c for c in CATALOGUE}


NOT_COUNTS = ("at", "ok", "error", "last_ok", "detail")   # what the state file keeps per source besides its counters


class ApiError(Exception):
    def __init__(self, status: int, message: str, field: str | None = None):
        super().__init__(message)
        self.status, self.message, self.field = status, message, field


def http_post(url: str, payload: dict) -> tuple[int, dict]:
    """POST JSON and return (status, body). Network trouble raises OSError."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": f"lanes-companion/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            body = json.load(e)
        except Exception:  # noqa: BLE001
            body = {}
        return e.code, body if isinstance(body, dict) else {}


def parse_link(text) -> tuple[str, str]:
    """(hub address, code) from pasted text holding either link form."""
    bad = ApiError(400, "That doesn't look like a pairing link. Copy the whole link you were given and paste it again.", "link")
    found = LINK.search(text) if isinstance(text, str) else None
    if not found:
        raise bad
    u = urlsplit(found.group(0).rstrip(".,;)>'\""))
    if u.scheme == "lanes" and u.netloc == "pair":
        q = parse_qs(u.query)
        hub, code = (q.get("hub") or [""])[0], (q.get("code") or [""])[0]
    elif u.scheme in ("http", "https") and u.path.rstrip("/").endswith("/pair"):
        hub, code = f"{u.scheme}://{u.netloc}{u.path.rstrip('/')[:-5]}", u.fragment
    else:
        raise bad
    hub = hub.rstrip("/")
    if not CODE.fullmatch(code or "") or not urlsplit(hub).hostname:
        raise bad
    if hub_problem({"hub": {"url": hub, "token": "x"}}):
        raise ApiError(400, "That link points at a hub without https, so it can't be used safely. Ask whoever runs "
                            "your hub to give it an https address.", "link")
    return hub, code


def _masked(fields: list, values: dict) -> dict:
    spec, out = {f["key"]: f for f in fields}, {}
    for key, value in values.items():
        f = spec.get(key, {})
        if f.get("type") == "table" and isinstance(value, dict):
            out[key] = _masked(f["fields"], value)
        elif f.get("type") == "secret" or (not f and SECRET_WORDS.search(key)):
            out[key] = MASK if value else ""
        else:
            out[key] = value
    return out


def _check(f: dict, value):
    """The value to store for one setting, or an ApiError saying what is wrong with it."""
    kind, label, key = f["type"], f["label"], f["key"]

    def fail(why: str):
        raise ApiError(400, f"{label}: {why}", key)

    if kind == "bool":
        return value if isinstance(value, bool) else fail("choose on or off.")
    if kind == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            fail("give a whole number.")
        if not f.get("min", value) <= value <= f.get("max", value):
            fail(f"give a number from {f['min']} to {f['max']}.")
        return value
    if kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) and 0 < len(v.strip()) <= 500 for v in value) or len(value) > 200:
            fail("give a list of words or paths.")
        value = [v.strip() for v in value]
        if f.get("choices") and (wrong := [v for v in value if v not in f["choices"]]):
            fail(f"{wrong[0]} isn't one of {', '.join(f['choices'])}.")
        return value
    if not isinstance(value, str):
        fail("give some text.")
    value = value if kind == "secret" else value.strip()
    if len(value) > (8000 if kind == "secret" else 1000):
        fail("that is too long.")
    if kind == "choice" and value not in f["choices"]:
        fail(f"choose one of {', '.join(f['choices'])}.")
    if kind == "url":
        u = urlsplit(value)
        if u.scheme not in ("http", "https") or not u.hostname:
            fail("give a full address starting with http:// or https://.")
    if kind == "folder" and not Path(os.path.expanduser(value)).is_absolute():
        fail("choose a folder by its full location.")
    if kind == "folder" and not Path(os.path.expanduser(value)).is_dir():
        fail("that folder doesn't exist on this computer. Choose one that does.")
    if kind == "note" and (value.startswith(("/", "~")) or ".." in value.replace("\\", "/").split("/")):
        fail("give the note's path inside your notes folder, such as README.md.")
    return value


def _apply(fields: list, current: dict, changes: dict) -> dict:
    out, spec = dict(current), {f["key"]: f for f in fields}
    for key, value in changes.items():
        f = spec.get(key)
        if f is None:
            raise ApiError(400, f"There is no setting called '{key}' for this source.", key)
        if value is None or (value == "" and f["type"] in ("url", "folder", "choice", "note")):
            out.pop(key, None)
        elif f["type"] == "table":
            if not isinstance(value, dict):
                raise ApiError(400, f"{f['label']}: send these settings as a group.", key)
            out[key] = _apply(f["fields"], out.get(key) if isinstance(out.get(key), dict) else {}, value)
            if not out[key]:
                del out[key]
        elif f["type"] == "secret" and value == MASK:
            continue
        else:
            out[key] = _check(f, value)
    return out


class Api:
    """The endpoints, kept apart from HTTP so they can be called and tested directly."""

    def __init__(self, home: Path, runner: Runner, post=http_post, token: str | None = None):
        self.home, self.runner, self.post = home, runner, post
        self.token = token or secrets.token_urlsafe(32)
        self._settings = threading.Lock()   # one read-change-write of the settings file at a time

    def _read(self) -> dict:
        try:
            return read_settings(self.home)
        except (ValueError, OSError) as e:
            raise ApiError(500, f"The settings file can't be read ({e}). Fix it, or move it aside to start again.") from None

    def _write(self, data: dict) -> None:
        try:
            write_settings(data, self.home)
        except SettingsError as e:
            raise ApiError(500, f"The settings file holds something this app can't rewrite ({e}). Nothing was changed.") from None
        self.runner.reload()

    def handle(self, method: str, path: str, query: dict, body: dict) -> tuple[int, dict]:
        try:
            parts = path.strip("/").split("/")
            if parts[:1] != ["v1"] or len(parts) < 2:
                raise ApiError(404, "There is nothing at that address.")
            route, arg = parts[1], "/".join(parts[2:])
            table = {("GET", "status", False): lambda: self.status(),
                     ("POST", "pair", False): lambda: self.pair(body),
                     ("POST", "unpair", False): lambda: self.unpair(),
                     ("GET", "sources", False): lambda: self.sources(),
                     ("PUT", "sources", True): lambda: self.put_source(arg, body),
                     ("POST", "sync", False): lambda: self.sync(body),
                     ("GET", "preview", True): lambda: self.preview(arg),
                     ("GET", "log", False): lambda: self.log(query)}
            fn = table.get((method, route, bool(arg)))
            if fn is None:
                raise ApiError(405 if any(k[1:] == (route, bool(arg)) for k in table) else 404,
                               "There is nothing at that address.")
            return 200, fn()
        except ApiError as e:
            return e.status, {"error": e.message, **({"field": e.field} if e.field else {})}
        except Exception as e:  # noqa: BLE001
            log(f"local API: {type(e).__name__}: {e}")
            return 500, {"error": "Something went wrong inside the companion. The log has the details."}

    # status and pairing
    def _source_status(self, name: str, data: dict) -> dict:
        s = dict(self.runner.state.data.get(name) or {})
        counts = {k: v for k, v in s.items() if k not in NOT_COUNTS}
        return {"id": name, "on": source_on(data, name), "last_sync": s.get("at"), "last_ok": s.get("last_ok"), "ok": s.get("ok"),
                "error": None if s.get("ok", True) else s.get("error"), "counts": counts}

    def status(self) -> dict:
        data = self._read()
        hub = data.get("hub") if isinstance(data.get("hub"), dict) else {}
        url = str(hub.get("url", "")).rstrip("/")
        paired = hub_problem(data) is None
        return {"version": __version__, "paired": paired,
                "hub": url if url and "example.com" not in url else None,
                "device": hub.get("device") or None, "user": hub.get("user") or None,
                "hub_state": (HUB_CALL["state"] or "unknown") if paired else "not_paired",
                "hub_checked": HUB_CALL["at"] if paired else None,
                "sources": [self._source_status(name, data) for name in SOURCES]}

    def pair(self, body: dict) -> dict:
        hub, code = parse_link(body.get("link"))
        try:
            status, reply = self.post(f"{hub}/companion/v1/pair", {"code": code})
        except OSError:
            raise ApiError(502, f"Could not reach your hub at {hub}. Check this computer is online and try again.") from None
        reply = reply if isinstance(reply, dict) else {}
        if status in (400, 429):
            raise ApiError(status, reply.get("error") or "Your hub refused that link. Ask for a new one.", "link")
        if status == 404 or status == 405:
            raise ApiError(502, "That hub doesn't know about pairing links yet. Ask whoever runs it to update it.")
        token, device, user, offered = reply.get("token"), reply.get("device"), reply.get("user"), reply.get("sources")
        if status != 200 or not (isinstance(token, str) and token and isinstance(device, str) and isinstance(offered, list)):
            raise ApiError(502, "Your hub gave an answer this app doesn't understand. Try again in a minute, and if it keeps "
                                "happening, tell whoever runs your hub.")
        offered = [s for s in offered if isinstance(s, str)]
        with self._settings:
            data = self._read()
            data["hub"] = {**(data.get("hub") if isinstance(data.get("hub"), dict) else {}),
                           "url": hub, "token": token, "device": device, "user": str(user or "")}
            self._write(data)
        with LOCK:
            self.runner.state.data["hub"] = {"offered": offered}
            self.runner.state.save()
        note_hub(None)
        log(f"paired with {hub} as {device}")
        return {"paired": True, "hub": hub, "device": device, "user": str(user or ""), "offered": offered}

    def unpair(self) -> dict:
        with self._settings:
            data = self._read()
            if isinstance(data.get("hub"), dict):
                for key in ("token", "device", "user"):
                    data["hub"].pop(key, None)
                self._write(data)
        with LOCK:
            self.runner.state.data.pop("hub", None)
            self.runner.state.save()
        HUB_CALL.update(state=None, at=None)
        log("unpaired: this computer no longer syncs to a hub")
        return {"paired": False}

    # sources
    def _card(self, entry: dict, data: dict) -> dict:
        offered = (self.runner.state.data.get("hub") or {}).get("offered") if hub_problem(data) is None else None
        table = data.get(entry["id"]) if isinstance(data.get(entry["id"]), dict) else {}
        return {"id": entry["id"], "name": entry["name"], "reads": entry["reads"], "leaves": entry["leaves"],
                "experimental": entry["experimental"], "offered": None if offered is None else entry["id"] in offered,
                "on": source_on(data, entry["id"]),
                "extras": [{"package": x["package"], "for": x["for"], "required": x["required"],
                            "installed": importlib.util.find_spec(x["module"]) is not None,
                            "bundled": bundled()} for x in entry["extras"]],
                "count_labels": entry["count_labels"],
                "fields": entry["fields"],
                "settings": _masked(entry["fields"], {k: v for k, v in table.items() if k != "enabled"})}

    def sources(self) -> dict:
        data = self._read()
        return {"sources": [self._card(entry, data) for entry in CATALOGUE]}

    def put_source(self, arg: str, body: dict) -> dict:
        entry = BY_ID.get(arg)
        if entry is None:
            raise ApiError(404, "This companion has no source by that name.")
        on, changes = body.get("on"), body.get("settings", {})
        if on is not None and not isinstance(on, bool):
            raise ApiError(400, "Send on as true or false.", "on")
        if not isinstance(changes, dict):
            raise ApiError(400, "Send the settings as a group of names and values.", "settings")
        with self._settings:
            data = self._read()
            table = _apply(entry["fields"], data.get(arg) if isinstance(data.get(arg), dict) else {}, changes)
            if on is True:
                table.pop("enabled", None)
                for f in entry["fields"]:
                    if "default" in f and f["key"] not in table:
                        table[f["key"]] = f["default"]
            elif on is False:
                table["enabled"] = False
            elif arg not in data:
                table["enabled"] = False   # settings saved before the source is switched on
            if table.get("enabled", True) is not False:
                for f in entry["fields"]:
                    if f.get("required") and table.get(f["key"]) in (None, ""):
                        raise ApiError(400, f"Fill in {f['label']} before switching this on.", f["key"])
            data[arg] = table
            self._write(data)
            return self._card(entry, data)

    # doing things
    def sync(self, body: dict) -> dict:
        config, source = self.runner.config, body.get("source")
        if config is None:
            raise ApiError(409, "This computer isn't paired with a hub yet. Paste a pairing link first.")
        if source is not None and source not in SOURCES:
            raise ApiError(404, "This companion has no source by that name.")
        if source is not None and getattr(config, source) is None:
            raise ApiError(400, f"{BY_ID[source]['name']} is switched off. Switch it on first.")
        with LOCK:
            ok = sync_once(config, self.runner.state, only=source, hub=self.runner.hub())
        data = self._read()
        return {"ok": ok, "sources": [self._source_status(n, data) for n in SOURCES
                                      if (source or n) == n and getattr(config, n) is not None]}

    def preview(self, arg: str) -> dict:
        data = self._read()
        settings = data.get(arg) if isinstance(data.get(arg), dict) else {}
        if arg == "notes":
            if not settings.get("path"):
                raise ApiError(400, "Choose your notes folder first.", "path")
            root = Path(os.path.expanduser(str(settings["path"])))
            if not root.is_dir():
                raise ApiError(400, "That notes folder doesn't exist on this computer. Choose one that does.", "path")
            everything, kept = notes.scan(root, []), notes.scan(root, list(settings.get("exclude", [])))
            return {"source": "notes", "count": len(kept), "excluded": len(everything) - len(kept), "sample": sorted(kept)[:20]}
        if arg == "history":
            browsers = list(settings.get("browsers", BY_ID["history"]["fields"][0]["default"]))
            exclude, keep = list(settings.get("exclude_sites", [])), list(settings.get("keep_query_for", ["youtube.com"]))
            since = time.time() - int(settings.get("first_sync_days", 90)) * 86400
            seen, kept, found = 0, [], []
            for name, db, kind in history.profiles(browsers):
                if not db.exists():
                    continue
                try:
                    visits = history.read_visits(db, kind, since)
                except Exception:  # noqa: BLE001  (a locked or odd profile is skipped, as a sync would)
                    continue
                found.append(name)
                seen += len(visits)
                kept += [c for v in visits if (c := history.scrub(v, exclude, keep))]
            kept.sort(key=lambda v: v["ts"], reverse=True)
            return {"source": "history", "count": len(kept), "dropped": seen - len(kept), "browsers": found,
                    "sample": [{"at": v["ts"], "url": v["url"], "title": v["title"]} for v in kept[:20]]}
        raise ApiError(404, "A preview is only available for notes and browser history.")

    def log(self, query: dict) -> dict:
        try:
            after = int((query.get("after") or ["0"])[0])
        except ValueError:
            raise ApiError(400, "after must be a whole number.") from None
        lines = [{"n": n, "text": t} for n, t in list(LOG) if n > after]
        return {"lines": lines, "last": lines[-1]["n"] if lines else after}


def allowed_origins() -> set[str]:
    origins = {"tauri://localhost", "http://tauri.localhost"}
    return origins | {"http://localhost:1420"} if os.environ.get("LANES_COMPANION_DEV") == "1" else origins


def make_server(api: Api, port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "lanes-companion"
        sys_version = ""

        def log_message(self, format, *args) -> None:   # requests are not logged; the app polls often
            pass

        def _send(self, status: int, body: dict | None, origin: str | None, preflight: bool = False) -> None:
            raw = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            if body is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            if preflight:
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.send_header("Access-Control-Max-Age", "600")
            self.end_headers()
            self.wfile.write(raw)

        def _go(self, method: str) -> None:
            port = self.server.server_address[1]
            origin = self.headers.get("Origin")
            allowed = origin if origin in allowed_origins() else None
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return self._send(403, {"error": "This address only answers the Lanes app on this computer."}, None)
            if origin and not allowed:
                return self._send(403, {"error": "This address only answers the Lanes app on this computer."}, None)
            if method == "OPTIONS":
                return self._send(204, None, allowed, preflight=True)
            given = self.headers.get("Authorization", "").encode("utf-8", "replace")
            if not secrets.compare_digest(given, f"Bearer {api.token}".encode()):
                return self._send(401, {"error": "Missing or wrong token. Restart the Lanes app."}, allowed)
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                return self._send(413, {"error": "That request is too large."}, allowed)
            body: dict = {}
            if length:
                try:
                    body = json.loads(self.rfile.read(length))
                    assert isinstance(body, dict)
                except Exception:  # noqa: BLE001
                    return self._send(400, {"error": "The request must be a JSON object."}, allowed)
            url = urlsplit(self.path)
            status, reply = api.handle(method, url.path, parse_qs(url.query), body)
            self._send(status, reply, allowed)

        def do_GET(self) -> None:
            self._go("GET")

        def do_POST(self) -> None:
            self._go("POST")

        def do_PUT(self) -> None:
            self._go("PUT")

        def do_OPTIONS(self) -> None:
            self._go("OPTIONS")

        def do_DELETE(self) -> None:
            self._go("DELETE")

        def do_PATCH(self) -> None:
            self._go("PATCH")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


def watch_stdin(server: ThreadingHTTPServer) -> None:
    """Stop `server` when standard input reaches its end (the app that started us has gone)."""
    def run() -> None:
        try:
            fd = sys.stdin.fileno()
            while os.read(fd, 4096):
                pass
        except (OSError, ValueError):
            pass
        log("the app that started the companion has gone; stopping")
        server.shutdown()

    threading.Thread(target=run, daemon=True, name="watch-stdin").start()


def serve(home: Path, port: int = 0, watch_input: bool = False) -> int:
    runner = Runner(home)
    runner.reload()
    api = Api(home, runner)
    server = make_server(api, port)
    print(json.dumps({"port": server.server_address[1], "token": api.token}), flush=True)
    if watch_input:
        watch_stdin(server)
    threading.Thread(target=runner.loop, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runner.stop()
        server.server_close()
    return 0
