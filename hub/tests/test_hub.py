import base64
import hashlib
import json
import os
import time
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from lanes_hub import net
from lanes_hub.auth import OWNER
from lanes_hub.config import Config
from lanes_hub.connectors import groceries, news
from lanes_hub.sdk import READ, WRITE, Connector, Ctx, ToolError
from lanes_hub.server import build
from lanes_hub.store import Store

URL = "https://hub.test"
PASSWORD = "correct horse battery"
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Example</title>
<item><title>First &amp; foremost</title><link>https://example.com/a</link>
<pubDate>%s</pubDate><description>&lt;p&gt;Hello &lt;b&gt;there&lt;/b&gt;&lt;/p&gt;</description></item>
<item><title>Second</title><link>https://example.com/b</link><pubDate>%s</pubDate></item>
<item><title>Third</title><link>https://example.com/c</link><pubDate>%s</pubDate></item>
<item><title>Ancient</title><link>https://example.com/old</link><pubDate>Mon, 01 Jan 2001 00:00:00 GMT</pubDate></item>
</channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom one</title>
<link rel="alternate" href="https://example.org/1"/><updated>2026-11-30T08:00:00Z</updated>
<summary>Sum</summary></entry></feed>"""


def rss_now() -> bytes:
    from email.utils import formatdate
    stamp = formatdate(time.time() - 600).encode()
    return RSS % (stamp, stamp, stamp)


def new_store(data_dir) -> Store:
    """A Store on the database this test runs against (conftest.py chooses SQLite or Postgres)."""
    return Store(data_dir, os.environ.get("LANES_HUB_DATABASE_URL", ""))


def stored(store: Store) -> bytes:
    """Everything the database holds: the file itself on SQLite, every value of every row on Postgres.
    Tests look in it for secrets that must never be kept in the clear."""
    if store.dialect == "sqlite":
        return (store.data_dir / "hub.db").read_bytes()
    values = [str(v) for table in store.tables() for row in store.run(f'select * from "{table}"') for v in row]
    return "\n".join(values).encode()


def make(tmp_path, auth="oauth", connectors=None, settings=None):
    config = Config(public_url=URL, data_dir=tmp_path, auth=auth, settings=settings or {})
    store = new_store(tmp_path)
    store.set_user(OWNER, PASSWORD)
    return build(config, store, connectors), store


def rpc(client, method, params=None, token=None, id=1):
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}
    return client.post("/mcp", json=body, headers=headers)


def call(client, name, args=None, token=None) -> dict:
    r = rpc(client, "tools/call", {"name": name, "arguments": args or {}}, token)
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    return result.get("structuredContent") or json.loads(result["content"][0]["text"])


def sign_in(client, password=PASSWORD, user=None) -> dict:
    """The whole flow a connector goes through: register, authorize, sign in, exchange the code."""
    redirect = "https://claude.example/callback"
    reg = client.post("/register", json={"client_name": "Claude", "redirect_uris": [redirect],
                                         "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"],
                                         "response_types": ["code"]})
    assert reg.status_code == 201, reg.text
    client_id = reg.json()["client_id"]
    verifier = "v" * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    r = client.get("/authorize", params={"client_id": client_id, "response_type": "code", "redirect_uri": redirect,
                                         "code_challenge": challenge, "code_challenge_method": "S256", "state": "s1",
                                         "scope": "lanes", "resource": f"{URL}/mcp"}, follow_redirects=False)
    assert r.status_code == 302, r.text
    login = urlparse(r.headers["location"])
    assert login.path == "/login"
    txn = parse_qs(login.query)["txn"][0]
    form = client.get("/login", params={"txn": txn})
    assert "Claude" in form.text and "claude.example" in form.text
    done = client.post("/login", data={"txn": txn, "password": password, **({"user": user} if user else {})}, follow_redirects=False)
    if done.status_code != 302:
        return {"status": done.status_code, "txn": txn}
    back = parse_qs(urlparse(done.headers["location"]).query)
    assert back["state"] == ["s1"]
    tok = client.post("/token", data={"grant_type": "authorization_code", "code": back["code"][0], "client_id": client_id,
                                      "redirect_uri": redirect, "code_verifier": verifier, "resource": f"{URL}/mcp"})
    assert tok.status_code == 200, tok.text
    return {**tok.json(), "client_id": client_id, "code": back["code"][0], "verifier": verifier, "redirect": redirect}


@pytest.fixture
def feeds(monkeypatch):
    """Serve fixture feeds instead of the network; records what was asked for."""
    asked = []
    pages = {"https://example.com/feed": rss_now(), "https://example.org/atom": ATOM}

    async def fake_fetch(url, **kw):
        asked.append(url)
        if url.startswith("https://news.google.com/rss/search"):
            return rss_now()
        if url not in pages:
            raise ToolError("answered 404")
        return pages[url]
    monkeypatch.setattr(news, "fetch", fake_fetch)
    news._cache.clear()
    return asked


# ---------------------------------------------------------------- OAuth and the MCP endpoint

def test_mcp_refuses_without_a_token_and_points_at_the_metadata(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app, base_url=URL) as c:
        r = rpc(c, "tools/list")
        assert r.status_code == 401
        assert "resource_metadata" in r.headers["www-authenticate"]
        meta = c.get("/.well-known/oauth-authorization-server").json()
        assert meta["issuer"].rstrip("/") == URL and meta["registration_endpoint"] == f"{URL}/register"
        assert "S256" in meta["code_challenge_methods_supported"]
        assert c.get("/.well-known/oauth-protected-resource/mcp").status_code == 200


def test_full_sign_in_then_tools_are_listed_and_callable(tmp_path, feeds):
    app, store = make(tmp_path)
    with TestClient(app, base_url=URL) as c:
        tok = sign_in(c)
        names = {t["name"] for t in rpc(c, "tools/list", token=tok["access_token"]).json()["result"]["tools"]}
        assert {"news_collect", "news_add_feed", "news_prefs", "pulse", "hub_status"} <= names
        assert call(c, "hub_status", token=tok["access_token"])["sources"][0]["id"] == "news"
    lines = [json.loads(l) for l in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert any(l.get("event") == "login" for l in lines)


def test_wrong_password_gets_no_code_and_five_misses_kill_the_link(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app, base_url=URL) as c:
        out = sign_in(c, password="nope nope nope")
        assert out["status"] == 401
        for _ in range(4):
            c.post("/login", data={"txn": out["txn"], "password": "still wrong"})
        assert c.post("/login", data={"txn": out["txn"], "password": PASSWORD}, follow_redirects=False).status_code == 400


def test_a_code_works_once_and_a_refresh_token_rotates(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app, base_url=URL) as c:
        tok = sign_in(c)
        again = c.post("/token", data={"grant_type": "authorization_code", "code": tok["code"], "client_id": tok["client_id"],
                                       "redirect_uri": tok["redirect"], "code_verifier": tok["verifier"]})
        assert again.status_code == 400
        fresh = c.post("/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                       "client_id": tok["client_id"]})
        assert fresh.status_code == 200 and fresh.json()["access_token"] != tok["access_token"]
        replay = c.post("/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                        "client_id": tok["client_id"]})
        assert replay.status_code == 400
        assert rpc(c, "tools/list", token=fresh.json()["access_token"]).status_code == 200


def test_a_made_up_or_expired_token_is_refused(tmp_path):
    app, store = make(tmp_path)
    store.put_token("stale", "access", OWNER, "x", ["lanes"], None, time.time() - 1)
    with TestClient(app, base_url=URL) as c:
        assert rpc(c, "tools/list", token="made-up").status_code == 401
        assert rpc(c, "tools/list", token="stale").status_code == 401


def test_secrets_are_not_stored_in_the_clear(tmp_path):
    app, store = make(tmp_path)
    with TestClient(app, base_url=URL) as c:
        tok = sign_in(c)
    raw = stored(store)
    for secret in (PASSWORD, tok["access_token"], tok["refresh_token"], tok["code"]):
        assert secret.encode() not in raw


def test_auth_none_is_refused_off_loopback(tmp_path):
    with pytest.raises(SystemExit):
        Config(public_url=URL, data_dir=tmp_path, auth="none", host="0.0.0.0").validate()
    with pytest.raises(SystemExit):
        Config(public_url="http://hub.example.com", data_dir=tmp_path).validate()


# ---------------------------------------------------------------- the connector SDK

def fake_connector(log):
    c = Connector("shop", "Shop")

    @c.tool(READ, "Look.")
    async def look(ctx: Ctx, what: str) -> dict:
        return {"saw": what, "user": ctx.user}

    @c.tool(WRITE, "Order something.")
    async def order(ctx: Ctx, item: str, qty: int = 1) -> dict:
        if ctx.dry_run:
            return {"would_order": item, "qty": qty}
        log.append((item, qty))
        return {"ordered": item, "qty": qty}

    @c.tool(READ, "Breaks.")
    async def boom(ctx: Ctx) -> dict:
        raise RuntimeError("secret path /srv/private")
    return c


def test_a_write_tool_previews_first_and_runs_only_with_its_confirm_value(tmp_path):
    log = []
    app, _ = make(tmp_path, auth="none", connectors=[fake_connector(log)])
    with TestClient(app, base_url=URL) as c:
        tools = {t["name"]: t for t in rpc(c, "tools/list").json()["result"]["tools"]}
        assert "confirm" in tools["shop_order"]["inputSchema"]["properties"]
        assert "ctx" not in tools["shop_order"]["inputSchema"]["properties"]
        assert tools["shop_look"]["annotations"]["readOnlyHint"] is True
        assert "confirm" not in tools["shop_look"]["inputSchema"]["properties"]

        first = call(c, "shop_order", {"item": "tea", "qty": 2})
        assert first["status"] == "needs_confirmation" and first["preview"] == {"would_order": "tea", "qty": 2}
        assert log == []
        # the confirm value is bound to the exact arguments
        assert "error" in call(c, "shop_order", {"item": "tea", "qty": 20, "confirm": first["confirm"]})
        assert "error" in call(c, "shop_order", {"item": "tea", "qty": 2, "confirm": "ok_guess"})
        assert log == []
        # the mismatch above did not burn the token; the right call runs once
        assert call(c, "shop_order", {"item": "tea", "qty": 2, "confirm": first["confirm"]}) == {"ordered": "tea", "qty": 2}
        assert "error" in call(c, "shop_order", {"item": "tea", "qty": 2, "confirm": first["confirm"]})
        assert log == [("tea", 2)]


def test_a_crash_is_reported_without_its_details_and_is_audited(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[fake_connector([])])
    with TestClient(app, base_url=URL) as c:
        out = call(c, "shop_boom")
    assert "internal error" in out["error"] and "/srv/private" not in json.dumps(out)
    audit = (tmp_path / "audit.jsonl").read_text()
    assert '"outcome": "crash"' in audit


def test_the_audit_log_is_private_to_the_hub_user(tmp_path):
    _, store = make(tmp_path, auth="none", connectors=[])
    store.audit(event="x")
    assert (tmp_path / "audit.jsonl").stat().st_mode & 0o077 == 0


def test_audit_records_argument_names_not_values(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[fake_connector([])])
    with TestClient(app, base_url=URL) as c:
        call(c, "shop_look", {"what": "my-private-search"})
    audit = (tmp_path / "audit.jsonl").read_text()
    assert '"args": ["what"]' in audit and "my-private-search" not in audit


# ---------------------------------------------------------------- news

def test_feeds_parse_rss_and_atom_and_strip_markup():
    items = news.parse_feed(rss_now())
    assert [i["title"] for i in items][:2] == ["First & foremost", "Second"]
    assert items[0]["summary"] == "Hello there"
    atom = news.parse_feed(ATOM)
    assert atom[0]["url"] == "https://example.org/1" and atom[0]["published"]
    with pytest.raises(ToolError):
        news.parse_feed(b"<html>not a feed")


def test_news_collect_dedupes_posted_items_and_takes_feedback(tmp_path, feeds):
    app, _ = make(tmp_path, auth="none")
    with TestClient(app, base_url=URL) as c:
        assert "no sources yet" in call(c, "news_collect")["error"]
        added = call(c, "news_add_feed", {"url": "https://example.com/feed", "topic": "local"})
        assert added["added"]["name"] == "example.com" and added["entries_right_now"] == 4
        assert "already a source" in call(c, "news_add_feed", {"url": "https://example.com/feed"})["error"]
        assert "404" in call(c, "news_add_feed", {"url": "https://example.com/missing"})["error"]

        got = call(c, "news_collect")
        assert [i["title"] for i in got["items"]] == ["First & foremost", "Second", "Third"]  # the 2001 item is too old
        assert got["items"][0]["topic"] == "local"

        call(c, "news_mark_posted", {"ids": [got["items"][0]["id"]]})
        assert [i["title"] for i in call(c, "news_collect")["items"]] == ["Second", "Third"]
        assert len(call(c, "news_collect", {"include_posted": True})["items"]) == 3

        assert "error" in call(c, "news_feedback", {"title": "Second", "source": "example.com", "signal": "meh"})
        call(c, "news_feedback", {"title": "Second", "source": "example.com", "signal": "less", "note": "too much sport"})
        call(c, "news_set_prefs", {"text": "Three items, no sport."})
        prefs = call(c, "news_prefs")
        assert prefs["stated"] == "Three items, no sport." and prefs["by_source"] == {"example.com": {"more": 0, "less": 1}}

        topic = call(c, "news_add_topic", {"query": "heat pumps"})
        assert any("q=heat+pumps" in u for u in feeds) is False  # nothing fetched until it is collected
        call(c, "news_remove_source", {"source_id": topic["added"]["id"]})
        assert len(call(c, "news_sources")["sources"]) == 1


def test_pulse_wakes_for_a_fresh_batch_and_is_silent_after_one(tmp_path, feeds):
    app, _ = make(tmp_path, auth="none")
    with TestClient(app, base_url=URL) as c:
        assert call(c, "pulse") == {"wake": False, "items": []}  # no sources
        call(c, "news_add_feed", {"url": "https://example.com/feed"})
        woke = call(c, "pulse", {"lane": "news"})
        assert woke["wake"] is True and woke["items"][0]["new_items"] == 3
        assert call(c, "pulse", {"lane": "money"})["wake"] is False
        ids = [i["id"] for i in call(c, "news_collect")["items"]]
        call(c, "news_mark_posted", {"ids": ids[:1]})
        assert call(c, "pulse")["wake"] is False  # a batch just went out


def test_a_failing_source_is_reported_not_fatal(tmp_path, feeds):
    app, store = make(tmp_path, auth="none")
    store.put_doc(OWNER, "news", "sources", [
        {"id": "a", "kind": "feed", "url": "https://example.com/feed", "name": "Good", "topic": ""},
        {"id": "b", "kind": "feed", "url": "https://example.com/gone", "name": "Gone", "topic": ""}])
    with TestClient(app, base_url=URL) as c:
        got = call(c, "news_collect")
    assert len(got["items"]) == 3 and got["failed_sources"] == ["Gone: answered 404"]


# ---------------------------------------------------------------- fetching

@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://localhost:8080/", "http://169.254.169.254/latest",
                                 "http://10.0.0.5/feed", "file:///etc/passwd", "ftp://example.com/x"])
async def test_fetch_refuses_private_and_non_web_addresses(url):
    with pytest.raises(ToolError):
        await net.fetch(url)


def test_a_token_issued_for_another_resource_is_refused(tmp_path):
    app, store = make(tmp_path)
    store.put_token("elsewhere", "access", OWNER, "x", ["lanes"], "https://other.example/mcp", time.time() + 60)
    store.put_token("here", "access", OWNER, "x", ["lanes"], f"{URL}/mcp", time.time() + 60)
    with TestClient(app, base_url=URL) as c:
        assert rpc(c, "tools/list", token="elsewhere").status_code == 401
        assert rpc(c, "tools/list", token="here").status_code == 200


# ---------------------------------------------------------------- groceries
KROGER = {"KROGER_CLIENT_ID": "app-id", "KROGER_CLIENT_SECRET": "app-secret"}


@pytest.fixture
def kroger(monkeypatch):
    """Stand in for the Kroger API; records every call."""
    calls = []

    async def fake(method, path, *, bearer="", basic=None, form=None, body=None):
        calls.append({"method": method, "path": path, "bearer": bearer, "basic": basic, "form": form, "body": body})
        if path == "/connect/oauth2/token":
            assert basic == ("app-id", "app-secret")
            if form["grant_type"] == "authorization_code" and form["code"] != "good-code":
                raise ToolError("the store answered 400")
            if form["grant_type"] == "refresh_token" and form["refresh_token"] != "refresh-1":
                raise ToolError("the store answered 400")
            kind = form["grant_type"]
            return {"access_token": f"tok-{kind}", "refresh_token": "refresh-2" if kind != "client_credentials" else None,
                    "expires_in": 1800}
        if path.startswith("/locations"):
            return {"data": [{"locationId": "70300123", "name": "Main St", "chain": "KROGER",
                              "address": {"addressLine1": "1 Main St", "city": "Springfield"}}]}
        if path.startswith("/products"):
            return {"data": [{"productId": "0001111041700", "upc": "0001111041700", "brand": "Kroger", "description": "2% Milk",
                              "aisleLocations": [{"description": "Dairy"}],
                              "items": [{"size": "1 gal", "price": {"regular": 3.49, "promo": 2.99},
                                         "fulfillment": {"curbside": True, "delivery": False}}]}]}
        if path == "/cart/add":
            return {}
        raise AssertionError(path)
    monkeypatch.setattr(groceries, "_kroger", fake)
    groceries._app_token.clear()
    return calls


def test_the_list_adds_once_removes_and_records_what_was_bought(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[groceries.connector])
    with TestClient(app, base_url=URL) as c:
        first = call(c, "groceries_add", {"items": ["Oat milk", "2 lemons", "eggs x12", "2% milk"]})
        assert first["added"] == ["Oat milk", "lemons", "eggs", "2% milk"]
        again = call(c, "groceries_add", {"items": ["oat  MILK", "3 lemons"]})
        assert again["added"] == [] and again["count"] == 4
        listed = {i["name"]: i for i in call(c, "groceries_items")["items"]}
        assert listed["lemons"]["qty"] == "3" and listed["eggs"]["qty"] == "12" and listed["2% milk"]["qty"] == ""
        gone = call(c, "groceries_remove", {"items": [listed["eggs"]["id"], "bread"]})
        assert gone["removed"] == ["eggs"] and gone["not_on_list"] == ["bread"]
        done = call(c, "groceries_bought", {"items": ["oat milk", "coffee"]})
        assert done["bought"] == ["Oat milk", "coffee"] and done["left_on_list"] == ["lemons", "2% milk"]
        assert call(c, "groceries_bought")["left_on_list"] == []


def test_staples_come_from_repeat_buys_and_wake_the_home_lane_only_when_due(tmp_path):
    app, store = make(tmp_path, auth="none", connectors=[groceries.connector])
    now, day = time.time(), 86400
    store.put_doc(OWNER, "groceries", "history", {
        "coffee": [now - 30 * day, now - 20 * day, now - 10 * day],       # every 10 days, 10 days ago: due
        "olive oil": [now - 65 * day, now - 35 * day, now - 5 * day],     # every 30 days, 5 days ago: not due
        "saffron": [now - 400 * day],                                     # bought once: not a staple
    })
    with TestClient(app, base_url=URL) as c:
        found = {s["name"]: s for s in call(c, "groceries_staples")["staples"]}
        assert set(found) == {"coffee", "olive oil"}
        assert found["coffee"]["due"] and found["coffee"]["usual_gap_days"] == 10 and not found["olive oil"]["due"]
        assert call(c, "pulse", {"lane": "news"}) == {"wake": False, "items": []}
        woke = call(c, "pulse", {"lane": "home"})
        assert woke["wake"] and woke["items"][0]["due"] == ["coffee"]
        assert call(c, "pulse", {"lane": "home"})["wake"] is False          # not again for a few days
        store.put_doc(OWNER, "groceries", "last_nudge", 0)
        call(c, "groceries_add", {"items": ["coffee"]})
        assert call(c, "pulse", {"lane": "home"})["wake"] is False          # already on the list


def test_store_tools_say_so_plainly_when_the_hub_has_no_store_keys(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[groceries.connector])
    with TestClient(app, base_url=URL) as c:
        assert call(c, "groceries_store_status") == {"store_lookup": False, "store": None, "cart_linked": False}
        for name, args in [("groceries_stores", {"zip_code": "90210"}), ("groceries_link_cart", {})]:
            assert "not set up on this hub" in call(c, name, args)["error"]


def test_store_search_needs_a_store_and_reuses_the_app_token(tmp_path, kroger):
    app, _ = make(tmp_path, auth="none", connectors=[groceries.connector], settings=KROGER)
    with TestClient(app, base_url=URL) as c:
        assert "zip_code" in call(c, "groceries_stores", {"zip_code": "9021"})["error"]
        assert "no store chosen" in call(c, "groceries_search", {"term": "milk"})["error"]
        found = call(c, "groceries_stores", {"zip_code": "90210"})["stores"][0]
        assert found == {"location_id": "70300123", "name": "Main St", "chain": "KROGER", "address": "1 Main St, Springfield"}
        call(c, "groceries_set_store", {"location_id": found["location_id"], "name": found["name"]})
        milk = call(c, "groceries_search", {"term": "2% milk & more"})["products"][0]
        assert milk["name"] == "Kroger 2% Milk" and milk["price"] == 2.99 and milk["on_sale"] and milk["pickup"]
    assert [k["path"] for k in kroger].count("/connect/oauth2/token") == 1
    assert "filter.term=2%25%20milk%20%26%20more&filter.locationId=70300123" in kroger[-1]["path"]


def link(c, code="good-code"):
    url = call(c, "groceries_link_cart")["open_this_link"]
    query = parse_qs(urlparse(url).query)
    assert query["redirect_uri"] == [f"{URL}/link/groceries/callback"] and query["scope"] == ["cart.basic:write"]
    return query["state"][0], c.get("/link/groceries/callback", params={"state": query["state"][0], "code": code})


def test_linking_a_cart_is_single_use_and_a_refused_code_links_nothing(tmp_path, kroger):
    app, store = make(tmp_path, connectors=[groceries.connector], settings=KROGER)
    with TestClient(app, base_url=URL) as c:
        token = sign_in(c)["access_token"]
        url = call(c, "groceries_link_cart", token=token)["open_this_link"]
        state = parse_qs(urlparse(url).query)["state"][0]
        assert c.get("/link/groceries/callback", params={"state": "made-up", "code": "good-code"}).status_code == 400
        assert c.get("/login", params={"txn": state}).status_code == 400      # a store state is not a hub sign-in
        bad = c.get("/link/groceries/callback", params={"state": state, "code": "stolen"})
        assert bad.status_code == 502 and store.get_doc(OWNER, "groceries", "cart_token") is None
        assert c.get("/link/groceries/callback", params={"state": state, "code": "good-code"}).status_code == 400

        url = call(c, "groceries_link_cart", token=token)["open_this_link"]
        state = parse_qs(urlparse(url).query)["state"][0]
        ok = c.get("/link/groceries/callback", params={"state": state, "code": "good-code"})
        assert ok.status_code == 200 and "linked" in ok.text
        assert call(c, "groceries_store_status", token=token)["cart_linked"] is True
        assert c.get("/link/groceries/callback", params={"state": state, "code": "good-code"}).status_code == 400


def test_cart_adds_only_after_confirmation_and_refreshes_an_old_sign_in(tmp_path, kroger):
    app, store = make(tmp_path, auth="none", connectors=[groceries.connector], settings=KROGER)
    items = [{"upc": "0001111041700", "quantity": 2, "name": "2% Milk"}]
    with TestClient(app, base_url=URL) as c:
        assert "not linked" in call(c, "groceries_add_to_cart", {"items": items})["error"]
        assert link(c)[1].status_code == 200
        assert "upc" in call(c, "groceries_add_to_cart", {"items": [{"upc": "milk", "quantity": 1}]})["error"]
        assert "quantity" in call(c, "groceries_add_to_cart", {"items": [{"upc": "0001111041700", "quantity": 500}]})["error"]

        tok = store.get_doc(OWNER, "groceries", "cart_token")
        store.put_doc(OWNER, "groceries", "cart_token", {**tok, "refresh": "refresh-1", "expires": time.time() - 5})
        first = call(c, "groceries_add_to_cart", {"items": items})
        assert first["status"] == "needs_confirmation" and first["preview"]["would_add"] == items
        assert not [k for k in kroger if k["path"] == "/cart/add"]
        assert store.get_doc(OWNER, "groceries", "cart_token")["refresh"] == "refresh-2"

        done = call(c, "groceries_add_to_cart", {"items": items, "confirm": first["confirm"]})
        assert done["added"] == items
        sent = [k for k in kroger if k["path"] == "/cart/add"]
        assert len(sent) == 1 and sent[0]["method"] == "PUT" and sent[0]["bearer"] == "tok-refresh_token"
        assert sent[0]["body"] == {"items": [{"upc": "0001111041700", "quantity": 2, "modality": "PICKUP"}]}

        store.put_doc(OWNER, "groceries", "cart_token", {"access": "x", "refresh": "dead", "expires": 0})
        assert "run out" in call(c, "groceries_add_to_cart", {"items": items})["error"]
        assert store.get_doc(OWNER, "groceries", "cart_token") is None


def test_source_settings_come_from_the_environment_without_the_hub_prefix(monkeypatch, tmp_path):
    monkeypatch.setenv("LANES_KROGER_CLIENT_ID", "abc")
    monkeypatch.setenv("LANES_HUB_DATA", str(tmp_path))
    assert Config.from_env().settings == {"KROGER_CLIENT_ID": "abc"}
