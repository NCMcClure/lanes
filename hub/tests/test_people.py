"""Each person chooses their own sources, the /account page, and encryption at rest."""
import base64
import json
import os
import re
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from lanes_hub import cli as hub_cli
from lanes_hub.auth import OWNER, HubAuth
from lanes_hub.config import Config
from lanes_hub.connectors import groceries, news, notes
from lanes_hub.sdk import READ, SEAL_FAILED, AccountLink, Connector, Ctx
from lanes_hub.server import build
from lanes_hub.store import SEALED, SealError, Store
from test_hub import PASSWORD, URL, call, make, new_store, rpc, sign_in, stored

# A small source with every hook the switches have to reach: a tool, a gate, a companion sync and
# an outside account.
ping = Connector("ping", "Ping", about="Says hello back.",
                 schema="create table if not exists pings(user text not null, n integer not null, primary key(user, n));")


@ping.tool(READ, "Say hello.")
async def hello(ctx: Ctx) -> dict:
    return {"hello": ctx.user}


@ping.gate
async def always(ctx: Ctx) -> dict:
    return {"lane": "ping", "reason": "always"}


@ping.companion
async def ping_sync(ctx: Ctx, payload: dict) -> dict:
    ctx.upsert("pings", {"n": int(payload.get("n", 1))}, ("n",))
    return {"ok": True}


async def _connect(ctx: Ctx) -> str:
    return "https://outside.example/authorize?state=abc"


async def _disconnect(ctx: Ctx) -> None:
    ctx.put("linked", False)


@ping.account
async def ping_account(ctx: Ctx) -> AccountLink:
    """The outside sign-in row on /account. PING_OFF stands for a hub whose owner has not set the
    outside service up: the row then explains why instead of offering a link."""
    off = bool(ctx.config.settings.get("PING_OFF"))
    return AccountLink("Ping account", bool(ctx.get("linked")), note="Ping is not set up on this hub." if off else "",
                       connect=None if off else _connect, disconnect=_disconnect)


def tool_names(client, token) -> set[str]:
    r = rpc(client, "tools/list", token=token)
    assert r.status_code == 200, r.text
    return {t["name"] for t in r.json()["result"]["tools"]}


def join(client, store, auth, name):
    store.add_user(name)
    invite = parse_qs(urlparse(auth.invite(name)).query)["invite"][0]
    password = f"{name}'s long password"
    assert client.post("/join", data={"invite": invite, "password": password, "again": password}).status_code == 200
    return sign_in(client, password, user=name)["access_token"]


def account_login(client, user, password) -> str:
    """Sign in at /account; the CSRF value from the page that follows."""
    r = client.post("/account/login", data={"password": password, **({"user": user} if user else {})}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/account", r.text
    return csrf_of(client.get("/account").text)


def csrf_of(text: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', text).group(1)


def audit(store) -> list[dict]:
    return [json.loads(line) for line in (store.data_dir / "audit.jsonl").read_text().splitlines()]


@pytest.fixture
def shared(tmp_path):
    config = Config(public_url=URL, data_dir=tmp_path, mode="multi", connectors=("news", "groceries", "notes", "ping"),
                    default_connectors=("news",))
    store = new_store(tmp_path)
    app = build(config, store, [news.connector, groceries.connector, notes.connector, ping])
    with TestClient(app, base_url=URL) as client:
        auth = HubAuth(store, config)
        tokens = {name: join(client, store, auth, name) for name in ("sam", "alex")}
        yield client, store, tokens


# ---------------------------------------------------------------- choosing sources

def test_a_new_person_has_only_the_default_sources(shared):
    client, store, tokens = shared
    names = tool_names(client, tokens["sam"])
    assert {"pulse", "hub_status", "news_collect"} <= names
    assert not any(n.startswith(("groceries_", "notes_", "ping_")) for n in names)
    status = call(client, "hub_status", token=tokens["sam"])
    assert [s["id"] for s in status["sources"]] == ["news"] and status["account_page"] == f"{URL}/account"


def test_two_people_see_their_own_tools_and_a_switched_off_source_is_refused_and_audited(shared):
    client, store, tokens = shared
    store.set_source("sam", "groceries", True)
    store.set_source("alex", "news", False)
    sam, alex = tool_names(client, tokens["sam"]), tool_names(client, tokens["alex"])
    assert "groceries_add" in sam and "groceries_add" not in alex
    assert "news_collect" in sam and "news_collect" not in alex
    assert call(client, "groceries_add", {"items": ["oat milk"]}, tokens["sam"])["added"] == ["oat milk"]
    refused = call(client, "groceries_items", token=tokens["alex"])
    assert "not switched on Groceries" in refused["error"] and f"{URL}/account" in refused["error"]
    assert "oat milk" not in json.dumps(refused)   # and certainly not sam's list
    assert any(e.get("tool") == "groceries_items" and e.get("outcome") == "switched_off" and e["user"] == "alex"
               for e in audit(store))
    # switching off takes effect on the next call, and keeps the data
    store.set_source("sam", "groceries", False)
    assert "error" in call(client, "groceries_items", token=tokens["sam"])
    store.set_source("sam", "groceries", True)
    assert [i["name"] for i in call(client, "groceries_items", token=tokens["sam"])["items"]] == ["oat milk"]


def test_pulse_companion_sync_and_pairing_follow_each_persons_switches(shared):
    client, store, tokens = shared
    assert call(client, "pulse", {"lane": "ping"}, tokens["sam"]) == {"wake": False, "items": []}
    device = store.add_device("sam", "laptop")
    headers = {"Authorization": f"Bearer {device}"}
    refused = client.post("/companion/v1/ping", json={"n": 1}, headers=headers)
    assert refused.status_code == 403 and refused.json()["switched_off"] and "/account" in refused.json()["error"]
    assert store.run("select count(*) from pings where user=?", ("sam",))[0][0] == 0
    code = store.new_pair_code("sam", "desktop")
    assert client.post("/companion/v1/pair", json={"code": code}).json()["sources"] == []

    store.set_source("sam", "ping", True)
    assert call(client, "pulse", {"lane": "ping"}, tokens["sam"])["wake"] is True
    assert call(client, "pulse", {"lane": "ping"}, tokens["alex"])["wake"] is False
    assert client.post("/companion/v1/ping", json={"n": 1}, headers=headers).status_code == 200
    code = store.new_pair_code("sam", "desktop")
    assert client.post("/companion/v1/pair", json={"code": code}).json()["sources"] == ["ping"]


# ---------------------------------------------------------------- the account page

def test_the_account_page_needs_sign_in_and_says_nothing_before_it(shared):
    client, store, tokens = shared
    for path in ("/account", "/account/forget?source=groceries"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/account/login"
    login = client.get("/account/login")
    assert login.status_code == 200 and "Groceries" not in login.text and "sam" not in login.text
    for path in ("/account/switch", "/account/forget", "/account/link", "/account/unlink", "/account/logout"):
        r = client.post(path, data={"source": "groceries", "on": "1"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/account/login"
    assert store.source_choices("sam") == {}
    # a wrong name and a wrong password get the same answer
    wrong_name = client.post("/account/login", data={"user": "nobody", "password": "sam's long password"})
    wrong_password = client.post("/account/login", data={"user": "sam", "password": "not it at all"})
    assert wrong_name.status_code == wrong_password.status_code == 401
    assert wrong_name.text == wrong_password.text
    assert "account_login_failed" in {e.get("event") for e in audit(store)}


def test_signing_in_sets_a_fresh_strict_cookie_and_a_switch_needs_the_csrf_value(shared):
    client, store, tokens = shared
    client.cookies.set("__Host-lanes_account", "planted-before-sign-in", domain="hub.test", path="/")
    r = client.post("/account/login", data={"user": "sam", "password": "sam's long password"}, follow_redirects=False)
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-lanes_account=") and "planted-before-sign-in" not in cookie
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=1800"):
        assert flag.lower() in cookie.lower()
    page = client.get("/account")
    assert "Signed in as <strong>sam</strong>" in page.text
    assert page.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "Says hello back." in page.text and "Switch on" in page.text
    csrf = csrf_of(page.text)

    assert client.post("/account/switch", data={"source": "groceries", "on": "1"}).status_code == 403
    assert client.post("/account/switch", data={"source": "groceries", "on": "1", "csrf": "x" * 64}).status_code == 403
    foreign = client.post("/account/switch", data={"source": "groceries", "on": "1", "csrf": csrf},
                          headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403 and store.source_choices("sam") == {}

    done = client.post("/account/switch", data={"source": "groceries", "on": "1", "csrf": csrf}, follow_redirects=False)
    assert done.status_code == 303 and store.source_choices("sam") == {"groceries": True}
    assert "Groceries is on" in client.get(done.headers["location"]).text
    assert "groceries_add" in tool_names(client, tokens["sam"])
    assert client.post("/account/switch", data={"source": "nope", "on": "1", "csrf": csrf}).status_code == 400

    # the session is the person's own: alex's sign-in elsewhere does not change it, and sign-out ends it
    assert client.post("/account/logout", data={"csrf": csrf}).status_code == 200
    assert client.get("/account", follow_redirects=False).status_code == 303
    assert client.post("/account/switch", data={"source": "news", "on": "0", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert store.source_choices("sam") == {"groceries": True}


def test_an_outside_account_row_links_and_unlinks_through_the_generic_hook(shared):
    client, store, tokens = shared
    csrf = account_login(client, "sam", "sam's long password")
    assert "Ping account" not in client.get("/account").text   # only shown for a source that is on
    assert client.post("/account/link", data={"source": "ping", "csrf": csrf}).status_code == 400
    store.set_source("sam", "ping", True)
    assert "Ping account</strong>: Not linked" in client.get("/account").text
    r = client.post("/account/link", data={"source": "ping", "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://outside.example/")
    store.put_doc("sam", "ping", "linked", True)
    assert "Ping account</strong>: Linked" in client.get("/account").text
    r = client.post("/account/unlink", data={"source": "ping", "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and store.get_doc("sam", "ping", "linked") is False


def test_deleting_one_sources_data_leaves_the_others_and_asks_first(shared):
    client, store, tokens = shared
    for c in ("groceries", "notes", "ping"):
        store.set_source("sam", c, True)
    sam = tokens["sam"]
    call(client, "groceries_add", {"items": ["eggs"]}, sam)
    call(client, "news_set_prefs", {"text": "more science"}, sam)
    device = store.add_device("sam", "laptop")
    client.post("/companion/v1/notes", headers={"Authorization": f"Bearer {device}"}, json={
        "action": "upload", "files": [{"path": "Boiler.md", "text": "The boiler was serviced.", "mtime": 1, "sha": "a"}]})
    client.post("/companion/v1/ping", headers={"Authorization": f"Bearer {device}"}, json={"n": 3})
    store.put_doc("alex", "groceries", "list", [{"id": "g1", "name": "alex's eggs"}])
    csrf = account_login(client, "sam", "sam's long password")

    ask = client.get("/account/forget?source=notes")
    assert "cannot be undone" in ask.text and "still switched on" in ask.text
    client.post("/account/forget", data={"source": "notes", "csrf": csrf})   # no confirm=yes: nothing happens
    assert call(client, "notes_search", {"query": "boiler"}, sam)["results"]
    assert client.post("/account/forget", data={"source": "notes", "confirm": "yes"}).status_code == 403
    client.post("/account/forget", data={"source": "notes", "csrf": csrf, "confirm": "yes"})
    assert call(client, "notes_search", {"query": "boiler"}, sam).get("results", []) == []
    assert store.run("select count(*) from notes where user=?", ("sam",))[0][0] == 0

    client.post("/account/forget", data={"source": "ping", "csrf": csrf, "confirm": "yes"})
    assert store.run("select count(*) from pings where user=?", ("sam",))[0][0] == 0
    client.post("/account/forget", data={"source": "groceries", "csrf": csrf, "confirm": "yes"})
    assert call(client, "groceries_items", token=sam)["items"] == []
    assert call(client, "news_prefs", token=sam)["stated"] == "more science"          # other sources untouched
    assert store.get_doc("alex", "groceries", "list")[0]["name"] == "alex's eggs"    # other people untouched
    assert store.source_choices("sam")["groceries"] is True                          # still switched on
    assert {e.get("source") for e in audit(store) if e.get("event") == "source_data_deleted"} == {"notes", "ping", "groceries"}


def test_the_host_can_view_and_switch_someones_sources(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LANES_HUB_DATA", str(tmp_path))
    monkeypatch.setenv("LANES_HUB_URL", URL)
    monkeypatch.setenv("LANES_HUB_MODE", "multi")
    monkeypatch.setenv("LANES_HUB_CONNECTORS", "news,groceries,notes")
    new_store(tmp_path).add_user("sam")
    assert hub_cli.main(["user", "sources", "sam"]) == 0
    assert capsys.readouterr().out.splitlines() == ["news: on (the default)", "groceries: off (the default)", "notes: off (the default)"]
    assert hub_cli.main(["user", "sources", "sam", "--on", "groceries,notes", "--off", "news"]) == 0
    assert capsys.readouterr().out.splitlines() == ["news: off", "groceries: on", "notes: on"]
    assert hub_cli.main(["user", "sources", "sam", "--on", "racing"]) == 1
    assert "does not offer racing" in capsys.readouterr().err
    assert hub_cli.main(["user", "sources", "nobody"]) == 1
    monkeypatch.setenv("LANES_HUB_DEFAULT_CONNECTORS", "news,racing")
    with pytest.raises(SystemExit, match="does not offer"):
        Config.from_env()
    monkeypatch.setenv("LANES_HUB_DEFAULT_CONNECTORS", "")
    assert Config.from_env().default_connectors == ()
    monkeypatch.delenv("LANES_HUB_DEFAULT_CONNECTORS")
    assert Config.from_env().default_connectors == ("news",)
    monkeypatch.setenv("LANES_HUB_MODE", "single")
    assert hub_cli.main(["user", "sources", "sam"]) == 0 and "every source it offers" in capsys.readouterr().out


def test_a_single_owner_hub_is_unchanged_and_its_account_page_links_an_outside_account(tmp_path, monkeypatch):
    app, store = make(tmp_path, connectors=[news.connector, groceries.connector, ping])
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        names = tool_names(client, token)
        assert {"news_collect", "groceries_add", "ping_hello", "pulse", "hub_status"} <= names
        assert call(client, "pulse", {"lane": "ping"}, token)["wake"] is True
        csrf = account_login(client, None, PASSWORD)
        page = client.get("/account").text
        assert "Signed in as <strong>owner</strong>" in page and "Switch off" not in page and "Switch on" not in page
        assert "Ping account</strong>: Not linked" in page
        assert client.post("/account/switch", data={"source": "news", "on": "0", "csrf": csrf}).status_code == 400
        assert client.post("/account/link", data={"source": "groceries", "csrf": csrf}).status_code == 400   # no outside sign-in
        r = client.post("/account/link", data={"source": "ping", "csrf": csrf}, follow_redirects=False)
        target = urlparse(r.headers["location"])
        assert r.status_code == 303 and target.netloc == "outside.example" and parse_qs(target.query)["state"]
        store.put_doc(OWNER, "ping", "linked", True)
        assert "Ping account</strong>: Linked" in client.get("/account").text
        client.post("/account/unlink", data={"source": "ping", "csrf": csrf})
        assert store.get_doc(OWNER, "ping", "linked") is False
        assert "Ping account</strong>: Not linked" in client.get("/account").text
    app = build(Config(public_url=URL, data_dir=tmp_path, settings={"PING_OFF": "1"}), store, [ping])   # not set up this time
    with TestClient(app, base_url=URL) as client:
        csrf = account_login(client, None, PASSWORD)
        assert "Ping is not set up on this hub." in client.get("/account").text
        r = client.post("/account/link", data={"source": "ping", "csrf": csrf}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].endswith("/account")     # nothing to link to


# ---------------------------------------------------------------- encryption at rest

def test_tokens_documents_and_queued_work_are_not_kept_in_the_clear(tmp_path):
    app, store = make(tmp_path, connectors=[groceries.connector, notes.connector])
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        call(client, "groceries_add", {"items": ["unicorn-milk-4417"]}, token)
        call(client, "groceries_set_usual", {"item": "unicorn-milk-4417", "usual": "usual-brand-9931"}, token)
        store.put_doc(OWNER, "ping", "linked", {"access": "outside-access-token-7713"})
        store.queue_op(OWNER, "notes", {"kind": "capture", "text": "secret-capture-5521"})
        raw = stored(store)
        for secret in (b"unicorn-milk-4417", b"usual-brand-9931", b"outside-access-token-7713", b"secret-capture-5521"):
            assert secret not in raw
        assert all(v.startswith(SEALED) for (v,) in store.run("select value from docs"))
        assert call(client, "groceries_items", token=token)["items"][0]["name"] == "unicorn-milk-4417"
        assert store.pending_ops(OWNER, "notes")[0]["text"] == "secret-capture-5521"
        assert b"unicorn-milk-4417" not in (tmp_path / "audit.jsonl").read_bytes()


def test_a_sealed_value_moved_to_another_person_or_key_will_not_open(tmp_path):
    app, store = make(tmp_path, connectors=[groceries.connector])
    store.add_user("sam")
    store.put_doc(OWNER, "groceries", "list", [{"id": "g1", "name": "owner's item"}])
    store.put_doc("sam", "groceries", "list", [])
    store.put_doc(OWNER, "groceries", "usual", {"oat milk": "x"})
    value = store.run("select value from docs where user=? and key='list'", (OWNER,))[0][0]
    store.run("update docs set value=? where user='sam' and key='list'", (value,))
    with pytest.raises(SealError):
        store.get_doc("sam", "groceries", "list")
    store.run("update docs set value=? where user=? and key='usual'", (value, OWNER))
    with pytest.raises(SealError):
        store.get_doc(OWNER, "groceries", "usual")
    with pytest.raises(SealError):   # and another source's field
        store.open(store.seal("x", OWNER, "groceries", "a"), OWNER, "notes", "a")
    ctx = Ctx(user=OWNER, connector="groceries", store=store, config=Config())
    assert ctx.open(ctx.seal("hello", "column"), "column") == "hello" and ctx.open("old plain", "column") == "old plain"
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        assert call(client, "groceries_set_usual", {"item": "oat milk", "usual": "y"}, token) == {"error": SEAL_FAILED}


def test_the_wrong_or_a_missing_key_stops_the_hub_with_a_plain_message(tmp_path, monkeypatch):
    store = new_store(tmp_path)
    store.put_doc(OWNER, "news", "prefs", "kept")
    with pytest.raises(SystemExit, match="not the one this database was encrypted with"):
        Store(tmp_path, os.environ.get("LANES_HUB_DATABASE_URL", ""), key=os.urandom(32))
    monkeypatch.setenv("LANES_HUB_KEY", base64.b64encode(os.urandom(32)).decode())
    with pytest.raises(SystemExit, match="not the one this database was encrypted with"):
        new_store(tmp_path)
    monkeypatch.setenv("LANES_HUB_KEY", "too short")
    with pytest.raises(SystemExit, match="32 random bytes"):
        new_store(tmp_path)
    monkeypatch.delenv("LANES_HUB_KEY")
    key = (tmp_path / "hub.key").read_text()
    (tmp_path / "hub.key").unlink()
    if store.dialect == "sqlite":
        with pytest.raises(SystemExit, match="holds encrypted values"):
            new_store(tmp_path)
    else:   # Postgres: the same database reached from a folder with no key in it
        with pytest.raises(SystemExit, match="holds encrypted values"):
            new_store(tmp_path / "elsewhere")
    assert not (tmp_path / "hub.key").exists()   # no new key was made over the old data
    monkeypatch.setenv("LANES_HUB_KEY", key.strip())
    assert new_store(tmp_path).get_doc(OWNER, "news", "prefs") == "kept"


def test_values_written_before_encryption_are_read_and_lanes_hub_encrypt_seals_them(tmp_path, monkeypatch, capsys):
    store = new_store(tmp_path)
    store.run("insert into docs values(?,?,?,?)", (OWNER, "groceries", "list", json.dumps([{"name": "legacy-oats-3141"}])))
    store.run("insert into ops(user, connector, op, created) values(?,?,?,?)",
              (OWNER, "notes", json.dumps({"text": "legacy-capture-2718"}), 1.0))
    assert store.get_doc(OWNER, "groceries", "list") == [{"name": "legacy-oats-3141"}]
    assert store.pending_ops(OWNER, "notes")[0]["text"] == "legacy-capture-2718"
    store.close()

    monkeypatch.setenv("LANES_HUB_DATA", str(tmp_path))
    monkeypatch.setenv("LANES_HUB_URL", URL)
    assert hub_cli.main(["encrypt"]) == 0
    assert "Encrypted 2 stored values" in capsys.readouterr().out
    store = new_store(tmp_path)
    raw = stored(store)
    assert b"legacy-oats-3141" not in raw and b"legacy-capture-2718" not in raw
    assert store.get_doc(OWNER, "groceries", "list") == [{"name": "legacy-oats-3141"}]
    assert store.pending_ops(OWNER, "notes")[0]["text"] == "legacy-capture-2718"
    assert hub_cli.main(["encrypt"]) == 0 and "Encrypted 0 stored values" in capsys.readouterr().out


def test_without_a_key_or_anywhere_to_write_one_the_hub_will_not_start(tmp_path, monkeypatch, capsys):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    monkeypatch.setenv("LANES_HUB_KEY_FILE", str(locked / "hub.key"))
    try:
        with pytest.raises(SystemExit, match="could not create one") as stop:
            new_store(tmp_path / "data")
        assert "LANES_HUB_KEY" in str(stop.value)
    finally:
        locked.chmod(0o700)
    # a key from the environment needs no file at all
    monkeypatch.delenv("LANES_HUB_KEY_FILE")
    monkeypatch.setenv("LANES_HUB_KEY", base64.b64encode(os.urandom(32)).decode())
    new_store(tmp_path / "data").put_doc(OWNER, "news", "prefs", "x")
    assert not (tmp_path / "data" / "hub.key").exists()
    assert hub_cli.main(["key", "new"]) == 0
    assert len(base64.b64decode(capsys.readouterr().out.strip())) == 32


def test_a_key_file_is_made_private_on_first_start(tmp_path):
    new_store(tmp_path)
    assert (tmp_path / "hub.key").stat().st_mode & 0o777 == 0o600
