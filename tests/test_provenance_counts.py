# -*- coding: utf-8 -*-
"""Regression: source counts in data-provenance.json must not be all-zero in PG mode.

A PG-backed crawl never writes data/latest.json, so `_count_from_snapshot()` (the
old only source of truth) returned 0 for every source and /api/data showed a zero
marquee even though Postgres held 1,600+ repos.
"""

import json

from radar_pkg import core, crawl


def test_count_from_db_used_before_snapshot(monkeypatch):
    # provenance has no snapshot to read (PG-only crawl) ...
    monkeypatch.setattr(crawl, "_count_from_snapshot", lambda _m: 0)
    # ... but the database knows the real distribution
    monkeypatch.setattr(
        crawl,
        "_count_from_db",
        lambda m: {"github": 1522, "mcp": 25, "arxiv": 30}.get(m, 0),
    )
    monkeypatch.setattr(
        "sources.awesome_lists._get_count", lambda: 7, raising=False
    )
    monkeypatch.setattr(
        "sources.hackernews_ai._get_count", lambda: 9, raising=False
    )
    written = {}

    monkeypatch.setattr(
        core,
        "atomic_json_write",
        lambda path, payload: written.update(payload),
    )
    crawl._write_provenance()

    assert written["sources_count"]["github"] == 1522
    assert written["sources_count"]["mcp"] == 25
    assert written["sources_count"]["arxiv"] == 30
    # sources without DB rows still fall back to the module counters
    assert written["sources_count"]["awesome_lists"] == 7
    assert written["sources_count"]["hackernews_ai"] == 9


def test_count_from_db_returns_zero_without_db(monkeypatch):
    import db as _db

    monkeypatch.setattr(_db, "_DB_OK", False)
    assert crawl._count_from_db("github") == 0


def test_provenance_payload_keeps_shape(monkeypatch, tmp_path):
    monkeypatch.setattr(crawl, "_count_from_db", lambda _m: 0)
    monkeypatch.setattr(crawl, "_count_from_snapshot", lambda _m: 0)
    out = tmp_path / "prov.json"
    monkeypatch.setattr(
        core, "atomic_json_write", lambda _path, payload: out.write_text(json.dumps(payload))
    )
    # point DATA at tmp so the seed lookup cannot read the repo's real seed file
    monkeypatch.setattr(crawl, "DATA", tmp_path)
    crawl._write_provenance()
    payload = json.loads(out.read_text())
    assert set(payload["sources_count"]) == {
        "github",
        "huggingface",
        "mcp",
        "arxiv",
        "awesome_lists",
        "hackernews_ai",
    }
    assert payload["queries_total"] == len(crawl.TOP_5K_QUERIES)
    assert "crawled_at" in payload
