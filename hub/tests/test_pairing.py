"""Pairing a companion with a one-time link, and the companion's local API for the desktop app.

The hub runs in-process; the companion's API runs on a real loopback socket, so the Host, token
and origin checks are exercised the way the app will meet them."""
import http.client
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
import tomllib
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "companion"))

from lanes_companion import api as c_api  # noqa: E402
from lanes_companion import cli as c_cli  # noqa: E402
from lanes_companion import history as c_history  # noqa: E402
from lanes_companion.config import TEMPLATE, SettingsError, dumps, read_settings, write_settings  # noqa: E402

from lanes_hub import cli as hub_cli  # noqa: E402
from lanes_hub.auth import OWNER  # noqa: E402
from lanes_hub.config import Config  # noqa: E402
from lanes_hub.connectors import history, notes  # noqa: E402
from lanes_hub.server import build  # noqa: E402
from test_companion import Wire, chrome_db  # noqa: E402
from test_hub import URL, call, make, new_store, stored  # noqa: E402


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "ACK_WAIT", 0)
    app, store = make(tmp_path / "hub", auth="none", connectors=[notes.connector, history.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store


def exchange(client, code):
    return client.post("/companion/v1/pair", json={"code": code})


# ---------------------------------------------------------------- pairing on the hub

def test_a_pairing_code_works_once_and_a_used_or_expired_one_gets_the_same_refusal(hub):
    client, store = hub
    code = store.new_pair_code(OWNER, "laptop")
    assert store.devices(OWNER) == [] and store.pending_pairs(OWNER)[0][0] == "laptop"   # no token exists before pairing
    assert code not in stored(store).decode("latin1")

    first = exchange(client, code)
    assert first.status_code == 200
    got = first.json()
    assert got["device"] == "laptop" and got["user"] == OWNER and got["sources"] == ["notes", "history"]
    assert got["token"].startswith("lanes_dev_") and store.get_token(got["token"], "device")["client_id"] == "laptop"
    assert store.devices(OWNER) == ["laptop"] and store.pending_pairs(OWNER) == []

    again = exchange(client, code)
    expired = exchange(client, store.new_pair_code(OWNER, "desktop", ttl=-1))
    made_up = exchange(client, "x" * 32)
    assert again.status_code == expired.status_code == made_up.status_code == 400
    assert again.json() == expired.json() == made_up.json() and "expired or was already used" in again.json()["error"]
    assert exchange(client, None).json() == again.json()   # a malformed body says nothing different either


def test_a_new_link_replaces_the_old_one_and_removing_the_device_kills_both_link_and_token(hub):
    client, store = hub
    old = store.new_pair_code(OWNER, "laptop")
    new = store.new_pair_code(OWNER, "laptop")
    assert exchange(client, old).status_code == 400
    token = exchange(client, new).json()["token"]
    wire = Wire(client, token)
    assert wire.post("notes", {"action": "hello"}) == {"ops": []}   # a paired device can sync

    pending = store.new_pair_code(OWNER, "laptop")   # re-pairing replaces the token at exchange time
    assert store.remove_device(OWNER, "laptop")
    assert client.post("/companion/v1/notes", json={"action": "hello"},
                       headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert exchange(client, pending).status_code == 400
    assert not store.remove_device(OWNER, "laptop")


def test_repeated_wrong_codes_are_locked_out_even_when_the_right_one_follows(hub):
    client, store = hub
    good = store.new_pair_code(OWNER, "laptop")
    for _ in range(5):
        assert exchange(client, f"guess-{_}-" + "y" * 24).status_code == 400
    locked = exchange(client, good)
    assert locked.status_code == 429 and "15 minutes" in locked.json()["error"]
    assert store.pending_pairs(OWNER)   # the locked-out attempt did not burn the real code


def test_a_clicked_link_shows_a_page_that_says_to_paste_it(hub):
    client, _ = hub
    page = client.get("/pair")
    assert page.status_code == 200 and "paste it" in page.text and "Lanes app" in page.text


def test_shared_mode_pairs_to_the_right_person_and_the_cli_shows_no_token(tmp_path, monkeypatch, capsys):
    data = tmp_path / "hub"
    monkeypatch.setenv("LANES_HUB_DATA", str(data))
    monkeypatch.setenv("LANES_HUB_URL", URL)
    monkeypatch.setenv("LANES_HUB_MODE", "multi")
    store = new_store(data)
    store.add_user("sam")
    store.add_user("alex")
    assert hub_cli.main(["device", "pair", "laptop", "--user", "sam"]) == 0
    printed = capsys.readouterr().out
    assert "lanes_dev_" not in printed
    link = re.search(r"https://\S+", printed).group(0)
    hub_url, code = c_api.parse_link(f"Here you go:\n{link}\n")
    assert hub_url == URL

    assert hub_cli.main(["device", "list", "--user", "sam"]) == 0
    assert "laptop (waiting to be paired" in capsys.readouterr().out
    assert hub_cli.main(["device", "add", "desktop", "--user", "alex"]) == 0
    both = capsys.readouterr().out
    assert "lanes_dev_" in both and f"{URL}/pair#" in both

    app = build(Config(public_url=URL, data_dir=data, mode="multi"), store, [notes.connector])
    with TestClient(app, base_url=URL) as client:
        got = exchange(client, code).json()
        assert got["user"] == "sam" and got["device"] == "laptop" and got["sources"] == ["notes"]
        assert store.devices("sam") == ["laptop"] and store.devices("alex") == ["desktop"]
        # a code for someone removed in the meantime is refused like any other
        late = store.new_pair_code("alex", "tablet")
        assert store.remove_user("alex")
        assert exchange(client, late).status_code == 400


# ---------------------------------------------------------------- the companion's settings file

def uncommented_template() -> str:
    """The companion's template with every optional section switched on, as a person would."""
    return re.sub(r"(?m)^# (\[|[a-z_]+ = )", r"\1", TEMPLATE)


def test_the_toml_writer_round_trips_the_template_and_a_filing_table():
    for text in (TEMPLATE, uncommented_template()):
        data = tomllib.loads(text)
        assert tomllib.loads(dumps(data)) == data
    full = tomllib.loads(uncommented_template())
    assert full["notes"]["filing"]["check"] == ["python3", "scripts/check.py"] and full["racing"]["browser"] == "firefox"
    odd = {"hub": {"url": "https://hub.example.com", "token": 'quote " back \\ tab \t newline \n bell \x07 del \x7f'},
           "notes": {"exclude": [], "filing": {"check_ok_up_to": 0, "write_under": ["a b", "ü"]}, "allow_additions": False},
           "key with space": {"x.y": 1.5}}
    assert tomllib.loads(dumps(odd)) == odd
    with pytest.raises(SettingsError):
        dumps({"hub": {"when": datetime(2026, 1, 1)}})
    with pytest.raises(SettingsError):
        dumps({"hub": {"nested": [{"a": 1}]}})


def test_a_write_that_cannot_be_read_back_leaves_the_file_alone(tmp_path):
    write_settings({"hub": {"url": "https://hub.example.com"}}, tmp_path)
    assert stat.S_IMODE((tmp_path / "config.toml").stat().st_mode) == 0o600
    before = (tmp_path / "config.toml").read_text()
    with pytest.raises(SettingsError):
        write_settings({"hub": {"url": float("nan")}}, tmp_path)
    assert (tmp_path / "config.toml").read_text() == before and not list(tmp_path.glob("*.tmp"))


# ---------------------------------------------------------------- the companion's local API

class Local:
    """The companion's local API on a real loopback port, talking to the in-process hub."""

    def __init__(self, home, client):
        self.calls = []

        def post(url, payload):
            self.calls.append(url)
            assert url.startswith(URL)
            r = client.post(urlsplit(url).path, json=payload)
            return r.status_code, r.json()

        self.runner = c_cli.Runner(home, make_hub=lambda url, token: Wire(client, token))
        self.runner.reload()
        self.api = c_api.Api(home, self.runner, post=post)
        self.server = c_api.make_server(self.api, 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def request(self, method, path, body=None, token=True, host=None, origin=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Host": host or f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {self.api.token if token is True else token}"
        if origin:
            headers["Origin"] = origin
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        return r.status, (json.loads(raw) if raw else None), dict(r.getheaders()), raw

    def __call__(self, method, path, body=None):
        status, reply, _, raw = self.request(method, path, body)
        assert self.api.token.encode() not in raw
        return status, reply


@pytest.fixture
def local(hub, tmp_path, monkeypatch):
    monkeypatch.setattr(c_cli, "listen", lambda *a, **k: None)   # live listeners have their own tests
    client, store = hub
    home = tmp_path / "companion"
    home.mkdir()
    app = Local(home, client)
    yield app, client, store, home
    app.server.shutdown()
    app.server.server_close()


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    for rel, text in {"Home/Heat pumps.md": "Heat pumps move heat.\n", "Recipes/Lemon pasta.md": "Lemons.\n",
                      "Private/Diary.md": "Secret heat pump plans.\n", "Journal/2026-01-01.md": "Excluded too.\n"}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


def test_the_local_api_refuses_a_missing_or_wrong_token_a_foreign_host_and_a_foreign_origin(local, monkeypatch):
    app = local[0]
    assert app.request("GET", "/v1/status", token=False)[0] == 401
    assert app.request("GET", "/v1/status", token="nope")[0] == 401
    assert app.request("GET", "/v1/status", host=f"rebind.example.com:{app.port}")[0] == 403
    assert app.request("GET", "/v1/status", host="127.0.0.1:1")[0] == 403
    status, reply, headers, _ = app.request("GET", "/v1/status", origin="https://evil.example.com")
    assert status == 403 and "Access-Control-Allow-Origin" not in headers
    assert app.request("GET", "/v1/status", host=f"localhost:{app.port}")[0] == 200

    status, _, headers, _ = app.request("GET", "/v1/status", origin="tauri://localhost")
    assert status == 200 and headers["Access-Control-Allow-Origin"] == "tauri://localhost"
    status, _, headers, _ = app.request("OPTIONS", "/v1/status", token=False, origin="http://tauri.localhost")
    assert status == 204 and "Authorization" in headers["Access-Control-Allow-Headers"]
    assert app.request("GET", "/v1/status", origin="http://localhost:1420")[0] == 403
    monkeypatch.setenv("LANES_COMPANION_DEV", "1")
    assert app.request("GET", "/v1/status", origin="http://localhost:1420")[0] == 200
    assert app("GET", "/v1/nowhere")[0] == 404 and app("DELETE", "/v1/status")[0] in (404, 405, 501)


def test_pairing_through_the_local_api_then_syncing_notes_and_unpairing(local, vault):
    app, client, store, home = local
    status, reply = app("GET", "/v1/status")
    assert reply["paired"] is False and reply["hub"] is None and [s["id"] for s in reply["sources"]] == list(c_cli.SOURCES)
    assert app("POST", "/v1/sync", {"source": None})[0] == 409

    assert app("POST", "/v1/pair", {"link": "hello there"})[0] == 400
    assert app("POST", "/v1/pair", {"link": f"http://hub.example.net/pair#{'a' * 32}"})[1]["field"] == "link"   # no https
    code = store.new_pair_code(OWNER, "laptop")
    status, reply = app("POST", "/v1/pair", {"link": f"  {URL}/pair#{code}\n"})
    assert status == 200, reply
    assert reply == {"paired": True, "hub": URL, "device": "laptop", "user": OWNER, "offered": ["notes", "history"]}
    assert app.calls == [f"{URL}/companion/v1/pair"]
    path = home / "config.toml"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and read_settings(home)["hub"]["token"].startswith("lanes_dev_")
    token = read_settings(home)["hub"]["token"]
    status, reply = app("GET", "/v1/status")
    assert reply["paired"] and reply["device"] == "laptop" and token not in json.dumps(reply)
    status, again = app("POST", "/v1/pair", {"link": f"lanes://pair?hub={URL}&code={code}"})
    assert status == 400 and "already used" in again["error"]

    cards = {c["id"]: c for c in app("GET", "/v1/sources")[1]["sources"]}
    assert cards["notes"]["offered"] is True and cards["media"]["offered"] is False and cards["notes"]["on"] is False
    assert app("PUT", "/v1/sources/notes", {"on": True})[1]["field"] == "path"
    status, card = app("PUT", "/v1/sources/notes", {"on": True, "settings": {"path": str(vault)}})
    assert status == 200 and card["on"] and card["settings"]["exclude"] == ["Private/**", "Journal/**"]
    status, reply = app("POST", "/v1/sync", {"source": "notes"})
    assert status == 200 and reply["ok"] and reply["sources"][0]["counts"]["sent"] == 2
    assert [r["path"] for r in call(client, "notes_search", {"query": "heat"})["results"]] == ["Home/Heat pumps.md"]
    assert app("POST", "/v1/sync", {"source": "history"})[0] == 400   # switched off
    assert any("notes: notes 2" in line["text"] for line in app("GET", "/v1/log?after=0")[1]["lines"])

    assert app("POST", "/v1/unpair", {}) == (200, {"paired": False})
    assert "token" not in read_settings(home)["hub"] and app.runner.config is None
    assert app("GET", "/v1/status")[1]["paired"] is False


def test_settings_round_trip_keeps_other_sources_and_masks_secrets(local, vault):
    app, _, _, home = local
    start = tomllib.loads(uncommented_template())
    start["media"]["seerr_key"] = "media-secret-key"
    start["racing"]["cookie"] = "session=racing-secret"
    write_settings(start, home)

    cards = {c["id"]: c for c in app("GET", "/v1/sources")[1]["sources"]}
    assert cards["media"]["settings"]["seerr_key"] == c_api.MASK and cards["media"]["settings"]["tautulli_key"] == ""
    assert cards["racing"]["settings"]["cookie"] == c_api.MASK and cards["racing"]["experimental"] is True
    assert cards["finance"]["extras"][0]["package"] == "finance" and isinstance(cards["finance"]["extras"][0]["installed"], bool)
    raw = json.dumps(cards)
    assert "media-secret-key" not in raw and "racing-secret" not in raw

    status, card = app("PUT", "/v1/sources/notes", {"settings": {"path": str(vault), "exclude": ["Private/**"],
                                                                 "filing": {"captures": "by-subject", "check_ok_up_to": 1}}})
    assert status == 200 and card["settings"]["filing"]["captures"] == "by-subject"
    status, card = app("PUT", "/v1/sources/media", {"settings": {"seerr_key": c_api.MASK, "seerr_url": "http://media.example.net:5055"}})
    assert status == 200 and card["settings"]["seerr_key"] == c_api.MASK
    now = read_settings(home)
    assert now["media"]["seerr_key"] == "media-secret-key" and now["media"]["seerr_url"] == "http://media.example.net:5055"
    assert now["racing"] == start["racing"] and now["finance"] == start["finance"] and now["history"] == start["history"]
    assert now["notes"]["filing"]["check"] == ["python3", "scripts/check.py"] and now["notes"]["exclude"] == ["Private/**"]

    assert app("PUT", "/v1/sources/media", {"on": False})[1]["on"] is False
    assert read_settings(home)["media"]["seerr_key"] == "media-secret-key"   # off keeps the settings
    assert app("PUT", "/v1/sources/media", {"on": True})[1]["on"] is True
    for bad, field in [({"settings": {"seerr_url": "localhost"}}, "seerr_url"),
                       ({"settings": {"nonsense": 1}}, "nonsense")]:
        status, reply = app("PUT", "/v1/sources/media", bad)
        assert status == 400 and reply["field"] == field
    assert app("PUT", "/v1/sources/notes", {"settings": {"path": str(vault / "nope")}})[1]["field"] == "path"
    assert app("PUT", "/v1/sources/notes", {"settings": {"allow_additions": "yes"}})[1]["field"] == "allow_additions"
    assert app("PUT", "/v1/sources/history", {"settings": {"browsers": ["netscape"]}})[1]["field"] == "browsers"
    assert app("PUT", "/v1/sources/history", {"settings": {"first_sync_days": True}})[1]["field"] == "first_sync_days"
    assert app("PUT", "/v1/sources/nothing", {})[0] == 404
    assert read_settings(home)["media"]["seerr_url"] == "http://media.example.net:5055"   # refused changes wrote nothing


def test_preview_shows_what_would_leave_with_excludes_applied(local, vault, tmp_path, monkeypatch):
    app, _, _, home = local
    assert app("GET", "/v1/preview/notes")[1]["field"] == "path"
    write_settings({"notes": {"path": str(vault), "exclude": ["Private/**", "Journal/**"]},
                    "history": {"browsers": ["chrome"], "exclude_sites": ["mybank.com"], "keep_query_for": []}}, home)
    status, reply = app("GET", "/v1/preview/notes")
    assert status == 200 and reply == {"source": "notes", "count": 2, "excluded": 2,
                                       "sample": ["Home/Heat pumps.md", "Recipes/Lemon pasta.md"]}

    now, db = time.time(), tmp_path / "History"
    chrome_db(db, [(now - 600, "https://www.example.com/guide?session=SECRET", "Guide"),
                   (now - 300, "https://mybank.com/accounts", "Bank")])
    monkeypatch.setattr(c_history, "profiles", lambda browsers: [("chrome:Default", db, "chromium")] if browsers == ["chrome"] else [])
    status, reply = app("GET", "/v1/preview/history")
    assert status == 200 and reply["count"] == 1 and reply["dropped"] == 1 and reply["browsers"] == ["chrome:Default"]
    assert reply["sample"][0]["url"] == "https://www.example.com/guide" and "SECRET" not in json.dumps(reply)
    assert app("GET", "/v1/preview/media")[0] == 404


def test_serve_ui_prints_one_line_of_json_and_logs_elsewhere(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LANES_COMPANION_HOME", str(tmp_path / "home"))
    started = {}

    def fake_serve_forever(self):
        started["port"] = self.server_address[1]
        c_cli.log("hello from the loop")
        raise KeyboardInterrupt

    monkeypatch.setattr(c_api.ThreadingHTTPServer, "serve_forever", fake_serve_forever)
    try:
        assert c_cli.main(["serve-ui"]) == 0
    finally:
        monkeypatch.setattr(c_cli, "_log_to_stderr", False)
    out, err = capsys.readouterr()
    line = json.loads(out)
    assert out.count("\n") == 1 and line["port"] == started["port"] and len(line["token"]) > 30
    assert "hello from the loop" in err and os.stat(tmp_path / "home").st_mode & 0o077 == 0


# ---------------------------------------------------------------- what the desktop app reads (status, errors, labels)

COMPANION_DIR = Path(__file__).resolve().parents[2] / "companion"


def run_companion(args, home, stdin, env_extra=None):
    env = {**os.environ, "PYTHONPATH": str(COMPANION_DIR), "LANES_COMPANION_HOME": str(home), **(env_extra or {})}
    return subprocess.Popen([sys.executable, *args], stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)


def ask(port, token, method, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body="{}" if method == "POST" else None,
                 headers={"Authorization": f"Bearer {token}"} if token else {})
    r = conn.getresponse()
    r.read()
    conn.close()
    return r.status


@pytest.mark.parametrize("entry", [["-m", "lanes_companion.cli", "serve-ui"], ["-m", "lanes_companion", "serve-ui"]])
def test_serve_ui_started_as_a_module_prints_one_line_on_stdout_and_ends_when_stdin_closes(tmp_path, entry):
    proc = run_companion(entry, tmp_path / "home", subprocess.PIPE)
    try:
        info = json.loads(proc.stdout.readline())
        assert ask(info["port"], None, "GET", "/v1/status") == 401
        assert ask(info["port"], info["token"], "POST", "/v1/unpair") == 200   # writes a log line
        proc.stdin.close()
        out, err = proc.communicate(timeout=20)
    finally:
        proc.kill()
    assert proc.returncode == 0
    assert out == "", "nothing but the first line may reach stdout"
    assert "unpaired" in err   # the log went to stderr, whichever way the module was started


def test_serve_ui_with_stay_ignores_a_closed_stdin(tmp_path):
    proc = run_companion(["-m", "lanes_companion", "serve-ui", "--stay"], tmp_path / "home", subprocess.DEVNULL)
    try:
        info = json.loads(proc.stdout.readline())
        time.sleep(1.5)
        assert proc.poll() is None and ask(info["port"], info["token"], "GET", "/v1/status") == 200
    finally:
        proc.kill()
        proc.communicate()


def test_status_says_when_a_source_last_worked_and_how_the_hub_answered(local, vault, monkeypatch):
    app, client, store, home = local
    status = app("GET", "/v1/status")[1]
    assert status["hub_state"] == "not_paired" and status["hub_checked"] is None
    assert all(s["last_ok"] is None for s in status["sources"])

    code = store.new_pair_code(OWNER, "laptop")
    assert app("POST", "/v1/pair", {"link": f"{URL}/pair#{code}"})[0] == 200
    status = app("GET", "/v1/status")[1]
    assert status["hub_state"] == "ok" and status["hub_checked"] > 0
    app("PUT", "/v1/sources/notes", {"on": True, "settings": {"path": str(vault)}})
    reply = app("POST", "/v1/sync", {"source": "notes"})[1]
    first = reply["sources"][0]
    assert first["ok"] and first["last_ok"] == first["last_sync"] and "last_ok" not in first["counts"] and "detail" not in first["counts"]

    real = app.runner.make_hub
    outcomes = iter([("unreachable", "could not reach the hub ([Errno 111] Connection refused)"),
                     ("unknown_device", "the hub does not know this computer's token"), ("source_off", "x"), ("unknown", "x")])

    class Down:
        def post(self, source, payload):
            kind, text = next(outcomes)
            raise c_cli.HubError(text, kind)

    wanted = {"unreachable": "unreachable", "unknown_device": "unknown_device", "source_off": "ok", "unknown": "unknown"}
    app.runner.make_hub = lambda url, token: Down()
    for kind in wanted:
        time.sleep(0.01)
        reply = app("POST", "/v1/sync", {"source": "notes"})[1]
        mine = reply["sources"][0]
        status = app("GET", "/v1/status")[1]
        assert status["hub_state"] == wanted[kind], kind
        assert mine["ok"] is False and mine["last_ok"] == first["last_ok"] and mine["last_sync"] > first["last_sync"]
        assert not re.search(r"Error|Errno|Traceback|\[|\]", mine["error"]), mine["error"]
    app.runner.make_hub = real
    assert c_cli.State(home).data["notes"]["last_ok"] == first["last_ok"]   # persisted across a restart
    assert app("POST", "/v1/unpair", {})[0] == 200
    assert app("GET", "/v1/status")[1]["hub_state"] == "not_paired"


def test_sync_errors_are_plain_sentences_and_the_detail_goes_to_the_log(tmp_path, monkeypatch):
    state, config = c_cli.State(tmp_path), c_cli.Config(url="https://hub.example.net", token="t", notes={}, home=tmp_path)
    logged = []
    monkeypatch.setattr(c_cli, "log", logged.append)
    monkeypatch.setattr(c_cli, "SOURCES", {"notes": (None, 60)})

    def fails_with(error):
        monkeypatch.setitem(c_cli.SOURCES, "notes", (lambda hub, settings, log: (_ for _ in ()).throw(error), 60))
        c_cli.sync_once(config, state, hub=object())
        return state.data["notes"]["error"]

    said = {
        "unreachable": fails_with(c_cli.HubError("could not reach the hub ([Errno 111] refused)", "unreachable")),
        "device": fails_with(c_cli.HubError("the hub does not know this computer's token", "unknown_device")),
        "folder": fails_with(SystemExit("The notes folder /secret/path does not exist.")),
        "missing": fails_with(ModuleNotFoundError("No module named 'numpy'")),
        "other": fails_with(KeyError("boom")),
    }
    assert "hub.example.net" in said["unreachable"] and "internet connection" in said["unreachable"]
    assert "Pair it again" in said["device"]
    assert "Notes folder" in said["folder"] and "/secret/path" not in said["folder"]
    assert "not installed" in said["missing"] and "pip install" in said["missing"]
    assert said["other"] == "Something went wrong reading Notes folder. The details are in the activity log."
    for text in said.values():
        assert not re.search(r"Error|Errno|Exception|Traceback|/secret", text), text
    assert any("KeyError" in line and "boom" in line for line in logged)   # the technical text is in the log
    n = len(logged)
    fails_with(KeyError("boom"))
    assert len(logged) == n   # the same failure is not logged again every minute

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert fails_with(ModuleNotFoundError("numpy")) == "Notes folder needs a part that is not included in this version of the app."


def test_cards_carry_count_labels_that_cover_every_counter_and_extras_say_if_they_are_bundled(local, monkeypatch):
    app, *_ = local
    cards = {c["id"]: c for c in app("GET", "/v1/sources")[1]["sources"]}
    assert cards["notes"]["count_labels"] == {"notes": "notes found", "sent": "sent", "removed": "removed", "written": "added by Claude"}
    assert set(cards["racing"]["count_labels"]) == {"new", "telemetry"} and set(cards["history"]["count_labels"]) == {"visits"}
    assert all(c["count_labels"] for c in cards.values())
    assert all(x["bundled"] is False for c in cards.values() for x in c["extras"])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    cards = {c["id"]: c for c in app("GET", "/v1/sources")[1]["sources"]}
    assert all(x["bundled"] is True for c in cards.values() for x in c["extras"]) and cards["finance"]["extras"]
    assert c_cli.PLAIN_NAMES == {c["id"]: c["name"] for c in c_api.CATALOGUE}   # the two name lists stay together
