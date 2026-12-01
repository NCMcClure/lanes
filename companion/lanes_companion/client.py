"""One call to the hub. Only ever outbound, so nothing has to be opened on this computer."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import __version__


class HubError(Exception):
    """A call to the hub failed. `kind` says why without anyone matching the text:
    "unreachable" (no answer, or a proxy in front of it is down), "unknown_device" (the hub does not
    know this computer's token), "source_off" (the hub is fine but has that source switched off),
    or "unknown" (anything else)."""

    def __init__(self, message: str = "", kind: str = "unknown"):
        super().__init__(message)
        self.kind = kind


class Hub:
    def __init__(self, url: str, token: str):
        self.url, self.token = url, token

    def post(self, source: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"{self.url}/companion/v1/{source}", data=json.dumps(payload).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                     "User-Agent": f"lanes-companion/{__version__}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                why = json.load(e).get("error", "")
            except Exception:
                why = ""
            if e.code == 401:
                raise HubError("the hub does not know this computer's token", "unknown_device") from None
            if e.code == 404:
                raise HubError(f"the hub has no '{source}' source switched on", "source_off") from None
            raise HubError(f"the hub answered {e.code} {why}".strip(), "unreachable" if e.code in (502, 503, 504) else "unknown") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise HubError(f"could not reach the hub ({getattr(e, 'reason', e)})", "unreachable") from None
