# -*- coding: utf-8 -*-
"""radar_pkg.lockfile — content-hash lockfile for installed skills.

Format (data/skills-lock.json):

    {"version": 1,
     "entries": {"owner/repo": {"commit": "<sha>", "content_hash": "<hex>",
                                "installed_at": "<iso>", "targets": ["claude"]}}}

`content_hash` is sha256 over, in sorted relative-path order, each file's
`relpath + NUL + sha256(file bytes)`, concatenated, then sha256 again. `.git`
is skipped. Pure hash functions + tiny JSON I/O; no git, no network.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

LOCK_NAME = "skills-lock.json"
VERSION = 1
_SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}


def _iter_files(root: Path):
    """Yield (relpath, path) for every file under root, skipping VCS noise."""
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(root)
        if any(part in _SKIP_DIRS for part in rel.parts):
            continue
        yield rel.as_posix(), p


def content_hash(root: Path) -> str:
    """Deterministic tree hash of a skill directory (see module docstring)."""
    root = Path(root)
    if not root.is_dir():
        return ""
    h = hashlib.sha256()
    for rel, p in _iter_files(root):
        try:
            file_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            continue
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(file_hash.encode("ascii"))
    return h.hexdigest()


def lock_path(data_dir: Path) -> Path:
    return Path(data_dir) / LOCK_NAME


def load(data_dir: Path) -> dict:
    """Return the lockfile dict; missing/corrupt file yields an empty v1 shell."""
    path = lock_path(data_dir)
    empty = {"version": VERSION, "entries": {}}
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return empty
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), dict):
        return empty
    return {"version": raw.get("version", VERSION), "entries": raw["entries"]}


def save(data_dir: Path, lock: dict) -> None:
    """Atomic write of the lockfile (caller owns concurrency)."""
    import os
    import tempfile

    path = lock_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".skills-lock.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(lock, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def record(lock: dict, name: str, commit: str, tree_hash: str, targets: list[str], installed_at: str) -> dict:
    """Upsert one entry; returns the lock dict for chaining."""
    entries = lock.setdefault("entries", {})
    prev = entries.get(name) or {}
    entries[name] = {
        "commit": commit or prev.get("commit", ""),
        "content_hash": tree_hash or prev.get("content_hash", ""),
        "installed_at": installed_at,
        "targets": list(targets),
    }
    return lock


def verify(lock: dict, cache_dir: Path) -> list[dict]:
    """Compare each locked entry against the cache dir on disk.

    Returns [{name, status, expected, actual}] with status in
    ok | missing | commit_mismatch | hash_mismatch. `commit` comes from git in
    the caller (this function stays git-free and only checks content_hash).
    """
    out = []
    for name, entry in sorted((lock.get("entries") or {}).items()):
        owner, _, repo = name.partition("/")
        target = Path(cache_dir) / f"{owner}__{repo}"
        if not target.is_dir():
            out.append({"name": name, "status": "missing",
                        "expected": entry.get("content_hash", ""), "actual": ""})
            continue
        actual = content_hash(target)
        if actual != entry.get("content_hash", ""):
            out.append({"name": name, "status": "hash_mismatch",
                        "expected": entry.get("content_hash", ""), "actual": actual})
        else:
            out.append({"name": name, "status": "ok",
                        "expected": entry.get("content_hash", ""), "actual": actual})
    return out
