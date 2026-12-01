"""History from linked YouTube and Reddit accounts, and from a Google Takeout file.

Reddit and Google are stood in for by one fake behind an httpx MockTransport, so the hub's real
requests (headers, forms, paging) are what the fake sees. No test reaches the network."""
import base64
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
from test_people import account_login, join  # noqa: E402

KEYS = {"REDDIT_CLIENT_ID": "rid", "REDDIT_CLIENT_SECRET": "rsecret", "REDDIT_USERNAME": "hubdev",
        "GOOGLE_CLIENT_ID": "gid", "GOOGLE_CLIENT_SECRET": "gsecret"}
NOW = time.time()


def post(i: int, sub: str = "espresso", title: str = "") -> dict:
    return {"kind": "t3", "data": {"name": f"t3_p{i}", "title": title or f"Post number {i} about grinders",
                                   "subreddit": sub, "author": "someone_else", "selftext": "private words",
                                   "permalink": f"/r/{sub}/comments/p{i}/post/", "created_utc": NOW - i * 3600}}


def comment(i: int) -> dict:
    return {"kind": "t1", "data": {"name": f"t1_c{i}", "link_title": "Best hand grinder?", "subreddit": "coffee",
                                   "author": "another_person", "body": "their comment text",
                                   "permalink": f"/r/coffee/comments/x/y/c{i}/", "created_utc": NOW - 50000}}


class Fake:
    """Reddit and Google, as far as the hub uses them."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.codes = {"r-good": "sam_r", "r-alex": "alex_r", "g-good": "yt-sam"}   # one-time codes -> account
        self.reddit = {"sam_r": {"saved": [post(i) for i in range(3)] + [comment(1)], "upvoted": [post(10, "heatpumps",
                                                                                                      "Heat pump rebates")]},
                       "alex_r": {"saved": [post(500, "knitting", "Alex knits a scarf")], "upvoted": []}}
        self.access: dict[str, str] = {}    # access token -> account
        self.refresh: dict[str, str] = {}   # refresh token -> account
        self.revoked: list[str] = []
        self.likes = [{"id": f"vid{i}", "snippet": {"title": f"Liked video {i} on latte art", "channelTitle": "Barista Channel",
                                                    "publishedAt": "2025-01-0%dT10:00:00Z" % (i + 1)}} for i in range(3)]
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
        assert request.headers["user-agent"] == "web:lanes-hub-history:0.1 (by /u/hubdev)"
        if url.host == "www.reddit.com" and url.path == "/api/v1/access_token":
            assert request.headers["authorization"] == "Basic " + base64.b64encode(b"rid:rsecret").decode()
            return self.grant(form, refresh_on_refresh=False)
        if url.host == "oauth2.googleapis.com" and url.path == "/token":
            assert form["client_id"] == "gid" and form["client_secret"] == "gsecret"
            return self.grant(form, refresh_on_refresh=False, scope=history.YOUTUBE_SCOPE)
        if url.path in ("/api/v1/revoke_token", "/revoke"):
            self.revoked.append(form["token"])
            self.refresh.pop(form["token"], None)
            return httpx.Response(200)
        account = self.access.get(request.headers.get("authorization", "").removeprefix("Bearer "))
        if account is None:
            return httpx.Response(401, json={"error": 401})
        if url.host == "oauth.reddit.com":
            limits = {"x-ratelimit-remaining": "90", "x-ratelimit-reset": "300", "x-ratelimit-used": "10"}
            if url.path == "/api/v1/me":
                return httpx.Response(200, json={"name": account}, headers=limits)
            m = re.fullmatch(r"/user/(\w+)/(saved|upvoted)", url.path)
            assert m and m.group(1) == account, url   # a person's lists are only ever asked for as that person
            return httpx.Response(200, json=self.listing(self.reddit[account][m.group(2)], url.params), headers=limits)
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

    def grant(self, form: dict, refresh_on_refresh: bool, scope: str = "history identity") -> httpx.Response:
        if form["grant_type"] == "authorization_code":
            account = self.codes.pop(form["code"], None)   # a code works once
            if account is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={**self.issue(account), "scope": scope})
        account = self.refresh.get(form.get("refresh_token", ""))
        if account is None:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(200, json={**self.issue(account, refresh=refresh_on_refresh), "scope": scope})

    @staticmethod
    def listing(items: list, params) -> dict:
        start = next((i + 1 for i, c in enumerate(items) if c["data"]["name"] == params.get("after")), 0)
        size = int(params.get("limit", 25))
        chunk = items[start:start + size]
        return {"kind": "Listing", "data": {"children": chunk,
                                            "after": chunk[-1]["data"]["name"] if start + size < len(items) else None}}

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


def start(client, service: str):
    nonce, action = forms(client)[service]
    assert action == "link"
    r = client.post("/link/history/accounts", data={"nonce": nonce, "service": service, "action": "link"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    target = urlparse(r.headers["location"])
    return target, {k: v[0] for k, v in parse_qs(target.query).items()}


def link(client, service: str, code: str) -> httpx.Response:
    _, q = start(client, service)
    return client.get(f"/link/history/{service}", params={"state": q["state"], "code": code})


# ---------------------------------------------------------------- linking

def test_linking_reddit_from_the_account_page_is_one_time_and_bound_to_the_person(owner, fake):
    client, store, token = owner
    page = client.get("/account").text
    assert "YouTube and Reddit</strong>: Not linked" in page
    from test_people import csrf_of
    r = client.post("/account/link", data={"source": "history", "csrf": csrf_of(page)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"{URL}/link/history/accounts"

    target, q = start(client, "reddit")
    assert target.netloc == "www.reddit.com" and target.path == "/api/v1/authorize"
    assert q["duration"] == "permanent" and q["scope"] == "history identity" and q["response_type"] == "code"
    assert q["redirect_uri"] == f"{URL}/link/history/reddit" and q["client_id"] == "rid"
    assert client.get("/link/history/reddit", params={"state": "forged", "code": "r-good"}).status_code == 400
    assert client.get("/link/history/youtube", params={"state": q["state"], "code": "r-good"}).status_code == 400   # wrong service
    # (that refusal did not use the state up: a state is only spent by its own service's callback)
    done = client.get("/link/history/reddit", params={"state": q["state"], "code": "r-good"})
    assert done.status_code == 200 and "linked" in done.text
    assert client.get("/link/history/reddit", params={"state": q["state"], "code": "r-good"}).status_code == 400   # replayed
    assert store.get_doc(OWNER, "history", "reddit_token")["name"] == "sam_r"
    assert "Reddit: linked" in client.get("/account").text

    # The page's form value works once, and a form from another site is ignored.
    nonce, _ = forms(client)["youtube"]
    assert client.post("/link/history/accounts", data={"nonce": nonce, "service": "youtube", "action": "link"},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/link/history/accounts", data={"nonce": "made-up", "service": "youtube", "action": "link"}).status_code == 403
    assert client.post("/link/history/accounts", data={"nonce": nonce, "service": "youtube", "action": "link"},
                       follow_redirects=False).status_code == 303
    assert client.post("/link/history/accounts", data={"nonce": nonce, "service": "youtube", "action": "link"}).status_code == 403

    status = call(client, "history_status", token=token)
    assert status["accounts"]["reddit"]["linked"] and not status["accounts"]["youtube"]["linked"]
    assert status["kinds"] == {"reddit-saved": 4, "reddit-upvoted": 1}


def test_linking_youtube_asks_for_a_lasting_read_only_sign_in(owner, fake):
    client, store, token = owner
    target, q = start(client, "youtube")
    assert target.netloc == "accounts.google.com" and target.path == "/o/oauth2/v2/auth"
    assert q["scope"] == "https://www.googleapis.com/auth/youtube.readonly"
    assert q["access_type"] == "offline" and q["prompt"] == "consent" and q["redirect_uri"] == f"{URL}/link/history/youtube"
    refused = client.get("/link/history/youtube", params={"state": q["state"], "code": "stolen"})
    assert refused.status_code == 502 and store.get_doc(OWNER, "history", "youtube_token") is None
    assert client.get("/link/history/youtube", params={"state": q["state"], "code": "g-good"}).status_code == 400   # spent
    assert link(client, "youtube", "g-good").status_code == 200

    synced = call(client, "history_sync_accounts", token=token)
    assert synced["synced"]["youtube"]["new"] == {"youtube-like": 3, "youtube-playlist": 1, "youtube-subscription": 1}
    found = call(client, "history_recall", {"query": "latte"}, token)["pages"]
    assert len(found) == 3 and found[0]["kind"] == "youtube-like" and found[0]["how"] == "liked on YouTube"
    assert found[0]["context"] == "Barista Channel" and "published" in found[0]["time_is"] and "visits" not in found[0]
    bread = call(client, "history_recall", {"query": "sourdough"}, token)["pages"]
    assert bread[0]["kind"] == "youtube-playlist" and bread[0]["context"] == "playlist: Kitchen ideas / Bread Maker"
    assert call(client, "history_recall", {"query": "deleted video"}, token)["pages"] == []
    assert call(client, "history_recall", {"query": "woodworking"}, token)["pages"][0]["url"] == "https://www.youtube.com/channel/UCwood"


def test_a_callback_carrying_another_persons_state_links_nothing(tmp_path, fake):
    config = Config(public_url=URL, data_dir=tmp_path, mode="multi", connectors=("history",), default_connectors=("history",),
                    settings=KEYS)
    store = new_store(tmp_path)
    app = build(config, store, [history.connector])
    with TestClient(app, base_url=URL) as client:
        auth = HubAuth(store, config)
        tokens = {name: join(client, store, auth, name) for name in ("sam", "alex")}
        account_login(client, "sam", "sam's long password")
        _, q = start(client, "reddit")                       # sam starts linking...
        account_login(client, "alex", "alex's long password")
        r = client.get("/link/history/reddit", params={"state": q["state"], "code": "r-alex"})   # ...alex's browser finishes
        assert r.status_code == 403 and "different hub account" in r.text
        assert store.get_doc("sam", "history", "reddit_token") is None and store.get_doc("alex", "history", "reddit_token") is None
        assert client.get("/link/history/reddit", params={"state": q["state"], "code": "r-alex"}).status_code == 400   # and it is spent

        # No hub session in the browser at all: refused the same way.
        _, q = start(client, "reddit")
        client.cookies.clear()
        assert client.get("/link/history/reddit", params={"state": q["state"], "code": "r-alex"}).status_code == 403
        assert client.get("/link/history/accounts", follow_redirects=False).headers["location"] == "/account/login"

        # Each links their own; neither sees the other's items or tokens.
        account_login(client, "sam", "sam's long password")
        assert link(client, "reddit", "r-good").status_code == 200
        account_login(client, "alex", "alex's long password")
        assert link(client, "reddit", "r-alex").status_code == 200
        sam = call(client, "history_recent", {"hours": 24 * 60, "limit": 100}, tokens["sam"])["pages"]
        alex = call(client, "history_recall", {"query": "scarf"}, tokens["alex"])["pages"]
        assert alex and all(p["context"] == "r/knitting" for p in alex)
        assert call(client, "history_recall", {"query": "scarf"}, tokens["sam"])["pages"] == []
        assert call(client, "history_recall", {"query": "grinders"}, tokens["alex"])["pages"] == []
        assert {p["context"] for p in sam} <= {"r/espresso", "r/coffee", "r/heatpumps"}
        assert store.get_doc("sam", "history", "reddit_token")["name"] == "sam_r"
        assert store.get_doc("alex", "history", "reddit_token")["name"] == "alex_r"
        text = json.dumps(call(client, "history_status", token=tokens["alex"]))
        assert "acc-" not in text and "ref-" not in text and "sam" not in text


# ---------------------------------------------------------------- syncing

def test_reddit_items_keep_title_and_subreddit_but_not_authors_or_text(owner, fake):
    client, store, token = owner
    link(client, "reddit", "r-good")
    saved = call(client, "history_recall", {"query": "grinder", "kind": "reddit-saved"}, token)["pages"]
    assert {p["title"] for p in saved} == {"Post number 0 about grinders", "Post number 1 about grinders",
                                           "Post number 2 about grinders", "Comment in: Best hand grinder?"}
    assert saved[0]["how"] == "saved on Reddit" and saved[0]["url"].startswith("https://www.reddit.com/r/")
    raw = stored(store)
    for gone in (b"someone_else", b"another_person", b"private words", b"their comment text"):
        assert gone not in raw


def test_paging_stops_at_items_already_kept_and_a_large_backlog_is_capped_per_sync(owner, fake, monkeypatch):
    client, store, token = owner
    monkeypatch.setattr(history, "MAX_PAGES", 2)
    fake.reddit["sam_r"]["saved"] = [post(i) for i in range(250)]
    link(client, "reddit", "r-good")
    first = call(client, "history_sync_accounts", token=token)["synced"]["reddit"]["new"]
    assert first["reddit-saved"] == 200                                   # two pages of 100, then it stops for now
    assert "Still fetching" in call(client, "history_status", token=token)["accounts"]["reddit"]["note"]
    second = call(client, "history_sync_accounts", token=token)["synced"]["reddit"]["new"]
    assert second["reddit-saved"] == 50                                   # carries on where it left off
    assert "note" not in call(client, "history_status", token=token)["accounts"]["reddit"]

    fake.reddit["sam_r"]["saved"] = [post(-1, title="Brand new save"), post(-2, title="Another new save")] + fake.reddit["sam_r"]["saved"]
    before = fake.asked("/user/sam_r/saved")
    assert call(client, "history_sync_accounts", token=token)["synced"]["reddit"]["new"]["reddit-saved"] == 2
    assert fake.asked("/user/sam_r/saved") - before == 1                 # the first page already held kept items
    new = call(client, "history_recent", {"hours": 1, "kind": "reddit"}, token)["pages"]
    assert {p["title"] for p in new if "first noticed" in p["time_is"]} == {"Brand new save", "Another new save"}
    assert all("when it was posted" in p["time_is"] for p in new if p["title"].startswith("Post number"))   # the backlog
    assert store.run("select count(*) from activity where user=? and kind='reddit-saved'", (OWNER,))[0][0] == 252


def test_an_expired_access_token_is_refreshed(owner, fake):
    client, store, token = owner
    link(client, "reddit", "r-good")
    call(client, "history_sync_accounts", token=token)
    tok = store.get_doc(OWNER, "history", "reddit_token")
    store.put_doc(OWNER, "history", "reddit_token", {**tok, "expires": 0})
    before = fake.asked("/api/v1/access_token")
    assert "error" not in call(client, "history_sync_accounts", token=token)["synced"]["reddit"]
    assert fake.asked("/api/v1/access_token") == before + 1
    after = store.get_doc(OWNER, "history", "reddit_token")
    assert after["access"] != tok["access"] and after["refresh"] == tok["refresh"]   # Reddit keeps the same refresh token
    # A token the service has stopped accepting early is refreshed once and the call repeated.
    fake.access.pop(after["access"])
    assert "error" not in call(client, "history_sync_accounts", token=token)["synced"]["reddit"]
    assert store.get_doc(OWNER, "history", "reddit_token")["access"] != after["access"]


def test_a_revoked_sign_in_is_flagged_and_what_was_kept_is_still_found(owner, fake):
    client, store, token = owner
    link(client, "reddit", "r-good")
    call(client, "history_sync_accounts", token=token)
    fake.access.clear()
    fake.refresh.clear()                                                  # the person revoked the app at Reddit
    assert call(client, "history_sync_accounts", token=token)["synced"]["reddit"] == {"needs_signin": True}
    reddit = call(client, "history_status", token=token)["accounts"]["reddit"]
    assert not reddit["linked"] and "link Reddit again" in reddit["needs_attention"]
    assert store.get_doc(OWNER, "history", "reddit_token") is None
    assert call(client, "history_recall", {"query": "rebates"}, token)["pages"][0]["kind"] == "reddit-upvoted"
    assert "needs to be linked again" in client.get("/account").text.lower()
    assert "Link it again" in client.get("/link/history/accounts").text


def test_kind_filters_and_the_rollup_by_kind(owner, fake):
    client, store, token = owner
    link(client, "reddit", "r-good")
    now = time.time()
    store.run_many("insert into visits(user, source, ts, url, host, title) values(?,?,?,?,?,?)", [
        (OWNER, "chrome:Default", now - 60, "https://example.com/grinders", "example.com", "Grinder reviews"),
        (OWNER, "takeout:youtube", now - 120, "https://www.youtube.com/watch?v=g1", "youtube.com", "Grinder teardown"),
    ])
    found = call(client, "history_recall", {"query": "grinder"}, token)["pages"]
    assert {p["kind"] for p in found} == {"browser", "youtube-watch", "reddit-saved"}
    browser = next(p for p in found if p["kind"] == "browser")
    assert browser["how"] == "visited in a browser" and browser["visits"] == 1 and "time_is" not in browser
    assert {p["kind"] for p in call(client, "history_recall", {"query": "grinder", "kind": "youtube"}, token)["pages"]} == {"youtube-watch"}
    assert {p["kind"] for p in call(client, "history_recall", {"query": "grinder", "kind": "reddit"}, token)["pages"]} == {"reddit-saved"}
    assert [p["kind"] for p in call(client, "history_recent", {"kind": "browser"}, token)["pages"]] == ["browser"]
    assert "kind must be one of" in call(client, "history_recall", {"query": "x", "kind": "tiktok"}, token)["error"]
    by_kind = {k["kind"]: k["items"] for k in call(client, "history_rollup", token=token)["by_kind"]}
    assert by_kind["browser"] == 1 and by_kind["youtube-watch"] == 1 and by_kind["reddit-saved"] >= 3
    assert call(client, "history_status", token=token)["kinds"]["youtube-watch"] == 1


def test_unlinking_forgets_and_revokes_the_tokens_and_tokens_are_never_kept_in_the_clear(owner, fake):
    client, store, token = owner
    link(client, "reddit", "r-good")
    link(client, "youtube", "g-good")
    call(client, "history_sync_accounts", token=token)
    tokens = [store.get_doc(OWNER, "history", f"{s}_token") for s in ("reddit", "youtube")]
    raw = stored(store)
    for t in tokens:
        assert t["access"].encode() not in raw and t["refresh"].encode() not in raw
    text = json.dumps([call(client, n, token=token) for n in ("history_status", "history_link_account")])
    assert "acc-" not in text and "ref-" not in text
    audit = (store.data_dir / "audit.jsonl").read_text()
    assert "acc-" not in audit and "ref-" not in audit

    nonce, action = forms(client)["youtube"]
    assert action == "unlink"
    client.post("/link/history/accounts", data={"nonce": nonce, "service": "youtube", "action": "unlink"})
    assert store.get_doc(OWNER, "history", "youtube_token") is None and tokens[1]["refresh"] in fake.revoked
    assert store.get_doc(OWNER, "history", "reddit_token") is not None     # the other stays linked
    assert call(client, "history_recall", {"query": "latte"}, token)["pages"]   # what was fetched stays until deleted
    from test_people import csrf_of
    client.post("/account/unlink", data={"source": "history", "csrf": csrf_of(client.get("/account").text)})
    assert store.get_doc(OWNER, "history", "reddit_token") is None and tokens[0]["refresh"] in fake.revoked


def test_services_the_host_has_not_set_up_are_reported_as_unavailable(tmp_path, fake):
    app, store = make(tmp_path, connectors=[history.connector], settings={"REDDIT_CLIENT_ID": "rid", "REDDIT_CLIENT_SECRET": "rs"})
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        accounts = call(client, "history_status", token=token)["accounts"]
        assert accounts["youtube"]["available"] is False and "not available on this hub" in accounts["youtube"]["note"]
        assert accounts["reddit"] == {"available": True, "linked": False, "last_sync": None}
        assert "YouTube is not available" in call(client, "history_link_account", {"service": "youtube"}, token)["error"]
        assert call(client, "history_link_account", {"service": "reddit"}, token)["open_this_link"] == f"{URL}/link/history/accounts"
        assert "not available" in call(client, "history_recall", {"query": "x", "kind": "youtube-like"}, token)["note"]
        assert "no account is linked" in call(client, "history_sync_accounts", token=token)["error"]
        account_login(client, None, PASSWORD)
        assert "<strong>YouTube</strong>: not available on this hub" in client.get("/link/history/accounts").text
    app, store = make(tmp_path, connectors=[history.connector])   # the same data folder: on Postgres, the same database
    with TestClient(app, base_url=URL) as client:
        token = sign_in(client)["access_token"]
        assert "neither YouTube nor Reddit" in call(client, "history_sync_accounts", token=token)["error"]
        account_login(client, None, PASSWORD)
        assert "Neither is set up on this hub" in client.get("/account").text
    assert not fake.calls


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
