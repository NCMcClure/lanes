"""Fetching URLs that a person supplied, without letting them reach the hub's own network."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

from .sdk import ToolError

MAX_BYTES = 2_000_000
USER_AGENT = "lanes-hub/0.1 (feed reader)"


async def _check(url: str, allow_private: bool) -> str | None:
    """Refuse anything that is not a public web address. Returns the address to connect to, so the
    name is not looked up a second time (a second lookup could answer with a private address)."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ToolError(f"not a web address: {url}")
    if allow_private:
        return None
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ToolError(f"could not find {u.hostname}")
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ToolError(f"{u.hostname} is not a public address")
    return infos[0][4][0]


async def fetch(url: str, *, allow_private: bool = False, client: httpx.AsyncClient | None = None) -> bytes:
    """GET a URL: public addresses only, a few redirects, a size cap and a short timeout."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=10, headers={"User-Agent": USER_AGENT})
    try:
        for _ in range(4):
            address = await _check(url, allow_private)
            u, target, extra = urlparse(url), url, {}
            if address:   # connect to the address that was checked; the name still goes in Host and the certificate check
                host = f"[{address}]" if ":" in address else address
                target = u._replace(netloc=f"{host}:{u.port}" if u.port else host).geturl()
                extra = {"headers": {"Host": u.netloc}, "extensions": {"sni_hostname": u.hostname}}
            async with client.stream("GET", target, follow_redirects=False, **extra) as r:
                if r.is_redirect and "location" in r.headers:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise ToolError(f"{u.hostname} answered {r.status_code}")
                body = b""
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise ToolError("the page is too large")
                return body
        raise ToolError("too many redirects")
    except httpx.HTTPError as e:
        raise ToolError(f"could not fetch {urlparse(url).hostname}: {type(e).__name__}")
    finally:
        if own:
            await client.aclose()
