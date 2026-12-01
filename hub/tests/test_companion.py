"""The companion and the hub together: a real notes folder and a real browser-history file on
one side, the hub's tools on the other, with only the HTTP hop replaced."""
import sqlite3
import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "companion"))

from lanes_companion import history as c_history  # noqa: E402
from lanes_companion import notes as c_notes  # noqa: E402
from lanes_companion.client import HubError  # noqa: E402
from lanes_companion.config import Config as CompanionConfig  # noqa: E402

from lanes_hub.auth import OWNER  # noqa: E402
from lanes_hub.connectors import history, notes  # noqa: E402
from test_hub import URL, call, make  # noqa: E402


class Wire:
    """Stands in for the companion's HTTP client, talking to the hub app in-process."""

    def __init__(self, client, token):
        self.client, self.token, self.sent = client, token, []

    def post(self, source, payload):
        self.sent.append((source, payload))
        r = self.client.post(f"/companion/v1/{source}", json=payload, headers={"Authorization": f"Bearer {self.token}"})
        if r.status_code != 200:
            raise HubError(f"{r.status_code} {r.json().get('error')}")
        return r.json()


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "ACK_WAIT", 0)   # these tests sync by hand; the live path has its own test
    app, store = make(tmp_path / "hub", auth="none", connectors=[notes.connector, history.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store, Wire(client, store.add_device(OWNER, "laptop"))


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    for rel, text in {
        "Home/Heating/Heat pumps.md": "# How heat pumps work\n\nA heat pump moves heat instead of making it. Rebates end in March.\n",
        "Recipes/Lemon pasta.md": "Lemons, butter, parmesan. Twenty minutes.\n",
        "Private/Diary.md": "Nobody should read this heat pump secret.\n",
        "Journal/2026-01-01.md": "Excluded too.\n",
        ".obsidian/workspace.md": "editor state\n",
        "Recipes/photo.png": "not a note",
    }.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


SETTINGS = {"capture_folder": "Inbox", "exclude": ["Private/**", "Journal/**"]}


def test_a_companion_needs_a_device_token_and_a_source_the_hub_has(hub):
    client, store, wire = hub
    assert client.post("/companion/v1/notes", json={"action": "hello"}).status_code == 401
    assert client.post("/companion/v1/notes", json={"action": "hello"}, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.post("/companion/v1/news", json={}, headers={"Authorization": f"Bearer {wire.token}"}).status_code == 404
    assert wire.post("notes", {"action": "hello"}) == {"ops": []}
    assert wire.token not in (store.data_dir / "hub.db").read_bytes().decode("latin1")
    assert store.remove_device(OWNER, "laptop")
    assert client.post("/companion/v1/notes", json={"action": "hello"}, headers={"Authorization": f"Bearer {wire.token}"}).status_code == 401


def test_notes_sync_sends_only_what_is_allowed_and_only_what_changed(hub, vault):
    client, _, wire = hub
    first = c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)
    assert first == {"notes": 2, "sent": 2, "removed": 0, "written": 0}
    everything = str(wire.sent)
    assert "Nobody should read" not in everything and "Diary" not in everything and "editor state" not in everything

    found = call(client, "notes_search", {"query": "heat pumps rebates"})["results"]
    assert [r["path"] for r in found] == ["Home/Heating/Heat pumps.md"] and found[0]["title"] == "How heat pumps work"
    assert call(client, "notes_search", {"query": "secret"})["results"] == []
    assert call(client, "notes_browse")["folders"] == [{"name": "Home", "notes": 1}, {"name": "Recipes", "notes": 1}]
    assert call(client, "notes_read", {"path": "Recipes/Lemon pasta"})["text"].startswith("Lemons")
    assert "error" in call(client, "notes_read", {"path": "../hub/hub.db"})

    wire.sent.clear()
    assert c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)["sent"] == 0
    assert not [p for _, p in wire.sent if p["action"] == "upload"]

    (vault / "Recipes/Lemon pasta.md").write_text("Lemons, butter, parmesan, and capers.\n")
    (vault / "Home/Heating/Heat pumps.md").unlink()
    again = c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)
    assert again["sent"] == 1 and again["removed"] == 1
    assert call(client, "notes_search", {"query": "capers"})["results"][0]["path"] == "Recipes/Lemon pasta.md"
    assert call(client, "notes_search", {"query": "heat"})["results"] == []
    assert call(client, "notes_status")["notes"] == 1


def test_additions_are_searchable_at_once_and_land_in_the_folder_at_the_next_sync(hub, vault):
    client, _, wire = hub
    assert "never synced" in call(client, "notes_capture", {"text": "too early"})["error"]
    c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)

    cap = call(client, "notes_capture", {"text": "Induction hobs need 32 amp circuits", "title": "Hob wiring"})
    cap = {"path": cap["paths"][0]}
    assert cap["path"].startswith("Inbox/") and cap["path"].endswith("Hob wiring.md")
    call(client, "notes_append", {"path": "Recipes/Lemon pasta.md", "text": "Add zest at the end."})
    call(client, "notes_new", {"path": "Home/Plumbing/Stopcock", "text": "Under the kitchen sink."})
    assert "already exists" in call(client, "notes_new", {"path": "Recipes/Lemon pasta.md", "text": "x"})["error"]
    assert "no note" in call(client, "notes_append", {"path": "Nope.md", "text": "x"})["error"]
    assert call(client, "notes_search", {"query": "induction"})["results"][0]["path"] == cap["path"]
    assert len(call(client, "notes_status")["waiting_to_be_written"]) == 3
    assert not (vault / cap["path"]).exists()

    done = c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)
    assert done["written"] == 3 and done["sent"] == 3
    assert (vault / cap["path"]).read_text() == "Induction hobs need 32 amp circuits\n"
    assert (vault / "Recipes/Lemon pasta.md").read_text() == "Lemons, butter, parmesan. Twenty minutes.\n\nAdd zest at the end.\n"
    assert (vault / "Home/Plumbing/Stopcock.md").read_text() == "Under the kitchen sink.\n"
    status = call(client, "notes_status")
    assert status["waiting_to_be_written"] == [] and status["could_not_write"] == [] and status["notes"] == 4
    assert c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None) == {"notes": 4, "sent": 0, "removed": 0, "written": 0}


def test_the_companion_never_overwrites_and_never_writes_outside_the_folder(tmp_path, vault):
    outside = tmp_path / "outside.md"
    for bad in ["../outside.md", "/etc/passwd.md", "Home/../../outside.md", ".obsidian/x.md", "Home/run.sh"]:
        assert c_notes.apply(vault, {"id": 1, "changes": [{"kind": "new", "path": bad, "text": "x"}]}, {})["ok"] is False
    assert not outside.exists()
    (vault / "Link").symlink_to(tmp_path)
    assert c_notes.apply(vault, {"id": 1, "changes": [{"kind": "new", "path": "Link/outside.md", "text": "x"}]}, {})["ok"] is False
    assert not outside.exists()
    assert c_notes.apply(vault, {"id": 1, "changes": [{"kind": "new", "path": "Private/x.md", "text": "x"}]}, {"exclude": ["Private/**"]})["ok"] is False

    taken = c_notes.apply(vault, {"id": 2, "changes": [{"kind": "new", "path": "Recipes/Lemon pasta.md", "text": "a different note"}]}, {})
    assert taken == {"id": 2, "ok": True, "paths": ["Recipes/Lemon pasta 2.md"]}
    assert (vault / "Recipes/Lemon pasta.md").read_text().startswith("Lemons")
    assert c_notes.apply(vault, {"id": 3, "changes": [{"kind": "append", "path": "Recipes/Gone.md", "text": "x"}]}, {})["ok"] is False


def test_a_renamed_or_failed_addition_does_not_leave_a_ghost_note_on_the_hub(hub, vault):
    client, _, wire = hub
    c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)
    call(client, "notes_new", {"path": "Recipes/Soup", "text": "Leeks."})
    call(client, "notes_new", {"path": "Private/Plan", "text": "Hidden."})
    (vault / "Recipes/Soup.md").write_text("Someone wrote this first.\n")      # created on the computer in the meantime
    c_notes.sync(wire, {"path": str(vault), **SETTINGS}, log=lambda *_: None)
    assert (vault / "Recipes/Soup.md").read_text() == "Someone wrote this first.\n"
    assert (vault / "Recipes/Soup 2.md").read_text() == "Leeks.\n"
    assert call(client, "notes_read", {"path": "Recipes/Soup"})["text"] == "Someone wrote this first.\n"
    assert call(client, "notes_read", {"path": "Recipes/Soup 2"})["text"] == "Leeks.\n"
    assert not (vault / "Private/Plan.md").exists()
    assert "error" in call(client, "notes_read", {"path": "Private/Plan"})
    assert call(client, "notes_status")["could_not_write"][0]["paths"] == ["Private/Plan.md"]


def chrome_db(path, visits):
    con = sqlite3.connect(path)
    con.executescript("create table urls(id integer primary key, url text, title text);"
                      "create table visits(id integer primary key, url integer, visit_time integer);")
    for i, (ts, url, title) in enumerate(visits, 1):
        con.execute("insert into urls values(?,?,?)", (i, url, title))
        con.execute("insert into visits(url, visit_time) values(?,?)", (i, int((ts + c_history.CHROME_EPOCH) * 1_000_000)))
    con.commit()
    con.close()


def firefox_db(path, visits):
    con = sqlite3.connect(path)
    con.executescript("create table moz_places(id integer primary key, url text, title text);"
                      "create table moz_historyvisits(id integer primary key, place_id integer, visit_date integer);")
    for i, (ts, url, title) in enumerate(visits, 1):
        con.execute("insert into moz_places values(?,?,?)", (i, url, title))
        con.execute("insert into moz_historyvisits(place_id, visit_date) values(?,?)", (i, int(ts * 1_000_000)))
    con.commit()
    con.close()


def test_history_is_scrubbed_on_the_computer_and_only_new_visits_are_sent(hub, tmp_path):
    client, _, wire = hub
    now = time.time()
    chrome, firefox = tmp_path / "History", tmp_path / "places.sqlite"
    chrome_db(chrome, [
        (now - 7200, "https://www.example.com/heat-pumps?utm_source=x&session=SECRETTOKEN#top", "Heat pump guide"),
        (now - 3600, "https://www.youtube.com/watch?v=abc123&pp=TRACKINGBLOB&t=42", "Espresso basics - YouTube"),
        (now - 3500, "https://accounts.youtube.com/signin?continue=x&token=OAUTHSECRET", "Sign in"),
        (now - 1800, "https://mybank.com/accounts/12345", "Your accounts"),
        (now - 900, "https://user:hunter2@intranet.example.org/page", "Intranet"),
        (now - 600, "http://192.168.1.1/admin", "Router"),
        (now - 500, "chrome://settings/", "Settings"),
        (now - 400, "https://nas.local/files", "NAS"),
    ])
    firefox_db(firefox, [(now - 300, "https://example.org/article", "An article")])
    found = [("chrome:Default", chrome, "chromium"), ("firefox:abc.default", firefox, "firefox"), ("edge:Default", tmp_path / "missing", "chromium")]
    settings = {"exclude_sites": ["mybank.com"], "keep_query_for": ["youtube.com"]}

    assert c_history.sync(wire, settings, log=lambda *_: None, found=found) == {"visits": 5}
    sent = str(wire.sent)
    for secret in ["OAUTHSECRET", "TRACKINGBLOB", "SECRETTOKEN", "utm_source", "mybank", "hunter2", "192.168", "nas.local", "chrome://"]:
        assert secret not in sent
    pages = {p["url"]: p for p in call(client, "history_recent", {"hours": 24})["pages"]}
    assert set(pages) == {"https://www.example.com/heat-pumps", "https://www.youtube.com/watch?v=abc123",
                          "https://intranet.example.org/page", "https://example.org/article",
                          "https://accounts.youtube.com/signin"}
    assert call(client, "history_recall", {"query": "heat pump"})["pages"][0]["title"] == "Heat pump guide"
    assert [p["title"] for p in call(client, "history_recent", {"host": "youtube.com"})["pages"]] == ["Sign in", "Espresso basics - YouTube"]
    assert call(client, "history_rollup")["top_sites"][0]["visits"] == 1
    assert {s["source"] for s in call(client, "history_status")["sources"]} == {"chrome:Default", "firefox:abc.default"}

    assert c_history.sync(wire, settings, log=lambda *_: None, found=found) == {"visits": 0}   # nothing new
    con = sqlite3.connect(firefox)
    con.execute("insert into moz_places values(2, 'https://example.org/second', 'Second')")
    con.execute("insert into moz_historyvisits(place_id, visit_date) values(2, ?)", (int((now - 10) * 1_000_000),))
    con.commit()
    con.close()
    assert c_history.sync(wire, settings, log=lambda *_: None, found=found) == {"visits": 1}


def test_the_hub_drops_visits_that_are_not_web_pages_or_are_out_of_range(hub):
    client, _, wire = hub
    now = time.time()
    reply = wire.post("history", {"action": "visits", "source": "chrome:Default", "visits": [
        {"ts": now, "url": "javascript:alert(1)", "title": "x"}, {"ts": now, "url": "file:///etc/passwd", "title": "x"},
        {"ts": now - 900 * 86400, "url": "https://old.example.com/", "title": "old"},
        {"ts": now + 9 * 86400, "url": "https://future.example.com/", "title": "future"},
        {"ts": now - 5, "url": "https://ok.example.com/", "title": "ok"}]})
    assert reply["stored"] == 1


def test_companion_settings_refuse_a_plain_http_hub(tmp_path):
    (tmp_path / "config.toml").write_text('[hub]\nurl = "http://hub.somewhere.net"\ntoken = "t"\n')
    with pytest.raises(SystemExit, match="https"):
        CompanionConfig.load(tmp_path)
    (tmp_path / "config.toml").write_text('[hub]\nurl = "https://hub.somewhere.net/"\ntoken = "t"\n[notes]\npath = "~/n"\n')
    cfg = CompanionConfig.load(tmp_path)
    assert cfg.url == "https://hub.somewhere.net" and cfg.notes == {"path": "~/n"} and cfg.history is None


def test_a_read_only_folder_refuses_additions_on_both_sides(hub, vault):
    client, _, wire = hub
    settings = {"path": str(vault), **SETTINGS}
    c_notes.sync(wire, settings, log=lambda *_: None)
    call(client, "notes_new", {"path": "Recipes/Queued", "text": "queued before the switch"})
    before = sorted(p.as_posix() for p in vault.rglob("*"))
    c_notes.sync(wire, {**settings, "allow_additions": False}, log=lambda *_: None)
    assert sorted(p.as_posix() for p in vault.rglob("*")) == before
    status = call(client, "notes_status")
    assert status["read_only"] and status["waiting_to_be_written"] == [] and status["could_not_write"][0]["paths"] == ["Recipes/Queued.md"]
    assert "read-only" in call(client, "notes_capture", {"text": "nope"})["error"]
    assert "read-only" in call(client, "notes_append", {"path": "Recipes/Lemon pasta.md", "text": "nope"})["error"]
    assert "error" in call(client, "notes_read", {"path": "Recipes/Queued"})
    assert call(client, "notes_search", {"query": "lemons"})["results"]


# ---------------------------------------------------------------- a folder with its own rules
CHECKER = """
import pathlib, sys
bad = [str(p) for p in pathlib.Path('knowledge').rglob('*.md') if p.name != 'index.md' and not p.read_text().startswith('---')]
listed = pathlib.Path('knowledge/index.md').read_text()
bad += [f'UNLISTED {d.name}' for d in pathlib.Path('knowledge').iterdir() if d.is_dir() and f'`{d.name}/`' not in listed]
for b in bad: print('  CRITICAL  ', b)
print(len(bad), 'CRITICAL')
sys.exit(2 if bad else 1)   # 1 = warnings only, which this folder accepts
"""
NOTE = "---\ntags: [a, b, c]\nsummary: \"Old summary.\"\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Kettle\n\nBoils water.\n"


@pytest.fixture
def strict(tmp_path):
    root = tmp_path / "strict"
    (root / "knowledge/home").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "scripts/check.py").write_text(CHECKER)
    (root / "knowledge/index.md").write_text("# Knowledge\n\n- `home/` things at home\n")
    (root / "knowledge/home/kettle.md").write_text(NOTE)
    (root / "RULES.md").write_text("File by subject. No inbox.\n")
    return root, {"path": str(root), "conventions": "RULES.md", "filing": {
        "captures": "by-subject", "write_under": ["knowledge"], "name_style": "kebab", "may_update": ["updated", "summary"],
        "check": [sys.executable, "scripts/check.py"], "check_ok_up_to": 1}}


def test_a_folder_with_rules_tells_the_model_and_refuses_what_breaks_them(hub, strict):
    client, _, wire = hub
    root, settings = strict
    c_notes.sync(wire, settings, log=lambda *_: None)
    told = call(client, "notes_conventions")
    assert told["written_conventions"] == "File by subject. No inbox.\n"
    assert any("No inbox" in r for r in told["rules"]) and any("checker" in r for r in told["rules"])
    assert "no inbox" in call(client, "notes_capture", {"text": "a thought"})["error"]
    assert "only go under" in call(client, "notes_new", {"path": "scratch/idea", "text": "x"})["error"]
    assert "hyphens" in call(client, "notes_new", {"path": "knowledge/home/My Kettle", "text": "x"})["error"]
    assert "header fields" in call(client, "notes_append", {"path": "knowledge/home/kettle.md", "text": "x", "set_fields": {"tags": "[x]"}})["error"]
    assert call(client, "notes_status")["waiting_to_be_written"] == []
    # the same rules hold on the computer even if a hub were to send something that breaks them
    for path in ["scratch/idea.md", "knowledge/home/My Kettle.md"]:
        assert c_notes.apply(root, {"id": 1, "changes": [{"kind": "new", "path": path, "text": "---\nx: 1\n---\n"}]}, settings)["ok"] is False
    taken = c_notes.apply(root, {"id": 1, "changes": [{"kind": "new", "path": "knowledge/home/kettle.md", "text": "---\nx: 1\n---\n"}]}, settings)
    assert taken["ok"] is False and not (root / "knowledge/home/kettle 2.md").exists()


def test_the_folders_checker_undoes_a_bad_addition_and_says_why(hub, strict):
    client, _, wire = hub
    root, settings = strict
    c_notes.sync(wire, settings, log=lambda *_: None)
    snapshot = lambda: {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}  # noqa: E731
    before = snapshot()

    call(client, "notes_new", {"path": "knowledge/home/toaster", "text": "No header block, so the checker rejects it."})
    call(client, "notes_add", {"changes": [   # a new topic folder without its line in the index: rejected as a whole
        {"kind": "append", "path": "knowledge/home/kettle.md", "text": "Descaled in March."},
        {"kind": "new", "path": "knowledge/garden/tomatoes", "text": "---\ntags: [a]\n---\n# Tomatoes\n"}]})
    c_notes.sync(wire, settings, log=lambda *_: None)
    assert snapshot() == before and not (root / "knowledge/garden").exists()
    failed = call(client, "notes_status")["could_not_write"]
    assert "toaster.md" in failed[0]["why"] and "UNLISTED garden" in failed[1]["why"] and str(root) not in str(failed)
    assert "error" in call(client, "notes_read", {"path": "knowledge/home/toaster"})
    assert "Descaled" not in call(client, "notes_read", {"path": "knowledge/home/kettle"})["text"]

    call(client, "notes_add", {"changes": [
        {"kind": "append", "path": "knowledge/index.md", "text": "- `garden/` what grows"},
        {"kind": "new", "path": "knowledge/garden/tomatoes", "text": "---\ntags: [a]\n---\n# Tomatoes\n"},
        {"kind": "append", "path": "knowledge/home/kettle.md", "text": "Descaled in March.", "set": {"summary": 'Boils water; "descaled" in March.'}}]})
    c_notes.sync(wire, settings, log=lambda *_: None)
    assert (root / "knowledge/garden/tomatoes.md").exists() and "`garden/`" in (root / "knowledge/index.md").read_text()
    kettle = (root / "knowledge/home/kettle.md").read_text()
    today = time.strftime("%Y-%m-%d")
    assert kettle == NOTE.replace('"Old summary."', '"Boils water; \\"descaled\\" in March."').replace("updated: 2026-01-01", f"updated: {today}") + "\nDescaled in March.\n"
    assert "created: 2026-01-01" in kettle
    assert call(client, "notes_read", {"path": "knowledge/home/kettle"})["text"] == kettle


def test_an_addition_is_written_while_the_tool_call_waits_when_the_computer_is_listening(hub, strict, monkeypatch):
    import threading
    client, _, wire = hub
    root, settings = strict
    c_notes.sync(wire, settings, log=lambda *_: None)
    monkeypatch.setattr(notes, "ACK_WAIT", 10)

    def listen(times):   # what `lanes-companion run` does: hold a request open, act the moment work arrives
        for _ in range(times):
            ops = wire.post("notes", {"action": "hello", "wait": 10}).get("ops", [])
            if ops:
                c_notes.sync(wire, settings, log=lambda *_: None, ops=ops)
    listener = threading.Thread(target=listen, args=(2,))
    listener.start()
    time.sleep(0.3)
    started = time.time()
    good = call(client, "notes_new", {"path": "knowledge/home/toaster", "text": "---\ntags: [a]\n---\n# Toaster\n"})
    bad = call(client, "notes_new", {"path": "knowledge/home/iron", "text": "no header"})
    listener.join(timeout=15)
    assert time.time() - started < 8
    assert good == {"paths": ["knowledge/home/toaster.md"], "status": "written into the notes folder"}
    assert (root / "knowledge/home/toaster.md").exists()
    assert "refused" in bad["error"] and "iron.md" in bad["error"] and not (root / "knowledge/home/iron.md").exists()


# ---------------------------------------------------------------- media
from lanes_companion import media as c_media  # noqa: E402
from lanes_hub.connectors import media  # noqa: E402

MEDIA = {"seerr_url": "http://seerr.lan:5055", "seerr_key": "SEERRKEY", "tautulli_url": "http://tautulli.lan:8181", "tautulli_key": "TAUTKEY"}


def fake_services(posted):
    """Stand in for Overseerr/Jellyseerr and Tautulli."""
    titles = {("movie", 11): {"id": 11, "title": "Heat", "releaseDate": "1995-12-15", "voteAverage": 8.3, "runtime": 170,
                              "genres": [{"name": "Crime"}], "mediaInfo": {"status": 5}},
              ("movie", 12): {"id": 12, "title": "Thief", "releaseDate": "1981-03-27", "voteAverage": 7.4, "genres": []},
              ("tv", 21): {"id": 21, "name": "Slow Horses", "firstAirDate": "2022-04-01", "numberOfSeasons": 2,
                           "seasons": [{"seasonNumber": 0}, {"seasonNumber": 1}, {"seasonNumber": 2}], "genres": []}}

    def fetch(url, *, method="GET", headers=None, body=None, timeout=20):
        from urllib.parse import parse_qs, urlsplit
        u = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.netloc == "tautulli.lan:8181":
            assert q["apikey"] == "TAUTKEY"
            if q["cmd"] == "get_history":
                now = time.time()
                return {"response": {"data": {"data": [
                    {"media_type": "movie", "rating_key": 500, "title": "Heat", "year": 1995, "percent_complete": 97, "date": now - 86400},
                    {"media_type": "episode", "grandparent_rating_key": 600, "grandparent_title": "Slow Horses", "percent_complete": 40, "date": now - 3600}]}}}
            return {"response": {"data": {"guids": ["imdb://tt0113277", "tmdb://11"]}}}
        assert headers["X-Api-Key"] == "SEERRKEY" and u.path.startswith("/api/v1")
        path = u.path[len("/api/v1"):]
        if path == "/search":
            assert "%20" in u.query or " " not in q["query"]
            return {"results": [{**v, "mediaType": k[0]} for k, v in titles.items() if q["query"].lower() in (v.get("title") or v.get("name")).lower()]
                    + [{"id": 99, "mediaType": "person", "name": "Michael Mann"}]}
        if path == "/movie/11/recommendations":
            return {"results": [titles[("movie", 12)], titles[("movie", 11)]]}
        if path == "/discover/trending":
            return {"results": [{**titles[("tv", 21)], "mediaType": "tv"}] if q["page"] == "1" else []}
        if path == "/discover/movies/upcoming":
            return {"results": [titles[("movie", 12)]]}
        if path == "/request" and method == "POST":
            posted.append(body)
            titles[(body["mediaType"], body["mediaId"])]["mediaInfo"] = {"status": 3}
            return {}
        if path == "/request":
            return {"results": [{"type": k[0], "createdAt": "2026-11-30T10:00:00Z", "media": {"tmdbId": k[1], "status": v["mediaInfo"]["status"]}}
                                for k, v in titles.items() if v.get("mediaInfo")]}
        kind, tmdb = path.strip("/").split("/")
        return titles[(kind, int(tmdb))]
    return fetch, titles


@pytest.fixture
def media_hub(tmp_path):
    app, store = make(tmp_path / "hub", auth="none", connectors=[media.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store, Wire(client, store.add_device(OWNER, "server"))


def listening(wire, fetch, times=1):
    """What `lanes-companion run` does for media: hold a request open and answer what arrives."""
    import threading

    def loop():
        for _ in range(times):
            ops = wire.post("media", {"action": "hello", "wait": 10}).get("ops", [])
            if ops:
                c_media.live(wire, MEDIA, ops, log=lambda *_: None, fetch=fetch)
    t = threading.Thread(target=loop)
    t.start()
    time.sleep(0.3)
    return t


def test_media_snapshot_gives_taste_signals_without_the_computer_being_on(media_hub):
    client, _, wire = media_hub
    assert "never synced" in call(client, "media_signals")["error"]
    fetch, _ = fake_services([])
    assert c_media.sync(wire, MEDIA, log=lambda *_: None, fetch=fetch) == {"watched": 2, "candidates": 2}
    assert "SEERRKEY" not in str(wire.sent) and "TAUTKEY" not in str(wire.sent) and "rating_key" not in str(wire.sent)
    got = call(client, "media_signals")
    assert [(w["title"], w["plays"], w["finished"]) for w in got["watched_last_90_days"]] == [("Slow Horses", 1, 0), ("Heat", 1, 1)]
    thief, horses = got["candidates"]
    assert thief["title"] == "Thief" and thief["why"] == ["like Heat", "upcoming"] and horses["why"] == ["trending"]   # Heat itself is owned
    assert call(client, "media_status")["services"] == ["requests", "tautulli"]

    call(client, "media_mark_picked", {"items": [{"type": "movie", "tmdb": 12, "title": "Thief"}]})
    call(client, "media_feedback", {"type": "movie", "tmdb": 12, "title": "Thief", "signal": "liked", "note": "more Mann"})
    after = call(client, "media_signals")
    assert [c["title"] for c in after["candidates"]] == ["Slow Horses"] and after["recently_picked"] == ["Thief"]
    assert after["pick_feedback"] == [{"title": "Thief", "type": "movie", "feedback": "liked", "note": "more Mann", "requested": None}]


def test_a_lookup_is_relayed_live_and_says_so_plainly_when_the_computer_is_off(media_hub, monkeypatch):
    client, store, wire = media_hub
    fetch, _ = fake_services([])
    t = listening(wire, fetch)
    found = call(client, "media_search", {"query": "heat"})["results"]
    t.join(timeout=15)
    assert found == [{"type": "movie", "tmdb": 11, "title": "Heat", "year": "1995", "rating": 8.3, "overview": "", "status": "in library"}]

    import lanes_hub.sdk as sdk
    original = sdk.Ctx.ask
    monkeypatch.setattr(sdk.Ctx, "ask", lambda self, op, seconds=20: original(self, op, 0.2))
    assert "not answering" in call(client, "media_search", {"query": "heat"})["error"]
    assert store.pending_ops(OWNER, "media") == []       # the stale lookup will not run later


def test_a_request_previews_first_is_tracked_and_wakes_the_lane_when_it_arrives(media_hub):
    client, _, wire = media_hub
    posted = []
    fetch, titles = fake_services(posted)
    c_media.sync(wire, MEDIA, log=lambda *_: None, fetch=fetch)

    t = listening(wire, fetch)
    assert "already in library" in call(client, "media_request", {"type": "movie", "tmdb": 11})["error"]
    t.join(timeout=15)

    t = listening(wire, fetch)
    first = call(client, "media_request", {"type": "tv", "tmdb": 21})
    t.join(timeout=15)
    assert first["status"] == "needs_confirmation" and first["preview"]["would_request"]["title"] == "Slow Horses" and posted == []

    t = listening(wire, fetch)
    done = call(client, "media_request", {"type": "tv", "tmdb": 21, "confirm": first["confirm"]})
    t.join(timeout=15)
    assert done == {"requested": True, "title": "Slow Horses", "year": "2022"}
    assert posted == [{"mediaType": "tv", "mediaId": 21, "seasons": [1, 2]}]

    c_media.sync(wire, MEDIA, log=lambda *_: None, fetch=fetch)
    assert call(client, "pulse", {"lane": "media"})["wake"] is False            # requested, not here yet
    titles[("tv", 21)]["mediaInfo"]["status"] = 5
    c_media.sync(wire, MEDIA, log=lambda *_: None, fetch=fetch)
    woke = call(client, "pulse", {"lane": "media"})
    assert woke["wake"] and woke["items"][0]["ready"] == ["Slow Horses"]
    assert call(client, "pulse", {"lane": "media"})["wake"] is False            # said once


def test_a_media_service_failure_reaches_the_model_as_a_plain_sentence(media_hub):
    client, _, wire = media_hub

    def broken(url, **kw):
        raise c_media.ServiceError("could not reach seerr.lan:5055 (connection refused)")
    t = listening(wire, broken)
    out = call(client, "media_info", {"type": "movie", "tmdb": 11})
    t.join(timeout=15)
    assert out == {"error": "the media server could not do that: could not reach seerr.lan:5055 (connection refused)"}


# ---------------------------------------------------------------- finance
from lanes_companion import finance as c_finance  # noqa: E402
from lanes_hub.connectors import finance  # noqa: E402


class FakeBook:
    """Stands in for an Actual budget; records what was changed."""
    changed = []

    def __init__(self, settings):
        self.settings = settings

    def __enter__(self):
        if self.settings.get("down"):
            raise ConnectionError("actual.lan:5006 password=hunter2 refused")
        return self

    def __exit__(self, *exc):
        pass

    def accounts(self):
        return {"accounts": [{"name": "Checking", "balance": 1200.5, "counts_toward_budget": True}], "budget_total": 1200.5, "off_budget_total": 0.0}

    def month(self, month):
        return {"month": month, "income": 4000.0, "budgeted": 3000.0, "spent": 2100.0, "groups": []}

    def set_budget(self, month, category, amount, dry_run):
        if category != "Groceries":
            raise c_finance.BudgetError(f"no single category called {category!r}; finance_categories lists them")
        change = {"month": month, "category": category, "from": 400.0, "to": amount}
        if dry_run:
            return {"would_set": change}
        FakeBook.changed.append(change)
        return {"set": change}


@pytest.fixture
def finance_hub(tmp_path):
    FakeBook.changed = []
    app, store = make(tmp_path / "hub", auth="none", connectors=[finance.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store, Wire(client, store.add_device(OWNER, "server"))


def answering(wire, settings, times=1):
    import threading

    def loop():
        for _ in range(times):
            ops = wire.post("finance", {"action": "hello", "wait": 10}).get("ops", [])
            if ops:
                c_finance.live(wire, settings, ops, book=FakeBook)
    t = threading.Thread(target=loop)
    t.start()
    time.sleep(0.3)
    return t


def test_money_is_answered_live_and_none_of_it_is_kept_on_the_hub(finance_hub):
    client, store, wire = finance_hub
    assert call(client, "finance_status") == {"connected": False, "changes_allowed": False, "last_seen": None}
    c_finance.sync(wire, {"allow_changes": False})
    t = answering(wire, {}, times=2)
    assert call(client, "finance_accounts")["budget_total"] == 1200.5
    assert call(client, "finance_month", {"month": "2026-03"})["spent"] == 2100.0
    t.join(timeout=25)
    assert "error" in call(client, "finance_month", {"month": "March"})
    stored = (store.data_dir / "hub.db").read_bytes() + (store.data_dir / "audit.jsonl").read_bytes()
    for figure in [b"1200.5", b"2100", b"Checking", b"4000"]:
        assert figure not in stored
    assert store.pending_ops(OWNER, "finance") == []


def test_budget_changes_are_off_unless_the_computer_allows_them_and_then_need_a_yes(finance_hub):
    client, _, wire = finance_hub
    args = {"month": "2026-03", "category": "Groceries", "amount": 450}
    c_finance.sync(wire, {"allow_changes": False})
    assert "switched off" in call(client, "finance_set_budget", args)["error"]
    # even if a hub asked anyway, the computer refuses
    assert c_finance.answer({}, {"id": 1, "do": "set_budget", **args, "dry_run": False}, FakeBook)["ok"] is False
    assert FakeBook.changed == []

    allowed = {"allow_changes": True}
    c_finance.sync(wire, allowed)
    t = answering(wire, allowed)
    first = call(client, "finance_set_budget", args)
    t.join(timeout=15)
    assert first["status"] == "needs_confirmation" and first["preview"] == {"would_set": {"month": "2026-03", "category": "Groceries", "from": 400.0, "to": 450.0}}
    assert FakeBook.changed == []
    t = answering(wire, allowed)
    done = call(client, "finance_set_budget", {**args, "confirm": first["confirm"]})
    t.join(timeout=15)
    assert done["set"]["to"] == 450.0 and len(FakeBook.changed) == 1

    t = answering(wire, allowed)
    wrong = call(client, "finance_set_budget", {**args, "category": "Yachts"})
    t.join(timeout=15)
    assert "no single category" in wrong["error"] and len(FakeBook.changed) == 1


def test_a_budget_server_failure_never_carries_its_details_to_the_hub(finance_hub):
    client, _, wire = finance_hub
    t = answering(wire, {"down": True})
    out = call(client, "finance_accounts")
    t.join(timeout=15)
    assert out == {"error": "the budget server could not be read (ConnectionError)"}
    assert "hunter2" not in str(wire.sent)
