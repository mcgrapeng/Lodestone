"""Tests for radar_pkg.lockfile — content-hash lockfile.

Run: python3 -m tests.test_lockfile
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import lockfile  # noqa: E402


def _make_skill(root: Path, files: dict) -> Path:
    for rel, content in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
    return root


def test_hash_is_stable_and_order_independent():
    with tempfile.TemporaryDirectory() as td:
        a = _make_skill(Path(td) / "a", {"SKILL.md": "x", "lib/util.py": "y"})
        b = _make_skill(Path(td) / "b", {"lib/util.py": "y", "SKILL.md": "x"})
        assert lockfile.content_hash(a) == lockfile.content_hash(b)
        assert lockfile.content_hash(a) != ""


def test_hash_changes_when_a_file_changes():
    with tempfile.TemporaryDirectory() as td:
        a = _make_skill(Path(td) / "a", {"SKILL.md": "x"})
        before = lockfile.content_hash(a)
        (a / "SKILL.md").write_text("changed")
        assert lockfile.content_hash(a) != before


def test_hash_skips_git_dir():
    with tempfile.TemporaryDirectory() as td:
        a = _make_skill(Path(td) / "a", {"SKILL.md": "x"})
        before = lockfile.content_hash(a)
        (a / ".git").mkdir()
        (a / ".git" / "HEAD").write_text("ref")
        assert lockfile.content_hash(a) == before


def test_record_and_load_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        data = Path(td)
        lock = {"version": 1, "entries": {}}
        lockfile.record(lock, "o/r", "abc123", "deadbeef", ["claude"], "2026-12-31T00:00:00")
        lockfile.save(data, lock)
        loaded = lockfile.load(data)
        assert loaded["entries"]["o/r"]["commit"] == "abc123"
        assert loaded["entries"]["o/r"]["targets"] == ["claude"]


def test_verify_reports_ok_and_hash_mismatch():
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td) / "cache"
        skill = _make_skill(cache / "o__r", {"SKILL.md": "hello"})
        lock = {"version": 1, "entries": {}}
        lockfile.record(lock, "o/r", "", lockfile.content_hash(skill), ["claude"], "now")
        rows = lockfile.verify(lock, cache)
        assert rows == [{
            "name": "o/r", "status": "ok",
            "expected": lockfile.content_hash(skill),
            "actual": lockfile.content_hash(skill),
        }]
        (skill / "SKILL.md").write_text("tampered")
        assert lockfile.verify(lock, cache)[0]["status"] == "hash_mismatch"


def test_verify_reports_missing_cache():
    with tempfile.TemporaryDirectory() as td:
        lock = {"version": 1, "entries": {"o/r": {"content_hash": "x"}}}
        rows = lockfile.verify(lock, Path(td))
        assert rows[0]["status"] == "missing"


def test_skills_verify_cli_runs():
    r = subprocess.run(
        [sys.executable, "radar.py", "skills", "verify"],
        cwd=str(Path(__file__).parent.parent),
        capture_output=True, text=True, timeout=30,
    )
    assert r.returncode in (0, 1)
    out = json.loads(r.stdout)
    assert "ok" in out and "entries" in out


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
