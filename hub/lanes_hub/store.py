"""Storage: accounts, OAuth state, per-user connector documents, confirmations, audit.

Secrets that only need to be recognized again (passwords, tokens, codes) are stored hashed.
The rows live in SQLite (one file in the data folder, the default) or Postgres (see db.py); the
audit log is a file in the data folder either way.

Encryption at rest
------------------
Values that have to be usable again (a store account's tokens, a person's preferences, lists and
snapshots, work queued for their companion) are sealed with AES-256-GCM before they are written:
every `docs` value, every queued op, and whatever a source seals itself with ctx.seal. The goal is
that a copy of the database without the key (a backup, a disk image, a dump) gives away none of
them. It is NOT protection from the host: whoever runs the hub holds the key and can read
everything, so a shared hub still rests on trusting its host.

Why AES-GCM rather than Fernet: GCM takes associated data, which binds each ciphertext to the
person, source and field it belongs to, so a value copied onto another person's row or another
key fails to open instead of being quietly accepted; Fernet has no associated data. A 96-bit
random nonce per value is safe for far more writes than one hub makes under one key.

A sealed value is text: `lh1:` (the scheme's version, so it can change later) and base64 of
nonce + ciphertext + tag. Anything without the prefix is a value written before encryption and is
read as it is, then sealed the next time it is written (`lanes-hub encrypt` seals them all at once).

Not sealed, because the database has to read them: columns behind full-text search (a note's
title and body) and columns that are matched, grouped or de-duplicated in SQL (history's
addresses and titles, which recall searches with `like`). Ids, times and names stay readable too.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Mapping, Sequence

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .db import Database, connect, ident

SEALED = "lh1:"
KEY_CHECK = "lanes-hub key check"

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
create table if not exists pair_codes(code_hash text primary key, user text not null, device text not null, expires real not null);
create table if not exists sources(user text not null, connector text not null, enabled integer not null,
    primary key(user, connector));
create table if not exists meta(name text primary key, value text not null);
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


class SealError(Exception):
    """A sealed value that will not open. Raised, never swallowed: an empty answer would look like
    a person's data had gone, when really the key is wrong or the row was tampered with."""


class Sealer:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("the encryption key must be 32 bytes")
        self._aead = AESGCM(key)

    @staticmethod
    def _bind(where: Sequence[str]) -> bytes:
        return json.dumps(["lanes-hub", *where]).encode()   # a JSON list: no two bindings run together

    def seal(self, text: str, *where: str) -> str:
        nonce = os.urandom(12)
        return SEALED + base64.urlsafe_b64encode(nonce + self._aead.encrypt(nonce, text.encode(), self._bind(where))).decode()

    def open(self, value: str, *where: str) -> str:
        """The text inside a sealed value; a value written before encryption comes back as it is."""
        if not value.startswith(SEALED):
            return value
        try:
            raw = base64.urlsafe_b64decode(value[len(SEALED):])
            return self._aead.decrypt(raw[:12], raw[12:], self._bind(where)).decode()
        except (InvalidTag, ValueError, binascii.Error):
            raise SealError("a stored value would not decrypt: the hub's encryption key (LANES_HUB_KEY or its key "
                            "file) is not the one it was written with, or the value was moved or altered") from None


def new_key() -> str:
    """32 random bytes in base64, the form LANES_HUB_KEY and the key file take."""
    return base64.b64encode(os.urandom(32)).decode()


def _decode_key(text: str, where: str) -> bytes:
    text = text.strip().replace("-", "+").replace("_", "/")
    try:
        key = base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise SystemExit(f"{where} must be 32 random bytes written in base64 (`lanes-hub key new` prints one).")
    return key


def load_key(data_dir: Path, env: Mapping[str, str], existing: bool) -> bytes:
    """The hub's encryption key: LANES_HUB_KEY, else the file at LANES_HUB_KEY_FILE, else hub.key in
    the data folder, made (0600) the first time the hub starts. `existing` says the database
    already holds sealed values, in which case a missing key is an error, never a new key: a new
    one could not open what is there.

    A key file next to a SQLite database protects little against someone who copies the whole
    data folder, so the recommended setup keeps the key elsewhere: LANES_HUB_KEY from the
    host's secret store, or LANES_HUB_KEY_FILE on another disk. On Postgres the data folder is
    already separate from the database, so the default file is a reasonable home."""
    if env.get("LANES_HUB_KEY", "").strip():
        return _decode_key(env["LANES_HUB_KEY"], "LANES_HUB_KEY")
    path = Path(env.get("LANES_HUB_KEY_FILE") or data_dir / "hub.key")
    if path.exists():
        try:
            return _decode_key(path.read_text(), f"The key file {path}")
        except OSError as e:
            raise SystemExit(f"The hub could not read its encryption key at {path} ({e.strerror}).") from None
    if existing:
        raise SystemExit(f"This hub's database holds encrypted values, but there is no key at {path} and "
                         "LANES_HUB_KEY is not set. Put back the key it was using (from wherever you keep a copy); "
                         "a new key could not read what is there, so the hub will not make one.")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(new_key() + "\n")
    except OSError as e:
        raise SystemExit(f"The hub needs an encryption key and could not create one at {path} ({e.strerror}). Set "
                         "LANES_HUB_KEY to 32 random bytes in base64 (`lanes-hub key new` prints one), or "
                         "LANES_HUB_KEY_FILE to a file the hub can write.") from None
    return _decode_key(path.read_text(), f"The key file {path}")


class Store:
    def __init__(self, data_dir: Path, database_url: str = "", key: bytes | None = None):
        """`key` is the encryption key; left out, it comes from the environment or the key file
        (see load_key). A key that does not match the one the database was written with stops
        the hub here, with a plain message, before anything can be misread."""
        data_dir.mkdir(parents=True, exist_ok=True)
        data_dir.chmod(0o700)
        self.data_dir = data_dir
        self._lock = threading.Lock()
        # Live state, not stored: who is waiting for queued work, and for its result.
        self.op_waiters: dict[tuple[str, str], object] = {}   # (user, connector) -> asyncio.Event
        self.ack_waiters: dict[int, object] = {}              # op id -> asyncio.Future
        self._fails: dict[str, list[float]] = {}
        self._search: dict[str, dict[str, float]] = {}   # searchable table -> {column: weight}
        # One connection behind one lock, for both backends. Store calls come from the event loop's
        # thread and each is a short statement, so a pool would add little; the cost is that a slow
        # query holds up everyone else's, which is why sources keep theirs small and indexed.
        self._db: Database = connect(database_url, data_dir)
        self._db.script(SCHEMA)
        check = self._db.execute("select value from meta where name='key_check'")
        existing = bool(check) or bool(self._db.execute("select 1 from docs where value like ? limit 1", (SEALED + "%",)))
        self._sealer = Sealer(key if key is not None else load_key(data_dir, os.environ, existing))
        if not check:
            self._db.execute("insert into meta values('key_check', ?) on conflict(name) do nothing",
                             (self._sealer.seal(KEY_CHECK, "key-check"),))
        else:
            try:
                assert self._sealer.open(check[0][0], "key-check") == KEY_CHECK
            except (SealError, AssertionError):
                self._db.close()
                raise SystemExit("The hub's encryption key is not the one this database was encrypted with. Set "
                                 "LANES_HUB_KEY (or LANES_HUB_KEY_FILE) to the original key; nothing has been changed.") from None

    @property
    def dialect(self) -> str:
        return self._db.dialect

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # sealing: see "Encryption at rest" above
    def seal(self, value: str, user: str, connector: str, field: str) -> str:
        """`value` encrypted and bound to this person, source and field."""
        return self._sealer.seal(value, user, connector, field)

    def open(self, value: str, user: str, connector: str, field: str) -> str:
        """The inverse of seal, given the same person, source and field. Unsealed text (written
        before encryption) comes back unchanged; a value that will not open raises SealError."""
        return self._sealer.open(value, user, connector, field)

    def encrypt_all(self) -> int:
        """Seal every docs value and queued op still in the clear. Returns how many were sealed."""
        with self._lock, self._db.transaction():
            docs = self._db.execute("select user, connector, key, value from docs where value not like ?", (SEALED + "%",))
            for user, connector, key, value in docs:
                self._db.execute("update docs set value=? where user=? and connector=? and key=?",
                                 (self.seal(value, user, connector, f"doc:{key}"), user, connector, key))
            ops = self._db.execute("select id, user, connector, op from ops where op not like ?", (SEALED + "%",))
            for op_id, user, connector, op in ops:
                self._db.execute("update ops set op=? where id=?", (self.seal(op, user, connector, "op"), op_id))
            return len(docs) + len(ops)

    def compact(self) -> None:
        """Rewrite the SQLite file so pages that held values before they were sealed are gone."""
        if self.dialect == "sqlite":
            with self._lock:
                self._db.execute("vacuum")

    def _run(self, sql: str, args: Sequence = ()) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, args)

    def run(self, sql: str, args: tuple = ()) -> list[tuple]:
        """For a source's own tables (declared in its Connector's schema)."""
        return self._run(sql, args)

    def run_many(self, sql: str, rows: list[tuple]) -> None:
        with self._lock:
            self._db.executemany(sql, rows)

    def tables(self) -> dict[str, set[str]]:
        """Every table in the database, with its column names."""
        with self._lock:
            return self._db.tables()

    def add_schema(self, script: str) -> None:
        with self._lock:
            self._db.script(script)

    def add_search(self, table: str, columns: dict[str, float]) -> None:
        """Make a source's table searchable by words (see Connector.search)."""
        if not columns:
            raise ValueError(f"search on {table} names no columns")
        with self._lock:
            self._db.add_search(table, columns)
        self._search[table] = dict(columns)

    def upsert(self, table: str, row: dict, key: Sequence[str]) -> None:
        """Insert a row, or update the one with the same key. Portable SQL, the same on both backends."""
        cols, key = [ident(c) for c in row], [ident(k) for k in key]
        if not set(key) <= set(cols):
            raise ValueError("every key column must be in the row")
        rest = [c for c in cols if c not in key]
        action = f"do update set {', '.join(f'{c}=excluded.{c}' for c in rest)}" if rest else "do nothing"
        self._run(f"insert into {ident(table)}({', '.join(cols)}) values({', '.join('?' for _ in cols)}) "
                  f"on conflict({', '.join(key)}) {action}", tuple(row.values()))

    def search(self, user: str, table: str, words: Sequence[str], select: Sequence[str], *, where: str = "",
               args: Sequence = (), snippet: str = "", limit: int = 20) -> list[tuple]:
        """This person's rows of a searchable table holding every word, best match first."""
        weights = self._search.get(table)
        if weights is None:
            raise ValueError(f"{table} is not declared searchable (Connector(search=...))")
        if snippet and snippet not in weights:
            raise ValueError(f"snippet column {snippet} is not one of the searched columns")
        if not words:
            return []
        sql, params = self._db.search_sql(table, list(words), list(select), weights, user, where, args, snippet, limit)
        return self._run(sql, params)

    # devices: a companion signs in with a long-lived token that is only kept hashed
    def add_device(self, user: str, name: str) -> str:
        token = "lanes_dev_" + secrets.token_urlsafe(32)
        self._run("delete from oauth_tokens where kind='device' and user=? and client_id=?", (user, name))
        self.put_token(token, "device", user, name, [], None, None)
        return token

    def devices(self, user: str) -> list[str]:
        return [r[0] for r in self._run("select client_id from oauth_tokens where kind='device' and user=?", (user,))]

    def remove_device(self, user: str, name: str) -> bool:
        """Ends that computer's token and any pairing link still waiting to be used for it."""
        with self._lock:
            pending = self._db.execute("delete from pair_codes where user=? and device=? returning 1", (user, name))
            return bool(self._db.execute("delete from oauth_tokens where kind='device' and user=? and client_id=? returning 1",
                                         (user, name)) or pending)

    # pairing: a one-time code a companion trades for its device token, so nobody copies a token by hand
    def new_pair_code(self, user: str, device: str, ttl: float = 900) -> str:
        """A fresh code for this device. Older unused codes for it stop working: one live link per device."""
        code = secrets.token_urlsafe(24)   # 192 bits
        with self._lock, self._db.transaction():
            self._db.execute("delete from pair_codes where expires<? or (user=? and device=?)", (time.time(), user, device))
            self._db.execute("insert into pair_codes values(?,?,?,?)", (digest(code), user, device, time.time() + ttl))
        return code

    def use_pair_code(self, code: str) -> tuple[str, str] | None:
        """(user, device) for a live code, burning it in the same step so two exchanges cannot both win."""
        with self._lock:
            rows = self._db.execute("delete from pair_codes where code_hash=? returning user, device, expires",
                                    (digest(code),))
        return (rows[0][0], rows[0][1]) if rows and rows[0][2] > time.time() else None

    def pending_pairs(self, user: str) -> list[tuple[str, float]]:
        return [(r[0], r[1]) for r in self._run("select device, expires from pair_codes where user=? and expires>? order by device",
                                                (user, time.time()))]

    # ops: work a source hands to the person's companion (a note to write, a request to place)
    def queue_op(self, user: str, connector: str, op: dict) -> int:
        with self._lock:
            op_id = self._db.execute("insert into ops(user, connector, op, created) values(?,?,?,?) returning id",
                                     (user, connector, self.seal(json.dumps(op), user, connector, "op"), time.time()))[0][0]
        if waiter := self.op_waiters.get((user, connector)):
            waiter.set()   # a companion is holding a request open for exactly this
        return op_id

    def pending_ops(self, user: str, connector: str) -> list[dict]:
        return [{"id": i, **json.loads(self.open(op, user, connector, "op"))} for i, op in
                self._run("select id, op from ops where user=? and connector=? order by id limit 50", (user, connector))]

    def finish_op(self, user: str, connector: str, op_id: int) -> dict | None:
        with self._lock:
            rows = self._db.execute("delete from ops where id=? and user=? and connector=? returning op",
                                    (op_id, user, connector))
        return json.loads(self.open(rows[0][0], user, connector, "op")) if rows else None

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
            if not self._db.execute("select 1 from users where id=?", (user,)):
                return False
            with self._db.transaction():
                self._delete_rows(user, [t for t, columns in self._db.tables().items() if "user" in columns])
                self._db.execute("delete from users where id=?", (user,))
        return True

    def _delete_rows(self, user: str, tables: Sequence[str], connector: str = "") -> None:
        """One person's rows in `tables`; with `connector`, only that source's rows of the hub's
        shared tables (docs, ops, confirmations). The lock and a transaction are the caller's."""
        known = self._db.tables()
        for table in tables:
            if "user" in known.get(table, ()):
                self._db.execute(f'delete from "{ident(table)}" where user=?', (user,))
        if connector:
            self._db.execute("delete from docs where user=? and connector=?", (user, connector))
            self._db.execute("delete from ops where user=? and connector=?", (user, connector))
            prefix = connector.replace("_", "\\_") + "\\_%"   # that source's tools, and no source whose id merely starts the same
            self._db.execute("delete from confirmations where user=? and tool like ? escape '\\'", (user, prefix))

    def forget_source(self, user: str, connector: str, tables: Sequence[str]) -> None:
        """Delete everything kept for one person by one source: its documents, queued work and
        pending confirmations, and that person's rows in the source's own `tables`. Whether the
        source is switched on is left as it is."""
        if not re.fullmatch(r"[a-z0-9_]+", connector):
            raise ValueError("not a source id")
        with self._lock, self._db.transaction():
            self._delete_rows(user, tables, connector)

    # which sources a person has switched on (shared hubs). A missing row means "the host's default".
    def source_choices(self, user: str) -> dict[str, bool]:
        return {c: bool(on) for c, on in self._run("select connector, enabled from sources where user=?", (user,))}

    def set_source(self, user: str, connector: str, on: bool) -> None:
        self.upsert("sources", {"user": user, "connector": connector, "enabled": int(on)}, ("user", "connector"))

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
        self.upsert("oauth_clients", {"client_id": client_id, "data": data}, ("client_id",))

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

    def drop_expired_tokens(self, kind: str) -> None:
        self._run("delete from oauth_tokens where kind=? and expires<?", (kind, time.time()))

    def drop_tokens_for(self, user: str, client_id: str) -> None:
        self._run("delete from oauth_tokens where user=? and client_id=?", (user, client_id))

    # per-user connector documents, sealed (see "Encryption at rest")
    def get_doc(self, user: str, connector: str, key: str, default=None):
        rows = self._run("select value from docs where user=? and connector=? and key=?", (user, connector, key))
        return json.loads(self.open(rows[0][0], user, connector, f"doc:{key}")) if rows else default

    def put_doc(self, user: str, connector: str, key: str, value) -> None:
        sealed = self.seal(json.dumps(value), user, connector, f"doc:{key}")
        self.upsert("docs", {"user": user, "connector": connector, "key": key, "value": sealed}, ("user", "connector", "key"))

    # confirmations: one-time, bound to one user, one tool and one exact set of arguments
    def new_confirmation(self, user: str, tool: str, args_hash: str, ttl: float = 600) -> str:
        token = "ok_" + secrets.token_urlsafe(12)
        self._run("delete from confirmations where expires<?", (time.time(),))
        self._run("insert into confirmations values(?,?,?,?,?)", (digest(token), user, tool, args_hash, time.time() + ttl))
        return token

    def use_confirmation(self, token: str, user: str, tool: str, args_hash: str) -> bool:
        with self._lock:
            return len(self._db.execute(
                "delete from confirmations where token_hash=? and user=? and tool=? and args_hash=? and expires>? returning 1",
                (digest(token), user, tool, args_hash, time.time()))) == 1

    # audit: one JSON line per tool call. Arguments are recorded by name only, never by value.
    def audit(self, **event) -> None:
        event = {"ts": round(time.time(), 3), **event}
        opener = lambda path, flags: os.open(path, flags, 0o600)  # noqa: E731
        with self._lock, open(self.data_dir / "audit.jsonl", "a", opener=opener) as f:
            f.write(json.dumps(event, default=str) + "\n")
