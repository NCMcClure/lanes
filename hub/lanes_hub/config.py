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
    # The sources this hub OFFERS. On a single-owner hub every one of them is on; on a shared hub
    # each person switches on the ones they want, at /account.
    connectors: tuple[str, ...] = ("news", "groceries")
    # Shared hubs: what a person has on until they choose for themselves. None means every offered
    # source (how a hub built in code behaved before people chose); from_env makes it "news", since
    # a source that needs a companion, an outside sign-in or the host's paid keys should be a choice
    # the person makes, and every source on adds tools to their model's context.
    default_connectors: tuple[str, ...] | None = None
    # A hosted hub must not let a user-supplied feed URL reach the host's own network.
    allow_private_urls: bool = False
    # Where the rows live. Empty: SQLite, one file in data_dir. A postgresql:// address: Postgres,
    # for a hub shared widely enough that one file is the wrong home (needs lanes-hub[postgres]).
    # The audit log stays a file in data_dir either way.
    database_url: str = ""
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
        cfg.default_connectors = tuple(c for c in e.get("LANES_HUB_DEFAULT_CONNECTORS", "news").split(",") if c)
        if "LANES_HUB_DEFAULT_CONNECTORS" in e and not set(cfg.default_connectors) <= set(cfg.connectors):
            raise SystemExit("LANES_HUB_DEFAULT_CONNECTORS names sources the hub does not offer: "
                             + ", ".join(sorted(set(cfg.default_connectors) - set(cfg.connectors)))
                             + ". Add them to LANES_HUB_CONNECTORS or take them out.")
        cfg.allow_private_urls = e.get("LANES_HUB_ALLOW_PRIVATE_URLS", "") == "1"
        cfg.database_url = e.get("LANES_HUB_DATABASE_URL", "").strip()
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
        if self.database_url and urlparse(self.database_url).scheme not in ("postgresql", "postgres"):
            raise SystemExit("LANES_HUB_DATABASE_URL must be a postgresql:// address, or unset for SQLite")
        u = urlparse(self.public_url)
        if self.auth == "oauth" and u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"):
            raise SystemExit("LANES_HUB_URL must be https unless it is a loopback address")

    @property
    def public_host(self) -> str:
        return urlparse(self.public_url).netloc
