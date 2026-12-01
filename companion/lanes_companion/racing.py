"""Sync a person's own iRacing history to their hub, and analyse their telemetry files.

Experimental. iRacing is not handing out API clients, so this reads results the way the members
site does: with the sign-in cookie from the browser on this computer where the person is logged
in to members-ng.iracing.com. The cookie never leaves this computer. It is only ever sent to
iracing.com, it is cached in the companion's own folder (readable by this user only), and it is
never logged. Everything here is read-only: nothing registers for a race or changes the account.

Three ways to supply the cookie, set with `browser` under [racing]:
  firefox                 any system; Firefox keeps cookies unencrypted in its profile
  chrome, chromium, brave Linux only, and needs: pip install 'lanes-companion[racing-chrome]'
  cookie = "..."          paste the Cookie header from the browser's developer tools (any system)

Telemetry (.ibt files) needs numpy: pip install 'lanes-companion[racing]'.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .config import default_dir
from .history import _chromium_dirs, _firefox_dirs

BASE = "https://members-ng.iracing.com/bff/pub/proxy/data/"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
CATS = {1: "Oval", 2: "Road", 3: "Dirt Oval", 4: "Dirt Road", 5: "Sports Car", 6: "Formula Car"}
LIC_KEY = {"oval": 1, "sports_car": 5, "formula_car": 6, "dirt_oval": 3, "dirt_road": 4, "road": 2}
DETAILS_PER_RUN = 40
TELEMETRY_PER_RUN, TELEMETRY_DAYS, SETTLE_MIN = 3, 14, 5

SCHEMA = """
create table if not exists sessions(
  subsession_id integer primary key, start_time text, event_type text, official integer,
  series_id integer, series_name text, season_year integer, season_quarter integer, race_week integer,
  license_category_id integer, car_name text, track_name text, track_config text, num_drivers integer,
  start_pos integer, finish_pos integer, finish_pos_class integer, laps_complete integer,
  laps_led integer, incidents integer, sof integer, champ_points integer, winner_name text,
  detail_fetched integer default 0);
create table if not exists race_detail(
  subsession_id integer primary key, old_ir integer, new_ir integer, old_sr integer, new_sr integer,
  old_lic integer, new_lic integer, best_lap integer, avg_lap integer, best_lap_num integer,
  reason_out text, class_id integer, class_size integer, field text, start_pos_class integer);
create table if not exists laps(
  subsession_id integer, lap_number integer, lap_time integer, incident integer, events text,
  primary key(subsession_id, lap_number));
create table if not exists ir_chart(category_id integer, day text, irating integer, primary key(category_id, day));
create table if not exists telemetry(name text primary key, mtime real, summary text, analysed real);
create table if not exists kv(key text primary key, value text);
"""


class AuthError(Exception):
    """The iRacing sign-in is missing or no longer valid: the person has to log in again."""


# ---------------------------------------------------------------- the sign-in cookie

def _copy_db(path: Path, query: str) -> list[tuple]:
    """The browser keeps its database locked, so a copy is read."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "cookies.sqlite"
        shutil.copy2(path, copy)
        for extra in ("-wal", "-shm"):
            if Path(str(path) + extra).exists():
                shutil.copy2(str(path) + extra, str(copy) + extra)
        con = sqlite3.connect(copy)
        try:
            return con.execute(query).fetchall()
        finally:
            con.close()


def firefox_cookies(dirs: list[Path] | None = None) -> dict:
    for profile in (dirs if dirs is not None else _firefox_dirs()):
        db = profile / "cookies.sqlite"
        if not db.exists():
            continue
        found = dict(_copy_db(db, "select name, value from moz_cookies where host like '%iracing.com' "
                                  "and host != 'oauth.iracing.com' order by lastAccessed"))
        if found:
            return found
    raise AuthError("no iRacing sign-in found in Firefox on this computer")


def chromium_cookies(name: str) -> dict:
    if sys.platform != "linux":
        raise AuthError(f"reading {name}'s cookies only works on Linux. On this system, log in to iRacing in "
                        "Firefox and set browser = \"firefox\", or paste the cookie into the settings file.")
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except ImportError:
        raise AuthError("reading Chrome's cookies needs: pip install 'lanes-companion[racing-chrome]'") from None

    def derive(password: bytes) -> bytes:
        return PBKDF2HMAC(algorithm=hashes.SHA1(), length=16, salt=b"saltysalt", iterations=1).derive(password)

    keys = [derive(b"peanuts")]   # what Chromium uses when the desktop has no keyring
    try:
        import secretstorage
        bus = secretstorage.dbus_init()
        for collection in secretstorage.get_all_collections(bus):
            if not collection.is_locked():
                keys = [derive(i.get_secret()) for i in collection.get_all_items()
                        if i.get_label().endswith("Safe Storage")] + keys
    except Exception:  # noqa: BLE001  (no keyring, no desktop session: the fallback key may still work)
        pass

    def decrypt(blob: bytes, strip: bool) -> str | None:
        for key in keys:
            d = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).decryptor()
            plain = d.update(blob[3:]) + d.finalize()
            if not plain or not 1 <= plain[-1] <= 16:
                continue
            plain = plain[:-plain[-1]]
            try:
                return (plain[32:] if strip else plain).decode()
            except UnicodeDecodeError:
                continue
        return None

    for profile in _chromium_dirs(name):
        db = next((p for p in (profile / "Cookies", profile / "Network/Cookies") if p.exists()), None)
        if db is None:
            continue
        version = int(dict(_copy_db(db, "select key, value from meta")).get("version", 0))
        out = {}
        for cookie, blob in _copy_db(db, "select name, encrypted_value from cookies where host_key like '%iracing.com' "
                                         "and host_key != 'oauth.iracing.com'"):
            if blob[:3] in (b"v10", b"v11") and (value := decrypt(blob, version >= 24)) is not None:
                out[cookie] = value
        if out:
            return out
    raise AuthError(f"no readable iRacing sign-in found in {name} on this computer")


def read_cookies(settings: dict) -> dict:
    if settings.get("cookie"):
        return dict(part.strip().split("=", 1) for part in str(settings["cookie"]).split(";") if "=" in part)
    browser = settings.get("browser", "firefox")
    if browser == "firefox":
        return firefox_cookies()
    if browser in ("chrome", "chromium", "brave"):
        return chromium_cookies(browser)
    raise SystemExit("[racing] browser must be firefox, chrome, chromium or brave (or set cookie).")


def http_json(url: str, cookies: dict | None = None):
    headers = {"User-Agent": UA}
    if cookies:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return json.load(r)


class Client:
    def __init__(self, settings: dict, home: Path, fetch=http_json, pause: float = 0.4):
        self.settings, self.fetch, self.pause = settings, fetch, pause
        self.cache = home / "racing-session.json"
        self.cookies = self._cached()
        self.refreshed, self.calls = False, 0

    def _cached(self) -> dict | None:
        try:
            return json.loads(self.cache.read_text())
        except (OSError, ValueError):
            return None

    def _refresh(self) -> None:
        if self.refreshed:
            raise AuthError("the iRacing sign-in in the browser is no longer valid: log in to members-ng.iracing.com again")
        self.cookies, self.refreshed = read_cookies(self.settings), True
        tmp = self.cache.with_suffix(".tmp")
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(self.cookies, f)
        tmp.replace(self.cache)

    def get(self, endpoint: str, **params):
        """GET a data endpoint, following the signed link iRacing answers with."""
        query = {k: v for k, v in params.items() if v is not None}
        url = BASE + endpoint.strip("/") + ("?" + urllib.parse.urlencode(query) if query else "")
        if not self.cookies:
            self._refresh()
        for attempt in range(4):
            try:
                self.calls += 1
                body = self.fetch(url, self.cookies)
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    self._refresh()
                elif e.code == 429 or e.code >= 500:
                    time.sleep(self.pause * 12 * (attempt + 1))
                else:
                    raise
        else:
            raise RuntimeError(f"iRacing did not answer for {endpoint}")
        if isinstance(body, dict) and "link" in body and len(body) <= 3:
            body = self.fetch(body["link"])
        if isinstance(body, dict):   # big result sets come as chunk files: inline them as _rows
            holder = body["data"] if isinstance(body.get("data"), dict) else body
            if chunks := holder.get("chunk_info"):
                holder["_rows"] = [row for name in chunks.get("chunk_file_names") or []
                                   for row in self.fetch(chunks["base_download_url"] + name)]
        time.sleep(self.pause)   # one person's account: no bursts
        return body


# ---------------------------------------------------------------- the local record

def open_db(home: Path) -> sqlite3.Connection:
    con = sqlite3.connect(home / "racing.db", timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def kv_get(con, key: str, default=None):
    row = con.execute("select value from kv where key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def kv_set(con, key: str, value) -> None:
    con.execute("insert or replace into kv values(?,?)", (key, json.dumps(value)))


def lap_s(t) -> float | None:
    """iRacing lap time (1/10000 s) to seconds; None when missing."""
    return round(t / 10000, 3) if t and t > 0 else None


def fmt_lap(t) -> str:
    s = lap_s(t)
    if s is None:
        return "-"
    m, sec = divmod(s, 60)
    return f"{int(m)}:{sec:06.3f}" if m else f"{sec:.3f}"


def local(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()


def lic_name(level) -> str:
    return "RDCBAP"[min((level - 1) // 4, 5)] if level else "?"


def store_session(con, r: dict) -> None:
    t = r.get("track") or {}
    con.execute("""insert into sessions(subsession_id, start_time, event_type, official, series_id, series_name,
        season_year, season_quarter, race_week, license_category_id, car_name, track_name, track_config, num_drivers,
        start_pos, finish_pos, finish_pos_class, laps_complete, laps_led, incidents, sof, champ_points, winner_name)
        values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        on conflict(subsession_id) do update set finish_pos=excluded.finish_pos, incidents=excluded.incidents,
        champ_points=excluded.champ_points""",
                (r["subsession_id"], r["start_time"], r.get("event_type_name"), int(bool(r.get("official_session"))),
                 r.get("series_id"), r.get("series_name"), r.get("season_year"), r.get("season_quarter"),
                 r.get("race_week_num"), r.get("license_category_id"), r.get("car_name"), t.get("track_name"),
                 t.get("config_name"), r.get("num_drivers"), (r.get("starting_position") or 0) + 1,
                 (r.get("finish_position") or 0) + 1, (r.get("finish_position_in_class") or 0) + 1,
                 r.get("laps_complete"), r.get("laps_led"), r.get("incidents"), r.get("event_strength_of_field"),
                 r.get("champ_points"), r.get("winner_name")))


def fetch_detail(con, client: Client, sid: int, cust: int) -> None:
    result = client.get("results/get", subsession_id=sid)
    race = next((s for s in result.get("session_results", []) if s.get("simsession_number") == 0), None)
    rows = race["results"] if race else []
    me = next((x for x in rows if x.get("cust_id") == cust), None) \
        or next((d for x in rows for d in x.get("driver_results") or [] if d.get("cust_id") == cust), None)   # team events
    if not me:
        con.execute("update sessions set detail_fetched=2 where subsession_id=?", (sid,))
        return
    cls = me.get("car_class_id")
    # the field without anyone's name: position in class, best and average lap, laps, class
    field = [[x.get("finish_position_in_class", 0) + 1, x.get("best_lap_time"), x.get("average_lap"),
              x.get("laps_complete"), x.get("car_class_id")] for x in rows]
    start = me.get("starting_position_in_class")
    con.execute("insert or replace into race_detail values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, me.get("oldi_rating"), me.get("newi_rating"), me.get("old_sub_level"), me.get("new_sub_level"),
                 me.get("old_license_level"), me.get("new_license_level"), me.get("best_lap_time"), me.get("average_lap"),
                 me.get("best_lap_num"), me.get("reason_out"), cls, sum(1 for x in rows if x.get("car_class_id") == cls),
                 json.dumps(field), start + 1 if start is not None else None))
    try:
        laps = client.get("results/lap_data", subsession_id=sid, simsession_number=0, cust_id=cust)
        for lap in laps.get("_rows", []):
            if lap.get("lap_number", 0) >= 1:
                con.execute("insert or replace into laps values(?,?,?,?,?)",
                            (sid, lap["lap_number"], lap.get("lap_time"), int(bool(lap.get("incident"))),
                             ",".join(lap.get("lap_events") or [])))
    except Exception:  # noqa: BLE001  (laps are a bonus; the result itself is stored)
        pass
    con.execute("update sessions set detail_fetched=1 where subsession_id=?", (sid,))


def pull(con, client: Client, log=print) -> dict:
    """Bring the local record up to date with iRacing. The first run walks every season since they joined."""
    info = client.get("member/info")
    cust, now = info["cust_id"], datetime.now(timezone.utc)
    kv_set(con, "driver", {"name": info.get("display_name"), "member_since": info.get("member_since")})
    licences = [{"category": CATS.get(lic.get("category_id") or LIC_KEY.get(key)), "licence": lic.get("group_name"),
                 "sr": lic.get("safety_rating"), "irating": lic.get("irating")}
                for key, lic in (info.get("licenses") or {}).items()]
    kv_set(con, "licences", {"as_of": date.today().isoformat(), "licences": licences})
    owned = sorted({i for p in info.get("track_packages") or [] for i in p.get("content_ids") or []})
    kv_set(con, "owned_tracks", owned)

    this = (now.year, (now.month - 1) // 3 + 1)
    if kv_get(con, "first_sync") is None:
        first_year = int(str(info.get("member_since") or now.year)[:4])
        quarters = [(y, q) for y in range(first_year, now.year + 1) for q in (1, 2, 3, 4)]
    else:   # the current iRacing quarter and its neighbours: seasons straddle calendar quarters
        prev = (this[0], this[1] - 1) if this[1] > 1 else (this[0] - 1, 4)
        nxt = (this[0], this[1] + 1) if this[1] < 4 else (this[0] + 1, 1)
        quarters = [prev, this, nxt]
    new = 0
    for y, q in quarters:
        if (y, q) > ((this[0], this[1] + 1) if this[1] < 4 else (this[0] + 1, 1)):
            continue
        found = client.get("results/search_series", cust_id=cust, season_year=y, season_quarter=q)
        rows = (found.get("data") or {}).get("_rows", []) if isinstance(found.get("data"), dict) else found.get("_rows", [])
        for r in rows:
            new += not con.execute("select 1 from sessions where subsession_id=?", (r["subsession_id"],)).fetchone()
            store_session(con, r)
        con.commit()
    year_ago = (now - timedelta(days=365)).isoformat()
    todo = [r[0] for r in con.execute("select subsession_id from sessions where event_type='Race' and detail_fetched=0 "
                                      "and start_time>=? order by start_time desc limit ?", (year_ago, DETAILS_PER_RUN))]
    for sid in todo:
        fetch_detail(con, client, sid, cust)
        con.commit()
    for (cat,) in con.execute("select distinct license_category_id from sessions where license_category_id is not null").fetchall():
        try:
            chart = client.get("member/chart_data", cust_id=cust, category_id=cat, chart_type=1)
            for point in chart.get("data") or []:
                con.execute("insert or replace into ir_chart values(?,?,?)", (cat, point["when"], point["value"]))
        except Exception as e:  # noqa: BLE001
            log(f"racing: no iRating history for {CATS.get(cat, cat)} ({type(e).__name__})")
    if time.time() - kv_get(con, "schedule_at", 0) > 20 * 3600:
        try:
            kv_set(con, "schedule", schedule(con, client, set(owned)))
            kv_set(con, "schedule_at", time.time())
        except Exception as e:  # noqa: BLE001
            log(f"racing: schedule unavailable ({type(e).__name__})")
    if kv_get(con, "first_sync") is None:
        kv_set(con, "first_sync", now.isoformat())
    con.commit()
    return {"new_sessions": new, "details": len(todo)}


def schedule(con, client: Client, owned: set) -> list[dict]:
    """This race week and the next, for the series they raced in the last six weeks."""
    since = (datetime.now(timezone.utc) - timedelta(days=42)).isoformat()
    raced = [r[0] for r in con.execute("select series_id from sessions where event_type='Race' and start_time>=? "
                                       "group by series_id order by count(*) desc", (since,))]
    if not raced:
        return []
    seasons, today, out = client.get("series/seasons", include_series="true"), datetime.now(timezone.utc).date(), []

    def week(w):
        if not w:
            return None
        t = w["track"]
        return {"race_week": w["race_week_num"] + 1, "starts": w["start_date"],
                "track": t["track_name"] + (f" ({t['config_name']})" if t.get("config_name") else ""),
                "owned": t["track_id"] in owned,
                "length": f"{w['race_lap_limit']} laps" if w.get("race_lap_limit")
                else f"{w['race_time_limit']} min" if w.get("race_time_limit") else None}
    for series in raced:
        s = next((x for x in seasons if x.get("series_id") == series and x.get("active")), None)
        if not s:
            continue
        weeks = s.get("schedules") or []
        current = next((w for w in weeks if date.fromisoformat(w["start_date"]) <= today
                        <= datetime.fromisoformat(w["week_end_time"].replace("Z", "+00:00")).date()), None)
        upcoming = next((w for w in weeks if date.fromisoformat(w["start_date"]) > today), None)
        out.append({"series": s["season_name"], "this_week": week(current), "next_week": week(upcoming), "weeks_total": len(weeks)})
    return out


def race_view(con, sid: int, laps: bool = False) -> dict:
    s = con.execute("select * from sessions where subsession_id=?", (sid,)).fetchone()
    d = con.execute("select * from race_detail where subsession_id=?", (sid,)).fetchone()
    when = local(s["start_time"])
    v = {"id": sid, "when": f"{when:%a %b} {when.day}, {when:%H:%M}", "date": when.date().isoformat(), "start_time": s["start_time"],
         "season": f"{s['season_year']} S{s['season_quarter']}", "race_week": (s["race_week"] or 0) + 1,
         "series": s["series_name"], "car": s["car_name"],
         "track": (s["track_name"] or "") + (f" ({s['track_config']})" if s["track_config"] else ""),
         "category": CATS.get(s["license_category_id"]), "official": bool(s["official"]), "field_size": s["num_drivers"],
         "sof": s["sof"], "start_overall": s["start_pos"], "finish_overall": s["finish_pos"],
         "finish_in_class": s["finish_pos_class"], "laps": s["laps_complete"], "laps_led": s["laps_led"],
         "incidents": s["incidents"], "champ_points": s["champ_points"],
         "results_url": f"https://members-ng.iracing.com/web/racing/results-stats/results?subsessionid={sid}"}
    if d:
        v.update({"multiclass": bool(d["class_size"] and s["num_drivers"] and d["class_size"] < s["num_drivers"]),
                  "start_in_class": d["start_pos_class"] or s["start_pos"], "class_size": d["class_size"],
                  "irating": [d["old_ir"], d["new_ir"]],
                  "irating_change": d["new_ir"] - d["old_ir"] if d["old_ir"] and d["old_ir"] > 0 and d["new_ir"] else None,
                  "sr_change": round((d["new_sr"] - d["old_sr"]) / 100, 2) if d["old_sr"] is not None and d["new_sr"] is not None else None,
                  "licence": [lic_name(d["old_lic"]), lic_name(d["new_lic"])], "reason_out": d["reason_out"],
                  "best_lap": fmt_lap(d["best_lap"]), "avg_lap": fmt_lap(d["avg_lap"]), "best_lap_num": d["best_lap_num"]})
        same = [f for f in json.loads(d["field"] or "[]") if f[4] == d["class_id"]]
        bests = sorted(f[1] for f in same if f[1] and f[1] > 0)
        avgs = sorted(f[2] for f in same if f[2] and f[2] > 0 and f[3] and f[3] >= max(1, (s["laps_complete"] or 1) // 2))
        if d["best_lap"] and d["best_lap"] > 0 and bests:
            v["best_lap_rank"] = f"{bests.index(d['best_lap']) + 1 if d['best_lap'] in bests else '?'} of {len(bests)}"
            v["gap_to_fastest_lap_s"] = round((d["best_lap"] - bests[0]) / 10000, 3)
        if d["avg_lap"] and d["avg_lap"] > 0 and avgs:
            v["avg_lap_rank"] = f"{sum(1 for a in avgs if a < d['avg_lap']) + 1} of {len(avgs)}"
            v["avg_vs_top3_s_per_lap"] = round((d["avg_lap"] - sum(avgs[:3]) / len(avgs[:3])) / 10000, 3)
            v["avg_vs_median_s_per_lap"] = round((d["avg_lap"] - statistics.median(avgs)) / 10000, 3)
    rows = con.execute("select * from laps where subsession_id=? order by lap_number", (sid,)).fetchall()
    if rows:
        times = [(r["lap_number"], lap_s(r["lap_time"]), r["incident"], r["events"]) for r in rows]
        clean = [t for n, t, inc, _ in times if t and not inc and n > 1]
        v["incident_laps"] = [[n, ev] for n, t, inc, ev in times if inc]
        if laps:
            v["lap_times"] = [[n, t, ev or ""] for n, t, inc, ev in times]
        if len(clean) >= 3:
            half = len(clean) // 2
            v.update({"clean_laps": len(clean), "clean_lap_stdev_s": round(statistics.pstdev(clean), 3),
                      "clean_lap_spread_s": round(max(clean) - min(clean), 3),
                      "second_half_vs_first_half_s": round(statistics.mean(clean[half:]) - statistics.mean(clean[:half]), 3)})
    v["milestones"] = milestones(con, s, d)
    return v


def milestones(con, s, d) -> list[str]:
    """Things worth a word about this race, judged against everything before it."""
    if not s["official"]:
        return []
    prior = con.execute("select * from sessions where event_type='Race' and official=1 and start_time<? "
                        "order by start_time desc", (s["start_time"],)).fetchall()
    out, cat = [], CATS.get(s["license_category_id"])
    if s["finish_pos_class"] == 1 and not any(p["finish_pos_class"] == 1 for p in prior):
        out.append("first official win ever")
    elif s["finish_pos_class"] == 1 and not any(p["finish_pos_class"] == 1 and p["series_id"] == s["series_id"] for p in prior):
        out.append(f"first win in {s['series_name']}")
    if s["finish_pos_class"] <= 3 and not any(p["finish_pos_class"] <= 3 and p["series_id"] == s["series_id"] for p in prior):
        out.append(f"first podium in {s['series_name']}")
    if d and d["new_lic"] and d["old_lic"] and lic_name(d["new_lic"]) != lic_name(d["old_lic"]):
        out.append(f"licence {'promotion' if d['new_lic'] > d['old_lic'] else 'demotion'}: "
                   f"{lic_name(d['old_lic'])} to {lic_name(d['new_lic'])} ({cat})")
    if d and d["new_ir"]:
        before = [r[0] for r in con.execute("select irating from ir_chart where category_id=? and day<?",
                                            (s["license_category_id"], s["start_time"][:10]))]
        if before and d["new_ir"] > max(before) and (not d["old_ir"] or d["new_ir"] > d["old_ir"]):
            out.append(f"new {cat} iRating high: {d['new_ir']}")
        out += [f"crossed {mark} iRating" for mark in (1500, 2000, 2500, 3000, 4000, 5000)
                if d["old_ir"] and d["old_ir"] < mark <= d["new_ir"]]
    if s["incidents"] == 0 and (s["laps_complete"] or 0) > 0:
        streak = 1
        for p in prior:
            if not p["laps_complete"]:
                continue   # a 0-lap disconnect is neither clean nor dirty
            if p["incidents"]:
                break
            streak += 1
        if streak >= 3:
            out.append(f"{streak} clean races in a row")
    return out


def snapshot(con) -> dict:
    """What the hub keeps: recent races, this week's totals, licences, schedule, iRating history."""
    ids = [r[0] for r in con.execute("select subsession_id from sessions where event_type='Race' order by start_time desc limit 40")]
    races = [race_view(con, sid, laps=i < 12) for i, sid in enumerate(ids)]
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    week = [r for r in races if r["start_time"] >= week_ago]
    practice = con.execute("select count(*), coalesce(sum(laps_complete),0) from sessions where event_type='Practice' "
                           "and start_time>=?", (week_ago,)).fetchone()
    totals = {"races": len(week), "practice_sessions": practice[0], "practice_laps": practice[1],
              "irating_change": sum(r.get("irating_change") or 0 for r in week),
              "sr_change": round(sum(r.get("sr_change") or 0 for r in week), 2),
              "incidents_per_race": round(statistics.mean(r["incidents"] or 0 for r in week), 1) if week else None,
              "wins": sum(r["finish_in_class"] == 1 for r in week), "podiums": sum(r["finish_in_class"] <= 3 for r in week)}
    season, stats = con.execute("select season_year, season_quarter from sessions order by start_time desc limit 1").fetchone(), None
    if season:
        s = con.execute("select count(*) n, avg(incidents) inc, sum(finish_pos_class=1) w, sum(finish_pos_class<=3) pod, "
                        "avg(finish_pos_class) fin from sessions where event_type='Race' and official=1 and season_year=? "
                        "and season_quarter=?", tuple(season)).fetchone()
        stats = {"season": f"{season[0]} S{season[1]}", "races": s["n"], "avg_incidents": round(s["inc"] or 0, 1),
                 "wins": s["w"] or 0, "podiums": s["pod"] or 0, "avg_finish": round(s["fin"] or 0, 1)}
    since = (date.today() - timedelta(days=365)).isoformat()
    raced = {r[0] for r in con.execute("select distinct license_category_id from sessions where event_type='Race'")}
    irating = {CATS.get(cat, str(cat)): [[r[0][:10], r[1]] for r in con.execute(
        "select day, irating from ir_chart where category_id=? and day>=? order by day", (cat, since))] for cat in sorted(raced)}
    licences = kv_get(con, "licences", {"licences": []})
    licences["licences"] = [x for x in licences["licences"] if x["category"] in irating]
    telemetry = [json.loads(r[0]) for r in con.execute("select summary from telemetry where summary is not null "
                                                       "order by mtime desc limit 8")]
    return {"driver": (kv_get(con, "driver") or {}).get("name"), "races": races, "week": totals, "season_so_far": stats,
            "licences": licences, "schedule": kv_get(con, "schedule", []), "irating_last_12_months": irating,
            "telemetry": telemetry, "total_official_races": con.execute(
                "select count(*) from sessions where event_type='Race' and official=1").fetchone()[0]}


# ---------------------------------------------------------------- telemetry files

def analyse_new(con, folder: Path, log=print) -> int:
    """Analyse .ibt files from the last two weeks that have not been looked at yet. Newest first, a few per run."""
    now, done = time.time(), 0
    files = [p for p in folder.glob("*.ibt") if now - p.stat().st_mtime < TELEMETRY_DAYS * 86400
             and now - p.stat().st_mtime > SETTLE_MIN * 60]
    for path in sorted(files, key=lambda p: -p.stat().st_mtime):
        if done >= TELEMETRY_PER_RUN:
            break
        if con.execute("select 1 from telemetry where name=?", (path.name,)).fetchone():
            continue
        try:
            from . import telemetry
        except ImportError:
            log("racing: telemetry needs numpy: pip install 'lanes-companion[racing]'")
            return 0
        try:
            summary = {**telemetry.summary(str(path)), "recorded": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="minutes")}
        except Exception as e:  # noqa: BLE001  (a file cut short by a crash, an unknown layout)
            log(f"racing: could not read {path.name} ({type(e).__name__})")
            summary = None
        con.execute("insert or replace into telemetry values(?,?,?,?)",
                    (path.name, path.stat().st_mtime, json.dumps(summary) if summary else None, now))
        con.commit()
        done += 1
    return done


def sync(hub, settings: dict, log=print, client: Client | None = None) -> dict:
    home = Path(settings.get("state_dir") or default_dir())
    con = open_db(home)
    (home / "racing.db").chmod(0o600)
    try:
        try:
            counts = pull(con, client or Client(settings, home), log)
        except AuthError as e:
            hub.post("racing", {"action": "signed_out", "why": str(e)[:300]})
            raise
        analysed = analyse_new(con, Path(settings["telemetry_dir"]).expanduser(), log) if settings.get("telemetry_dir") else 0
        hub.post("racing", {"action": "snapshot", "data": snapshot(con)})
        return {"new": counts["new_sessions"], "telemetry": analysed}
    finally:
        con.close()
