"""Tests for the /api/gain JSON-snapshot fallback and its annotations.

Run: python3 -m tests.test_gain_snapshot
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import serve  # noqa: E402


def _snap(td: str, snap: dict) -> None:
    (Path(td) / "latest.json").write_text(json.dumps(snap))


def test_gain_keeps_real_source_provenance():
    """A repo whose rows carry source=mcp_registry must not be relabelled
    json_snapshot — sourceOf() would classify it as GitHub instead."""
    snap = {
        "stars_today": {"owner/mcp-srv": 12, "owner/plain": 5},
        "hot_now": [
            {"name": "owner/mcp-srv", "source": "mcp_registry", "stars": 100, "topics": ["mcp"]},
            {"name": "owner/plain", "stars": 50, "topics": ["ai"]},
        ],
        "categories": [],
    }
    with tempfile.TemporaryDirectory() as td:
        _snap(td, snap)
        with patch.object(serve, "DATA", Path(td)), patch.object(
            serve.db, "_DB_OK", False
        ), patch.object(serve, "detect_local_skills", return_value={"skills": {}}):
            out = serve._gain_snapshot_payload(1, 24)
    by_name = {r["name"]: r for r in out["gainers"]}
    assert by_name["owner/mcp-srv"]["source"] == "mcp_registry"
    assert by_name["owner/plain"]["source"] == "json_snapshot"


def test_gain_rows_carry_per_cli_install_flags():
    snap = {
        "stars_today": {"owner/agent-kit": 9},
        "hot_now": [
            {"name": "owner/agent-kit", "url": "https://github.com/owner/agent-kit",
             "stars": 120, "topics": ["ai-agent"]}
        ],
        "categories": [],
    }
    local = {
        "skills": {
            "agent-kit": {"claude": True, "codex": False, "opencode": True, "easycode": False,
                          "url": "https://github.com/owner/agent-kit"}
        }
    }
    with tempfile.TemporaryDirectory() as td:
        _snap(td, snap)
        with patch.object(serve, "DATA", Path(td)), patch.object(
            serve.db, "_DB_OK", False
        ), patch.object(serve, "detect_local_skills", return_value=local):
            out = serve._gain_snapshot_payload(1, 24)
    r = out["gainers"][0]
    assert r["local_installed"] is True
    assert r["local_installed_claude"] is True
    assert r["local_installed_codex"] is False
    assert r["local_installed_opencode"] is True
    assert "velocity_percentile" in r


def test_gain_snapshot_honours_min_delta():
    """PG filters gain rows at min_delta; the snapshot fallback ignored it, so the
    same /api/gain request returned different sets depending on the backend."""
    snap = {
        "stars_today": {"owner/big": 120, "owner/small": 3, "owner/mid": 60},
        "hot_now": [
            {"name": "owner/big", "stars": 1000, "topics": []},
            {"name": "owner/small", "stars": 10, "topics": []},
            {"name": "owner/mid", "stars": 500, "topics": []},
        ],
        "categories": [],
    }
    with tempfile.TemporaryDirectory() as td:
        _snap(td, snap)
        with patch.object(serve, "DATA", Path(td)), patch.object(
            serve.db, "_DB_OK", False
        ), patch.object(serve, "detect_local_skills", return_value={"skills": {}}):
            at50 = serve._gain_snapshot_payload(1, 24, min_delta=50)
            at0 = serve._gain_snapshot_payload(1, 24, min_delta=0)
    assert [g["name"] for g in at50["gainers"]] == ["owner/big", "owner/mid"]
    assert at50["min_delta"] == 50
    assert {g["name"] for g in at0["gainers"]} == {"owner/big", "owner/mid", "owner/small"}


def test_gain_returns_none_without_snapshot():
    with tempfile.TemporaryDirectory() as td:
        with patch.object(serve, "DATA", Path(td)):
            assert serve._gain_snapshot_payload(1, 24) is None


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
