"""One call to the hub. Only ever outbound, so nothing has to be opened on this computer."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import __version__


class HubError(Exception):
    pass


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
                raise HubError("the hub does not know this computer's token") from None
            if e.code == 404:
                raise HubError(f"the hub has no '{source}' source switched on") from None
            raise HubError(f"the hub answered {e.code} {why}".strip()) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise HubError(f"could not reach the hub ({getattr(e, 'reason', e)})") from None
