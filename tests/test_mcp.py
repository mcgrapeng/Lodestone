"""Tests for radar_pkg.mcp — read-only MCP stdio server.

Run: python3 -m tests.test_mcp

The SDK is optional: tests skip the server-shape checks when `mcp` is not
installed; the tool implementations (search/snapshot/local) always run.
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import mcp, serve  # noqa: E402

try:
    # alias: a bare `import mcp...` would rebind the local name below to the
    # SDK package and shadow radar_pkg.mcp
    import mcp.server.fastmcp as _fastmcp  # noqa: F401
    HAVE_SDK = True
except Exception:
    HAVE_SDK = False


def _snapshot_file(td: str, snap: dict) -> Path:
    p = Path(td) / "latest.json"
    p.write_text(json.dumps(snap))
    return p


def test_search_repos_reads_snapshot_when_no_pg():
    snap = {
        "hot_now": [
            {"name": "owner/agent-kit", "url": "https://github.com/owner/agent-kit",
             "description": "autonomous agents", "desc_zh": "自主代理框架",
             "stars": 120, "lang": "Python", "topics": ["ai-agent"], "best_category": "agent",
             "is_skill": True},
            {"name": "owner/vec-db", "description": "vector db", "desc_zh": "向量库",
             "stars": 80, "topics": ["rag"]},
        ],
        "categories": [],
    }
    with tempfile.TemporaryDirectory() as td:
        _snapshot_file(td, snap)
        with patch.object(serve.db, "_DB_OK", False), patch.object(
            serve.core, "DATA", Path(td)
        ):
            hits = mcp.search_repos("agent")
            zh = mcp.search_repos("自主")
    assert [h["name"] for h in hits] == ["owner/agent-kit"]
    assert hits[0]["desc"] == "自主代理框架"
    assert hits[0]["is_skill"] is True
    assert [h["name"] for h in zh] == ["owner/agent-kit"]


def test_search_repos_empty_query_returns_empty():
    assert mcp.search_repos("") == []
    assert mcp.search_repos("   ") == []


def test_get_snapshot_shape():
    snap = {"hot_now": [{"name": "a/b", "stars": 10}], "categories": [], "fetched_at": "2026-12-30T00:00:00"}
    with tempfile.TemporaryDirectory() as td:
        _snapshot_file(td, snap)
        with patch.object(serve.db, "_DB_OK", False), patch.object(
            serve.core, "DATA", Path(td)
        ):
            out = mcp.get_snapshot(limit=5)
    assert out["fetched_at"] == "2026-12-30T00:00:00"
    assert isinstance(out["sources"], list)
    assert [r["name"] for r in out["repos"]] == ["a/b"]


def test_list_local_summarises_skills():
    fake_local = {
        "skills": {
            "superpowers": {"claude": True, "codex": False, "url": "https://github.com/obra/superpowers",
                             "source": "cache", "stars": 2576},
        },
        "commands": {}, "agents": {}, "plugins": [],
    }
    with patch("radar_pkg.detect.detect_local_skills", return_value=fake_local):
        out = mcp.list_local()
    assert out["counts"]["skills"] == 1
    s = out["skills"][0]
    assert s["name"] == "superpowers"
    assert s["targets"] == ["claude"]
    assert s["stars"] == 2576


def test_build_server_exposes_three_read_only_tools():
    if not HAVE_SDK:
        import pytest
        pytest.skip("mcp SDK not installed")
    import asyncio

    srv = mcp.build_server()
    tools = asyncio.run(srv.list_tools())
    names = {t.name for t in tools}
    assert names == {"search_repos", "get_snapshot", "list_local"}
    by_name = {t.name: t for t in tools}
    # search_repos requires a query; the others take only an optional limit
    assert "query" in (by_name["search_repos"].inputSchema.get("required") or [])
    assert set((by_name["get_snapshot"].inputSchema.get("properties") or {})) == {"limit"}
    assert not (by_name["list_local"].inputSchema.get("properties") or {})
    # read-only: no tool takes a write-ish argument
    for t in tools:
        props = set((t.inputSchema.get("properties") or {}).keys())
        assert props <= {"query", "limit"}, (t.name, props)


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
