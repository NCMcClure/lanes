"""Sharing a hub between people, and the places and racing sources."""
import json
import sqlite3
import sys
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse, urlsplit

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "companion"))

from lanes_companion import racing as c_racing  # noqa: E402

from lanes_hub.auth import OWNER, HubAuth  # noqa: E402
from lanes_hub.config import Config  # noqa: E402
from lanes_hub.connectors import groceries, notes, places, racing  # noqa: E402
from lanes_hub.server import build  # noqa: E402
from lanes_hub.store import Store  # noqa: E402
from test_companion import Wire  # noqa: E402
from test_hub import PASSWORD, URL, call, make, sign_in  # noqa: E402


# ---------------------------------------------------------------- a hub shared by several people

@pytest.fixture
def shared(tmp_path):
    config = Config(public_url=URL, data_dir=tmp_path, mode="multi")
    store = Store(tmp_path)
    app = build(config, store, [groceries.connector, notes.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store, HubAuth(store, config)


def join(client, store, auth, name, password):
    assert store.add_user(name)
    link = urlparse(auth.invite(name))
    invite = parse_qs(link.query)["invite"][0]
    assert name in client.get("/join", params={"invite": invite}).text
    done = client.post("/join", data={"invite": invite, "password": password, "again": password})
    return invite, done


def test_each_person_chooses_a_password_and_sees_only_their_own_data(shared):
    client, store, auth = shared
    for name, password in (("sam", "sam's long password"), ("alex", "alex's long password")):
        invite, done = join(client, store, auth, name, password)
        assert done.status_code == 200 and f"{URL}/mcp" in done.text
        assert client.get("/join", params={"invite": invite}).status_code == 400   # the link worked once
    sam = sign_in(client, "sam's long password", user="sam")["access_token"]
    alex = sign_in(client, "alex's long password", user="alex")["access_token"]
    call(client, "groceries_add", {"items": ["oat milk"]}, sam)
    assert [i["name"] for i in call(client, "groceries_items", token=sam)["items"]] == ["oat milk"]
    assert call(client, "groceries_items", token=alex)["items"] == []

    # a companion's token belongs to one person, and what it syncs lands with them alone
    wire = Wire(client, store.add_device("sam", "laptop"))
    wire.post("notes", {"action": "upload", "files": [{"path": "Home/Boiler.md", "text": "The boiler was serviced in May.", "mtime": 1, "sha": "a"}]})
    assert call(client, "notes_search", {"query": "boiler"}, sam)["results"]
    assert call(client, "notes_search", {"query": "boiler"}, alex).get("results", []) == []


def test_sign_in_does_not_say_which_names_exist_and_locks_after_five_misses(shared):
    client, store, auth = shared
    join(client, store, auth, "sam", "sam's long password")
    wrong_name = sign_in(client, "sam's long password", user="nobody")
    wrong_password = sign_in(client, "not the password", user="sam")
    assert wrong_name["status"] == wrong_password["status"] == 401
    for _ in range(4):
        sign_in(client, "not the password", user="sam")
    assert sign_in(client, "sam's long password", user="sam")["status"] == 429   # even the right one, for 15 minutes
    assert store.add_user("alex") and sign_in(client, "", user="alex")["status"] == 401   # no password chosen yet: no way in


def test_a_short_or_mistyped_password_is_refused_at_the_invitation(shared):
    client, store, auth = shared
    store.add_user("sam")
    invite = parse_qs(urlparse(auth.invite("sam")).query)["invite"][0]
    assert client.post("/join", data={"invite": invite, "password": "short", "again": "short"}).status_code == 400
    assert client.post("/join", data={"invite": invite, "password": "long enough here", "again": "long enough hero"}).status_code == 400
    assert client.post("/join", data={"invite": "made-up", "password": "long enough here", "again": "long enough here"}).status_code == 400
    assert not store.verify_user("sam", "long enough here")


def test_removing_someone_ends_their_access_and_deletes_what_was_kept_for_them(shared):
    client, store, auth = shared
    for name in ("sam", "alex"):
        join(client, store, auth, name, f"{name}'s long password")
    sam = sign_in(client, "sam's long password", user="sam")["access_token"]
    alex = sign_in(client, "alex's long password", user="alex")["access_token"]
    device = store.add_device("sam", "laptop")
    for token in (sam, alex):
        call(client, "groceries_add", {"items": ["eggs"]}, token)
    Wire(client, device).post("notes", {"action": "upload", "files": [{"path": "A.md", "text": "sam's note", "mtime": 1, "sha": "a"}]})

    assert store.remove_user("sam") and not store.remove_user("sam")
    headers = {"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {sam}"}
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=headers).status_code == 401
    assert client.post("/companion/v1/notes", json={"action": "hello"}, headers={"Authorization": f"Bearer {device}"}).status_code == 401
    raw = (store.data_dir / "hub.db").read_bytes()
    assert b"sam's note" not in raw
    assert [i["name"] for i in call(client, "groceries_items", token=alex)["items"]] == ["eggs"]


def test_a_single_owner_hub_has_no_invitations_and_a_shared_one_refuses_unsafe_settings(tmp_path):
    app, _ = make(tmp_path / "one")
    with TestClient(app, base_url=URL) as client:
        assert client.get("/join").status_code == 404
    with pytest.raises(SystemExit):
        Config(public_url=URL, mode="multi", allow_private_urls=True).validate()
    with pytest.raises(SystemExit):
        Config(mode="multi", auth="none").validate()


# ---------------------------------------------------------------- places

def post(title, upvotes, text=""):
    return {"data": {"title": title, "permalink": f"/r/localfood/comments/{upvotes}/", "subreddit": "localfood", "selftext": text,
                     "score": upvotes, "num_comments": 3}}


POSTS = [post("The breakfast burrito at Corner Diner is underrated", 40), post("Where do you take visitors?", 12, "Corner Diner, every time."),
         {"data": {"title": "Weekly thread", "permalink": "/x/", "stickied": True, "score": 1}}]


def place(name, minutes, rating=4.6, reviews=900, status="OPERATIONAL", lat=1.0):
    return ({"id": name, "displayName": {"text": name}, "shortFormattedAddress": "1 Main St", "rating": rating,
             "userRatingCount": reviews, "businessStatus": status, "googleMapsUri": f"https://maps.example/{name}",
             "location": {"latitude": lat, "longitude": 1.0}, "priceRange": {"startPrice": {"units": "10", "currencyCode": "USD"},
                                                                             "endPrice": {"units": "20"}},
             "addressComponents": [{"types": ["neighborhood"], "shortText": "Old Town"}]},
            {"legs": [{"duration": f"{minutes * 60}s"}]})


@pytest.fixture
def town(tmp_path, monkeypatch):
    known = {"corner diner": place("Corner Diner", 9), "far cafe": place("Far Cafe", 55), "shut inn": place("Shut Inn", 5, status="CLOSED_PERMANENTLY"),
             "new spot": place("New Spot", 7, rating=4.9, reviews=12)}
    asked = []

    async def fake_post(key, body, fields):
        assert key == "MAPSKEY"
        asked.append(body)
        if "routingParameters" not in body:
            return {"places": [{"displayName": {"text": "Old Town"}, "formattedAddress": "Old Town, Springfield", "location": {"latitude": 1.0, "longitude": 1.0}}]}
        hits = [v for k, v in known.items() if k in body["textQuery"].lower()]
        return {"places": [h[0] for h in hits], "routingSummaries": [h[1] for h in hits]}

    async def fake_http(method, url, **kw):
        if url.endswith("/access_token"):
            assert kw["auth"] == ("RID", "RSECRET")
            return {"access_token": "RTOKEN", "expires_in": 3600}
        assert url.startswith("https://oauth.reddit.com/r/localfood/") and kw["headers"]["Authorization"] == "Bearer RTOKEN"
        if url.endswith("/search") and "corner" not in kw["params"]["q"].lower():
            return {"data": {"children": []}}
        return {"data": {"children": POSTS}}
    monkeypatch.setattr(places, "_post", fake_post)
    monkeypatch.setattr(places, "_http", fake_http)
    places._cache.clear()
    places._reddit_token.clear()
    app, store = make(tmp_path, auth="none", connectors=[places.connector],
                      settings={"GOOGLE_MAPS_KEY": "MAPSKEY", "REDDIT_CLIENT_ID": "RID", "REDDIT_CLIENT_SECRET": "RSECRET"})
    with TestClient(app, base_url=URL) as client:
        yield client, store, asked


def test_places_says_plainly_when_the_hub_has_no_maps_key(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[places.connector])
    with TestClient(app, base_url=URL) as client:
        assert call(client, "places_prefs")["lookups_available"] is False
        assert "no Google Maps key" in call(client, "places_set_home", {"place": "Old Town"})["error"]


def test_a_place_is_vetted_against_distance_rating_and_local_talk(town):
    client, store, asked = town
    assert "home base" in call(client, "places_vet", {"name": "Corner Diner", "kind": "food"})["error"]
    assert call(client, "places_set_home", {"place": "Old Town"}) == {"home": "Old Town, Springfield"}
    call(client, "places_set_prefs", {"max_minutes": 20, "subreddits": ["r/localfood"], "likes": "diners, calm places"})
    assert "not a subreddit" in call(client, "places_set_prefs", {"subreddits": ["local food!"]})["error"]

    good = call(client, "places_vet", {"name": "corner diner", "kind": "food"})
    assert good["tier"] == "solid" and good["minutes"] == 9 and good["warnings"] == []
    assert good["reddit"]["posts"] == 2 and good["reddit"]["upvotes"] == 52 and good["evidence"] == ["Google", "local subreddits"]
    assert asked[-1]["routingParameters"]["travelMode"] == "DRIVE"
    thin = call(client, "places_vet", {"name": "New Spot", "kind": "food"})
    assert thin["tier"] == "wildcard" and "few Google reviews" in thin["warnings"] and thin["evidence"] == ["Google"]
    assert call(client, "places_vet", {"name": "Far Cafe", "kind": "food"})["tier"] == "drop"
    assert call(client, "places_vet", {"name": "Shut Inn", "kind": "food"})["tier"] == "drop"
    assert "nothing called" in call(client, "places_vet", {"name": "Nowhere", "kind": "food"})["error"]


def test_suggestions_are_remembered_so_they_are_not_repeated_and_replies_shape_the_next_ones(town):
    client, store, _ = town
    call(client, "places_set_home", {"place": "Old Town"})
    call(client, "places_set_prefs", {"subreddits": ["localfood"]})
    assert "vet it first" in call(client, "places_mark_suggested", {"ids": ["corner-diner"]})["error"]
    for name in ("Corner Diner", "New Spot"):
        call(client, "places_vet", {"name": name, "kind": "food"})
    call(client, "places_mark_suggested", {"ids": ["corner-diner", "new-spot"]})
    call(client, "places_save", {"place": "new spot"})
    call(client, "places_feedback", {"place": "Corner Diner", "signal": "liked", "note": "great burrito"})
    leads = call(client, "places_leads")
    assert len(leads["posts"]) == 2 and leads["skip_recently_suggested"] == ["Corner Diner", "New Spot"]
    assert leads["liked"] == ["Corner Diner (food)"] and leads["on_shortlist"] == ["New Spot"]
    assert leads["skip_been_or_disliked"] == ["Corner Diner"]
    short = call(client, "places_shortlist")
    assert [p["name"] for p in short["shortlist"]] == ["New Spot"] and short["recent"][0]["note"] == "great burrito"


def test_without_reddit_keys_places_still_vets_and_says_what_it_could_not_check(tmp_path, monkeypatch):
    async def fake_post(key, body, fields):
        hit = place("Corner Diner", 9)
        return {"places": [hit[0]], "routingSummaries": [hit[1]]}

    async def no_reddit(*a, **kw):
        raise AssertionError("Reddit must not be called without keys")
    monkeypatch.setattr(places, "_post", fake_post)
    monkeypatch.setattr(places, "_http", no_reddit)
    app, _ = make(tmp_path, auth="none", connectors=[places.connector], settings={"GOOGLE_MAPS_KEY": "MAPSKEY"})
    with TestClient(app, base_url=URL) as client:
        call(client, "places_set_home", {"place": "Old Town"})
        call(client, "places_set_prefs", {"subreddits": ["localfood"]})
        card = call(client, "places_vet", {"name": "Corner Diner", "kind": "food"})
        assert card["tier"] == "solid" and card["reddit"] is None and card["evidence"] == ["Google"]
        leads = call(client, "places_leads")
        assert leads["posts"] == [] and "web search" in leads["note"]
        assert call(client, "places_prefs")["reddit_available"] is False


def test_place_lookups_stop_at_the_daily_allowance(town, monkeypatch):
    client, store, asked = town
    monkeypatch.setattr(places, "DAILY_LOOKUPS", 2)
    call(client, "places_set_home", {"place": "Old Town"})
    call(client, "places_vet", {"name": "Corner Diner", "kind": "food"})
    assert "allowance" in call(client, "places_vet", {"name": "New Spot", "kind": "food"})["error"]
    assert len(asked) == 2


# ---------------------------------------------------------------- racing

ME = 4242


def iso(hours_ago):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fake_iracing(sessions, signed_in=lambda: True):
    """Stand in for the iRacing data endpoints. Counts calls; answers 401 when signed out."""
    calls = []

    def fetch(url, cookies=None):
        u = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        endpoint = u.path.split("/data/")[-1]
        calls.append(endpoint)
        if not signed_in() or (cookies or {}).get("iracing") != "SESSION":
            raise urllib.error.HTTPError(url, 401, "Unauthorized", None, None)
        if endpoint == "member/info":
            return {"cust_id": ME, "display_name": "Test Driver", "member_since": f"{datetime.now().year}-01-05",
                    "licenses": {"sports_car": {"category_id": 5, "group_name": "Class D", "safety_rating": 3.2, "irating": 1400}},
                    "track_packages": [{"content_ids": [7]}]}
        if endpoint == "results/search_series":
            now = datetime.now(timezone.utc)
            mine = [s for s in sessions if (int(s["start_time"][:4]), (int(s["start_time"][5:7]) - 1) // 3 + 1)
                    == (int(q["season_year"]), int(q["season_quarter"]))]
            return {"data": {"chunk_info": None, "_rows": mine}} if (int(q["season_year"]), int(q["season_quarter"])) <= (now.year, 4) else {}
        if endpoint == "results/get":
            sid = int(q["subsession_id"])
            return {"session_results": [{"simsession_number": 0, "results": [
                {"cust_id": ME, "display_name": "Test Driver", "finish_position_in_class": 0, "car_class_id": 1, "oldi_rating": 1350,
                 "newi_rating": 1400, "old_sub_level": 300, "new_sub_level": 320, "old_license_level": 6, "new_license_level": 6,
                 "best_lap_time": 900000, "average_lap": 910000, "best_lap_num": 4, "laps_complete": 5, "starting_position_in_class": 2},
                {"cust_id": 1, "display_name": "Somebody Else", "finish_position_in_class": 1, "car_class_id": 1,
                 "best_lap_time": 905000, "average_lap": 930000, "laps_complete": 5}]}], "subsession_id": sid}
        if endpoint == "results/lap_data":
            return {"_rows": [{"lap_number": n, "lap_time": 900000 + n * 1000, "incident": n == 3, "lap_events": ["off track"] if n == 3 else []}
                              for n in range(0, 6)]}
        if endpoint == "member/chart_data":
            return {"data": [{"when": "2026-01-10", "value": 1300}, {"when": iso(30)[:10], "value": 1350}]}
        if endpoint == "series/seasons":
            today = datetime.now(timezone.utc).date()
            return [{"series_id": 9, "active": True, "season_name": "Club Cup", "schedules": [
                {"race_week_num": 3, "start_date": (today - timedelta(days=1)).isoformat(), "week_end_time": (today + timedelta(days=5)).isoformat() + "T00:00:00Z",
                 "track": {"track_id": 7, "track_name": "Home Circuit"}, "race_lap_limit": 12},
                {"race_week_num": 4, "start_date": (today + timedelta(days=6)).isoformat(), "week_end_time": (today + timedelta(days=12)).isoformat() + "T00:00:00Z",
                 "track": {"track_id": 8, "track_name": "Away Circuit", "config_name": "Short"}, "race_time_limit": 20}]}]
        raise AssertionError(endpoint)
    return fetch, calls


def session(sid, hours_ago, kind="Race", finish=0, incidents=2):
    return {"subsession_id": sid, "start_time": iso(hours_ago), "event_type_name": kind, "official_session": True, "series_id": 9,
            "series_name": "Club Cup", "season_year": 2026, "season_quarter": 4, "race_week_num": 3, "license_category_id": 5,
            "car_name": "Small Car", "track": {"track_name": "Home Circuit"}, "num_drivers": 2, "starting_position": 2,
            "finish_position": finish, "finish_position_in_class": finish, "laps_complete": 5, "laps_led": 1, "incidents": incidents,
            "event_strength_of_field": 1500, "champ_points": 80, "winner_name": "Somebody Else"}


@pytest.fixture
def paddock(tmp_path):
    app, store = make(tmp_path / "hub", auth="none", connectors=[racing.connector])
    home = tmp_path / "companion"
    home.mkdir()
    with TestClient(app, base_url=URL) as client:
        yield client, Wire(client, store.add_device(OWNER, "rig")), home


def drive(wire, home, fetch):
    settings = {"cookie": "iracing=SESSION; other=1", "state_dir": str(home)}
    return c_racing.sync(wire, settings, log=lambda *_: None, client=c_racing.Client(settings, home, fetch=fetch, pause=0))


def test_races_reach_the_hub_with_pace_and_milestones_but_without_other_drivers(paddock):
    client, wire, home = paddock
    assert "never synced" in call(client, "racing_recent")["error"]
    sessions = [session(100, 400, finish=4), session(101, 300, kind="Practice"), session(102, 5)]
    fetch, calls = fake_iracing(sessions)
    assert drive(wire, home, fetch)["new"] == 3
    assert "Somebody Else" not in json.dumps(wire.sent) and "SESSION" not in json.dumps(wire.sent)

    got = call(client, "racing_recent", {"days": 30})
    assert [r["id"] for r in got["races"]] == [102, 100] and got["not_yet_reported"] == [102]
    win = got["races"][0]
    assert win["finish_in_class"] == 1 and win["irating_change"] == 50 and win["sr_change"] == 0.2
    assert win["avg_lap_rank"] == "1 of 2" and win["incident_laps"] == [[3, "off track"]] and "lap_times" not in win
    assert "first official win ever" in win["milestones"] and "new Sports Car iRating high: 1400" in win["milestones"]
    assert len(call(client, "racing_race", {"id": 102})["lap_times"]) == 5
    week = call(client, "racing_week")
    assert week["totals"]["races"] == 1 and week["totals"]["wins"] == 1 and week["licences"]["licences"][0]["licence"] == "Class D"
    assert week["schedule"][0]["this_week"] == {"race_week": 4, "starts": week["schedule"][0]["this_week"]["starts"],
                                                "track": "Home Circuit", "owned": True, "length": "12 laps"}
    assert week["schedule"][0]["next_week"]["owned"] is False
    assert call(client, "racing_progress")["irating_last_12_months"]["Sports Car"][0] == ["2026-01-10", 1300]

    # the lane is woken once for the fresh race, and not again once it has been talked about
    assert call(client, "pulse", {"lane": "racing"})["items"][0]["race_ids"] == [102]
    call(client, "racing_mark_reported", {"ids": [102]})
    assert call(client, "pulse", {"lane": "racing"})["wake"] is False

    # a second sync asks only for the quarters around now, and fetches no race twice
    before = len(calls)
    assert drive(wire, home, fetch)["new"] == 0
    assert calls[before:].count("results/get") == 0 and calls[before:].count("results/search_series") <= 3
    assert (home / "racing-session.json").stat().st_mode & 0o077 == 0


def test_a_dead_sign_in_is_reported_as_something_the_person_can_fix(paddock):
    client, wire, home = paddock
    fetch, _ = fake_iracing([], signed_in=lambda: False)
    with pytest.raises(c_racing.AuthError):
        drive(wire, home, fetch)
    assert "log in to members-ng.iracing.com again" in call(client, "racing_status")["needs_login"]
    assert "log in" in call(client, "racing_recent")["error"]
    fetch, _ = fake_iracing([session(200, 3)])
    drive(wire, home, fetch)
    assert call(client, "racing_status")["needs_login"] is None


def test_the_sign_in_is_read_from_a_firefox_profile(tmp_path):
    profile = tmp_path / "abc.default"
    profile.mkdir()
    con = sqlite3.connect(profile / "cookies.sqlite")
    con.execute("create table moz_cookies(name text, value text, host text, lastAccessed integer)")
    con.executemany("insert into moz_cookies values(?,?,?,?)", [("iracing", "SESSION", ".iracing.com", 2), ("x", "y", "oauth.iracing.com", 1),
                                                                ("sid", "bank", ".mybank.com", 3)])
    con.commit()
    con.close()
    assert c_racing.firefox_cookies([profile]) == {"iracing": "SESSION"}
    with pytest.raises(c_racing.AuthError):
        c_racing.firefox_cookies([tmp_path / "missing"])


def test_the_telemetry_header_is_read_without_extra_libraries():
    telemetry = pytest.importorskip("lanes_companion.telemetry")
    text = ("WeekendInfo:\n TrackName: home circuit\n TrackID: 7\n TrackLength: 3.61 km\n TrackDisplayName: Home Circuit\n"
            " TrackConfigName:\n SubSessionID: 102\n EventType: Race\nSessionInfo:\n Sessions:\n - SessionNum: 0\n   SessionLaps: unlimited\n"
            "   SessionType: Practice\n - SessionNum: 1\n   SessionType: Race\nDriverInfo:\n DriverCarIdx: 1\n Drivers:\n - CarIdx: 0\n"
            "   UserName: Somebody Else\n   CarScreenName: Big Car\n - CarIdx: 1\n   UserName: Test Driver\n   CarScreenName: Small Car\n")
    info = telemetry._session_info(text)
    meta = telemetry.session_meta(info)
    assert meta["track"] == "Home Circuit" and meta["track_config"] is None and meta["subsession_id"] == 102
    assert meta["car"] == "Small Car" and meta["sessions"] == {0: "Practice", 1: "Race"}
    assert telemetry._track_len_m(info, {}) == pytest.approx(3610)


# ---------------------------------------------------------------- fetching what a person points the hub at

async def test_a_feed_is_fetched_from_the_address_that_was_checked_not_looked_up_again(monkeypatch):
    import asyncio

    from lanes_hub import net
    lookups, asked = [], []

    async def lookup(host, port, **kw):
        lookups.append(host)
        return [(2, 1, 6, "", ("93.184.216.34", port))]

    class Response:
        is_redirect, status_code, headers = False, 200, {}

        async def aiter_bytes(self):
            yield b"ok"

    class Stream:
        async def __aenter__(self):
            return Response()

        async def __aexit__(self, *a):
            return False

    class Client:
        def stream(self, method, url, **kw):
            asked.append((url, kw))
            return Stream()
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    assert await net.fetch("https://feeds.example.org/rss?x=1", client=Client()) == b"ok"
    url, kw = asked[0]
    assert url == "https://93.184.216.34/rss?x=1" and lookups == ["feeds.example.org"]
    assert kw["headers"]["Host"] == "feeds.example.org" and kw["extensions"]["sni_hostname"] == "feeds.example.org"
