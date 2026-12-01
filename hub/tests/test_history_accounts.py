"""History from a linked YouTube account, from a Google Takeout file, and the Reddit posts the
Library lane reads in Duet's browser and files with history_add_items.

Google is stood in for by a fake behind an httpx MockTransport, so the hub's real requests
(headers, forms, paging) are what the fake sees. No test reaches the network, and nothing in the
hub talks to Reddit any more."""
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "companion"))

from lanes_companion import history as c_history  # noqa: E402

from lanes_hub.auth import OWNER, HubAuth  # noqa: E402
from lanes_hub.config import Config  # noqa: E402
from lanes_hub.connectors import history  # noqa: E402
from lanes_hub.server import build  # noqa: E402
from test_companion import Wire  # noqa: E402
from test_hub import PASSWORD, URL, call, make, new_store, sign_in, stored  # noqa: E402
from test_people import account_login, csrf_of, join  # noqa: E402

KEYS = {"GOOGLE_CLIENT_ID": "gid", "GOOGLE_CLIENT_SECRET": "gsecret"}


def like(i: int, title: str = "") -> dict:
    return {"id": f"vid{i}", "snippet": {"title": title or f"Liked video {i} on latte art", "channelTitle": "Barista Channel",
                                         "publishedAt": "2025-01-0%dT10:00:00Z" % (i % 9 + 1)}}


class Fake:
    """Google, as far as the hub uses it."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.codes = {"g-good": "yt-sam", "g-alex": "yt-alex"}   # one-time codes -> account
        self.access: dict[str, str] = {}    # access token -> account
        self.refresh: dict[str, str] = {}   # refresh token -> account
        self.revoked: list[str] = []
        self.likes = [like(i) for i in range(3)]
        self.n = 0

    def issue(self, account: str, refresh: bool = True) -> dict:
        self.n += 1
        token = f"acc-{account}-{self.n}"
        self.access[token] = account
        out = {"access_token": token, "token_type": "bearer", "expires_in": 3600}
        if refresh:
            out["refresh_token"] = f"ref-{account}-{self.n}"
            self.refresh[out["refresh_token"]] = account
        return out

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        url = request.url
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.method == "POST" else {}
        assert request.headers["user-agent"] == history.AGENT
        assert "reddit" not in url.host
        if url.host == "oauth2.googleapis.com" and url.path == "/token":
            assert form["client_id"] == "gid" and form["client_secret"] == "gsecret"
            return self.grant(form)
        if url.host == "oauth2.googleapis.com" and url.path == "/revoke":
            self.revoked.append(form["token"])
            self.refresh.pop(form["token"], None)
            return httpx.Response(200)
        account = self.access.get(request.headers.get("authorization", "").removeprefix("Bearer "))
        if account is None:
            return httpx.Response(401, json={"error": 401})
        if url.host == "www.googleapis.com":
            what = url.path.removeprefix("/youtube/v3/")
            if what == "videos":
                assert url.params["myRating"] == "like"
                return httpx.Response(200, json=self.page(self.likes, url.params))
            if what == "playlists":
                return httpx.Response(200, json={"items": [{"id": "PL1", "snippet": {"title": "Kitchen ideas"}}]})
            if what == "playlistItems":
                return httpx.Response(200, json={"items": [
                    {"snippet": {"title": "Sourdough at home", "publishedAt": "2026-02-01T09:00:00Z",
                                 "videoOwnerChannelTitle": "Bread Maker", "resourceId": {"videoId": "bread1"}}},
                    {"snippet": {"title": "Deleted video", "publishedAt": "2026-02-02T09:00:00Z",
                                 "resourceId": {"videoId": "gone1"}}}]})
            if what == "subscriptions":
                return httpx.Response(200, json={"items": [{"snippet": {"title": "Woodworking Weekly",
                                                                        "publishedAt": "2024-06-01T00:00:00Z",
                                                                        "resourceId": {"channelId": "UCwood"}}}]})
        raise AssertionError(f"unexpected request {request.method} {url}")

    def grant(self, form: dict) -> httpx.Response:
        scope = history.YOUTUBE_SCOPE
        if form["grant_type"] == "authorization_code":
            account = self.codes.pop(form["code"], None)   # a code works once
            if account is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={**self.issue(account), "scope": scope})
        account = self.refresh.get(form.get("refresh_token", ""))
        if account is None:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(200, json={**self.issue(account, refresh=False), "scope": scope})   # Google keeps the refresh token

    @staticmethod
    def page(items: list, params) -> dict:
        start, size = int(params.get("pageToken", 0)), int(params.get("maxResults", 5))
        return {"items": items[start:start + size], **({"nextPageToken": str(start + size)} if start + size < len(items) else {})}

    def asked(self, path: str) -> int:
        return sum(1 for r in self.calls if r.url.path == path)


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(history, "TRANSPORT", httpx.MockTransport(f))
    history._busy.clear()
    history._pause.clear()
    return f


@pytest.fixture
def owner(tmp_path, fake):
    app, store = make(tmp_path, connectors=[history.connector], settings=KEYS)
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        account_login(client, None, PASSWORD)
        yield client, store, token


FORM = re.compile(r'name="nonce" value="([^"]+)"><input type="hidden" name="service" value="(\w+)">'
                  r'<input type="hidden" name="action" value="(\w+)">')


def forms(client) -> dict:
    page = client.get("/link/history/accounts")
    assert page.status_code == 200, page.text
    return {service: (nonce, action) for nonce, service, action in FORM.findall(page.text)}


def start(client, service: str = "youtube"):
    nonce, action = forms(client)[service]
    assert action == "link"
    r = client.post("/link/history/accounts", data={"nonce": nonce, "service": service, "action": "link"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    target = urlparse(r.headers["location"])
    return target, {k: v[0] for k, v in parse_qs(target.query).items()}


def link(client, code: str) -> httpx.Response:
    _, q = start(client)
    return client.get("/link/history/youtube", params={"state": q["state"], "code": code})


# ---------------------------------------------------------------- linking YouTube

def test_linking_youtube_from_the_account_page_is_one_time_and_asks_for_a_lasting_read_only_sign_in(owner, fake):
    client, store, token = owner
    page = client.get("/account").text
    assert "YouTube</strong>: Not linked" in page and "Reddit needs no link here" in page
    r = client.post("/account/link", data={"source": "history", "csrf": csrf_of(page)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"{URL}/link/history/accounts"
    assert set(forms(client)) == {"youtube"}                                  # Reddit has no button any more
    assert "sign in to Reddit in Claude's own browser" in client.get("/link/history/accounts").text
    assert client.get("/link/history/reddit").status_code == 404

    target, q = start(client)
    assert target.netloc == "accounts.google.com" and target.path == "/o/oauth2/v2/auth"
    assert q["scope"] == "https://www.googleapis.com/auth/youtube.readonly"
    assert q["access_type"] == "offline" and q["prompt"] == "consent" and q["redirect_uri"] == f"{URL}/link/history/youtube"
    assert client.get("/link/history/youtube", params={"state": "forged", "code": "g-good"}).status_code == 400
    refused = client.get("/link/history/youtube", params={"state": q["state"], "code": "stolen"})
    assert refused.status_code == 502 and store.get_doc(OWNER, "history", "youtube_token") is None
    assert client.get("/link/history/youtube", params={"state": q["state"], "code": "g-good"}).status_code == 400   # spent
    assert link(client, "g-good").status_code == 200
    assert "YouTube: linked" in client.get("/account").text

    # The page's form value works once, and a form from another site is ignored.
    nonce, action = forms(client)["youtube"]
    assert action == "unlink"
    assert client.post("/link/history/accounts", data={"nonce": nonce, "service": "youtube", "action": "unlink"},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/link/history/accounts", data={"nonce": "made-up", "service": "youtube", "action": "unlink"}).status_code == 403
    assert store.get_doc(OWNER, "history", "youtube_token") is not None

    synced = call(client, "history_sync_accounts", token=token)
    assert synced["synced"]["youtube"]["new"] == {"youtube-like": 3, "youtube-playlist": 1, "youtube-subscription": 1}
    found = call(client, "history_recall", {"query": "latte"}, token)["pages"]
    assert len(found) == 3 and found[0]["kind"] == "youtube-like" and found[0]["how"] == "liked on YouTube"
    assert found[0]["context"] == "Barista Channel" and "published" in found[0]["time_is"] and "visits" not in found[0]
    bread = call(client, "history_recall", {"query": "sourdough"}, token)["pages"]
    assert bread[0]["kind"] == "youtube-playlist" and bread[0]["context"] == "playlist: Kitchen ideas / Bread Maker"
    assert call(client, "history_recall", {"query": "deleted video"}, token)["pages"] == []
    assert call(client, "history_recall", {"query": "woodworking"}, token)["pages"][0]["url"] == "https://www.youtube.com/channel/UCwood"
    status = call(client, "history_status", token=token)
    assert set(status["accounts"]) == {"youtube"} and status["accounts"]["youtube"]["linked"]


def test_a_callback_carrying_another_persons_state_links_nothing(tmp_path, fake):
    config = Config(public_url=URL, data_dir=tmp_path, mode="multi", connectors=("history",), default_connectors=("history",),
                    settings=KEYS)
    store = new_store(tmp_path)
    app = build(config, store, [history.connector])
    with TestClient(app, base_url=URL) as client:
        auth = HubAuth(store, config)
        tokens = {name: join(client, store, auth, name) for name in ("sam", "alex")}
        account_login(client, "sam", "sam's long password")
        _, q = start(client)                                  # sam starts linking...
        account_login(client, "alex", "alex's long password")
        r = client.get("/link/history/youtube", params={"state": q["state"], "code": "g-alex"})   # ...alex's browser finishes
        assert r.status_code == 403 and "different hub account" in r.text
        assert store.get_doc("sam", "history", "youtube_token") is None and store.get_doc("alex", "history", "youtube_token") is None
        assert client.get("/link/history/youtube", params={"state": q["state"], "code": "g-alex"}).status_code == 400   # and it is spent

        # No hub session in the browser at all: refused the same way.
        _, q = start(client)
        client.cookies.clear()
        assert client.get("/link/history/youtube", params={"state": q["state"], "code": "g-alex"}).status_code == 403
        assert client.get("/link/history/accounts", follow_redirects=False).headers["location"] == "/account/login"

        # Each links their own; neither sees the other's tokens.
        account_login(client, "sam", "sam's long password")
        assert link(client, "g-good").status_code == 200
        account_login(client, "alex", "alex's long password")
        assert link(client, "g-alex").status_code == 200
        assert store.get_doc("sam", "history", "youtube_token")["access"].startswith("acc-yt-sam")
        assert store.get_doc("alex", "history", "youtube_token")["access"].startswith("acc-yt-alex")
        text = json.dumps(call(client, "history_status", token=tokens["alex"]))
        assert "acc-" not in text and "ref-" not in text and "sam" not in text


# ---------------------------------------------------------------- syncing YouTube

def test_paging_stops_at_items_already_kept_and_a_large_backlog_is_capped_per_sync(owner, fake, monkeypatch):
    client, store, token = owner
    monkeypatch.setattr(history, "MAX_PAGES", 2)
    fake.likes = [like(i) for i in range(250)]
    link(client, "g-good")
    first = call(client, "history_sync_accounts", token=token)["synced"]["youtube"]["new"]
    assert first["youtube-like"] == 100                                   # two pages of 50, then it stops for now
    assert "Still fetching" in call(client, "history_status", token=token)["accounts"]["youtube"]["note"]
    assert call(client, "history_sync_accounts", token=token)["synced"]["youtube"]["new"]["youtube-like"] == 100
    assert call(client, "history_sync_accounts", token=token)["synced"]["youtube"]["new"]["youtube-like"] == 50
    assert "note" not in call(client, "history_status", token=token)["accounts"]["youtube"]

    fake.likes = [like(1000, "Brand new like"), like(1001, "Another new like")] + fake.likes
    before = fake.asked("/youtube/v3/videos")
    assert call(client, "history_sync_accounts", token=token)["synced"]["youtube"]["new"]["youtube-like"] == 2
    assert fake.asked("/youtube/v3/videos") - before == 1                 # the first page already held kept items
    new = call(client, "history_recent", {"hours": 24 * 60, "kind": "youtube-like", "limit": 100}, token)["pages"]
    assert {p["title"] for p in new if "first noticed" in p["time_is"]} == {"Brand new like", "Another new like"}
    assert store.run("select count(*) from activity where user=? and kind='youtube-like'", (OWNER,))[0][0] == 252


def test_an_expired_access_token_is_refreshed(owner, fake):
    client, store, token = owner
    link(client, "g-good")
    call(client, "history_sync_accounts", token=token)
    tok = store.get_doc(OWNER, "history", "youtube_token")
    store.put_doc(OWNER, "history", "youtube_token", {**tok, "expires": 0})
    before = fake.asked("/token")
    assert "error" not in call(client, "history_sync_accounts", token=token)["synced"]["youtube"]
    assert fake.asked("/token") == before + 1
    after = store.get_doc(OWNER, "history", "youtube_token")
    assert after["access"] != tok["access"] and after["refresh"] == tok["refresh"]
    # A token the service has stopped accepting early is refreshed once and the call repeated.
    fake.access.pop(after["access"])
    assert "error" not in call(client, "history_sync_accounts", token=token)["synced"]["youtube"]
    assert store.get_doc(OWNER, "history", "youtube_token")["access"] != after["access"]


def test_a_revoked_sign_in_is_flagged_and_what_was_kept_is_still_found(owner, fake):
    client, store, token = owner
    link(client, "g-good")
    call(client, "history_sync_accounts", token=token)
    fake.access.clear()
    fake.refresh.clear()                                                  # the person revoked the app at Google
    assert call(client, "history_sync_accounts", token=token)["synced"]["youtube"] == {"needs_signin": True}
    youtube = call(client, "history_status", token=token)["accounts"]["youtube"]
    assert not youtube["linked"] and "link YouTube again" in youtube["needs_attention"]
    assert store.get_doc(OWNER, "history", "youtube_token") is None
    assert call(client, "history_recall", {"query": "latte"}, token)["pages"][0]["kind"] == "youtube-like"
    assert "needs to be linked again" in client.get("/account").text.lower()
    assert "Link it again" in client.get("/link/history/accounts").text


def test_unlinking_forgets_and_revokes_the_tokens_and_tokens_are_never_kept_in_the_clear(owner, fake):
    client, store, token = owner
    link(client, "g-good")
    call(client, "history_sync_accounts", token=token)
    tok = store.get_doc(OWNER, "history", "youtube_token")
    raw = stored(store)
    assert tok["access"].encode() not in raw and tok["refresh"].encode() not in raw
    text = json.dumps([call(client, n, token=token) for n in ("history_status", "history_link_account")])
    assert "acc-" not in text and "ref-" not in text
    audit = (store.data_dir / "audit.jsonl").read_text()
    assert "acc-" not in audit and "ref-" not in audit

    nonce, action = forms(client)["youtube"]
    assert action == "unlink"
    client.post("/link/history/accounts", data={"nonce": nonce, "service": "youtube", "action": "unlink"})
    assert store.get_doc(OWNER, "history", "youtube_token") is None and tok["refresh"] in fake.revoked
    assert call(client, "history_recall", {"query": "latte"}, token)["pages"]   # what was fetched stays until deleted

    fake.codes["g-again"] = "yt-sam"
    assert link(client, "g-again").status_code == 200
    again = store.get_doc(OWNER, "history", "youtube_token")
    client.post("/account/unlink", data={"source": "history", "csrf": csrf_of(client.get("/account").text)})
    assert store.get_doc(OWNER, "history", "youtube_token") is None and again["refresh"] in fake.revoked


def test_youtube_not_set_up_is_reported_as_unavailable_and_reddit_is_never_linked_on_the_hub(tmp_path, fake):
    app, store = make(tmp_path, connectors=[history.connector])
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        accounts = call(client, "history_status", token=token)["accounts"]
        assert accounts == {"youtube": accounts["youtube"]} and accounts["youtube"]["available"] is False
        assert "not available on this hub" in accounts["youtube"]["note"]
        assert "YouTube is not available" in call(client, "history_link_account", {"service": "youtube"}, token)["error"]
        assert "Duet's browser" in call(client, "history_link_account", {"service": "reddit"}, token)["error"]
        assert "not available" in call(client, "history_recall", {"query": "x", "kind": "youtube-like"}, token)["note"]
        assert "note" not in call(client, "history_recall", {"query": "x", "kind": "reddit-saved"}, token)
        assert "YouTube is not available" in call(client, "history_sync_accounts", token=token)["error"]
        account_login(client, None, PASSWORD)
        assert "<strong>YouTube</strong>: not available on this hub" in client.get("/link/history/accounts").text
        assert "YouTube is not set up on this hub" in client.get("/account").text
    app, store = make(tmp_path, connectors=[history.connector], settings=KEYS)   # same data folder (same database on Postgres)
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        assert "no account is linked" in call(client, "history_sync_accounts", token=token)["error"]
    assert not fake.calls


def test_reddit_settings_and_a_stored_reddit_sign_in_from_the_old_version_are_ignored(tmp_path, fake):
    old = {**KEYS, "REDDIT_CLIENT_ID": "rid", "REDDIT_CLIENT_SECRET": "rsecret", "REDDIT_USERNAME": "hubdev"}
    app, store = make(tmp_path, connectors=[history.connector], settings=old)
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        store.put_doc(OWNER, "history", "reddit_token", {"access": "acc-old", "refresh": "ref-old", "expires": 0, "name": "sam_r"})
        store.run_many("insert into activity(user, kind, item, ts, dated, url, host, title, context) values(?,?,?,?,?,?,?,?,?)",
                       [(OWNER, "reddit-saved", "t3_old1", time.time() - 9 * 86400, "posted",
                         "https://www.reddit.com/r/espresso/comments/old1/x/", "reddit.com", "An old saved grinder post", "r/espresso")])
        status = call(client, "history_status", token=token)
        assert "reddit" not in status["accounts"] and status["reddit"]["saved"] == 1
        assert call(client, "history_recall", {"query": "grinder"}, token)["pages"][0]["time_is"].startswith("when it was posted")
        # The old row's key is Reddit's own id, so the lane filing the same post again adds nothing.
        again = call(client, "history_add_items", {"kind": "reddit-saved", "items": [
            {"title": "An old saved grinder post", "url": "https://old.reddit.com/r/espresso/comments/old1/"}]}, token)
        assert again["new"] == 0 and again["already_known"] == 1
    assert not fake.calls                                                 # nothing reached Reddit, or anywhere


# ---------------------------------------------------------------- Reddit, filed by the Library lane

def add(client, items, kind="reddit-saved", token=None) -> dict:
    return call(client, "history_add_items", {"kind": kind, "items": items}, token)


@pytest.fixture
def lane(tmp_path):
    app, store = make(tmp_path, auth="none", connectors=[history.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store


def test_reddit_addresses_are_checked_and_one_post_in_any_form_is_one_row(lane):
    client, store = lane
    got = add(client, [
        {"title": "Best hand grinder under $100?", "url": "https://www.reddit.com/r/espresso/comments/abc123/best_hand_grinder/?utm_source=share#top"},
        {"title": "Best hand grinder under $100?", "url": "https://old.reddit.com/r/espresso/comments/ABC123/"},        # same post
        {"title": "Comment in: Heat pump rebates", "url": "https://reddit.com/r/heatpumps/comments/def456/rebates/ghi789/"},
        {"title": "A profile post", "url": "https://www.reddit.com/user/someone_else/comments/jkl012/my_post/"},
        {"title": "Elsewhere", "url": "https://example.com/r/espresso/comments/abc123/"},
        {"title": "Lookalike", "url": "https://reddit.com.evil.example/r/x/comments/zz1/"},
        {"title": "Plain http", "url": "http://www.reddit.com/r/espresso/comments/mno345/"},
        {"title": "A subreddit, not a post", "url": "https://www.reddit.com/r/espresso/"},
        {"title": "", "url": "https://www.reddit.com/r/espresso/comments/pqr678/"},
        {"title": "No address"},
    ])
    assert got["new"] == 3 and got["already_known"] == 1 and got["refused"] == 6
    assert got["refused_why"] == {"not on reddit.com": 2, "not an https address": 1,
                                  "not the address of a Reddit post or comment": 1, "no title": 1, "no url": 1}
    rows = {r[0]: r[1:] for r in store.run("select item, url, host, context from activity where user=? order by item", (OWNER,))}
    assert rows == {"t3_abc123": ("https://www.reddit.com/r/espresso/comments/abc123/", "reddit.com", "r/espresso"),
                    "t1_ghi789": ("https://www.reddit.com/r/heatpumps/comments/def456/comment/ghi789/", "reddit.com", "r/heatpumps"),
                    "t3_jkl012": ("https://www.reddit.com/comments/jkl012/", "reddit.com", "")}
    assert b"someone_else" not in stored(store)                           # a profile post's address names no one

    # Read again later, from another form of the address: nothing new, and the reply says to stop paging.
    later = add(client, [{"title": "Best hand grinder under $100?", "url": "https://reddit.com/r/espresso/comments/abc123/x"}])
    assert later["new"] == 0 and later["already_known"] == 1 and "stop paging" in later["next"]
    assert "next" not in got


def test_the_subreddit_comes_from_the_address_not_the_caller(lane):
    client, store = lane
    add(client, [{"title": "Grinder", "url": "https://www.reddit.com/r/espresso/comments/a1/", "context": "r/somethingelse"},
                 {"title": "No sub in it", "url": "https://www.reddit.com/comments/b2/", "context": "r/coffee"},
                 {"title": "Bad context", "url": "https://www.reddit.com/comments/c3/", "context": "posted by u/someone in r/x"},
                 {"title": "Profile sub", "url": "https://www.reddit.com/r/u_someone/comments/d4/"}])
    rows = dict(store.run("select item, context from activity where user=?", (OWNER,)))
    assert rows == {"t3_a1": "r/espresso", "t3_b2": "r/coffee", "t3_c3": "", "t3_d4": ""}
    assert b"u_someone" not in stored(store)


def test_unknown_kinds_are_refused_and_only_the_known_fields_reach_the_database(lane):
    client, store = lane
    assert "kind must be one of reddit-saved, reddit-upvoted" in add(client, [], kind="youtube-like")["error"]
    assert "kind must be one of" in add(client, [], kind="tiktok")["error"]
    got = add(client, [{"title": "Espresso\x00 shot\x1b[31m  timing‮​ guide\n\tpart two",
                        "url": "https://www.reddit.com/r/espresso/comments/e5/\x07",
                        "author": "another_person", "body": "their private comment text", "selftext": "private post words",
                        "score": 9001, "user": "someone-else-entirely", "kind": "browser"}], kind="reddit-upvoted")
    assert got["new"] == 1
    (row,) = store.run("select user, kind, item, title, url, context from activity", ())
    assert row == (OWNER, "reddit-upvoted", "t3_e5", "Espresso shot [31m timing guide part two",
                   "https://www.reddit.com/r/espresso/comments/e5/", "r/espresso")
    raw = stored(store)
    for gone in (b"another_person", b"their private comment text", b"private post words", b"someone-else-entirely"):
        assert gone not in raw


def test_caps_on_title_items_per_call_and_items_kept_per_kind(lane, monkeypatch):
    client, store = lane
    long = add(client, [{"title": "x" * 1000, "url": "https://www.reddit.com/r/a_b/comments/t1/"}])
    assert long["new"] == 1 and len(store.run("select title from activity", ())[0][0]) == history.TITLE_MAX

    many = [{"title": f"Post {i}", "url": f"https://www.reddit.com/r/espresso/comments/p{i}/"} for i in range(130)]
    got = add(client, many)
    assert got["new"] == 100 and got["refused"] == 30 and "send the rest in another call" in next(iter(got["refused_why"]))

    monkeypatch.setattr(history, "KIND_MAX", 50)
    dated = [{"title": f"Old {i}", "url": f"https://www.reddit.com/r/espresso/comments/o{i}/", "when": "2015-06-01"}
             for i in range(5)]
    got = add(client, dated)
    assert got["new"] == 5 and got["kept_of_this_kind"] == 50 and "56 of the oldest-dated" in got["dropped_oldest"]
    assert store.run("select count(*) from activity where user=? and kind='reddit-saved'", (OWNER,))[0][0] == 50
    assert add(client, [{"title": "Fresh", "url": "https://www.reddit.com/r/x1/comments/f1/"}], kind="reddit-upvoted")["new"] == 1


def test_dates_given_and_not_given_and_how_recall_and_recent_describe_them(lane):
    client, store = lane
    got = add(client, [
        {"title": "Sourdough starter tips", "url": "https://www.reddit.com/r/Breadit/comments/s1/", "when": "2024-03-14"},
        {"title": "Sourdough hydration chart", "url": "https://www.reddit.com/r/Breadit/comments/s2/"},
        {"title": "Sourdough from the future", "url": "https://www.reddit.com/r/Breadit/comments/s3/", "when": "2999-01-01"},
        {"title": "Sourdough nonsense date", "url": "https://www.reddit.com/r/Breadit/comments/s4/", "when": "last tuesday"},
    ])
    assert got["new"] == 4 and "2 'when' value(s)" in got["dates_ignored"]
    add(client, [{"title": "Sourdough oven spring", "url": "https://www.reddit.com/r/Breadit/comments/s5/"}], kind="reddit-upvoted")
    found = {p["title"]: p for p in call(client, "history_recall", {"query": "sourdough"})["pages"]}
    assert found["Sourdough starter tips"]["time_is"].startswith("when it was posted")
    assert found["Sourdough starter tips"]["last_visited"].startswith("2024-03-1")
    assert "first noticed" in found["Sourdough hydration chart"]["time_is"]
    assert found["Sourdough hydration chart"]["how"] == "saved on Reddit" and found["Sourdough hydration chart"]["context"] == "r/Breadit"
    assert found["Sourdough oven spring"]["kind"] == "reddit-upvoted" and found["Sourdough oven spring"]["how"] == "upvoted on Reddit"
    assert "visits" not in found["Sourdough oven spring"]
    assert {p["kind"] for p in call(client, "history_recall", {"query": "sourdough", "kind": "reddit-upvoted"})["pages"]} == {"reddit-upvoted"}
    recent = call(client, "history_recent", {"hours": 24, "kind": "reddit"})["pages"]
    assert {p["title"] for p in recent} == {"Sourdough hydration chart", "Sourdough from the future",
                                            "Sourdough nonsense date", "Sourdough oven spring"}   # the dated one is old
    assert {p["title"] for p in call(client, "history_recent", {"host": "reddit.com"})["pages"]} == {p["title"] for p in recent}

    status = call(client, "history_status")
    assert status["kinds"]["reddit-saved"] == 4 and status["kinds"]["reddit-upvoted"] == 1
    assert status["reddit"]["saved"] == 4 and status["reddit"]["upvoted"] == 1 and status["reddit"]["last_added"]
    assert "Library lane reads" in status["reddit"]["note"]


def test_two_people_never_see_each_others_reddit_items(tmp_path):
    config = Config(public_url=URL, data_dir=tmp_path, mode="multi", connectors=("history",), default_connectors=("history",))
    store = new_store(tmp_path)
    app = build(config, store, [history.connector])
    with TestClient(app, base_url=URL) as client:
        auth = HubAuth(store, config)
        sam, alex = (join(client, store, auth, name) for name in ("sam", "alex"))
        post = {"title": "Knitting a scarf", "url": "https://www.reddit.com/r/knitting/comments/k1/"}
        assert add(client, [post], token=alex)["new"] == 1
        assert add(client, [post], token=sam)["new"] == 1                  # the same post is new for each person
        add(client, [{"title": "Grinder deals", "url": "https://www.reddit.com/r/espresso/comments/g1/"}], token=sam)
        assert call(client, "history_recall", {"query": "grinder"}, alex)["pages"] == []
        assert [p["title"] for p in call(client, "history_recent", {"kind": "reddit"}, alex)["pages"]] == ["Knitting a scarf"]
        assert call(client, "history_status", token=alex)["reddit"]["saved"] == 1
        assert call(client, "history_status", token=sam)["reddit"]["saved"] == 2


def test_kind_filters_and_the_rollup_by_kind(lane):
    client, store = lane
    now = time.time()
    store.run_many("insert into visits(user, source, ts, url, host, title) values(?,?,?,?,?,?)", [
        (OWNER, "chrome:Default", now - 60, "https://example.com/grinders", "example.com", "Grinder reviews"),
        (OWNER, "takeout:youtube", now - 120, "https://www.youtube.com/watch?v=g1", "youtube.com", "Grinder teardown"),
    ])
    add(client, [{"title": f"Post {i} about grinders", "url": f"https://www.reddit.com/r/espresso/comments/q{i}/"} for i in range(3)])
    found = call(client, "history_recall", {"query": "grinder"})["pages"]
    assert {p["kind"] for p in found} == {"browser", "youtube-watch", "reddit-saved"}
    browser = next(p for p in found if p["kind"] == "browser")
    assert browser["how"] == "visited in a browser" and browser["visits"] == 1 and "time_is" not in browser
    assert {p["kind"] for p in call(client, "history_recall", {"query": "grinder", "kind": "youtube"})["pages"]} == {"youtube-watch"}
    assert {p["kind"] for p in call(client, "history_recall", {"query": "grinder", "kind": "reddit"})["pages"]} == {"reddit-saved"}
    assert [p["kind"] for p in call(client, "history_recent", {"kind": "browser"})["pages"]] == ["browser"]
    assert "kind must be one of" in call(client, "history_recall", {"query": "x", "kind": "tiktok"})["error"]
    by_kind = {k["kind"]: k["items"] for k in call(client, "history_rollup")["by_kind"]}
    assert by_kind == {"browser": 1, "youtube-watch": 1, "reddit-saved": 3}
    assert call(client, "history_status")["kinds"]["youtube-watch"] == 1


# ---------------------------------------------------------------- Google Takeout, through the companion

def takeout_entry(when: float, title: str | None, video: str | None, channel: str = "Coffee Lab", ad: bool = False) -> dict:
    e = {"header": "YouTube", "time": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(when)), "products": ["YouTube"]}
    if title is not None:
        e["title"] = title
    if video:
        e["titleUrl"] = f"https://www.youtube.com/watch?v={video}&t=42s"
        e["subtitles"] = [{"name": channel, "url": "https://www.youtube.com/channel/UCx"}]
    if ad:
        e["details"] = [{"name": "From Google Ads"}]
    return e


def test_a_takeout_watch_history_is_sent_once_as_youtube_watches(tmp_path, monkeypatch):
    monkeypatch.setattr(c_history, "_takeout_seen", {})
    app, store = make(tmp_path / "hub", auth="none", connectors=[history.connector])
    folder = tmp_path / "Takeout" / "YouTube and YouTube Music" / "history"
    folder.mkdir(parents=True)
    now = time.time()
    entries = [
        takeout_entry(now - 3600, "Watched Dialing in espresso", "esp1"),
        takeout_entry(now - 7200, None, "notitle1"),                                       # no title at all
        takeout_entry(now - 9000, "Watched https://www.youtube.com/watch?v=addr1", "addr1"),  # address in place of a title
        takeout_entry(now - 10800, "Watched a video that has been removed", None),         # removed: no address
        takeout_entry(now - 12000, "Watched Buy this blender", "ad1", ad=True),
        takeout_entry(now - 500 * 86400, "Watched Something from long ago", "old1"),
    ]
    (folder / "watch-history.json").write_text(json.dumps(entries))
    settings = {"browsers": [], "takeout_file": str(tmp_path / "Takeout"), "keep_query_for": ["youtube.com"]}
    with TestClient(app, base_url=URL) as client:
        wire = Wire(client, store.add_device(OWNER, "laptop"))
        assert c_history.sync(wire, settings, log=lambda *_: None, found=[]) == {"visits": 3}
        sent = [v for _, p in wire.sent if p.get("source") == "takeout:youtube" for v in p["visits"]]
        assert {v["url"] for v in sent} == {"https://www.youtube.com/watch?v=esp1", "https://www.youtube.com/watch?v=notitle1",
                                            "https://www.youtube.com/watch?v=addr1"}   # &t= trimmed like a browser visit
        watched = call(client, "history_recall", {"query": "espresso", "kind": "youtube-watch"})["pages"]
        assert watched[0]["title"] == "Dialing in espresso (Coffee Lab)" and watched[0]["how"].startswith("watched on YouTube")
        assert {p["title"] for p in call(client, "history_recent", {"kind": "youtube-watch"})["pages"]} == \
            {"Dialing in espresso (Coffee Lab)", ""}

        wire.sent.clear()
        assert c_history.sync(wire, settings, log=lambda *_: None, found=[]) == {"visits": 0}
        assert not [p for _, p in wire.sent if p.get("action") == "visits"]      # the unchanged file is not re-read

        entries.insert(0, takeout_entry(now - 60, "Watched Milk steaming", "milk1"))   # a newer export
        (folder / "watch-history.json").write_text(json.dumps(entries))
        assert c_history.sync(wire, settings, log=lambda *_: None, found=[]) == {"visits": 1}
        assert [v["url"] for _, p in wire.sent if p.get("action") == "visits" for v in p["visits"]] == \
            ["https://www.youtube.com/watch?v=milk1"]

        # The exclude list applies too: a person who excludes youtube.com sends no watches.
        monkeypatch.setattr(c_history, "_takeout_seen", {})
        entries.insert(0, takeout_entry(now - 30, "Watched Latte art", "latte1"))
        (folder / "watch-history.json").write_text(json.dumps(entries))
        assert c_history.sync(wire, {**settings, "exclude_sites": ["youtube.com"]}, log=lambda *_: None, found=[])["visits"] == 0
        assert call(client, "history_status")["kinds"]["youtube-watch"] == 4
