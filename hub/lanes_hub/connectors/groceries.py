"""Groceries: one shopping list, what gets bought again and again, and (optionally) a store.

The list and the staples work on any hub with nothing else set up. Store lookup and the cart
need a Kroger developer app (Kroger, Ralphs, Fred Meyer, King Soopers and the other Kroger
banners share one API): set LANES_KROGER_CLIENT_ID and LANES_KROGER_CLIENT_SECRET, and register
<hub address>/link/groceries/callback as the app's redirect address.

Kroger's public cart API can add to a cart and nothing else: it cannot read the cart, remove
from it, or check out. So this source never spends money; the person finishes in the store's app.

The linked store account's tokens are kept with ctx.put, so they are encrypted at rest like the
rest of a person's documents. The /account page shows the link and lets the person unlink it.
"""
from __future__ import annotations

import base64
import html
import json
import re
import statistics
import time
from urllib.parse import quote, urlencode

import httpx
from starlette.requests import Request
from starlette.responses import HTMLResponse

from ..sdk import READ, SAVE, WRITE, AccountLink, Connector, Ctx, ToolError

connector = Connector("groceries", "Groceries", lane="home", about=(
    "Keeps your shopping list and learns what you buy often, so it can remind you; if you link a store "
    "account, it can also look up prices and add things to your cart there, but never check out."))

API = "https://api.kroger.com/v1"
CART_SCOPE = "cart.basic:write"
MAX_LIST = 200
MAX_HISTORY = 400
DAY = 86400
_app_token: dict = {}


# ---------------------------------------------------------------- the list
def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().lower()


def _split(text: str) -> tuple[str, str]:
    """'2 oat milk' -> ('oat milk', '2'); 'eggs x12' -> ('eggs', '12'). Anything else keeps its words."""
    text = re.sub(r"\s+", " ", text).strip()[:120]
    if m := re.fullmatch(r"(\d+)\s*x?\s+(.+)", text):
        return m.group(2), m.group(1)
    if m := re.fullmatch(r"(.+?)\s*x\s*(\d+)", text):
        return m.group(1), m.group(2)
    return text, ""


def _find(items: list[dict], ref: str) -> dict | None:
    key = _norm(_split(ref)[0])
    return next((i for i in items if i["id"] == ref.strip() or _norm(i["name"]) == key), None)


@connector.tool(READ, "The shopping list as it stands: each item with its id, quantity and note.")
async def items(ctx: Ctx) -> dict:
    return {"items": ctx.get("list", []), "store": ctx.get("store")}


@connector.tool(SAVE, "Add items to the shopping list. Plain words, one item each, e.g. ['oat milk', '2 lemons']. "
                      "An item already on the list is not added twice.")
async def add(ctx: Ctx, items: list[str], note: str = "") -> dict:
    current, added, already = ctx.get("list", []), [], []
    for raw in items:
        name, qty = _split(raw)
        if not name:
            continue
        if found := _find(current, name):
            if qty:
                found["qty"] = qty
            already.append(found["name"])
            continue
        if len(current) >= MAX_LIST:
            raise ToolError(f"the list is full ({MAX_LIST} items)")
        seq = ctx.get("seq", 0) + 1
        ctx.put("seq", seq)
        current.append({"id": f"g{seq}", "name": name, "qty": qty, "note": note[:120], "added": int(time.time())})
        added.append(name)
    ctx.put("list", current)
    return {"added": added, "already_on_list": already, "count": len(current)}


@connector.tool(SAVE, "Take items off the shopping list without recording them as bought (a mistake, a change of "
                      "mind). Give ids or names.")
async def remove(ctx: Ctx, items: list[str]) -> dict:
    current, removed, missing = ctx.get("list", []), [], []
    for ref in items:
        if found := _find(current, ref):
            current.remove(found)
            removed.append(found["name"])
        else:
            missing.append(ref)
    ctx.put("list", current)
    return {"removed": removed, "not_on_list": missing, "count": len(current)}


@connector.tool(SAVE, "Record items as bought and take them off the list. Give ids or names; leave items empty for "
                      "'I bought everything'. Something bought that was never on the list can be named too. "
                      "This is what teaches the hub which things are staples.")
async def bought(ctx: Ctx, items: list[str] = []) -> dict:  # noqa: B006 (the default is never changed)
    current, history, now, done = ctx.get("list", []), ctx.get("history", {}), int(time.time()), []
    for ref in (items or [i["id"] for i in current]):
        found = _find(current, ref)
        name = found["name"] if found else _split(ref)[0]
        if not name:
            continue
        if found:
            current.remove(found)
        history[_norm(name)] = [*history.get(_norm(name), []), now][-12:]
        done.append(name)
    if len(history) > MAX_HISTORY:  # forget what was bought longest ago
        keep = sorted(history, key=lambda k: history[k][-1], reverse=True)[:MAX_HISTORY]
        history = {k: history[k] for k in keep}
    ctx.put("list", current)
    ctx.put("history", history)
    return {"bought": done, "left_on_list": [i["name"] for i in current]}


def _staples(ctx: Ctx) -> list[dict]:
    on_list, out, now = {_norm(i["name"]) for i in ctx.get("list", [])}, [], time.time()
    for name, times in ctx.get("history", {}).items():
        if len(times) < 3:
            continue
        gap = statistics.median(b - a for a, b in zip(times, times[1:])) / DAY
        if gap < 2:
            continue
        since = (now - times[-1]) / DAY
        out.append({"name": name, "times_bought": len(times), "usual_gap_days": round(gap),
                    "days_since": round(since), "due": since >= gap * 0.9 and name not in on_list,
                    "on_list": name in on_list})
    return sorted(out, key=lambda s: s["days_since"] - s["usual_gap_days"], reverse=True)


@connector.tool(READ, "Things this person buys again and again, with how often and how long it has been. 'due' "
                      "means the usual gap has passed and it is not on the list.")
async def staples(ctx: Ctx) -> dict:
    return {"staples": _staples(ctx)}


@connector.gate
async def running_low(ctx: Ctx) -> dict | None:
    """Worth a word in the Home lane when staples are due, at most twice a week."""
    if time.time() - ctx.get("last_nudge", 0) < 3 * DAY:
        return None
    due = [s["name"] for s in _staples(ctx) if s["due"]]
    if not due:
        return None
    ctx.put("last_nudge", time.time())
    return {"lane": "home", "reason": "staples are probably running low", "due": due[:8]}


# ---------------------------------------------------------------- the store (Kroger)
def _keys(ctx_or_config) -> tuple[str, str]:
    settings = getattr(ctx_or_config, "config", ctx_or_config).settings
    cid, secret = settings.get("KROGER_CLIENT_ID"), settings.get("KROGER_CLIENT_SECRET")
    if not (cid and secret):
        raise ToolError("store lookup is not set up on this hub (its owner has to add a Kroger developer app). "
                        "The shopping list and staples work without it.")
    return cid, secret


async def _kroger(method: str, path: str, *, bearer: str = "", basic: tuple[str, str] | None = None,
                  form: dict | None = None, body: dict | None = None) -> dict:
    """One call to the Kroger API. Tests replace this."""
    headers = {"Accept": "application/json"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    if basic:
        headers["Authorization"] = "Basic " + base64.b64encode(":".join(basic).encode()).decode()
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.request(method, API + path, headers=headers, data=form, json=body)
    if r.status_code == 401:
        raise ToolError("the store refused the hub's sign-in")
    if r.status_code >= 400:
        raise ToolError(f"the store answered {r.status_code}")
    return r.json() if r.content else {}


async def _token(ctx: Ctx) -> str:
    keys = _keys(ctx)
    if _app_token.get("id") == keys[0] and _app_token.get("expires", 0) > time.time() + 60:
        return _app_token["token"]
    d = await _kroger("POST", "/connect/oauth2/token", basic=keys,
                      form={"grant_type": "client_credentials", "scope": "product.compact"})
    _app_token.update(id=keys[0], token=d["access_token"], expires=time.time() + d.get("expires_in", 1800))
    return d["access_token"]


def _product(p: dict) -> dict:
    item = (p.get("items") or [{}])[0]
    price, ful = item.get("price") or {}, item.get("fulfillment") or {}
    aisle = (p.get("aisleLocations") or [{}])[0]
    return {"upc": p.get("upc") or p.get("productId"), "name": " ".join(filter(None, [p.get("brand"), p.get("description")])),
            "size": item.get("size", ""), "price": price.get("promo") or price.get("regular"),
            "regular_price": price.get("regular"), "on_sale": bool(price.get("promo")),
            "aisle": aisle.get("description") or "", "pickup": bool(ful.get("curbside")),
            "delivery": bool(ful.get("delivery")), "stock": item.get("inventory", {}).get("stockLevel", "")}


@connector.tool(READ, "Is store lookup set up on this hub, which store is chosen, and is the cart linked.")
async def store_status(ctx: Ctx) -> dict:
    settings = ctx.config.settings
    return {"store_lookup": bool(settings.get("KROGER_CLIENT_ID") and settings.get("KROGER_CLIENT_SECRET")),
            "store": ctx.get("store"), "cart_linked": bool(ctx.get("cart_token"))}


@connector.tool(READ, "Find Kroger-family stores (Kroger, Ralphs, Fred Meyer, King Soopers, Smith's and others) near "
                      "a US zip code.")
async def stores(ctx: Ctx, zip_code: str) -> dict:
    if not re.fullmatch(r"\d{5}", zip_code):
        raise ToolError("zip_code must be five digits")
    d = await _kroger("GET", f"/locations?filter.zipCode.near={zip_code}&filter.limit=6", bearer=await _token(ctx))
    return {"stores": [{"location_id": s["locationId"], "name": s.get("name", ""), "chain": s.get("chain", ""),
                        "address": ", ".join(filter(None, [(s.get("address") or {}).get("addressLine1"),
                                                           (s.get("address") or {}).get("city")]))}
                       for s in d.get("data", [])]}


@connector.tool(SAVE, "Choose the store that prices and availability are looked up at, by location_id from "
                      "groceries_stores.")
async def set_store(ctx: Ctx, location_id: str, name: str = "") -> dict:
    if not re.fullmatch(r"[0-9A-Za-z]{6,12}", location_id):
        raise ToolError("that does not look like a location_id from groceries_stores")
    previous = ctx.get("store")
    ctx.put("store", {"location_id": location_id, "name": name[:80]})
    return {"store": ctx.get("store"), "previous": previous}


def _store(ctx: Ctx) -> str:
    store = ctx.get("store")
    if not store:
        raise ToolError("no store chosen yet: find one with groceries_stores and save it with groceries_set_store")
    return store["location_id"]


@connector.tool(READ, "Search the chosen store for a product: name, size, price, sale, aisle and whether pickup or "
                      "delivery is offered. Short searches work best ('oat milk', not a whole sentence).")
async def search(ctx: Ctx, term: str, limit: int = 6) -> dict:
    term = re.sub(r"\s+", " ", term).strip()
    if len(term) < 3:
        raise ToolError("search needs at least three letters")
    loc, limit = _store(ctx), max(1, min(limit, 15))
    d = await _kroger("GET", f"/products?filter.term={quote(term[:60])}&filter.locationId={loc}&filter.limit={limit}",
                      bearer=await _token(ctx))
    return {"products": [_product(p) for p in d.get("data", [])]}


@connector.tool(SAVE, "Start linking the person's store account so items can be added to their cart. Returns a link "
                      "for them to open and sign in at the store; it is good for ten minutes. Give them the link "
                      "as it is. Afterwards groceries_store_status shows cart_linked.")
async def link_cart(ctx: Ctx) -> dict:
    return {"open_this_link": await _authorize_url(ctx), "expires_in_minutes": 10}


async def _authorize_url(ctx: Ctx) -> str:
    """The store's sign-in page, carrying a one-time state value that says whose link it is."""
    cid, _ = _keys(ctx)
    state = ctx.store.put_pending(json.dumps({"user": ctx.user, "for": "groceries"}))
    return f"{API}/connect/oauth2/authorize?" + urlencode(
        {"response_type": "code", "client_id": cid, "redirect_uri": _redirect(ctx.config), "scope": CART_SCOPE,
         "state": state}, quote_via=quote)


async def _unlink(ctx: Ctx) -> None:
    ctx.put("cart_token", None)


@connector.account
async def store_account(ctx: Ctx) -> AccountLink:
    """The store-account row on /account. The store has no way to revoke a link from here, so
    unlinking forgets the hub's tokens; the store's own account settings can end it on their side."""
    settings = ctx.config.settings
    ready = bool(settings.get("KROGER_CLIENT_ID") and settings.get("KROGER_CLIENT_SECRET"))
    linked = bool(ctx.get("cart_token"))
    return AccountLink(
        "Store account (Kroger and its sister stores)", linked,
        note="" if ready else "Store lookup is not set up on this hub, so there is no store account to link yet.",
        connect=_authorize_url if ready else None, disconnect=_unlink)


def _redirect(config) -> str:
    return f"{config.public_url}/link/groceries/callback"


def _page(text: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Lanes hub</title>'
                        f'<body style="font:16px system-ui;max-width:28rem;margin:4rem auto;padding:0 1rem">'
                        f"<p>{html.escape(text)}</p></body></html>", status_code=status,
                        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})


@connector.route("callback")
async def callback(request: Request, store, config) -> HTMLResponse:
    """Where the store sends the person back after they sign in."""
    state, code = request.query_params.get("state", ""), request.query_params.get("code", "")
    raw = store.get_pending(state) if state else None
    pending = json.loads(raw) if raw else {}
    if pending.get("for") != "groceries":
        return _page("This link has expired or was already used. Ask for a new one in your Home channel.", 400)
    store.drop_pending(state)
    if not code:
        return _page("The store did not confirm the sign-in, so nothing was linked.", 400)
    try:
        d = await _kroger("POST", "/connect/oauth2/token", basic=_keys(config),
                          form={"grant_type": "authorization_code", "code": code, "redirect_uri": _redirect(config)})
    except ToolError:
        store.audit(user=pending["user"], tool="groceries_link_cart", outcome="refused")
        return _page("The store did not accept the sign-in, so nothing was linked. Ask for a new link and try again.", 502)
    store.put_doc(pending["user"], "groceries", "cart_token", {
        "access": d["access_token"], "refresh": d.get("refresh_token", ""), "expires": time.time() + d.get("expires_in", 1800)})
    store.audit(user=pending["user"], tool="groceries_link_cart", outcome="linked")
    return _page("Your store account is linked. You can close this tab and go back to Claude.")


async def _cart_token(ctx: Ctx) -> str:
    tok = ctx.get("cart_token")
    if not tok:
        raise ToolError("the cart is not linked yet: call groceries_link_cart and give the person the link")
    if tok["expires"] > time.time() + 60:
        return tok["access"]
    if not tok.get("refresh"):
        ctx.put("cart_token", None)
        raise ToolError("the store sign-in has run out: call groceries_link_cart for a new link")
    try:
        d = await _kroger("POST", "/connect/oauth2/token", basic=_keys(ctx),
                          form={"grant_type": "refresh_token", "refresh_token": tok["refresh"]})
    except ToolError:
        ctx.put("cart_token", None)
        raise ToolError("the store sign-in has run out: call groceries_link_cart for a new link") from None
    tok = {"access": d["access_token"], "refresh": d.get("refresh_token") or tok["refresh"],
           "expires": time.time() + d.get("expires_in", 1800)}
    ctx.put("cart_token", tok)
    return tok["access"]


@connector.tool(WRITE, "Add products to the person's cart at the store, for pickup. items is a list of "
                       "{'upc': from groceries_search, 'quantity': 1, 'name': what it is}. This only adds: it "
                       "cannot read the cart, remove from it or check out, so removals and paying happen in the "
                       "store's own app. Nothing is bought.")
async def add_to_cart(ctx: Ctx, items: list[dict]) -> dict:
    if not items or len(items) > 40:
        raise ToolError("give between 1 and 40 items")
    lines = []
    for item in items:
        upc, qty = str(item.get("upc", "")), item.get("quantity", 1)
        if not re.fullmatch(r"\d{8,14}", upc) or not isinstance(qty, int) or not 1 <= qty <= 24:
            raise ToolError("each item needs a upc from groceries_search and a quantity from 1 to 24")
        lines.append({"upc": upc, "quantity": qty, "name": str(item.get("name", ""))[:80]})
    token = await _cart_token(ctx)  # also checked on the preview, so a yes is never followed by "not linked"
    if ctx.dry_run:
        return {"would_add": lines, "store": ctx.get("store"),
                "note": "Adds to the cart only. Nothing is bought, and it cannot be undone from here."}
    await _kroger("PUT", "/cart/add", bearer=token,
                  body={"items": [{"upc": line["upc"], "quantity": line["quantity"], "modality": "PICKUP"} for line in lines]})
    return {"added": lines, "next": "The store gives no way to read the cart back, so ask the person to check it in "
                                    "the store's app, where they can also remove items and check out."}
