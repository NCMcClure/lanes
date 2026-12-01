"""Cover art for media picks: reaches the model as data from a hub tool, fetched by the companion."""
import base64
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "companion"))

from lanes_companion import media as c_media  # noqa: E402

from lanes_hub.auth import OWNER, HubAuth  # noqa: E402
from lanes_hub.config import Config  # noqa: E402
from lanes_hub.connectors import media  # noqa: E402
from lanes_hub.server import build  # noqa: E402
from test_companion import MEDIA, Wire, fake_services  # noqa: E402
from test_hub import URL, call, make, new_store, sign_in  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"fake picture " * 20


def with_posters(titles):
    titles[("movie", 12)]["posterPath"] = "/thief1.jpg"
    titles[("tv", 21)]["posterPath"] = "/horses2.jpg"
    titles[("movie", 11)]["posterPath"] = "/heat3.jpg"


def image_log(body=JPEG):
    seen = []

    def image(url, **_):
        seen.append(url)
        return body
    return image, seen


def answer_one(wire, fetch, image):
    """The companion's live loop, once: pick up what the hub is waiting on and answer it."""
    def loop():
        ops = wire.post("media", {"action": "hello", "wait": 10}).get("ops", [])
        if ops:
            c_media.live(wire, MEDIA, ops, log=lambda *_: None, fetch=fetch, image=image)
    t = threading.Thread(target=loop)
    t.start()
    time.sleep(0.3)
    return t


@pytest.fixture
def media_hub(tmp_path):
    app, store = make(tmp_path / "hub", auth="none", connectors=[media.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store, Wire(client, store.add_device(OWNER, "server"))


def synced(wire, image=None):
    fetch, titles = fake_services([])
    with_posters(titles)
    c_media.sync(wire, MEDIA, log=lambda *_: None, fetch=fetch)
    return fetch, titles


def test_titles_carry_a_poster_flag_and_id_but_never_the_image_path(media_hub):
    client, _, wire = media_hub
    fetch, _ = synced(wire)
    cands = {c["title"]: c for c in call(client, "media_signals")["candidates"]}
    assert cands["Thief"]["has_poster"] is True and cands["Thief"]["poster_id"] == "movie-12"
    assert cands["Slow Horses"]["poster_id"] == "tv-21"
    assert "poster_path" not in str(call(client, "media_signals")) and "thief1" not in str(call(client, "media_signals"))

    t = answer_one(wire, fetch, image_log()[0])
    hit = call(client, "media_search", {"query": "heat"})["results"][0]
    t.join()
    assert hit["has_poster"] is True and hit["poster_id"] == "movie-11" and "poster_path" not in hit
    t = answer_one(wire, fetch, image_log()[0])
    info = call(client, "media_info", {"type": "movie", "tmdb": 12})
    t.join()
    assert info["has_poster"] is True and info["poster_id"] == "movie-12"


def test_a_title_without_a_poster_says_so(media_hub):
    client, _, wire = media_hub
    fetch, _ = fake_services([])
    c_media.sync(wire, MEDIA, log=lambda *_: None, fetch=fetch)
    thief = next(c for c in call(client, "media_signals")["candidates"] if c["title"] == "Thief")
    assert thief["has_poster"] is False and "poster_id" not in thief
    assert "not known" in call(client, "media_poster", {"poster_id": "movie-12"})["error"]


def test_the_poster_comes_back_as_base64_then_from_cache_without_the_companion(media_hub):
    client, _, wire = media_hub
    fetch, _ = synced(wire)
    call(client, "media_signals")
    image, seen = image_log()
    t = answer_one(wire, fetch, image)
    got = call(client, "media_poster", {"poster_id": "movie-12"})
    t.join()
    assert got["mime"] == "image/jpeg" and got["bytes"] == len(JPEG) and base64.b64decode(got["base64"]) == JPEG
    assert got["poster_id"] == "movie-12" and got["title"] == "Thief" and got["save_as"] == "thief.jpg"
    assert seen == ["https://image.tmdb.org/t/p/w342/thief1.jpg"]
    # nothing is listening now: a second call must not need the companion
    again = call(client, "media_poster", {"poster_id": "movie-12"})
    assert again == got and len(seen) == 1


def test_an_unknown_or_malformed_id_is_refused_without_asking_the_companion(media_hub, monkeypatch):
    client, store, wire = media_hub
    synced(wire)
    for bad in ("movie-999", "tv-12", "../../etc", "/abc.jpg", "movie-1; x"):
        assert "media_signals or media_search" in call(client, "media_poster", {"poster_id": bad})["error"]
    assert store.pending_ops(OWNER, "media") == []


def test_when_the_companion_is_off_and_nothing_is_cached_it_says_so(media_hub):
    client, store, wire = media_hub
    synced(wire)
    assert "not answering" in call(client, "media_poster", {"poster_id": "movie-12"})["error"]
    assert store.pending_ops(OWNER, "media") == []


def test_the_cache_keeps_only_the_most_recent_sixty(media_hub, monkeypatch):
    client, store, wire = media_hub
    fetch, _ = fake_services([])
    cands = [{"type": "movie", "tmdb": 1000 + i, "title": f"T{i}", "poster_path": f"/p{i}.jpg", "why": []} for i in range(70)]
    wire.post("media", {"action": "snapshot", "data": {"services": ["requests"], "candidates": cands[:70]}})
    ctx_docs = lambda: store.run("select key from docs where user=? and connector='media' and key like 'poster:%'", (OWNER,))  # noqa: E731
    monkeypatch.setattr(media, "POSTER_CACHE", 3)
    image, _ = image_log()
    for i in range(5):
        t = answer_one(wire, fetch, image)
        assert "base64" in call(client, "media_poster", {"poster_id": f"movie-{1000 + i}"})
        t.join()
    assert sorted(k for (k,) in ctx_docs()) == [f"poster:movie-{1000 + i}" for i in (2, 3, 4)]


def test_an_image_over_the_cap_is_refused(media_hub):
    client, store, wire = media_hub
    fetch, _ = synced(wire)
    call(client, "media_signals")
    t = answer_one(wire, fetch, image_log(b"\xff\xd8\xff" + b"x" * (400 * 1024))[0])
    err = call(client, "media_poster", {"poster_id": "movie-12"})["error"]
    t.join()
    assert "too large" in err
    assert store.get_doc(OWNER, "media", "poster:movie-12") is None


def test_the_companion_fetches_only_a_plain_path_on_the_tmdb_host():
    image, seen = image_log()
    m = c_media.Media(MEDIA, image=image)
    for bad in ("https://evil.example/x.jpg", "/../x.jpg", "/a/b.jpg", "/x.jpg?y=1", "x.jpg", "/x.gif", "", None, "//evil.example/x.jpg"):
        assert c_media.answer(m, {"id": 1, "do": "poster", "path": bad})["ok"] is False
    assert seen == []
    ok = c_media.answer(m, {"id": 2, "do": "poster", "path": "/abc123.jpg"})
    assert ok["ok"] and seen == ["https://image.tmdb.org/t/p/w342/abc123.jpg"]
    # something that is not a picture is refused too
    page = c_media.Media(MEDIA, image=lambda url, **_: b"<html>nope</html>")
    assert c_media.answer(page, {"id": 3, "do": "poster", "path": "/a.png"})["ok"] is False


def test_the_companion_image_fetch_does_not_follow_redirects_or_exceed_the_cap(monkeypatch):
    import io
    import urllib.error

    class Opener:
        def __init__(self, body):
            self.body = body

        def open(self, req, timeout=None):
            r = io.BytesIO(self.body)
            r.headers = {}
            return r

    monkeypatch.setattr(c_media.urllib.request, "build_opener", lambda *h: Opener(b"x" * (c_media.POSTER_MAX + 1)))
    with pytest.raises(c_media.ServiceError, match="too large"):
        c_media.get_image("https://image.tmdb.org/t/p/w342/a.jpg")
    assert c_media._NoRedirect().redirect_request(None, None, 302, "", {}, "http://elsewhere/") is None
    assert urllib.error  # imported for the redirect path above


def test_another_person_cannot_fetch_a_poster_that_is_not_in_their_own_pool(tmp_path):
    config = Config(public_url=URL, data_dir=tmp_path, mode="multi")
    store = new_store(tmp_path)
    app = build(config, store, [media.connector])
    auth = HubAuth(store, config)
    with TestClient(app, base_url=URL) as client:
        tokens = {}
        for name in ("sam", "alex"):
            store.add_user(name)
            invite = parse_qs(urlparse(auth.invite(name)).query)["invite"][0]
            client.post("/join", data={"invite": invite, "password": f"{name}'s long password", "again": f"{name}'s long password"})
            tokens[name] = sign_in(client, f"{name}'s long password", user=name)["access_token"]
        sam = Wire(client, store.add_device("sam", "pc"))
        alex = Wire(client, store.add_device("alex", "pc"))
        fetch, _ = synced(sam)
        call(client, "media_signals", token=tokens["sam"])
        t = answer_one(sam, fetch, image_log()[0])
        assert "base64" in call(client, "media_poster", {"poster_id": "movie-12"}, tokens["sam"])
        t.join()
        # alex has the same hub but neither the pool nor the cache
        assert "media_signals or media_search" in call(client, "media_poster", {"poster_id": "movie-12"}, tokens["alex"])["error"]
        assert store.pending_ops("alex", "media") == []
        # once it is in alex's own pool, alex gets it (through alex's companion, not sam's cache)
        alex.post("media", {"action": "snapshot", "data": {"services": ["requests"], "candidates": [
            {"type": "movie", "tmdb": 12, "title": "Thief", "poster_path": "/other9.jpg", "why": []}]}})
        image, seen = image_log()
        t = answer_one(alex, fetch, image)
        assert "base64" in call(client, "media_poster", {"poster_id": "movie-12"}, tokens["alex"])
        t.join()
        assert seen == ["https://image.tmdb.org/t/p/w342/other9.jpg"]
