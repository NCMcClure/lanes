"""Sync a folder of markdown notes to the hub, and write queued additions into it.

The folder is the truth. This never deletes a note and never overwrites one: a new note that
would land on an existing file gets a different name (or is refused, in a folder with naming
rules), and an append only adds to the end. The one thing it may change in an existing note is
a header field the settings explicitly allow, such as the date it was last updated.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
from datetime import date
from pathlib import Path

EXTENSIONS = (".md", ".markdown", ".txt")
MAX_BYTES = 400_000
BATCH_BYTES = 1_500_000


def _excluded(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(rel, p.rstrip("/*") + "/*") or rel == p.rstrip("/*") for p in patterns)


def scan(root: Path, exclude: list[str]) -> dict[str, Path]:
    """Every note that may leave this computer, by its path inside the folder."""
    found = {}
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in files:
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            if name.startswith(".") or not name.lower().endswith(EXTENSIONS) or _excluded(rel, exclude):
                continue
            try:
                if path.is_symlink() or path.stat().st_size > MAX_BYTES:
                    continue
            except OSError:
                continue
            found[rel] = path
    return found


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:32]


def _inside(root: Path, rel: str) -> Path:
    """The file for a path the hub named, refusing anything that would land outside the folder."""
    parts = rel.replace("\\", "/").split("/")
    if not rel or any(p in ("", ".", "..") or p.startswith(".") for p in parts) or not rel.lower().endswith(EXTENSIONS):
        raise ValueError("not a path inside the notes folder")
    target = (root / rel).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("not a path inside the notes folder")
    return target


KEBAB = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def _run_check(root: Path, filing: dict) -> tuple[bool, str]:
    """Run the folder's own checker, if one is set. Returns (passed, what it said)."""
    command = filing.get("check")
    if not command:
        return True, ""
    try:
        done = subprocess.run(list(command), cwd=root, capture_output=True, text=True, timeout=int(filing.get("check_timeout", 60)))
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"the folder's checker could not run ({e})"
    said = (done.stdout + done.stderr).strip()
    return done.returncode <= int(filing.get("check_ok_up_to", 0)), said


def _problems(said: str, root: Path) -> str:
    """The checker's lines that matter to whoever asked: errors first, paths made relative."""
    lines = [ln.strip().replace(str(root.resolve()) + "/", "").replace(str(root) + "/", "") for ln in said.splitlines() if ln.strip()]
    serious = [re.sub(r"\s+", " ", ln) for ln in lines if re.match(r"\W*(critical|error|fail(ed|ure)?)\b", ln, re.I)]
    return " | ".join((serious or lines[-6:])[:8])[:600]


def _set_fields(text: str, fields: dict) -> str:
    """Set single-line fields in a note's header block (the part between the leading '---' lines)."""
    if not fields or not text.startswith("---\n") or "\n---" not in text[4:]:
        return text
    end = text.index("\n---", 4)
    head, rest = text[4:end].split("\n"), text[end:]
    for key, value in fields.items():
        value = str(value).replace("\n", " ").strip()
        line = f"{key}: {json.dumps(value) if key != 'updated' else value}"
        for i, existing in enumerate(head):
            if re.match(rf"{re.escape(key)}\s*:", existing):
                head[i] = line
                break
        else:
            head.append(line)
    return "---\n" + "\n".join(head) + rest


def _target(root: Path, change: dict, settings: dict) -> Path:
    filing, rel = settings.get("filing") or {}, str(change["path"])
    target = _inside(root, rel)
    rel = target.relative_to(root.resolve()).as_posix()
    if _excluded(rel, list(settings.get("exclude", []))):
        raise ValueError("that folder is excluded on this computer")
    roots = [r.strip("/") for r in filing.get("write_under", [])]
    if roots and not any(rel.startswith(r + "/") for r in roots):
        raise ValueError(f"additions only go under: {', '.join(roots)}")
    if change["kind"] == "new" and filing.get("name_style") == "kebab" \
            and not all(KEBAB.fullmatch(p) for p in rel.rsplit(".", 1)[0].split("/")):
        raise ValueError("names here are lowercase words joined by hyphens, folders included")
    return target


def apply(root: Path, op: dict, settings: dict) -> dict:
    """Carry out one queued addition (one or several changes), all or nothing. Returns the ack.

    If the folder has its own checker, it runs afterwards, and a failing result undoes every
    change: files this created are removed and appended notes get their old content back."""
    filing = settings.get("filing") or {}
    undo: list = []          # how to take each change back, newest last
    paths: list[str] = []
    strict = filing.get("name_style") == "kebab" or filing.get("captures") == "by-subject"
    try:
        fine_before, _ = _run_check(root, filing)
        for change in op["changes"]:
            target = _target(root, change, settings)
            text = str(change["text"]).rstrip() + "\n"
            if change["kind"] == "append":
                if not target.is_file():
                    raise ValueError(f"{change['path']} no longer exists")
                before = target.read_bytes()
                fields = {k: v for k, v in (change.get("set") or {}).items() if k in filing.get("may_update", [])}
                if "updated" in filing.get("may_update", []):
                    fields["updated"] = date.today().isoformat()
                body = _set_fields(before.decode("utf-8", errors="replace"), fields).rstrip("\n") + "\n\n" + text
                undo.append(lambda t=target, b=before: t.write_bytes(b))
                target.write_text(body, encoding="utf-8")
            elif change["kind"] == "new":
                made = []
                for parent in reversed([p for p in target.parents if not p.exists()]):
                    parent.mkdir()
                    made.append(parent)
                undo.append(lambda dirs=made: [d.rmdir() for d in reversed(dirs) if d.is_dir() and not any(d.iterdir())])
                n = 1
                while True:
                    try:
                        with open(target, "x", encoding="utf-8") as f:   # "x": never overwrite
                            f.write(text)
                        break
                    except FileExistsError:
                        if strict:   # a folder with naming rules gets no invented "name 2" files
                            raise ValueError(f"a note already exists at {change['path']}") from None
                        n += 1
                        target = target.with_name(f"{_inside(root, str(change['path'])).stem} {n}{target.suffix}")
                undo.append(lambda t=target: t.unlink(missing_ok=True))
            else:
                raise ValueError("unknown kind of addition")
            paths.append(target.relative_to(root.resolve()).as_posix())
        passed, said = _run_check(root, filing)
        if not passed and fine_before:
            raise ValueError("the folder's checker rejected it: " + _problems(said, root))
        ack = {"id": op["id"], "ok": True, "paths": paths}
        if not passed:
            ack["warning"] = "the folder's checker was already failing before this addition, so it could not vouch for it"
        return ack
    except (ValueError, OSError, KeyError, TypeError) as e:
        for step in reversed(undo):
            try:
                step()
            except OSError:
                pass
        return {"id": op.get("id"), "ok": False, "error": str(e)[:600]}


def _rules(settings: dict) -> dict:
    filing = settings.get("filing") or {}
    rules = {k: filing[k] for k in ("captures", "name_style", "write_under", "may_update") if filing.get(k)}
    if filing.get("check"):
        rules["checked"] = True
    return rules


def sync(hub, settings: dict, log=print, ops: list | None = None) -> dict:
    root = Path(os.path.expanduser(settings["path"]))
    if not root.is_dir():
        raise SystemExit(f"The notes folder {root} does not exist.")
    exclude = list(settings.get("exclude", []))
    if ops is None:
        ops = hub.post("notes", {"action": "hello"}).get("ops", [])
    read_only = settings.get("allow_additions", True) is False
    acks = [{"id": op["id"], "ok": False, "error": "additions are switched off on this computer"} if read_only
            else apply(root, op, settings) for op in ops]
    for ack in acks:
        log(f"notes: wrote {', '.join(ack['paths'])}" if ack["ok"] else f"notes: refused an addition ({ack['error']})")

    files = scan(root, exclude)
    hashes = {rel: _sha(path) for rel, path in files.items()}
    manifest = {"action": "manifest", "files": hashes, "acks": acks, "read_only": read_only, "rules": _rules(settings),
                "capture_folder": settings.get("capture_folder", "Inbox")}
    if settings.get("conventions"):
        try:
            manifest["conventions"] = _inside(root, str(settings["conventions"])).read_text(encoding="utf-8", errors="replace")[:40_000]
        except (ValueError, OSError):
            manifest["conventions"] = ""
    reply = hub.post("notes", manifest)
    batch, size, sent = [], 0, 0
    for rel in reply.get("need", []):
        if rel not in files:
            continue
        text = files[rel].read_text(encoding="utf-8", errors="replace")
        batch.append({"path": rel, "sha": hashes[rel], "mtime": files[rel].stat().st_mtime, "text": text})
        size += len(text.encode())
        if size > BATCH_BYTES:
            sent += hub.post("notes", {"action": "upload", "files": batch})["stored"]
            batch, size = [], 0
    if batch:
        sent += hub.post("notes", {"action": "upload", "files": batch})["stored"]
    return {"notes": len(files), "sent": sent, "removed": reply.get("removed", 0), "written": sum(a["ok"] for a in acks)}
