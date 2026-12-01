"""SQLite storage: accounts, OAuth state, per-user connector documents, confirmations, audit.

Secrets that only need to be recognized again (passwords, tokens, codes) are stored hashed.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
create table if not exists users(id text primary key, password text not null, created real not null);
create table if not exists oauth_clients(client_id text primary key, data text not null);
create table if not exists oauth_pending(txn text primary key, data text not null, expires real not null, tries integer not null default 0);
create table if not exists oauth_codes(code_hash text primary key, data text not null, expires real not null);
create table if not exists oauth_tokens(token_hash text primary key, kind text not null, user text not null,
    client_id text not null, scopes text not null, resource text, expires real);
create table if not exists docs(user text not null, connector text not null, key text not null, value text not null,
    primary key(user, connector, key));
create table if not exists ops(id integer primary key autoincrement, user text not null, connector text not null,
    op text not null, created real not null);
create table if not exists confirmations(token_hash text primary key, user text not null, tool text not null,
    args_hash text not null, expires real not null);
"""


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}${key.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, _, key = stored.partition("$")
    return secrets.compare_digest(hash_password(password, bytes.fromhex(salt)), f"{salt}${key}")


class Store:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        data_dir.chmod(0o700)
        self.data_dir = data_dir
        self._lock = threading.Lock()
        # Live state, not stored: who is waiting for queued work, and for its result.
        self.op_waiters: dict[tuple[str, str], object] = {}   # (user, connector) -> asyncio.Event
        self.ack_waiters: dict[int, object] = {}              # op id -> asyncio.Future
        self._fails: dict[str, list[float]] = {}
        self._db = sqlite3.connect(data_dir / "hub.db", check_same_thread=False, isolation_level=None)
        self._db.execute("pragma secure_delete=on")  # spent codes and tokens leave no residue in free pages
        self._db.executescript(SCHEMA)
        (data_dir / "hub.db").chmod(0o600)

    def _run(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def run(self, sql: str, args: tuple = ()) -> list[tuple]:
        """For a source's own tables (declared in its Connector's schema)."""
        return self._run(sql, args)

    def run_many(self, sql: str, rows: list[tuple]) -> None:
        with self._lock:
            self._db.execute("begin")
            try:
                self._db.executemany(sql, rows)
                self._db.execute("commit")
            except Exception:
                self._db.execute("rollback")
                raise

    def add_schema(self, script: str) -> None:
        with self._lock:
            self._db.executescript(script)

    # devices: a companion signs in with a long-lived token that is only kept hashed
    def add_device(self, user: str, name: str) -> str:
        token = "lanes_dev_" + secrets.token_urlsafe(32)
        self._run("delete from oauth_tokens where kind='device' and user=? and client_id=?", (user, name))
        self.put_token(token, "device", user, name, [], None, None)
        return token

    def devices(self, user: str) -> list[str]:
        return [r[0] for r in self._run("select client_id from oauth_tokens where kind='device' and user=?", (user,))]

    def remove_device(self, user: str, name: str) -> bool:
        with self._lock:
            return self._db.execute("delete from oauth_tokens where kind='device' and user=? and client_id=?",
                                    (user, name)).rowcount > 0

    # ops: work a source hands to the person's companion (a note to write, a request to place)
    def queue_op(self, user: str, connector: str, op: dict) -> int:
        with self._lock:
            op_id = self._db.execute("insert into ops(user, connector, op, created) values(?,?,?,?)",
                                     (user, connector, json.dumps(op), time.time())).lastrowid
        if waiter := self.op_waiters.get((user, connector)):
            waiter.set()   # a companion is holding a request open for exactly this
        return op_id

    def pending_ops(self, user: str, connector: str) -> list[dict]:
        return [{"id": i, **json.loads(op)} for i, op in
                self._run("select id, op from ops where user=? and connector=? order by id limit 50", (user, connector))]

    def finish_op(self, user: str, connector: str, op_id: int) -> dict | None:
        with self._lock:
            rows = self._db.execute("select op from ops where id=? and user=? and connector=?", (op_id, user, connector)).fetchall()
            self._db.execute("delete from ops where id=? and user=? and connector=?", (op_id, user, connector))
        return json.loads(rows[0][0]) if rows else None

    # accounts
    def set_user(self, user: str, password: str) -> None:
        self._run("insert into users values(?,?,?) on conflict(id) do update set password=excluded.password",
                  (user, hash_password(password), time.time()))

    def add_user(self, user: str) -> bool:
        """An account with no password yet: nobody can sign in to it until one is chosen at /join."""
        if self.has_user(user):
            return False
        self._run("insert into users values(?,?,?)", (user, "", time.time()))
        return True

    def verify_user(self, user: str, password: str) -> bool:
        rows = self._run("select password from users where id=?", (user,))
        if not rows or not rows[0][0]:
            hash_password(password)   # spend the same time whether or not the name exists
            return False
        return check_password(password, rows[0][0])

    def users(self) -> list[str]:
        return [r[0] for r in self._run("select id from users order by created")]

    def has_user(self, user: str) -> bool:
        return bool(self._run("select 1 from users where id=?", (user,)))

    def remove_user(self, user: str) -> bool:
        """Delete an account and everything kept for it, in every source's tables."""
        with self._lock:
            if not self._db.execute("select 1 from users where id=?", (user,)).fetchall():
                return False
            tables = [r[0] for r in self._db.execute("select name from sqlite_master where type='table'")]
            self._db.execute("begin")
            try:
                for table in tables:
                    columns = [c[1] for c in self._db.execute(f'pragma table_info("{table}")')]
                    if "user" in columns:
                        self._db.execute(f'delete from "{table}" where user=?', (user,))
                self._db.execute("delete from users where id=?", (user,))
                self._db.execute("commit")
            except Exception:
                self._db.execute("rollback")
                raise
        return True

    # sign-in throttling: live state, so a restart forgives. Five misses in 15 minutes lock a name for 15.
    def login_locked(self, user: str) -> bool:
        fails = [t for t in self._fails.get(user, []) if time.time() - t < 900]
        self._fails[user] = fails
        return len(fails) >= 5

    def login_failed(self, user: str) -> None:
        if len(self._fails) > 5000:   # made-up names must not grow this without bound
            self._fails.clear()
        self._fails.setdefault(user, []).append(time.time())

    # OAuth clients, pending authorizations and codes: opaque JSON kept by the auth layer
    def put_client(self, client_id: str, data: str) -> None:
        self._run("insert or replace into oauth_clients values(?,?)", (client_id, data))

    def get_client(self, client_id: str) -> str | None:
        rows = self._run("select data from oauth_clients where client_id=?", (client_id,))
        return rows[0][0] if rows else None

    def put_pending(self, data: str, ttl: float = 600) -> str:
        txn = secrets.token_urlsafe(24)
        self._run("insert into oauth_pending(txn, data, expires) values(?,?,?)", (txn, data, time.time() + ttl))
        return txn

    def get_pending(self, txn: str) -> str | None:
        rows = self._run("select data from oauth_pending where txn=? and expires>? and tries<5", (txn, time.time()))
        return rows[0][0] if rows else None

    def fail_pending(self, txn: str) -> None:
        self._run("update oauth_pending set tries=tries+1 where txn=?", (txn,))

    def drop_pending(self, txn: str) -> None:
        self._run("delete from oauth_pending where txn=?", (txn,))

    def put_code(self, code: str, data: str, expires: float) -> None:
        self._run("insert into oauth_codes values(?,?,?)", (digest(code), data, expires))

    def get_code(self, code: str) -> str | None:
        rows = self._run("select data from oauth_codes where code_hash=? and expires>?", (digest(code), time.time()))
        return rows[0][0] if rows else None

    def drop_code(self, code: str) -> None:
        self._run("delete from oauth_codes where code_hash=?", (digest(code),))

    # tokens
    def put_token(self, token: str, kind: str, user: str, client_id: str, scopes: list[str],
                  resource: str | None, expires: float | None) -> None:
        self._run("insert into oauth_tokens values(?,?,?,?,?,?,?)",
                  (digest(token), kind, user, client_id, " ".join(scopes), resource, expires))

    def get_token(self, token: str, kind: str) -> dict | None:
        rows = self._run("select user, client_id, scopes, resource, expires from oauth_tokens "
                         "where token_hash=? and kind=?", (digest(token), kind))
        if not rows or (rows[0][4] is not None and rows[0][4] < time.time()):
            return None
        user, client_id, scopes, resource, expires = rows[0]
        return {"user": user, "client_id": client_id, "scopes": scopes.split(), "resource": resource, "expires": expires}

    def drop_token(self, token: str) -> None:
        self._run("delete from oauth_tokens where token_hash=?", (digest(token),))

    def drop_tokens_for(self, user: str, client_id: str) -> None:
        self._run("delete from oauth_tokens where user=? and client_id=?", (user, client_id))

    # per-user connector documents
    def get_doc(self, user: str, connector: str, key: str, default=None):
        rows = self._run("select value from docs where user=? and connector=? and key=?", (user, connector, key))
        return json.loads(rows[0][0]) if rows else default

    def put_doc(self, user: str, connector: str, key: str, value) -> None:
        self._run("insert or replace into docs values(?,?,?,?)", (user, connector, key, json.dumps(value)))

    # confirmations: one-time, bound to one user, one tool and one exact set of arguments
    def new_confirmation(self, user: str, tool: str, args_hash: str, ttl: float = 600) -> str:
        token = "ok_" + secrets.token_urlsafe(12)
        self._run("delete from confirmations where expires<?", (time.time(),))
        self._run("insert into confirmations values(?,?,?,?,?)", (digest(token), user, tool, args_hash, time.time() + ttl))
        return token

    def use_confirmation(self, token: str, user: str, tool: str, args_hash: str) -> bool:
        with self._lock:
            cur = self._db.execute(
                "delete from confirmations where token_hash=? and user=? and tool=? and args_hash=? and expires>?",
                (digest(token), user, tool, args_hash, time.time()))
            return cur.rowcount == 1

    # audit: one JSON line per tool call. Arguments are recorded by name only, never by value.
    def audit(self, **event) -> None:
        event = {"ts": round(time.time(), 3), **event}
        opener = lambda path, flags: os.open(path, flags, 0o600)  # noqa: E731
        with self._lock, open(self.data_dir / "audit.jsonl", "a", opener=opener) as f:
            f.write(json.dumps(event, default=str) + "\n")
