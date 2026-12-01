"""Every test runs against SQLite, and against Postgres as well when LANES_TEST_DATABASE_URL is set.

On Postgres each test gets a schema of its own, dropped afterwards, so tests stay isolated and
can share one server (and run in parallel). The backend reaches the code under test two ways:
LANES_HUB_DATABASE_URL in the environment, which the CLI reads, and test_hub.new_store(), which
make() and the tests that build a Store themselves use.

    docker run -d --name lanes-pg-test -e POSTGRES_PASSWORD=throwaway-test \\
        -p 127.0.0.1:55432:5432 postgres:17-alpine
    LANES_TEST_DATABASE_URL=postgresql://postgres:throwaway-test@127.0.0.1:55432/postgres \\
        uv run pytest -k postgres        # only the Postgres runs; drop -k for both
"""
from __future__ import annotations

import os
import uuid
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pytest

from lanes_hub.store import Store

PG = os.environ.get("LANES_TEST_DATABASE_URL", "")


def with_schema(url: str, schema: str) -> str:
    """The same server, with every unqualified table name resolving inside `schema`."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "options"] + [("options", f"-csearch_path={schema}")]
    return urlunsplit(parts._replace(query=urlencode(query)))


@pytest.fixture(autouse=True, params=["sqlite", "postgres"] if PG else ["sqlite"])
def backend(request, monkeypatch):
    opened: list[Store] = []
    real_init = Store.__init__

    def tracking_init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        opened.append(self)
    monkeypatch.setattr(Store, "__init__", tracking_init)
    # Anything named LANES_* reaches the hub as a source setting, so the test's own setting must not.
    monkeypatch.delenv("LANES_TEST_DATABASE_URL", raising=False)

    if request.param == "sqlite":
        monkeypatch.delenv("LANES_HUB_DATABASE_URL", raising=False)
        yield "sqlite"
        for store in opened:
            store.close()
        return

    import psycopg
    schema = "test_" + uuid.uuid4().hex[:16]
    with psycopg.connect(PG, autocommit=True) as admin:
        admin.execute(f"create schema {schema}")
    monkeypatch.setenv("LANES_HUB_DATABASE_URL", with_schema(PG, schema))
    try:
        yield "postgres"
    finally:
        for store in opened:
            store.close()
        with psycopg.connect(PG, autocommit=True) as admin:
            admin.execute(f"drop schema {schema} cascade")
