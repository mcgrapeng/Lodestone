"""Tests for /api/search: PG full-text + substring query and snapshot fallback.

Run: python3 -m tests.test_search

PG-backed assertions skip when no Postgres is reachable (same pattern as
tests/test_db.py). The snapshot fallback and the endpoint shape always run.
"""
import json
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import db  # noqa: E402
from radar_pkg import serve  # noqa: E402


def _pg_available() -> bool:
    if not db._DB_OK:
        return False
    try:
        conn = db.connect(database="postgres")
        conn.close()
        return True
    except Exception:
        return False


PG = _pg_available()


def test_search_payload_empty_query_returns_nothing():
    out = serve._search_payload("   ")
    assert out["repos"] == [] and out["total"] == 0
    assert out["source"] == "empty"


def test_search_payload_falls_back_to_snapshot():
    snap = {
        "hot_now": [
            {"name": "owner/agent-kit", "description": "autonomous agents", "desc_zh": "自主代理框架",
             "stars": 120, "topics": ["ai-agent"]},
            {"name": "owner/vec-db", "description": "vector database", "desc_zh": "向量数据库",
             "stars": 80, "topics": ["rag"]},
        ],
        "categories": [],
    }
    with tempfile.TemporaryDirectory() as td:
        latest = Path(td) / "latest.json"
        latest.write_text(json.dumps(snap))
        with patch.object(serve.db, "_DB_OK", False), patch.object(
            serve.core, "DATA", Path(td)
        ):
            zh = serve._search_payload("自主")
            en = serve._search_payload("vector")
            topics = serve._search_payload("rag")
            none = serve._search_payload("zzz-nope")
    assert [r["name"] for r in zh["repos"]] == ["owner/agent-kit"]
    assert zh["source"] == "snapshot"
    assert [r["name"] for r in en["repos"]] == ["owner/vec-db"]
    assert [r["name"] for r in topics["repos"]] == ["owner/vec-db"]
    assert none["repos"] == [] and none["total"] == 0


def test_search_payload_empty_when_no_pg_and_no_snapshot():
    with tempfile.TemporaryDirectory() as td:
        with patch.object(serve.db, "_DB_OK", False), patch.object(
            serve.core, "DATA", Path(td)
        ):
            out = serve._search_payload("agent")
    assert out["repos"] == [] and out["source"] == "none"


def _mk_db():
    name = f"ai_radar_search_{uuid.uuid4().hex[:8]}"
    db.ensure_database(database=name)
    db.ensure_schema(database=name)
    return name


def _drop_db(name):
    conn = db.connect(database="postgres")
    try:
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(f'DROP DATABASE IF EXISTS "{name}"')
    finally:
        conn.close()


def test_pg_search_matches_english_and_chinese():
    if not PG:
        import pytest
        pytest.skip("Postgres not reachable")
    name = _mk_db()
    try:
        conn = db.connect(database=name)
        try:
            db.upsert_repos(conn, [
                {
                    "name": "owner/agent-kit", "full_name": "owner/agent-kit",
                    "url": "https://github.com/owner/agent-kit",
                    "description": "A framework for autonomous agents",
                    "desc_zh": "自主代理框架", "stars": 120, "forks": 5,
                    "lang": "Python", "topics": ["ai-agent", "mcp"],
                    "best_category": "agent", "pushed": "2026-12-01",
                    "updated": "2026-12-01", "is_ai_relevant": True,
                    "source": "gh_graphql",
                },
                {
                    "name": "owner/vec-db", "full_name": "owner/vec-db",
                    "url": "https://github.com/owner/vec-db",
                    "description": "vector database for RAG", "desc_zh": "向量数据库",
                    "stars": 80, "forks": 3, "lang": "Rust", "topics": ["rag", "embedding"],
                    "best_category": "memory", "pushed": "2026-12-01",
                    "updated": "2026-12-01", "is_ai_relevant": True,
                },
            ])
            conn.commit()
            assert [r["name"] for r in db.query_search(conn, "agent")["repos"]] == ["owner/agent-kit"]
            assert [r["name"] for r in db.query_search(conn, "自主代理")["repos"]] == ["owner/agent-kit"]
            assert [r["name"] for r in db.query_search(conn, "rag")["repos"]] == ["owner/vec-db"]
            # topic array is searchable (ILIKE arm; simple config does not split it)
            assert [r["name"] for r in db.query_search(conn, "mcp")["repos"]] == ["owner/agent-kit"]
            assert db.query_search(conn, "zzz-nope")["total"] == 0
            # LIKE metacharacters must be literal: "%" used to match every row.
            assert db.query_search(conn, "%")["total"] == 0
            assert db.query_search(conn, "_")["total"] == 0
            hit = db.query_search(conn, "agent")["repos"][0]
            assert hit["source"] == "gh_graphql"
            assert hit["desc"] == "A framework for autonomous agents"
        finally:
            conn.close()
    finally:
        _drop_db(name)


def test_pg_search_trigger_updates_on_repo_change():
    """Edit to description/desc_zh must refresh search_tsv via the trigger."""
    if not PG:
        import pytest
        pytest.skip("Postgres not reachable")
    name = _mk_db()
    try:
        conn = db.connect(database=name)
        try:
            db.upsert_repos(conn, [{
                "name": "owner/edit-me", "full_name": "owner/edit-me",
                "url": "https://github.com/owner/edit-me",
                "description": "first keyword", "desc_zh": "旧描述",
                "stars": 10, "forks": 1, "lang": "Python", "topics": [],
                "best_category": None, "pushed": "2026-12-01", "updated": "2026-12-01",
                "is_ai_relevant": True,
            }])
            conn.commit()
            assert db.query_search(conn, "first")["total"] == 1
            db.upsert_repos(conn, [{
                "name": "owner/edit-me", "full_name": "owner/edit-me",
                "url": "https://github.com/owner/edit-me",
                "description": "second keyword", "desc_zh": "新描述",
                "stars": 10, "forks": 1, "lang": "Python", "topics": [],
                "best_category": None, "pushed": "2026-12-01", "updated": "2026-12-01",
                "is_ai_relevant": True,
            }])
            conn.commit()
            assert db.query_search(conn, "first")["total"] == 0
            assert db.query_search(conn, "second")["total"] == 1
        finally:
            conn.close()
    finally:
        _drop_db(name)


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
