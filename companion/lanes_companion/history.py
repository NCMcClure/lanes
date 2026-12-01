"""Read browser history on this computer and send new visits to the hub.

What leaves the computer is decided here: sites on the exclude list are dropped, and for every
site not on the keep list the part of the address after "?" is cut off, since that is where
search terms, tokens and other personal details tend to sit. On a kept site only the video,
search and playlist parts survive, and only on that exact site, not its subdomains.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CHROME_EPOCH = 11644473600  # seconds between 1601 and 1970
BATCH = 2000
# Even on a site whose query is kept, only these parts of it are: the video, the search, the playlist.
KEEP_PARAMS = ("v", "q", "search_query", "list")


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
    return {"visits": total}
