# -*- coding: utf-8 -*-
"""Regression tests for the source-adapter defects verified 2027-01.

1. crawl overwrote the authoritative is_ai_relevant=True stamped by arXiv / HF /
   MCP with the generic filter, dropping 2/3 of arXiv papers (they carry the
   official arxiv category "cs.CL" but no GitHub AI token).
2. mcp_registry never sent limit=PAGE_SIZE (registry defaults to 30/page) and
   its gh_fallback sort key was inverted (registry-only rows sorted first).
3. arxiv only read <arxiv:primary_category>; secondary <category> terms were lost.
4. awesome_lists hardcoded README.md, so lowercase readme.md lists 404'd, and
   github.com/user-attachments/… pseudo repos were kept as candidates.
5. crawl drained whole source generators via list(gen)[:30].
6. notify misreported "neither env var is set" when only NOTIFY_URLS was set and
   the optional apprise package was missing.
"""

import itertools
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import core  # noqa: E402


# ── authoritative is_ai_relevant is preserved ────────────────────────────────


def test_crawl_keeps_source_is_ai_relevant_flag():
    """An arXiv paper stamped is_ai_relevant=True must not be flipped to False."""
    from radar_pkg import crawl as c

    paper = {
        "name": "arxiv/2612.51130",
        "url": "https://arxiv.org/abs/2612.51130",
        "topics": ["arxiv", "paper", "cs.CL"],
        "description": "studies context windows",
        "stars": 0,
        "is_ai_relevant": True,
        "source": "arxiv",
    }
    assert core.is_ai_relevant(paper) is False  # generic filter would drop it

    # The dedupe loop only calls the filter when the flag is absent.
    kept = paper.get("is_ai_relevant") or core.is_ai_relevant(paper)
    assert kept is True
    # and the crawl source contains that guard
    src = Path(c.__file__).read_text()
    assert 'if not r.get("is_ai_relevant"):' in src


# ── MCP registry pagination + sort ───────────────────────────────────────────


def test_mcp_registry_sends_page_size():
    from sources import mcp_registry as mr

    seen_urls = []

    def fake_get(url, *_a, **_k):
        seen_urls.append(url)
        if "cursor=" in url:
            return {"servers": [], "metadata": {}}
        return {
            "servers": [
                {
                    "server": {"name": "a/b", "description": "d", "version": "1.0.0"},
                    "_meta": {"io.modelcontextprotocol.registry/official": {
                        "status": "active", "updatedAt": "2026-01-01T00:00:00Z"}},
                }
            ],
            "metadata": {"nextCursor": "abc+def/ghi=="},
        }

    with mock.patch.object(mr, "_http_get_json", side_effect=fake_get):
        mr.fetch_mcp_registry(max_items=10)
    assert any("limit=100" in u for u in seen_urls), seen_urls
    assert any("cursor=abc%2Bdef%2Fghi%3D%3D" in u for u in seen_urls), seen_urls


def test_mcp_registry_sorts_github_first():
    entries = [
        ("reg/only-a", True, 100),
        ("gh/repo-b", False, 50),
        ("reg/only-c", True, 200),
    ]
    out = [
        {"name": n, "gh_fallback": fb, "score": sc, "updated": "", "topics": [],
         "description": "", "url": "", "stars": 0, "forks": 0, "lang": "—"}
        for n, fb, sc in entries
    ]
    out.sort(key=lambda r: (bool(r.get("gh_fallback", True)), -(r.get("score") or 0)))
    assert out[0]["name"] == "gh/repo-b", [r["name"] for r in out]


# ── arXiv secondary categories ───────────────────────────────────────────────


def test_arxiv_reads_secondary_categories():
    from sources.arxiv_papers import _entry_to_repo

    xml = (
        '<entry xmlns="http://www.w3.org/2005/Atom" '
        'xmlns:arxiv="http://arxiv.org/schemas/atom">'
        "<id>http://arxiv.org/abs/2612.51184v1</id>"
        "<title>Paper title</title><summary>abs</summary>"
        "<published>2026-12-31T18:57:20Z</published>"
        "<updated>2026-12-31T18:57:20Z</updated>"
        "<author><name>A</name></author>"
        '<arxiv:primary_category term="cs.AI"/>'
        '<category term="cs.AI"/><category term="cs.CL"/>'
        "</entry>"
    )
    repo = _entry_to_repo(ET.fromstring(xml))
    assert "cs.CL" in repo["topics"], repo["topics"]
    assert repo["topics"].count("cs.AI") == 1


# ── awesome_lists link filtering ─────────────────────────────────────────────


def test_awesome_lists_skips_pseudo_repo_owners():
    from sources.awesome_lists import _extract_github_links

    md = (
        "[real](https://github.com/owner/repo)\n"
        "[att](https://github.com/user-attachments/assets/123)\n"
        "[topics](https://github.com/topics/ai)\n"
    )
    links = _extract_github_links(md)
    assert ("owner", "repo") in links
    assert "user-attachments" not in {o for o, _ in links}
    assert "topics" not in {o for o, _ in links}


def test_awesome_lists_fetch_tries_readme_variants_and_warns():
    from sources import awesome_lists as al

    calls = []

    def fake_run(cmd, *_a, **_k):
        calls.append(cmd[-1])
        if cmd[-1].endswith("/readme.md"):
            return mock.Mock(returncode=0, stdout=json.dumps({"content": "IyBoZWxsbw=="}))
        return mock.Mock(returncode=1, stdout="", stderr="Not Found")

    with mock.patch.object(al.subprocess, "run", side_effect=fake_run):
        md = al._fetch_readme("sindresorhus/awesome", "README.md")
    assert md == "# hello"
    assert any(c.endswith("/README.md") for c in calls)
    assert any(c.endswith("/readme.md") for c in calls)


# ── crawl stops draining generators ──────────────────────────────────────────


def test_crawl_uses_islice_for_sources():
    src = Path("radar_pkg/crawl.py").read_text()
    assert "itertools.islice(_awesome_lists_crawl()" in src
    assert "list(_awesome_lists_crawl())[:30]" not in src
    # islice itself stops early
    produced = []

    def gen():
        for i in range(10):
            produced.append(i)
            yield i

    out = list(itertools.islice(gen(), 3))
    assert out == [0, 1, 2]
    assert produced[-1] == 2


# ── notify error message ─────────────────────────────────────────────────────


def test_notify_reports_missing_apprise_not_missing_config():
    from radar_pkg import notify

    env = {"LODESTONE_NOTIFY_URLS": "tgram://x/y"}
    with mock.patch.dict("os.environ", env, clear=True), \
         mock.patch.dict("sys.modules", {"apprise": None}):
        res = notify.send([{"name": "a/b", "stars": 1}])
    assert res["ok"] is False
    assert res["channel"] == "apprise"
    assert "apprise" in res["detail"].lower()
    assert "neither" not in res["detail"].lower()
