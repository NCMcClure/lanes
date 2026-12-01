"""The hub as its own OAuth 2.1 authorization server, and the person's own account page.

The MCP SDK provides the endpoints (metadata, dynamic client registration, /authorize, /token,
PKCE checks). This module supplies the storage behind them and the pages a person sees: a
sign-in form that also says which app is asking for access, the invitation page, and /account,
where someone switches their sources on and off and links outside accounts.
"""
from __future__ import annotations

import html
import json
import re
import secrets
import time
from typing import Callable
from urllib.parse import urlsplit

from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizationParams,
                                      OAuthAuthorizationServerProvider, RefreshToken, TokenError,
                                      construct_redirect_uri)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from .config import Config
from .sdk import Ctx, ToolError
from .store import Store, digest

SCOPE = "lanes"
OWNER = "owner"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
CODE_TTL = 300
INVITE_TTL = 7 * 86400
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")
MIN_PASSWORD = 12
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action *; frame-ancestors 'none'",
                "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}
# The account page posts only to itself; "https:" is there because connecting an outside account
# answers its form with a redirect to that service, which browsers check against form-action.
ACCOUNT_HEADERS = {**PAGE_HEADERS, "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                   "form-action 'self' https:; frame-ancestors 'none'; base-uri 'none'"}
SESSION_TTL = 30 * 60

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Lanes hub</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:26rem;margin:12vh auto;padding:0 1.25rem;color:#1c1c1c}}
input,button{{font:inherit;width:100%;box-sizing:border-box;padding:.6rem;margin-top:.5rem}}
.err{{color:#a11}}small{{color:#666}}</style>
<h1>Lanes hub</h1>{body}</html>"""
FORM = """<p><strong>{client}</strong> is asking to use your connected sources.</p>
<p><small>After you sign in, you will be sent back to {redirect}.</small></p>{error}
<form method="post"><input type="hidden" name="txn" value="{txn}">{name}
<label>Hub password<input type="password" name="password" required></label>
<button>Sign in and allow</button></form>"""
NAME_FIELD = '<label>Your name on this hub<input name="user" autocomplete="username" autocapitalize="none" required></label>'
JOIN = """<p>Welcome, <strong>{user}</strong>. Choose a password for this hub. It guards everything the hub
keeps for you, so make it long and don't reuse one.</p>{error}
<form method="post"><input type="hidden" name="invite" value="{invite}">
<label>Password (at least 12 characters)<input type="password" name="password" autocomplete="new-password" minlength="12" required></label>
<label>Once more<input type="password" name="again" autocomplete="new-password" minlength="12" required></label>
<button>Set password</button></form>"""
JOINED = """<p>Your password is set, <strong>{user}</strong>.</p>
<p>In Claude, open Customize, then Connectors, add a custom connector and give it this address:</p>
<p><code>{url}/mcp</code></p><p>When it asks you to sign in, use the name <strong>{user}</strong> and the password you just chose.</p>"""


def page(body: str, status: int = 200, headers: dict | None = None) -> HTMLResponse:
    return HTMLResponse(PAGE.format(body=body), status_code=status, headers=headers or PAGE_HEADERS)


class HubAuth(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(self, store: Store, config: Config):
        self.store, self.config = store, config
        self.multi = config.mode == "multi"

    def invite(self, user: str) -> str:
        """A one-time link where this person chooses (or replaces) their password."""
        return f"{self.config.public_url}/join?invite={self.store.put_pending(json.dumps({'invite': user}), INVITE_TTL)}"

    async def join(self, request: Request) -> Response:
        form = await request.form() if request.method == "POST" else {}
        invite = str(form.get("invite") or request.query_params.get("invite") or "")
        pending = self.store.get_pending(invite)
        user = json.loads(pending).get("invite") if pending else None
        if not user or not self.store.has_user(user):
            return page("<p>This invitation has expired or was already used. Ask whoever runs this hub for a new one.</p>", 400)

        def form_page(error: str = "", status: int = 200) -> HTMLResponse:
            return page(JOIN.format(user=html.escape(user), invite=html.escape(invite),
                                    error=f'<p class="err">{error}</p>' if error else ""), status)

        if request.method != "POST":
            return form_page()
        password = str(form.get("password") or "")
        if len(password) < MIN_PASSWORD:
            return form_page(f"Use at least {MIN_PASSWORD} characters.", 400)
        if password != str(form.get("again") or ""):
            return form_page("Those two did not match.", 400)
        self.store.drop_pending(invite)
        self.store.set_user(user, password)
        self.store.audit(event="password_set", user=user)
        return page(JOINED.format(user=html.escape(user), url=html.escape(self.config.public_url)))

    # clients
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        data = self.store.get_client(client_id)
        return OAuthClientInformationFull.model_validate_json(data) if data else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        self.store.put_client(client_info.client_id, client_info.model_dump_json())

    # authorization: park the request, send the person to the sign-in page
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        txn = self.store.put_pending(json.dumps({"client_id": client.client_id, "params": params.model_dump(mode="json")}))
        return f"{self.config.public_url}/login?txn={txn}"

    async def login(self, request: Request) -> Response:
        form = await request.form() if request.method == "POST" else {}
        txn = str(form.get("txn") or request.query_params.get("txn") or "")
        pending = self.store.get_pending(txn)
        pending = json.loads(pending) if pending else {}
        if "client_id" not in pending:  # also a state value that a source handed out for its own sign-in
            return page("<p>This sign-in link has expired. Go back to Claude and connect again.</p>", 400)
        client = await self.get_client(pending["client_id"])
        params = AuthorizationParams.model_validate(pending["params"])
        if client is None:
            return page("<p>The app asking for access is no longer registered.</p>", 400)

        def form_page(error: str = "", status: int = 200) -> HTMLResponse:
            return page(FORM.format(client=html.escape(client.client_name or "An app"), txn=html.escape(txn),
                                    redirect=html.escape(params.redirect_uri.host or ""),
                                    name=NAME_FIELD if self.multi else "",
                                    error=f'<p class="err">{error}</p>' if error else ""), status)

        if request.method != "POST":
            return form_page()
        user = str(form.get("user") or "").strip().lower() if self.multi else OWNER
        if self.store.login_locked(user):
            return form_page("Too many wrong tries for that name. Wait 15 minutes and try again.", 429)
        # One answer for a wrong name and a wrong password, so the page does not say which names exist.
        if not (NAME.fullmatch(user) or user == OWNER) or not self.store.verify_user(user, str(form.get("password") or "")):
            self.store.fail_pending(txn)
            self.store.login_failed(user)
            self.store.audit(event="login_failed", client=client.client_id)
            return form_page("That name and password did not match." if self.multi else "That password did not match.", 401)

        self.store.drop_pending(txn)
        code = AuthorizationCode(
            code=secrets.token_urlsafe(32), scopes=params.scopes or [SCOPE], expires_at=time.time() + CODE_TTL,
            client_id=client.client_id, code_challenge=params.code_challenge, redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly, resource=params.resource,
            subject=user)
        self.store.put_code(code.code, code.model_dump_json(exclude={"code"}), code.expires_at)  # the code itself is only kept hashed
        self.store.audit(event="login", user=user, client=client.client_id)
        return RedirectResponse(construct_redirect_uri(str(params.redirect_uri), code=code.code, state=params.state),
                                status_code=302, headers={"Cache-Control": "no-store"})

    # codes and tokens
    async def load_authorization_code(self, client, authorization_code: str) -> AuthorizationCode | None:
        data = self.store.get_code(authorization_code)
        code = AuthorizationCode.model_validate({**json.loads(data), "code": authorization_code}) if data else None
        return code if code and code.client_id == client.client_id else None

    def _issue(self, user: str, client_id: str, scopes: list[str], resource: str | None) -> OAuthToken:
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = time.time()
        self.store.put_token(access, "access", user, client_id, scopes, resource, now + ACCESS_TTL)
        self.store.put_token(refresh, "refresh", user, client_id, scopes, resource, now + REFRESH_TTL)
        return OAuthToken(access_token=access, expires_in=ACCESS_TTL, scope=" ".join(scopes), refresh_token=refresh)

    async def exchange_authorization_code(self, client, authorization_code: AuthorizationCode) -> OAuthToken:
        self.store.drop_code(authorization_code.code)  # one use
        return self._issue(authorization_code.subject or OWNER, client.client_id,
                           authorization_code.scopes, authorization_code.resource)

    async def load_refresh_token(self, client, refresh_token: str) -> RefreshToken | None:
        row = self.store.get_token(refresh_token, "refresh")
        if not row or row["client_id"] != client.client_id:
            return None
        return RefreshToken(token=refresh_token, client_id=row["client_id"], scopes=row["scopes"],
                            expires_at=int(row["expires"]) if row["expires"] else None, subject=row["user"])

    async def exchange_refresh_token(self, client, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        row = self.store.get_token(refresh_token.token, "refresh")
        self.store.drop_token(refresh_token.token)  # rotate
        if not row:
            raise TokenError("invalid_grant", "refresh token already used")
        return self._issue(row["user"], client.client_id, scopes or row["scopes"], row["resource"])

    async def load_access_token(self, token: str) -> AccessToken | None:
        row = self.store.get_token(token, "access")
        if not row:
            return None
        return AccessToken(token=token, client_id=row["client_id"], scopes=row["scopes"],
                           expires_at=int(row["expires"]) if row["expires"] else None,
                           resource=row["resource"], subject=row["user"])

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        if token.subject:
            self.store.drop_tokens_for(token.subject, token.client_id)
        self.store.drop_token(token.token)

    async def exchange_identity_assertion(self, client, params) -> OAuthToken:
        raise TokenError("unsupported_grant_type", "identity assertions are not supported")


# ---------------------------------------------------------------- /account
ACCOUNT_STYLE = """<style>h2{font-size:1.1rem;margin-top:2rem}section{border-top:1px solid #ddd;padding:.75rem 0}
h3{font-size:1rem;margin:.25rem 0}.on{color:#176b2c}.off{color:#666}form.inline{margin:.25rem 0}
.row{background:#f5f5f2;padding:.5rem .75rem;margin:.5rem 0;border-radius:.3rem}.done{background:#eef6ee;padding:.5rem .75rem}
button.quiet{background:none;border:1px solid #bbb}a{color:#1d4f91}</style>"""
LOGIN_FORM = """<p>Sign in to choose your sources and link your accounts.</p>{error}
<form method="post" action="/account/login">{name}
<label>Hub password<input type="password" name="password" autocomplete="current-password" required></label>
<button>Sign in</button></form>"""
DONE = {"on": "{title} is on. Claude sees its tools from your next message.",
        "off": "{title} is off. Claude no longer sees it. What the hub keeps for it is still there.",
        "deleted": "Deleted everything the hub kept for {title}.",
        "unlinked": "Your {title} account is unlinked."}


class AccountPages:
    """/account: who is signed in, the sources this hub offers with a switch for each, outside
    accounts to link or unlink, a delete action per source, and sign-out.

    Its session is separate from Claude's tokens: a random value in an HttpOnly, SameSite=Lax
    cookie (Secure whenever the hub's public address is https, decided from LANES_HUB_URL rather
    than the request, so it holds behind a proxy that ends TLS), kept only hashed in the token
    table as kind "web", for 30 minutes. A fresh value is issued at every sign-in and the old one
    dropped, so a value planted before sign-in is worthless. Every POST needs a CSRF value derived
    from the session (a hash the database does not hold) and, when the browser sends one, an Origin
    that is the hub's own. Nothing about sources or people is shown before sign-in, and sign-in
    always lands on /account, so there is no redirect target to abuse."""

    def __init__(self, store: Store, config: Config, connectors: list, sources_for: Callable[[str], set[str]]):
        self.store, self.config, self.connectors, self.sources_for = store, config, connectors, sources_for
        self.multi = config.mode == "multi"
        self.secure = urlsplit(config.public_url).scheme == "https"
        self.cookie = "__Host-lanes_account" if self.secure else "lanes_account"
        self.by_id = {c.id: c for c in connectors}

    # sessions
    def _session(self, request: Request) -> tuple[str, str] | None:
        token = request.cookies.get(self.cookie, "")
        row = self.store.get_token(token, "web") if 0 < len(token) <= 200 else None
        if not row or not self.store.has_user(row["user"]):
            return None
        return row["user"], token

    @staticmethod
    def _csrf(token: str) -> str:
        return digest("csrf:" + token)

    def _same_origin(self, request: Request) -> bool:
        origin = request.headers.get("origin")
        if origin is None:
            return True   # old browsers and tests; SameSite=Lax and the CSRF value still apply
        want = urlsplit(self.config.public_url)
        return origin == f"{want.scheme}://{want.netloc}"

    def _page(self, body: str, status: int = 200) -> HTMLResponse:
        return page(ACCOUNT_STYLE + body, status, ACCOUNT_HEADERS)

    def _to(self, path: str) -> RedirectResponse:
        return RedirectResponse(path, status_code=303, headers={"Cache-Control": "no-store"})

    async def _form(self, request: Request):
        """(user, ctx-free form) for a POST that carries a live session and its CSRF value, or the
        response that refuses it."""
        if not self._same_origin(request):
            return self._page("<p>That request came from another site, so it was ignored.</p>", 403)
        session = self._session(request)
        if session is None:
            return self._to("/account/login")
        form = await request.form()
        if not secrets.compare_digest(str(form.get("csrf") or ""), self._csrf(session[1])):
            return self._page('<p>That form had expired. <a href="/account">Open your account page</a> and try again.</p>', 403)
        return session[0], form

    def _ctx(self, user: str, connector) -> Ctx:
        return Ctx(user=user, connector=connector.id, store=self.store, config=self.config)

    # sign-in and sign-out
    async def login(self, request: Request) -> Response:
        def form_page(error: str = "", status: int = 200) -> HTMLResponse:
            return self._page(LOGIN_FORM.format(name=NAME_FIELD if self.multi else "",
                                                error=f'<p class="err">{error}</p>' if error else ""), status)

        if request.method != "POST":
            return self._to("/account") if self._session(request) else form_page()
        if not self._same_origin(request):
            return form_page("That request came from another site, so it was ignored.", 403)
        form = await request.form()
        user = str(form.get("user") or "").strip().lower() if self.multi else OWNER
        if self.store.login_locked(user):
            return form_page("Too many wrong tries for that name. Wait 15 minutes and try again.", 429)
        # The same answer, after the same work, for a wrong name and a wrong password.
        if not (NAME.fullmatch(user) or user == OWNER) or not self.store.verify_user(user, str(form.get("password") or "")):
            self.store.login_failed(user)
            self.store.audit(event="account_login_failed")
            return form_page("That name and password did not match." if self.multi else "That password did not match.", 401)
        if old := request.cookies.get(self.cookie):
            self.store.drop_token(old)
        self.store.drop_expired_tokens("web")
        token = secrets.token_urlsafe(32)
        self.store.put_token(token, "web", user, "account", [], None, time.time() + SESSION_TTL)
        self.store.audit(event="account_login", user=user)
        response = self._to("/account")
        response.set_cookie(self.cookie, token, max_age=SESSION_TTL, path="/", secure=self.secure, httponly=True, samesite="lax")
        return response

    async def logout(self, request: Request) -> Response:
        got = await self._form(request)
        if isinstance(got, Response):
            return got
        self.store.drop_token(request.cookies.get(self.cookie, ""))
        response = self._page('<p>You are signed out. <a href="/account/login">Sign in again</a></p>')
        response.delete_cookie(self.cookie, path="/", secure=self.secure, httponly=True, samesite="lax")
        return response

    # the page
    async def home(self, request: Request) -> Response:
        session = self._session(request)
        if session is None:
            return self._to("/account/login")
        user, token = session
        csrf = html.escape(self._csrf(token))
        on = self.sources_for(user)
        hidden = f'<input type="hidden" name="csrf" value="{csrf}">'
        done, src = request.query_params.get("done", ""), self.by_id.get(request.query_params.get("source", ""))
        parts = [f'<p>Signed in as <strong>{html.escape(user)}</strong>.</p>']
        if done in DONE and src is not None:   # fixed sentences only: nothing from the address is echoed
            parts.append(f'<p class="done">{html.escape(DONE[done].format(title=src.title))}</p>')
        parts.append("<h2>Your sources</h2>")
        if self.multi:
            parts.append("<p>These are the sources this hub offers. Switch on the ones you want Claude to use for you. "
                         "Switching one off hides it from Claude straight away but does not delete what the hub keeps "
                         "for it; each source has its own delete link for that.</p>")
        else:
            parts.append("<p>You run this hub, so every source it offers is on for you. To change which ones it offers, "
                         "change the hub's settings. Each source has its own delete link below.</p>")
        for c in self.connectors:
            is_on = c.id in on
            sid = html.escape(c.id)
            parts.append(f'<section><h3>{html.escape(c.title)} <small class="{"on" if is_on else "off"}">'
                         f'{"On" if is_on else "Off"}</small></h3><p>{html.escape(c.about or "")}</p>')
            if self.multi:
                parts.append(f'<form class="inline" method="post" action="/account/switch">{hidden}'
                             f'<input type="hidden" name="source" value="{sid}"><input type="hidden" name="on" value="{0 if is_on else 1}">'
                             f'<button{" class=quiet" if is_on else ""}>{"Switch off" if is_on else "Switch on"}</button></form>')
            if is_on and c.accounts is not None:
                try:
                    link = await c.accounts(self._ctx(user, c))
                except Exception as e:   # one source's trouble must not take the whole page down
                    self.store.audit(event="account_row_failed", user=user, source=c.id, error=repr(e)[:200])
                    link = None
                if link is not None:
                    parts.append(self._account_row(c, link, hidden))
            parts.append(f'<p><small><a href="/account/forget?source={sid}">Delete what the hub keeps for '
                         f'{html.escape(c.title)}</a></small></p></section>')
        parts.append(f'<form method="post" action="/account/logout">{hidden}<button class="quiet">Sign out</button></form>')
        return self._page("".join(parts))

    def _account_row(self, c, link, hidden: str) -> str:
        sid = html.escape(c.id)
        state = "Linked" if link.linked else "Not linked"
        row = [f'<div class="row"><strong>{html.escape(link.label)}</strong>: {state}']
        if link.note:
            row.append(f"<br><small>{html.escape(link.note)}</small>")
        if link.linked and link.disconnect is not None:
            row.append(f'<form class="inline" method="post" action="/account/unlink">{hidden}'
                       f'<input type="hidden" name="source" value="{sid}"><button class="quiet">Unlink</button></form>')
        elif not link.linked and link.connect is not None:
            row.append(f'<form class="inline" method="post" action="/account/link">{hidden}'
                       f'<input type="hidden" name="source" value="{sid}"><button>Link it</button></form>')
        return "".join(row) + "</div>"

    # actions
    def _source(self, form):
        return self.by_id.get(str(form.get("source") or ""))

    async def switch(self, request: Request) -> Response:
        got = await self._form(request)
        if isinstance(got, Response):
            return got
        user, form = got
        c = self._source(form)
        if c is None:
            return self._page('<p>This hub does not offer that source. <a href="/account">Back to your account</a></p>', 400)
        if not self.multi:
            return self._page('<p>On a hub with one owner every source is on. <a href="/account">Back</a></p>', 400)
        turn_on = str(form.get("on")) == "1"
        self.store.set_source(user, c.id, turn_on)
        self.store.audit(event="source_on" if turn_on else "source_off", user=user, source=c.id)
        return self._to(f"/account?done={'on' if turn_on else 'off'}&source={c.id}")

    async def forget(self, request: Request) -> Response:
        if request.method != "POST":
            session = self._session(request)
            if session is None:
                return self._to("/account/login")
            c = self.by_id.get(request.query_params.get("source", ""))
            if c is None:
                return self._to("/account")
            still = ("<p>It is still switched on, so it will start keeping things again the next time it is used or "
                     "your computer syncs. Switch it off first if you want it to stay empty.</p>"
                     if c.id in self.sources_for(session[0]) else "")
            return self._page(
                f"<h2>Delete what the hub keeps for {html.escape(c.title)}?</h2>"
                f"<p>This deletes everything this hub holds for you in {html.escape(c.title)}: your settings and lists "
                f"for it, anything synced from your computer, and any linked account. It cannot be undone. Nothing in "
                f"your other sources changes, and nothing on your own computer is touched.</p>{still}"
                f'<form method="post" action="/account/forget"><input type="hidden" name="csrf" value="{html.escape(self._csrf(session[1]))}">'
                f'<input type="hidden" name="source" value="{html.escape(c.id)}"><input type="hidden" name="confirm" value="yes">'
                f'<button>Yes, delete it</button></form><p><a href="/account">No, go back</a></p>')
        got = await self._form(request)
        if isinstance(got, Response):
            return got
        user, form = got
        c = self._source(form)
        if c is None or form.get("confirm") != "yes":
            return self._to("/account")
        self.store.forget_source(user, c.id, c.tables)
        self.store.audit(event="source_data_deleted", user=user, source=c.id)
        return self._to(f"/account?done=deleted&source={c.id}")

    async def _link_action(self, request: Request, linking: bool) -> Response:
        got = await self._form(request)
        if isinstance(got, Response):
            return got
        user, form = got
        c = self._source(form)
        if c is None or c.accounts is None or c.id not in self.sources_for(user):
            return self._page('<p>That source is not on for you, so there is nothing to link. '
                              '<a href="/account">Back to your account</a></p>', 400)
        ctx = self._ctx(user, c)
        try:
            link = await c.accounts(ctx)
            action = None if link is None else (link.connect if linking else link.disconnect)
            if action is None:
                return self._to("/account")
            if linking:
                target = await action(ctx)
                if urlsplit(target).scheme not in ("https", "http"):
                    raise ToolError("that source gave no address to sign in at")
                self.store.audit(event="account_link_started", user=user, source=c.id)
                return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})
            await action(ctx)
        except ToolError as e:
            return self._page(f'<p>{html.escape(str(e))}</p><p><a href="/account">Back to your account</a></p>', 400)
        self.store.audit(event="account_unlinked", user=user, source=c.id)
        return self._to(f"/account?done=unlinked&source={c.id}")

    async def link(self, request: Request) -> Response:
        return await self._link_action(request, True)

    async def unlink(self, request: Request) -> Response:
        return await self._link_action(request, False)
