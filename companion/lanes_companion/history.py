"""Read browser history on this computer and send new visits to the hub.

What leaves the computer is decided here: sites on the exclude list are dropped, and for every
site not on the keep list the part of the address after "?" is cut off, since that is where
search terms, tokens and other personal details tend to sit. On a kept site only the video,
search and playlist parts survive, and only on that exact site, not its subdomains.

Optionally it also reads a YouTube watch history exported with Google Takeout (the JSON form,
watch-history.json; the HTML form is not read, since its dates are written out in the account's
language and time zone and cannot be read back reliably). Each watch goes through the same
exclusions and trimming as a browser visit and is sent with the source "takeout:youtube". Ads
and removed videos (which have no address) are left out. Only watches newer than the newest one
the hub already holds are sent, so a fresh export each month adds just the new part.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CHROME_EPOCH = 11644473600  # seconds between 1601 and 1970
BATCH = 2000
# Even on a site whose query is kept, only these parts of it are: the video, the search, the playlist.
KEEP_PARAMS = ("v", "q", "search_query", "list")
TAKEOUT_SOURCE = "takeout:youtube"
TAKEOUT_NAME = "watch-history.json"
KEEP_DAYS = 400   # the hub keeps about this long; older watches are not worth sending
_takeout_seen: dict[str, tuple] = {}   # path -> (mtime, size, newest sent): skip re-reading an unchanged file


def _chromium_dirs(name: str) -> list[Path]:
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library/Application Support"
        roots = {"chrome": "Google/Chrome", "chromium": "Chromium", "brave": "BraveSoftware/Brave-Browser", "edge": "Microsoft Edge"}
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        roots = {"chrome": "Google/Chrome/User Data", "chromium": "Chromium/User Data",
                 "brave": "BraveSoftware/Brave-Browser/User Data", "edge": "Microsoft/Edge/User Data"}
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        roots = {"chrome": "google-chrome", "chromium": "chromium", "brave": "BraveSoftware/Brave-Browser", "edge": "microsoft-edge"}
    root = base / roots[name]
    return [p.parent for p in sorted(root.glob("*/History"))] if root.is_dir() else []


def _firefox_dirs() -> list[Path]:
    home = Path.home()
    if sys.platform == "darwin":
        roots = [home / "Library/Application Support/Firefox/Profiles"]
    elif sys.platform == "win32":
        roots = [Path(os.environ.get("APPDATA", home / "AppData/Roaming")) / "Mozilla/Firefox/Profiles"]
    else:
        roots = [home / ".mozilla/firefox", home / "snap/firefox/common/.mozilla/firefox"]
    return [p.parent for root in roots if root.is_dir() for p in sorted(root.glob("*/places.sqlite"))]


def profiles(browsers: list[str]) -> list[tuple[str, Path, str]]:
    """(source name, history database, kind) for each browser profile found on this computer."""
    out = []
    for name in browsers:
        if name == "firefox":
            out += [(f"firefox:{d.name}", d / "places.sqlite", "firefox") for d in _firefox_dirs()]
        elif name in ("chrome", "chromium", "brave", "edge"):
            out += [(f"{name}:{d.name}", d / "History", "chromium") for d in _chromium_dirs(name)]
    return out


def read_visits(db: Path, kind: str, since: float) -> list[dict]:
    """Visits newer than `since`. The browser keeps its database locked, so a copy is read."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "history.sqlite"
        shutil.copy2(db, copy)
        for extra in ("-wal", "-shm"):
            if Path(str(db) + extra).exists():
                shutil.copy2(str(db) + extra, str(copy) + extra)
        con = sqlite3.connect(copy)
        try:
            if kind == "chromium":
                rows = con.execute(
                    "select v.visit_time/1000000.0 - ?, u.url, u.title from visits v join urls u on u.id=v.url "
                    "where v.visit_time > ? order by v.visit_time", (CHROME_EPOCH, int((since + CHROME_EPOCH) * 1_000_000)))
            else:
                rows = con.execute(
                    "select v.visit_date/1000000.0, p.url, p.title from moz_historyvisits v join moz_places p on p.id=v.place_id "
                    "where v.visit_date > ? order by v.visit_date", (int(since * 1_000_000),))
            return [{"ts": ts, "url": url, "title": title or ""} for ts, url, title in rows]
        finally:
            con.close()


def _matches(host: str, sites: list[str]) -> bool:
    return any(host == s or host.endswith("." + s) for s in (x.lower().removeprefix("www.") for x in sites))


def scrub(visit: dict, exclude: list[str], keep_query: list[str]) -> dict | None:
    """What may leave this computer for one visit, or None to drop it."""
    parts = urlsplit(visit["url"])
    host = (parts.hostname or "").lower().removeprefix("www.")
    if parts.scheme not in ("http", "https") or not host or _matches(host, exclude):
        return None
    if host in ("localhost",) or host.replace(".", "").isdigit() or host.endswith((".local", ".internal", ".lan", ".ts.net")):
        return None  # addresses on the person's own network say nothing useful and may name private machines
    # Exact site only: keeping "google.com" must not keep sign-in addresses on accounts.google.com.
    exact = host in (s.lower().removeprefix("www.") for s in keep_query)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if k in KEEP_PARAMS]) if exact else ""
    netloc = parts.hostname + (f":{parts.port}" if parts.port else "")  # never the user:password part
    return {"ts": visit["ts"], "url": urlunsplit((parts.scheme, netloc, parts.path, query, ""))[:600], "title": visit["title"][:300]}


def find_takeout(setting: str) -> Path | None:
    """The watch-history.json the setting names: the file itself, or a folder holding it (such as an
    unpacked Takeout download, where it sits a few folders down)."""
    path = Path(os.path.expanduser(setting))
    if path.is_file():
        return path
    if path.is_dir():
        direct = path / TAKEOUT_NAME
        return direct if direct.is_file() else next(iter(sorted(path.rglob(TAKEOUT_NAME))), None)
    return None


def read_takeout(path: Path) -> list[dict]:
    """Watches from a Takeout watch-history.json, as visits: {"ts", "url", "title"}."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict) or not isinstance(e.get("titleUrl"), str):
            continue   # a removed or private video has no address, so there is nothing to find it by
        if any(isinstance(d, dict) and d.get("name") == "From Google Ads" for d in e.get("details") or []):
            continue   # an ad that played, not something the person chose to watch
        try:
            ts = datetime.fromisoformat(str(e.get("time", "")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        title = str(e.get("title") or "").strip()
        title = title.removeprefix("Watched ").strip()
        if title.startswith(("http://", "https://")):
            title = ""   # Takeout writes the address in place of a title it no longer knows
        channel = next((str(s.get("name") or "") for s in e.get("subtitles") or [] if isinstance(s, dict)), "").strip()
        out.append({"ts": ts, "url": e["titleUrl"], "title": f"{title} ({channel})" if title and channel else title})
    return out


def _sync_takeout(hub, settings: dict, latest: dict, exclude: list[str], keep: list[str], log) -> int:
    path = find_takeout(str(settings["takeout_file"]))
    if path is None:
        log(f"history: no {TAKEOUT_NAME} found at the Takeout location in the settings")
        return 0
    since = max(latest.get(TAKEOUT_SOURCE, 0), time.time() - KEEP_DAYS * 86400)
    stat = path.stat()
    seen = _takeout_seen.get(str(path))
    if seen and seen[:2] == (stat.st_mtime, stat.st_size) and latest.get(TAKEOUT_SOURCE, 0) >= seen[2]:
        return 0   # the same file, and the hub still holds everything sent from it
    try:
        watches = read_takeout(path)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        log(f"history: could not read the Takeout file ({type(e).__name__})")
        return 0
    clean = [c for w in watches if w["ts"] > since and (c := scrub(w, exclude, keep))]
    clean.sort(key=lambda c: c["ts"])
    sent = 0
    for i in range(0, len(clean), BATCH):
        sent += hub.post("history", {"action": "visits", "source": TAKEOUT_SOURCE, "visits": clean[i:i + BATCH]})["stored"]
    _takeout_seen[str(path)] = (stat.st_mtime, stat.st_size, max([since, *(c["ts"] for c in clean)]))
    return sent


def sync(hub, settings: dict, log=print, found: list[tuple[str, Path, str]] | None = None) -> dict:
    exclude, keep = list(settings.get("exclude_sites", [])), list(settings.get("keep_query_for", ["youtube.com"]))
    latest = hub.post("history", {"action": "hello"}).get("latest", {})
    first_days = int(settings.get("first_sync_days", 90))
    total = 0
    for source, db, kind in (found if found is not None else profiles(list(settings.get("browsers", ["chrome", "firefox"])))):
        if not db.exists():
            continue
        try:
            visits = read_visits(db, kind, latest.get(source, time.time() - first_days * 86400))
        except (sqlite3.Error, OSError) as e:
            log(f"history: could not read {source} ({e})")
            continue
        clean = [c for v in visits if (c := scrub(v, exclude, keep))]
        for i in range(0, len(clean), BATCH):
            total += hub.post("history", {"action": "visits", "source": source, "visits": clean[i:i + BATCH]})["stored"]
    if settings.get("takeout_file"):   # watches count as visits sent: the app labels each counter it is given
        total += _sync_takeout(hub, settings, latest, exclude, keep, log)
    return {"visits": total}
