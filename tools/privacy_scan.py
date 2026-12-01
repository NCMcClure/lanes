#!/usr/bin/env python3
"""Fail when something personal or secret is about to ship.

Lanes was generalized from one person's own setup, so the risk is specific: a name, a host name,
a home folder or a key copied over with the code. Two kinds of check run on every file git would
publish (tracked files, plus new ones that are not ignored):

1. Shapes that are never right in a public repository: chat workspace IDs, private network
   names and addresses, home folders, real email addresses, API keys and private keys.
2. Specific words: the names and host names of the people who work on this. Listing them in the
   clear would publish them, so `private-terms.sha256` holds a hash of each word and the scan
   hashes every word it reads. That keeps the list out of plain sight; it is not secret (a short
   word's hash can be guessed), so nothing sensitive should rely on it.

    python3 tools/privacy_scan.py                 scan the repository
    python3 tools/privacy_scan.py path ...        scan these files or folders
    python3 tools/privacy_scan.py add WORD ...    add words to the hashed list

A line that has to contain one of the shapes (a test for the address check, say) can carry the
words `privacy-scan: allow`. Extra words for one run, never written down, go in the
LANES_PRIVATE_TERMS environment variable, separated by commas.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMS_FILE = Path(__file__).resolve().parent / "private-terms.sha256"
ALLOW = "privacy-scan: allow"
PLACEHOLDER_USERS = "user|you|me|name|someone|sam|alex|runner|app|lanes|nonroot|username"
SAFE_MAIL = re.compile(r"@((?:[\w-]+\.)*example\.(com|org|net)|[\w.-]+\.(test|example|invalid)|users\.noreply\.github\.com|anthropic\.com)$", re.I)

# (pattern, what it is, whether the match is printed in full)
SHAPES = [
    (re.compile(r"\b[CUDGW]0[A-Z0-9]{8,10}\b"), "chat workspace ID", True),
    (re.compile(r"\b[a-z0-9-]+\.ts\.net\b", re.I), "private network name", True),
    (re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b"), "private network address", True),
    (re.compile(rf"(?<![\w.~-])/(?:home|Users)/(?!(?:{PLACEHOLDER_USERS})\b)[A-Za-z][\w.-]*"), "home folder", True),
    (re.compile(rf"[A-Za-z]:\\+Users\\+(?!(?:{PLACEHOLDER_USERS})\b)[A-Za-z][\w.-]*"), "home folder", True),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "Google API key", False),
    (re.compile(r"\bxox[abeprs]-[0-9A-Za-z-]{10,}"), "Slack token", False),
    (re.compile(r"\bsk-(?:ant-)?[0-9A-Za-z_-]{24,}"), "API key", False),
    (re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[0-9A-Za-z_]{20,}"), "GitHub token", False),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS key", False),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key", False),
]
MAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b")   # a package@1.2.3 is not an address
WORD = re.compile(r"[a-z0-9]+")


def term_hash(word: str) -> str:
    return hashlib.sha256(f"lanes-private-term:{word.lower()}".encode()).hexdigest()


def load_terms() -> set[str]:
    terms = set()
    if TERMS_FILE.exists():
        terms = {line.split()[0] for line in TERMS_FILE.read_text().splitlines() if line.strip() and not line.startswith("#")}
    for word in os.environ.get("LANES_PRIVATE_TERMS", "").split(","):
        if word.strip():
            terms.add(term_hash(word.strip()))
    return terms


def mask(text: str) -> str:
    return text[:2] + "*" * max(len(text) - 2, 1)


def scan_text(text: str, terms: set[str] | None = None) -> list[tuple[int, str]]:
    """Every problem in one piece of text, as (line number, what)."""
    terms = load_terms() if terms is None else terms
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if ALLOW in line:
            continue
        for pattern, what, show in SHAPES:
            m = pattern.search(line)
            if m:
                found.append((number, f"{what} `{m.group(0) if show else mask(m.group(0))}`"))
        for m in MAIL.finditer(line):
            if not SAFE_MAIL.search(m.group(0)):
                found.append((number, f"email address `{mask(m.group(0))}`"))
        for word in dict.fromkeys(WORD.findall(line.lower())):
            if len(word) > 2 and term_hash(word) in terms:
                found.append((number, f"listed private word `{mask(word)}`"))
    return found


def published_files(root: Path) -> list[Path]:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"],
                             capture_output=True, check=True).stdout.decode()
        return [root / name for name in out.split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        skip = {".git", "__pycache__", ".venv", "dist", "node_modules"}
        return [p for p in root.rglob("*") if p.is_file() and not skip & set(p.parts)]


def scan(paths: list[Path]) -> list[str]:
    terms, problems = load_terms(), []
    for path in sorted(paths):
        if path == TERMS_FILE or not path.is_file():
            continue
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        for _, what in scan_text(str(shown), terms):
            problems.append(f"{shown}: in the file's name: {what}")
        raw = path.read_bytes()
        if b"\0" in raw[:8192]:
            continue   # not text
        for number, what in scan_text(raw.decode("utf-8", "replace"), terms):
            problems.append(f"{shown}:{number}: {what}")
    return problems


def add(words: list[str]) -> int:
    known = load_terms()
    new = [term_hash(w) for w in dict.fromkeys(w.strip().lower() for w in words) if w.strip() and term_hash(w) not in known]
    if not TERMS_FILE.exists():
        TERMS_FILE.write_text("# One hash per private word. See tools/privacy_scan.py; add with `privacy_scan.py add WORD`.\n")
    with TERMS_FILE.open("a") as f:
        f.writelines(h + "\n" for h in new)
    print(f"added {len(new)} word(s); {len(known) + len(new)} listed")
    return 0


def main(argv: list[str]) -> int:
    if argv[1:2] == ["add"]:
        return add(argv[2:])
    targets = []
    for arg in argv[1:]:
        path = Path(arg).resolve()
        targets += [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
    problems = scan(targets or published_files(ROOT))
    for line in problems:
        print(line)
    print(f"privacy scan: {'ok' if not problems else f'{len(problems)} problem(s)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
