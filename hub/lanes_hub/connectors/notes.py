"""Notes: search, read and add to a folder of markdown notes that lives on the person's computer.

The companion pushes a copy of the notes here, so they can be searched while that computer is
off. Additions (a capture, a new note, lines appended to a note) are queued and written into the
real folder at the companion's next sync. Nothing here can delete or overwrite a note.
"""
from __future__ import annotations

import re
import time
from datetime import datetime

from ..sdk import READ, SAVE, Connector, Ctx, ToolError

SCHEMA = """
create table if not exists notes(user text not null, path text not null, title text not null, mtime real not null,
    sha text not null, body text not null, primary key(user, path));
create virtual table if not exists notes_fts using fts5(title, body, path unindexed, user unindexed, tokenize='porter unicode61');
"""
connector = Connector("notes", "Notes", lane="library", schema=SCHEMA)

MAX_NOTES = 20_000
MAX_NOTE_CHARS = 200_000
MAX_ADD_CHARS = 20_000
PENDING = "pending"   # written here first, not yet confirmed by the companion
STALE = "stale"       # the companion's copy must replace ours at the next sync
EXTENSIONS = (".md", ".markdown", ".txt")


def clean_path(path: str) -> str:
    """A path inside the notes folder: relative, forward slashes, no hidden or parent parts."""
    path = path.replace("\\", "/").strip().strip("/")
    parts = path.split("/")
    if not path or len(path) > 240 or any(p in ("", ".", "..") or p.startswith(".") or p != p.strip() for p in parts) \
            or re.search(r'[\x00-\x1f<>:"|?*]', path):
        raise ToolError("that is not a usable note path")
    if not path.lower().endswith(EXTENSIONS):
        path += ".md"
    return path


def _title(path: str, body: str) -> str:
    if m := re.search(r"^#\s+(.+)$", body[:2000], re.M):
        return m.group(1).strip()[:200]
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def _put(ctx: Ctx, path: str, body: str, mtime: float, sha: str) -> None:
    body = body[:MAX_NOTE_CHARS]
    _drop(ctx, path)
    ctx.sql("insert into notes values(?,?,?,?,?,?)", (ctx.user, path, _title(path, body), mtime, sha, body))
    ctx.sql("insert into notes_fts(title, body, path, user) values(?,?,?,?)", (_title(path, body), body, path, ctx.user))


def _drop(ctx: Ctx, path: str) -> None:
    ctx.sql("delete from notes where user=? and path=?", (ctx.user, path))
    ctx.sql("delete from notes_fts where user=? and path=?", (ctx.user, path))


def _get(ctx: Ctx, path: str) -> tuple | None:
    rows = ctx.sql("select title, mtime, sha, body from notes where user=? and path=?", (ctx.user, path))
    return rows[0] if rows else None


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- companion sync
RULE_KEYS = ("captures", "name_style", "write_under", "may_update", "checked")


@connector.companion
async def sync(ctx: Ctx, payload: dict) -> dict:
    action = payload.get("action")
    if action == "hello":
        return {}
    if action == "manifest":
        files = payload.get("files")
        if not isinstance(files, dict) or len(files) > MAX_NOTES:
            raise ToolError(f"files must map up to {MAX_NOTES} paths to their hashes")
        ours = dict(ctx.sql("select path, sha from notes where user=?", (ctx.user,)))
        removed = 0
        for path, sha in ours.items():
            if path not in files and sha != PENDING:
                _drop(ctx, path)
                removed += 1
        rules = payload.get("rules") if isinstance(payload.get("rules"), dict) else {}
        ctx.put("sync", {"at": time.time(), "notes": len(files), "read_only": payload.get("read_only") is True,
                         "capture_folder": str(payload.get("capture_folder", "Inbox"))[:80],
                         "rules": {k: rules[k] for k in RULE_KEYS if k in rules}})
        if "conventions" in payload:
            ctx.put("conventions", str(payload["conventions"] or "")[:40_000])
        return {"need": [p for p, sha in files.items() if ours.get(p) != sha][:2000], "removed": removed}
    if action == "upload":
        stored = 0
        for f in payload.get("files") or []:
            _put(ctx, clean_path(str(f["path"])), str(f["text"]), float(f.get("mtime") or time.time()), str(f["sha"]))
            stored += 1
        return {"stored": stored}
    raise ToolError("unknown action")


@connector.acked
async def acked(ctx: Ctx, op: dict, result: dict) -> None:
    """The companion wrote (or refused) a queued addition: either way its copy is now the truth."""
    ok, written = bool(result.get("ok")), list(result.get("paths") or [])
    for i, change in enumerate(op["changes"]):
        path = change["path"]
        final = written[i] if ok and i < len(written) else path
        row = _get(ctx, path)
        if row and row[2] == PENDING and (not ok and change["kind"] == "new" or final != path):
            _drop(ctx, path)        # never written, or written under another name
        elif row:
            ctx.sql("update notes set sha=? where user=? and path=?", (STALE, ctx.user, path))
    if not ok:
        failed = ctx.get("failed", [])
        ctx.put("failed", [*failed, {"paths": [c["path"] for c in op["changes"]],
                                     "why": str(result.get("error", ""))[:600], "at": time.time()}][-10:])


# ---------------------------------------------------------------- reading
def _match(query: str) -> str:
    words = re.findall(r"[\w'-]+", query.lower())[:12]
    if not words:
        raise ToolError("search needs at least one word")
    return " ".join(f'"{w}"' for w in words)


@connector.tool(READ, "How many notes the hub holds, when the person's computer last synced them, and additions still "
                      "waiting to be written into the real notes folder.")
async def status(ctx: Ctx) -> dict:
    sync_info = ctx.get("sync")
    count = ctx.sql("select count(*) from notes where user=?", (ctx.user,))[0][0]
    return {"notes": count, "last_sync": datetime.fromtimestamp(sync_info["at"]).isoformat(timespec="minutes") if sync_info else None,
            "connected": bool(sync_info), "read_only": bool(sync_info and sync_info.get("read_only")), "waiting_to_be_written": [c["path"] for op in ctx.pending() for c in op["changes"]],
            "could_not_write": ctx.get("failed", [])}


@connector.tool(READ, "Search the person's notes by words. Returns the best matches with a short excerpt each; "
                      "use notes_read for the whole note. All words must appear; try fewer words if nothing comes back.")
async def search(ctx: Ctx, query: str, limit: int = 8, folder: str = "") -> dict:
    limit = max(1, min(limit, 25))
    rows = ctx.sql(
        "select f.path, f.title, snippet(notes_fts, 1, '', '', ' … ', 28), n.mtime from notes_fts f "
        "join notes n on n.user=f.user and n.path=f.path "
        "where notes_fts match ? and f.user=? and f.path like ? order by bm25(notes_fts, 6.0, 1.0) limit ?",
        (_match(query), ctx.user, (folder.strip("/") + "/%") if folder.strip("/") else "%", limit))
    return {"results": [{"path": p, "title": t, "excerpt": s, "changed": _day(m)} for p, t, s, m in rows]}


@connector.tool(READ, "Read one note by its path. Long notes come in pieces: pass the returned next_offset to continue.")
async def read(ctx: Ctx, path: str, offset: int = 0, max_chars: int = 12000) -> dict:
    row = _get(ctx, clean_path(path))
    if not row:
        raise ToolError("no note at that path; use notes_search or notes_browse to find it")
    title, mtime, sha, body = row
    offset, max_chars = max(0, offset), max(500, min(max_chars, 40000))
    piece = body[offset:offset + max_chars]
    out = {"path": clean_path(path), "title": title, "changed": _day(mtime), "text": piece, "length": len(body)}
    if offset + len(piece) < len(body):
        out["next_offset"] = offset + len(piece)
    if sha == PENDING:
        out["note"] = "This addition has not reached the person's notes folder yet."
    return out


@connector.tool(READ, "List one folder of the notes: its subfolders (with how many notes each holds) and its notes. "
                      "Leave folder empty for the top level.")
async def browse(ctx: Ctx, folder: str = "") -> dict:
    prefix = folder.replace("\\", "/").strip("/")
    prefix = prefix + "/" if prefix else ""
    rows = ctx.sql("select path, title, mtime from notes where user=? and path like ? order by path",
                   (ctx.user, prefix.replace("%", "") + "%"))
    folders, notes = {}, []
    for path, title, mtime in rows:
        rest = path[len(prefix):]
        if "/" in rest:
            name = rest.split("/", 1)[0]
            folders[name] = folders.get(name, 0) + 1
        elif len(notes) < 200:
            notes.append({"path": path, "title": title, "changed": _day(mtime)})
    return {"folder": prefix.rstrip("/"), "folders": [{"name": k, "notes": v} for k, v in folders.items()], "notes": notes}


@connector.tool(READ, "Notes changed most recently, newest first.")
async def recent(ctx: Ctx, days: int = 7, limit: int = 20) -> dict:
    rows = ctx.sql("select path, title, mtime from notes where user=? and mtime>? order by mtime desc limit ?",
                   (ctx.user, time.time() - max(1, min(days, 365)) * 86400, max(1, min(limit, 50))))
    return {"notes": [{"path": p, "title": t, "changed": _day(m)} for p, t, m in rows]}


# ---------------------------------------------------------------- adding
ACK_WAIT = 20   # seconds a tool waits for the person's computer to carry an addition out
KEBAB = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _rules(ctx: Ctx) -> dict:
    return (ctx.get("sync") or {}).get("rules") or {}


def _check_path(ctx: Ctx, path: str, new: bool) -> None:
    rules = _rules(ctx)
    roots = [r.strip("/") for r in rules.get("write_under") or []]
    if roots and not any(path.startswith(r + "/") for r in roots):
        raise ToolError(f"additions in this notes folder only go under: {', '.join(roots)}")
    if new and rules.get("name_style") == "kebab":
        parts = path.rsplit(".", 1)[0].split("/")
        if not all(KEBAB.fullmatch(p) for p in parts):
            raise ToolError("names in this notes folder are lowercase words joined by hyphens, folders included "
                            "(e.g. 'knowledge/home/heating/heat-pump-rebates')")


@connector.tool(READ, "How this person's notes folder is organized: its own written conventions, if it has any, and the "
                      "rules additions must follow. Read this before the first addition in a conversation.")
async def conventions(ctx: Ctx) -> dict:
    sync_info = ctx.get("sync")
    if not sync_info:
        raise ToolError("no notes folder is connected yet: the person's companion has never synced")
    rules = sync_info.get("rules") or {}
    plain = []
    if sync_info.get("read_only"):
        plain.append("Read-only: nothing can be added from here.")
    if rules.get("captures") == "by-subject":
        plain.append("No inbox: every addition goes straight to its home by subject. notes_capture is not available.")
    if rules.get("write_under"):
        plain.append(f"Additions only go under: {', '.join(rules['write_under'])}.")
    if rules.get("name_style") == "kebab":
        plain.append("New folders and notes are named in lowercase words joined by hyphens.")
    if rules.get("may_update"):
        plain.append(f"When appending, these header fields may be set: {', '.join(rules['may_update'])}.")
    if rules.get("checked"):
        plain.append("The folder's own checker runs after every addition; an addition that fails it is undone and the "
                     "checker's words are returned.")
    return {"rules": plain or ["No special rules: captures go to the inbox folder, and notes can be added anywhere."],
            "written_conventions": ctx.get("conventions", "") or None}


async def _add(ctx: Ctx, changes: list[dict]) -> dict:
    sync_info = ctx.get("sync")
    if not sync_info:
        raise ToolError("no notes folder is connected yet: the person's companion has never synced")
    if sync_info.get("read_only"):
        raise ToolError("this notes folder is read-only: its owner switched additions off on their computer. "
                        "Do not retry; tell them, and offer the text so they can add it themselves.")
    if not changes or len(changes) > 8:
        raise ToolError("give between 1 and 8 changes")
    may_update, clean, bodies = set(_rules(ctx).get("may_update") or []), [], {}
    for change in changes:
        kind, path, text = change.get("kind"), clean_path(str(change.get("path", ""))), str(change.get("text", "")).strip()
        if kind not in ("new", "append"):
            raise ToolError("each change is {'kind': 'new' or 'append', 'path': ..., 'text': ...}")
        if not text or len(text) > MAX_ADD_CHARS:
            raise ToolError(f"text must be between 1 and {MAX_ADD_CHARS} characters")
        existing = bodies.get(path) or (_get(ctx, path) or [None] * 4)[3]
        if kind == "new" and existing is not None:
            raise ToolError(f"a note already exists at {path}; append to it, or choose another path")
        if kind == "append" and existing is None:
            raise ToolError(f"no note at {path}; create it with kind 'new'")
        _check_path(ctx, path, new=kind == "new")
        fields = {str(k): re.sub(r"\s+", " ", str(v)).strip()[:400] for k, v in (change.get("set") or {}).items()}
        if kind == "append" and set(fields) - may_update:
            raise ToolError(f"only these header fields may be set here: {', '.join(sorted(may_update)) or 'none'}")
        clean.append({"kind": kind, "path": path, "text": text, **({"set": fields} if kind == "append" and fields else {})})
        bodies[path] = f"{existing.rstrip()}\n\n{text}\n" if existing else text + "\n"
    op_id = ctx.queue({"changes": clean})
    for path, body in bodies.items():
        _put(ctx, path, body, time.time(), PENDING)
    result = await ctx.wait_done(op_id, ACK_WAIT)
    if result is None:
        return {"paths": list(bodies), "status": "saved here, but their computer is not syncing right now; it is written "
                                                  "into the notes folder when it next does. notes_status shows the outcome."}
    if not result.get("ok"):
        raise ToolError(f"the notes folder refused this and nothing was changed: {str(result.get('error', ''))[:600]}")
    out = {"paths": result.get("paths") or list(bodies), "status": "written into the notes folder"}
    if result.get("warning"):
        out["warning"] = str(result["warning"])[:400]
    return out


@connector.tool(SAVE, "Capture something quickly into the notes inbox as a new note: a thought, a link, a quote. "
                      "Use this when no existing note is the obvious home. Not available in folders with no inbox "
                      "(notes_conventions says so); there, file by subject with notes_new or notes_append.")
async def capture(ctx: Ctx, text: str, title: str = "") -> dict:
    if _rules(ctx).get("captures") == "by-subject":
        raise ToolError("this notes folder has no inbox. Read notes_conventions, pick the home by subject (search "
                        "first and extend an existing note when one fits), then use notes_append or notes_new.")
    folder = (ctx.get("sync") or {}).get("capture_folder", "Inbox")
    name = re.sub(r'[\x00-\x1f<>:"|?*/\\.]+', " ", title or text.strip().split("\n")[0])[:60].strip() or "Capture"
    path = clean_path(f"{folder}/{datetime.now().strftime('%Y-%m-%d %H%M')} {name}")
    while _get(ctx, path):
        path = path[:-3] + " 2.md"
    return await _add(ctx, [{"kind": "new", "path": path, "text": text}])


@connector.tool(SAVE, "Create a new note at a path inside the notes folder, e.g. 'Home/Heating/Heat pumps'. Fails if "
                      "a note is already there.")
async def new(ctx: Ctx, path: str, text: str) -> dict:
    return await _add(ctx, [{"kind": "new", "path": path, "text": text}])


@connector.tool(SAVE, "Add text to the end of an existing note. Nothing already in the note is changed, except header "
                      "fields the folder allows to be set (see notes_conventions), given as set_fields, e.g. "
                      "{'summary': '...'}.")
async def append(ctx: Ctx, path: str, text: str, set_fields: dict = {}) -> dict:  # noqa: B006
    return await _add(ctx, [{"kind": "append", "path": path, "text": text, "set": set_fields}])


@connector.tool(SAVE, "Make several additions as one: all are written, or none. Use when one addition is not valid "
                      "without another, e.g. a note in a new folder plus the line that lists that folder in an "
                      "index note. changes is a list of {'kind': 'new' or 'append', 'path': ..., 'text': ..., and for "
                      "append optionally 'set': {header field: value}}.")
async def add(ctx: Ctx, changes: list[dict]) -> dict:
    return await _add(ctx, changes)
