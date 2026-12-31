# -*- coding: utf-8 -*-
"""radar_pkg.mcp — read-only MCP stdio server exposing Lodestone's data.

Tools (all read-only, no installs, no crawls):
  - search_repos(query, limit=10)   full-text + substring over repos (PG), or snapshot
  - get_snapshot(limit=20)          hot_now + source counts + fetched_at
  - list_local()                    installed skills across CLIs

Uses `mcp.server.fastmcp.FastMCP` from modelcontextprotocol/python-sdk (MIT),
an optional dependency: `pip install mcp` (or `pip install -e '.[mcp]'` from
a checkout) then run `python3 radar.py mcp`. Without the SDK the module imports lazily so the rest
of Lodestone is unaffected.
"""

from __future__ import annotations

import json
import sys

from radar_pkg import core


def _snapshot_repos(limit: int = 20) -> tuple[list[dict], str | None]:
    """hot_now + fetched_at from PG when available, else data/latest.json."""
    try:
        import db

        if db._DB_OK:
            conn = db.connect()
            try:
                return db.query_hot_now(conn, limit=limit), db.query_last_crawl_at(conn)
            finally:
                conn.close()
    except Exception as e:
        print(f"  [warn] mcp snapshot db failed ({e}); trying latest.json", file=sys.stderr)
    latest = core.DATA / "latest.json"
    if latest.is_file():
        try:
            snap = json.loads(latest.read_text())
            return (snap.get("hot_now") or [])[:limit], snap.get("fetched_at")
        except Exception:
            pass
    return [], None


def _compact(d: dict) -> dict:
    return {
        "name": d.get("name"),
        "url": d.get("url"),
        "desc": d.get("desc_zh") or d.get("description") or "",
        "stars": d.get("stars"),
        "lang": d.get("lang"),
        "topics": d.get("topics") or [],
        "category": d.get("best_category"),
        "is_skill": bool(d.get("is_skill")),
    }


def search_repos(query: str, limit: int = 10) -> list[dict]:
    """Search AI repos by name, description, Chinese summary or topics."""
    from radar_pkg import serve

    q = (query or "").strip()
    if not q:
        return []
    out = serve._search_payload(q, limit=max(1, min(50, int(limit))))
    return [_compact(r) for r in out.get("repos") or []]


def get_snapshot(limit: int = 20) -> dict:
    """Top AI repos (hot_now) plus per-source counts and fetch time."""
    from radar_pkg import serve

    repos, ts = _snapshot_repos(max(1, min(100, int(limit))))
    return {
        "fetched_at": ts,
        "sources": serve._sources_payload(),
        "repos": [_compact(r) for r in repos],
    }


def list_local() -> dict:
    """Installed skills/commands/agents/plugins across the supported CLIs."""
    from radar_pkg.detect import detect_local_skills

    local = detect_local_skills(force=True)
    skills = local.get("skills") or {}
    return {
        "skills": [
            {
                "name": name,
                "url": meta.get("url"),
                "source": meta.get("source"),
                "stars": meta.get("stars") or 0,
                "targets": [k for k in ("claude", "codex", "opencode", "easycode") if meta.get(k)],
            }
            for name, meta in skills.items()
        ],
        "counts": {
            "skills": len(skills),
            "commands": len(local.get("commands") or {}),
            "agents": len(local.get("agents") or {}),
            "plugins": len(local.get("plugins") or []),
        },
    }


def build_server():
    """Return a configured FastMCP server (raises ImportError without the SDK)."""
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(
        "lodestone",
        instructions=(
            "Read-only access to a Lodestone AI-tool radar: search repositories, "
            "read the current snapshot, and list locally installed skills."
        ),
    )

    @server.tool(name="search_repos")
    def _search_repos(query: str, limit: int = 10) -> list[dict]:
        """Search AI repositories by name, description, Chinese summary or topics."""
        return search_repos(query, limit)

    @server.tool(name="get_snapshot")
    def _get_snapshot(limit: int = 20) -> dict:
        """Return the current top AI repositories, per-source counts and fetch time."""
        return get_snapshot(limit)

    @server.tool(name="list_local")
    def _list_local() -> dict:
        """List skills, commands, agents and plugins installed on this machine."""
        return list_local()

    return server


def main() -> int:
    try:
        server = build_server()
    except ImportError:
        print(
            "[mcp] MCP SDK not installed — pip install mcp",
            file=sys.stderr,
        )
        return 2
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
