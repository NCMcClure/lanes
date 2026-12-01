"""Talk to the media services on this network on the hub's behalf.

Overseerr or Jellyseerr does the searching and requesting; Tautulli (optional) knows what was
actually watched; Radarr and Sonarr (optional) know what is downloading. Their API keys stay in
this computer's settings file and are never sent to the hub.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

# Overseerr/Jellyseerr media status: 2 pending, 3 processing, 4 partially available, 5 available.
STATUS = {2: "requested, waiting for approval", 3: "requested, not in library yet", 4: "partly in library", 5: "in library"}


POSTER_HOST = "https://image.tmdb.org/t/p/w342"
POSTER_PATH = re.compile(r"^/[A-Za-z0-9]+\.(jpg|png)$")
POSTER_MAX = 400 * 1024


class ServiceError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get_image(url: str, *, limit: int = POSTER_MAX, timeout: int = 10) -> bytes:
    """Fetch a small picture, refusing redirects and anything over the size cap."""
    req = urllib.request.Request(url, headers={"Accept": "image/jpeg,image/png"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            if int(r.headers.get("Content-Length") or 0) > limit:
                raise ServiceError("the poster is too large")
            raw = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise ServiceError(f"the poster host answered {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ServiceError(f"could not reach the poster host ({getattr(e, 'reason', e)})") from None
    if len(raw) > limit:
        raise ServiceError("the poster is too large")
    return raw


def http(url: str, *, method: str = "GET", headers: dict | None = None, body: dict | None = None, timeout: int = 20) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=hdrs), timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raise ServiceError(f"{urllib.parse.urlsplit(url).netloc} answered {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ServiceError(f"could not reach {urllib.parse.urlsplit(url).netloc} ({getattr(e, 'reason', e)})") from None
    return json.loads(raw) if raw else {}


class Media:
    def __init__(self, settings: dict, fetch=http, image=get_image):
        self.s, self.http, self.image = settings, fetch, image
        if not (settings.get("seerr_url") and settings.get("seerr_key")):
            raise SystemExit("[media] needs seerr_url and seerr_key (your Overseerr or Jellyseerr address and API key).")

    # -- the services
    def seerr(self, path: str, method: str = "GET", body: dict | None = None, **params) -> dict:
        # these servers reject "+" for a space; they need %20
        qs = "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote) if params else ""
        return self.http(f"{self.s['seerr_url'].rstrip('/')}/api/v1{path}{qs}", method=method, body=body,
                         headers={"X-Api-Key": self.s["seerr_key"]})

    def tautulli(self, cmd: str, **params) -> dict:
        qs = urllib.parse.urlencode({"apikey": self.s["tautulli_key"], "cmd": cmd, **params})
        return self.http(f"{self.s['tautulli_url'].rstrip('/')}/api/v2?{qs}")["response"]["data"]

    def services(self) -> list[str]:
        return ["requests"] + [n for n in ("tautulli", "radarr", "sonarr") if self.s.get(f"{n}_url") and self.s.get(f"{n}_key")]

    # -- shapes
    @staticmethod
    def compact(item: dict, kind: str | None = None) -> dict:
        return {"type": kind or item.get("mediaType"), "tmdb": item["id"], "title": item.get("title") or item.get("name"),
                "year": (item.get("releaseDate") or item.get("firstAirDate") or "")[:4] or None,
                "rating": item.get("voteAverage"), "overview": (item.get("overview") or "")[:220],
                "status": STATUS.get((item.get("mediaInfo") or {}).get("status"), "not in library"),
                "poster_path": item.get("posterPath") if POSTER_PATH.match(str(item.get("posterPath"))) else None}

    def poster(self, path) -> dict:
        """One cover from TMDB's image host. Only that host and a plain file path are ever used."""
        if not isinstance(path, str) or not POSTER_PATH.match(path):
            raise ServiceError("not a poster path")
        raw = self.image(POSTER_HOST + path)
        if len(raw) > POSTER_MAX:
            raise ServiceError("the poster is too large")
        if raw[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        elif raw[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        else:
            raise ServiceError("that was not a picture")
        return {"mime": mime, "base64": base64.b64encode(raw).decode(), "bytes": len(raw)}

    # -- live lookups the hub relays
    def handle(self, op: dict) -> dict:
        do = op.get("do")
        if do == "search":
            hits = [self.compact(r) for r in self.seerr("/search", query=op["query"], page=1).get("results", [])
                    if r.get("mediaType") in ("movie", "tv") and (not op.get("type") or r["mediaType"] == op["type"])]
            if op.get("year"):
                hits = [h for h in hits if h["year"] == str(op["year"])]
            return {"results": hits[:6]}
        if do == "info":
            d = self.seerr(f"/{op['type']}/{int(op['tmdb'])}")
            return {**self.compact(d, op["type"]), "genres": [g["name"] for g in d.get("genres", [])], "runtime": d.get("runtime"),
                    "seasons": d.get("numberOfSeasons"), "networks": [n["name"] for n in d.get("networks", [])]}
        if do == "poster":
            return self.poster(op.get("path"))
        if do == "request":
            d = self.seerr(f"/{op['type']}/{int(op['tmdb'])}")
            found = self.compact(d, op["type"])
            if found["status"] != "not in library":
                return {"requested": False, "title": found["title"], "status": found["status"]}
            body = {"mediaType": op["type"], "mediaId": int(op["tmdb"])}
            if op["type"] == "tv":
                body["seasons"] = [s["seasonNumber"] for s in d.get("seasons", []) if s.get("seasonNumber", 0) > 0]
            self.seerr("/request", method="POST", body=body)
            return {"requested": True, "title": found["title"], "year": found["year"]}
        if do == "requests":
            out = {"recent_requests": self.recent_requests(titles=True)}
            for name in ("radarr", "sonarr"):
                if name in self.services():
                    try:
                        q = self.http(f"{self.s[name + '_url'].rstrip('/')}/api/v3/queue?pageSize=50&includeMovie=true&includeSeries=true",
                                      headers={"X-Api-Key": self.s[name + "_key"]})
                        out[f"{name}_downloading"] = [
                            {"title": (i.get("movie") or i.get("series") or {}).get("title") or i.get("title"), "status": i.get("status"),
                             "time_left": i.get("timeleft"), "problem": i.get("errorMessage")
                             or "; ".join(m for s in i.get("statusMessages", []) for m in s.get("messages", []))[:200] or None}
                            for i in q.get("records", [])]
                    except ServiceError as e:
                        out[f"{name}_downloading"] = f"unavailable: {e}"
            return out
        raise ServiceError("unknown request")

    def recent_requests(self, titles: bool = False) -> list[dict]:
        out = []
        for r in self.seerr("/request", take=20, sort="added").get("results", []):
            m = r.get("media") or {}
            entry = {"type": r.get("type"), "tmdb": m.get("tmdbId"), "status": STATUS.get(m.get("status"), "unknown"),
                     "requested": (r.get("createdAt") or "")[:10]}
            if titles and entry["tmdb"]:
                try:
                    d = self.seerr(f"/{entry['type']}/{entry['tmdb']}")
                    entry["title"] = d.get("title") or d.get("name")
                except ServiceError:
                    pass
            out.append(entry)
        return out

    # -- the snapshot pushed to the hub
    def watched(self, days: int = 90) -> list[dict]:
        after = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        titles: dict = {}
        for r in self.tautulli("get_history", length=1000, after=after).get("data", []):
            episode = r.get("media_type") == "episode"
            key = r.get("grandparent_rating_key") if episode else r.get("rating_key")
            t = titles.setdefault(key, {"title": r.get("grandparent_title") if episode else r.get("title"),
                                        "type": "tv" if episode else "movie", "year": r.get("year"), "plays": 0, "finished": 0,
                                        "last": 0, "rating_key": key})
            t["plays"] += 1
            t["finished"] += (r.get("percent_complete") or 0) >= 85
            t["last"] = max(t["last"], r.get("date") or 0)
        return sorted(titles.values(), key=lambda t: -t["last"])

    def tmdb_id(self, rating_key) -> int | None:
        for guid in self.tautulli("get_metadata", rating_key=rating_key).get("guids", []):
            if guid.startswith("tmdb://"):
                return int(guid[7:])
        return None

    def snapshot(self, log=print) -> dict:
        watched, pool = [], {}
        if "tautulli" in self.services():
            try:
                watched = self.watched()
            except (ServiceError, KeyError) as e:
                log(f"media: watch history unavailable ({e})")

        def add(item: dict, kind: str | None, why: str) -> None:
            kind = kind or item.get("mediaType")
            if kind not in ("movie", "tv") or (item.get("mediaInfo") or {}).get("status") in STATUS:
                return
            entry = pool.setdefault((kind, item["id"]), {**self.compact(item, kind), "why": []})
            if why not in entry["why"]:
                entry["why"].append(why)

        for seed in [t for t in watched if t["finished"] or t["plays"] >= 3][:8]:
            try:
                if tid := self.tmdb_id(seed["rating_key"]):
                    for item in self.seerr(f"/{seed['type']}/{tid}/recommendations").get("results", [])[:10]:
                        add(item, seed["type"], f"like {seed['title']}")
            except (ServiceError, KeyError):
                continue
        for page in (1, 2):
            for item in self.seerr("/discover/trending", page=page).get("results", []):
                add(item, None, "trending")
        for item in self.seerr("/discover/movies/upcoming").get("results", [])[:10]:
            add(item, "movie", "upcoming")

        def score(c: dict) -> tuple:   # similar to what they watched first (more seeds = stronger), then rating
            likes = sum(w.startswith("like ") for w in c["why"])
            return (-(2 * likes + len(c["why"]) - likes), -(c["rating"] or 0))

        for t in watched:
            t["last"] = datetime.fromtimestamp(t["last"]).strftime("%Y-%m-%d")
            t.pop("rating_key", None)
        return {"services": self.services(), "watched": watched[:40], "candidates": sorted(pool.values(), key=score)[:60],
                "requests": self.recent_requests()}


def answer(media: Media, op: dict) -> dict:
    """One relayed lookup, as the ack the hub is waiting for."""
    try:
        return {"id": op["id"], "ok": True, "result": media.handle(op)}
    except (ServiceError, KeyError, ValueError, TypeError) as e:
        return {"id": op.get("id"), "ok": False, "error": f"the media server could not do that: {e}"[:300]}


def sync(hub, settings: dict, log=print, fetch=http, image=get_image) -> dict:
    media = Media(settings, fetch, image)
    snap = media.snapshot(log)
    hub.post("media", {"action": "snapshot", "data": snap})
    return {"watched": len(snap["watched"]), "candidates": len(snap["candidates"])}


def live(hub, settings: dict, ops: list, log=print, fetch=http, image=get_image) -> None:
    media = Media(settings, fetch, image)
    hub.post("media", {"action": "hello", "acks": [answer(media, op) for op in ops]})
