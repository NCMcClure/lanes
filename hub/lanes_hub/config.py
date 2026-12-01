"""Hub configuration, read from the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


@dataclass
class Config:
    # The address Claude reaches the hub at, e.g. https://hub.example.com. OAuth metadata is built from it.
    public_url: str = "http://127.0.0.1:8765"
    data_dir: Path = field(default_factory=lambda: Path.home() / ".local/share/lanes-hub")
    # "single": one owner account, made by `lanes-hub init`. "multi": several people, each added by
    # the host with `lanes-hub user add`, each with their own sign-in and their own data.
    mode: str = "single"
    # "oauth" is the only setting that may face the internet. "none" is for local development and
    # is refused unless the hub is bound to a loopback address.
    auth: str = "oauth"
    host: str = "127.0.0.1"
    port: int = 8765
    connectors: tuple[str, ...] = ("news", "groceries")
    # A hosted hub must not let a user-supplied feed URL reach the host's own network.
    allow_private_urls: bool = False
    # Settings that belong to one source, e.g. LANES_KROGER_CLIENT_ID becomes settings["KROGER_CLIENT_ID"].
    settings: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "Config":
        e = os.environ
        cfg = cls()
        cfg.public_url = e.get("LANES_HUB_URL", cfg.public_url).rstrip("/")
        cfg.data_dir = Path(e.get("LANES_HUB_DATA", cfg.data_dir))
        cfg.mode = e.get("LANES_HUB_MODE", cfg.mode)
        cfg.auth = e.get("LANES_HUB_AUTH", cfg.auth)
        cfg.host = e.get("LANES_HUB_HOST", cfg.host)
        cfg.port = int(e.get("LANES_HUB_PORT", cfg.port))
        cfg.connectors = tuple(c for c in e.get("LANES_HUB_CONNECTORS", ",".join(cfg.connectors)).split(",") if c)
        cfg.allow_private_urls = e.get("LANES_HUB_ALLOW_PRIVATE_URLS", "") == "1"
        cfg.settings = {k[6:]: v for k, v in e.items() if k.startswith("LANES_") and not k.startswith("LANES_HUB_") and v}
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if self.mode not in ("single", "multi"):
            raise SystemExit("LANES_HUB_MODE must be 'single' or 'multi'")
        if self.mode == "multi" and self.auth != "oauth":
            raise SystemExit("LANES_HUB_MODE=multi needs LANES_HUB_AUTH=oauth: without sign-in there is no telling people apart")
        if self.mode == "multi" and self.allow_private_urls:
            raise SystemExit("LANES_HUB_ALLOW_PRIVATE_URLS=1 is refused in multi mode: it would let anyone "
                             "with an account reach the host's own network")
        if self.auth not in ("oauth", "none"):
            raise SystemExit("LANES_HUB_AUTH must be 'oauth' or 'none'")
        if self.auth == "none" and self.host not in ("127.0.0.1", "::1", "localhost"):
            raise SystemExit("LANES_HUB_AUTH=none is only allowed on a loopback address")
        u = urlparse(self.public_url)
        if self.auth == "oauth" and u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"):
            raise SystemExit("LANES_HUB_URL must be https unless it is a loopback address")

    @property
    def public_host(self) -> str:
        return urlparse(self.public_url).netloc
