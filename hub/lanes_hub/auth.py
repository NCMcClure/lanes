"""The hub as its own OAuth 2.1 authorization server.

The MCP SDK provides the endpoints (metadata, dynamic client registration, /authorize, /token,
PKCE checks). This module supplies the storage behind them and the one page a person sees: a
sign-in form that also says which app is asking for access.
"""
from __future__ import annotations

import html
import json
import re
import secrets
import time

from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizationParams,
                                      OAuthAuthorizationServerProvider, RefreshToken, TokenError,
                                      construct_redirect_uri)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from .config import Config
from .store import Store

SCOPE = "lanes"
OWNER = "owner"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
CODE_TTL = 300
INVITE_TTL = 7 * 86400
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")
MIN_PASSWORD = 12
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action *",
                "Referrer-Policy": "no-referrer"}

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


def page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(PAGE.format(body=body), status_code=status, headers=PAGE_HEADERS)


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
