"""Places: somewhere to eat or something to do near the person, checked before it is suggested.

A lead becomes a suggestion only after `vet` has looked it up in Google Places: is it open, how
is it rated, how far is it from their home base. The hub gathers and remembers; choosing what to
suggest and how to say it is the lane's job.

Needs a Google Maps Platform key with the Places API (New) enabled, in LANES_GOOGLE_MAPS_KEY.
Lookups are billed to that key by Google, so each person gets a daily allowance.

The hub does not find leads itself. `leads` hands the lane what it needs to look (the home area,
travel limits, tastes, and what was already suggested, saved, liked or turned down), and the lane
searches the web and, where it helps, reads a local subreddit's public pages in Duet's browser.
So a `vet` card is checked against Google alone, and says so: a second, independent source is the
lane's job. (An older version read Reddit's API here; a `subreddits` list left in someone's saved
settings is no longer read.)
"""
from __future__ import annotations

import math
import re
import time
import unicodedata
from datetime import datetime

import httpx

from ..sdk import READ, SAVE, Connector, Ctx, ToolError

connector = Connector("places", "Places", lane="outings", about=(
    "Finds places to eat and things to do near you, with travel times; the hub keeps your home area "
    "(as rough as you like), your tastes, and the places you saved or turned down."))

SEARCH = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join("places." + f for f in (
    "id", "displayName", "formattedAddress", "shortFormattedAddress", "addressComponents", "location", "rating",
    "userRatingCount", "priceLevel", "priceRange", "businessStatus", "googleMapsUri", "primaryTypeDisplayName",
    "websiteUri", "editorialSummary")) + ",routingSummaries"
HOME_FIELDS = "places.displayName,places.formattedAddress,places.location"
MODES = {"drive": "DRIVE", "walk": "WALK", "bike": "BICYCLE"}
PACE = {"drive": 2.2, "walk": 13.0, "bike": 4.5}   # rough minutes per km when Google gives no route
PRICE = {"PRICE_LEVEL_FREE": "free", "PRICE_LEVEL_INEXPENSIVE": "$", "PRICE_LEVEL_MODERATE": "$$",
         "PRICE_LEVEL_EXPENSIVE": "$$$", "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$"}
KINDS = ("food", "activity")
DAILY_LOOKUPS = 60
DEFAULTS = {"home": None, "max_minutes": 20, "mode": "drive", "budget": "", "likes": ""}
CHECKED_WITH = ("Google Places only. That is one source: before calling it a sure thing, find a second, "
                "independent one yourself (a local write-up, a forum thread) or call it a wildcard.")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def slug(text: str) -> str:
    return norm(text).replace(" ", "-")[:60]


def _prefs(ctx: Ctx) -> dict:
    saved = ctx.get("prefs", {})
    return {k: saved.get(k, v) for k, v in DEFAULTS.items()}   # a stale key (an old `subreddits`) is left behind


async def _post(key: str, body: dict, fields: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(SEARCH, json=body, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields})
    except httpx.HTTPError as e:
        raise ToolError(f"could not reach Google Places ({type(e).__name__})")
    if r.status_code != 200:
        raise ToolError(f"Google Places answered {r.status_code}; the hub's key may be missing the Places API (New)")
    return r.json()


async def _google(ctx: Ctx, body: dict, fields: str) -> dict:
    key = ctx.config.settings.get("GOOGLE_MAPS_KEY")
    if not key:
        raise ToolError("this hub has no Google Maps key (LANES_GOOGLE_MAPS_KEY), so places cannot be looked up. "
                        "Whoever runs the hub has to add one.")
    day = datetime.now().strftime("%Y-%m-%d")
    used = ctx.get("lookups", {})
    if used.get("day") == day and used.get("n", 0) >= DAILY_LOOKUPS:
        raise ToolError(f"today's allowance of {DAILY_LOOKUPS} place lookups is used up; it resets tomorrow")
    ctx.put("lookups", {"day": day, "n": used.get("n", 0) + 1 if used.get("day") == day else 1})
    return await _post(key, body, fields)


def _picks(ctx: Ctx) -> list[dict]:
    return ctx.get("picks", [])


def _find(picks: list[dict], ref: str) -> dict | None:
    key = norm(ref)
    return next((p for p in picks if p["id"] == ref or norm(p["name"]) == key), None) \
        or next((p for p in picks if key and key in norm(p["name"])), None)


@connector.tool(READ, "The person's outing settings: home base, how far they will travel and how, budget and what "
                      "they like. Also says whether place lookups are available on this hub.")
async def prefs(ctx: Ctx) -> dict:
    p = _prefs(ctx)
    return {**p, "home": p["home"] and p["home"]["label"], "lookups_available": bool(ctx.config.settings.get("GOOGLE_MAPS_KEY"))}


@connector.tool(SAVE, "Set where travel times are measured from. An exact address is not needed: a neighbourhood, a "
                      "cross street or a landmark near home works, and is all the hub then keeps.")
async def set_home(ctx: Ctx, place: str) -> dict:
    found = (await _google(ctx, {"textQuery": place.strip()[:200], "maxResultCount": 1}, HOME_FIELDS)).get("places", [])
    if not found or not found[0].get("location"):
        raise ToolError(f"Google could not place '{place}'. Try a neighbourhood and city.")
    label = found[0].get("formattedAddress") or found[0]["displayName"]["text"]
    ctx.put("prefs", {**ctx.get("prefs", {}), "home": {"label": label, "lat": found[0]["location"]["latitude"],
                                                       "lng": found[0]["location"]["longitude"]}})
    return {"home": label}


@connector.tool(SAVE, "Change outing settings; anything left out stays as it is. max_minutes is the longest trip "
                      "they want (5 to 120). mode is 'drive', 'walk' or 'bike'. budget and likes are their own words "
                      "(e.g. '$15-40 a person', 'calm places, comedy, museums, no clubs').")
async def set_prefs(ctx: Ctx, max_minutes: int = 0, mode: str = "", budget: str = "", likes: str = "") -> dict:
    p = ctx.get("prefs", {})
    if max_minutes:
        p["max_minutes"] = max(5, min(int(max_minutes), 120))
    if mode:
        if mode not in MODES:
            raise ToolError("mode must be 'drive', 'walk' or 'bike'")
        p["mode"] = mode
    if budget:
        p["budget"] = budget[:120]
    if likes:
        p["likes"] = likes[:600]
    p.pop("subreddits", None)
    ctx.put("prefs", p)
    return {"saved": True, **{k: v for k, v in _prefs(ctx).items() if k != "home"}}


@connector.tool(READ, "What you need to find this round's leads yourself: their home area, how far and how they "
                      "travel, budget, likes, what they liked and disliked before, and what to skip (suggested in the "
                      "last six months, been or disliked, already on their shortlist). The hub gathers no leads: find "
                      "them with a web search near home_area (and, where it helps, a local subreddit's public pages "
                      "in Duet's browser), then vet each with places_vet before suggesting it.")
async def leads(ctx: Ctx) -> dict:
    p, picks = _prefs(ctx), _picks(ctx)
    recent = time.time() - 180 * 86400
    return {"home_area": p["home"] and p["home"]["label"],
            "travel": {"max_minutes": p["max_minutes"], "mode": p["mode"]}, "budget": p["budget"], "likes": p["likes"],
            "skip_recently_suggested": [x["name"] for x in picks if x["at"] > recent],
            "skip_been_or_disliked": [x["name"] for x in picks if x.get("been") or x.get("feedback") == "disliked"],
            "on_shortlist": [x["name"] for x in picks if x.get("saved") and not x.get("been")],
            "liked": [f"{x['name']} ({x['kind']})" for x in picks if x.get("feedback") == "liked"],
            "disliked": [f"{x['name']} ({x['kind']})" for x in picks if x.get("feedback") == "disliked"],
            **({} if p["home"] else {"note": "No home area yet: ask roughly where they live and save it with places_set_home."})}


def _area(place: dict) -> str | None:
    parts = place.get("addressComponents") or []
    for want in ("neighborhood", "sublocality_level_1", "sublocality", "locality"):
        for c in parts:
            if want in c.get("types", []):
                return c.get("shortText") or c.get("longText")
    return None


def _price(place: dict) -> str | None:
    r = place.get("priceRange") or {}
    lo, hi = (r.get("startPrice") or {}).get("units"), (r.get("endPrice") or {}).get("units")
    if lo and hi:
        return f"{lo} to {hi} {(r.get('startPrice') or {}).get('currencyCode', '')}".strip()
    return f"from {lo}" if lo else PRICE.get(place.get("priceLevel"))


def _km(a: dict, b: dict) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


@connector.tool(READ, "Check one place before suggesting it. Looks it up in Google Places: open or closed, rating, "
                      "price, travel time from their home base. kind is 'food' or 'activity'; near narrows the search "
                      "to an area. Returns a card with an id, warnings and a tier: 'solid' (open, well rated, within "
                      "reach, nothing thin on Google), 'wildcard' (something is thin: say what), or 'drop' (closed or "
                      "too far). Every card is checked against Google only (checked_with says so): find a second, "
                      "independent source yourself before calling a place a sure thing.")
async def vet(ctx: Ctx, name: str, kind: str, near: str = "") -> dict:
    name = name.strip()[:120]
    if kind not in KINDS:
        raise ToolError("kind must be 'food' or 'activity'")
    if len(name) < 2:
        raise ToolError("give the place's name")
    p = _prefs(ctx)
    if not p["home"]:
        raise ToolError("no home base set yet: ask roughly where they live and save it with places_set_home")
    origin = {"latitude": p["home"]["lat"], "longitude": p["home"]["lng"]}
    d = await _google(ctx, {"textQuery": f"{name} {near}".strip(), "maxResultCount": 3,
                            "locationBias": {"circle": {"center": origin, "radius": 30000}},
                            "routingParameters": {"origin": origin, "travelMode": MODES[p["mode"]]}}, FIELDS)
    found = d.get("places", [])
    if not found:
        raise ToolError(f"Google Places has nothing called '{name}' near them")
    routes = d.get("routingSummaries") or []
    key = norm(name)
    index = next((i for i, x in enumerate(found) if key in norm(x["displayName"]["text"]) or norm(x["displayName"]["text"]) in key), 0)
    place, gname = found[index], found[index]["displayName"]["text"]
    leg = ((routes[index] if index < len(routes) else {}).get("legs") or [{}])[0]
    minutes, estimated = (round(int(leg["duration"].rstrip("s")) / 60), False) if leg.get("duration") else (None, False)
    if minutes is None and place.get("location"):
        minutes, estimated = round(_km(origin, place["location"]) * PACE[p["mode"]]), True
    rating, count = place.get("rating"), place.get("userRatingCount") or 0

    warnings = []
    if place.get("businessStatus") not in (None, "OPERATIONAL"):
        warnings.append(f"Google says {place['businessStatus'].lower().replace('_', ' ')}")
    if minutes is not None and minutes > p["max_minutes"]:
        warnings.append(f"{minutes} minutes by {p['mode']} (their limit is {p['max_minutes']})")
    if key not in norm(gname) and norm(gname) not in key:
        warnings.append(f"Google matched '{gname}': check it is the same place")
    if not rating or count < 100:
        warnings.append("few Google reviews")
    elif rating < 4.2:
        warnings.append(f"Google rating only {rating}")
    closed = any(w.startswith("Google says") for w in warnings)
    tier = "drop" if closed or (minutes or 0) > p["max_minutes"] * 4 / 3 else "wildcard" if warnings else "solid"

    card = {"id": slug(gname), "name": gname, "kind": kind, "area": near or _area(place),
            "address": place.get("shortFormattedAddress") or place.get("formattedAddress"),
            "type": (place.get("primaryTypeDisplayName") or {}).get("text"), "price": _price(place),
            "minutes": minutes, "minutes_estimated": estimated, "mode": p["mode"],
            "google": {"rating": rating, "reviews": count, "maps": place.get("googleMapsUri")},
            "website": place.get("websiteUri"), "summary": (place.get("editorialSummary") or {}).get("text"),
            "checked_with": CHECKED_WITH, "tier": tier, "warnings": warnings,
            "their_budget": p["budget"] or None}
    cards = ctx.get("cards", {})
    cards[card["id"]] = {"name": gname, "kind": kind, "maps": card["google"]["maps"], "area": card["area"], "at": int(time.time())}
    ctx.put("cards", dict(sorted(cards.items(), key=lambda kv: kv[1]["at"])[-200:]))
    return card


def _entry(ctx: Ctx, picks: list[dict], ref: str) -> dict:
    """The pick a reply is about, by card id or name; a vetted place that was never suggested counts too."""
    if entry := _find(picks, ref):
        return entry
    card = ctx.get("cards", {}).get(ref) or next((c for c in ctx.get("cards", {}).values() if norm(c["name"]) == norm(ref)), None)
    if not card:
        raise ToolError(f"nothing called '{ref}' was vetted or suggested; vet it first")
    entry = {"id": slug(card["name"]), "name": card["name"], "kind": card["kind"], "maps": card.get("maps"),
             "area": card.get("area"), "at": int(time.time())}
    picks.append(entry)
    return entry


@connector.tool(SAVE, "Record that these vetted places were just suggested (by card id), so they are not suggested "
                      "again for six months.")
async def mark_suggested(ctx: Ctx, ids: list[str]) -> dict:
    picks = _picks(ctx)
    for ref in ids[:12]:
        _entry(ctx, picks, ref)["at"] = int(time.time())
    ctx.put("picks", picks[-400:])
    return {"recorded": len(ids[:12])}


@connector.tool(SAVE, "Put a place on the person's shortlist of places to go, by card id or name. Use when they say "
                      "'save that one' or react that way to a suggestion.")
async def save(ctx: Ctx, place: str) -> dict:
    picks = _picks(ctx)
    entry = _entry(ctx, picks, place)
    entry["saved"] = True
    ctx.put("picks", picks[-400:])
    return {"saved": entry["name"]}


@connector.tool(SAVE, "Record what the person said about a place, by card id or name: signal is 'been' (they went), "
                      "'liked' or 'disliked', with their words as the note. Only what they actually said.")
async def feedback(ctx: Ctx, place: str, signal: str, note: str = "") -> dict:
    if signal not in ("been", "liked", "disliked"):
        raise ToolError("signal must be 'been', 'liked' or 'disliked'")
    picks = _picks(ctx)
    entry = _entry(ctx, picks, place)
    entry["been"] = bool(entry.get("been")) or signal in ("been", "liked")   # "not for us" can be said without going
    if signal != "been":
        entry["feedback"] = signal
    if note:
        entry["note"] = note[:200]
    ctx.put("picks", picks[-400:])
    return {"recorded": signal, "place": entry["name"]}


@connector.tool(READ, "The person's shortlist (saved, not yet been), and what was suggested in the last 60 days with "
                      "what they said about each.")
async def shortlist(ctx: Ctx) -> dict:
    picks, recent = _picks(ctx), time.time() - 60 * 86400

    def view(x: dict) -> dict:
        return {k: x.get(k) for k in ("id", "name", "kind", "area", "maps", "feedback", "note") if x.get(k)}
    return {"shortlist": [view(x) for x in picks if x.get("saved") and not x.get("been")],
            "recent": [{**view(x), "been": bool(x.get("been")), "suggested": datetime.fromtimestamp(x["at"]).strftime("%Y-%m-%d")}
                       for x in picks if x["at"] > recent]}
