"""CLI contract: --help / --version exit 0, unknown commands exit 1,
and the reported version matches pyproject.toml.

Run: python3 -m pytest -q tests/test_cli_contract.py
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "radar.py", *args],
        cwd=str(ROOT), capture_output=True, text=True, timeout=30,
    )


def test_help_exits_zero_and_prints_usage():
    for flag in ("--help", "-h", "help"):
        r = _run(flag)
        assert r.returncode == 0, (flag, r.returncode, r.stderr[:200])
        assert "Commands:" in r.stdout


def test_version_exits_zero_and_matches_pyproject():
    r = _run("--version")
    assert r.returncode == 0, (r.returncode, r.stderr[:200])
    pyproject = (ROOT / "pyproject.toml").read_text()
    want = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)
    assert r.stdout.strip() == f"lodestone {want}"


def test_unknown_command_exits_nonzero():
    r = _run("definitely-not-a-command")
    assert r.returncode == 1
    assert "Commands:" in r.stdout
