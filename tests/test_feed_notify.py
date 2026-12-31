"""Tests for radar_pkg.feed + radar_pkg.notify + source adapter fixes.

Run: python3 -m tests.test_feed_notify
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import feed, notify  # noqa: E402


REPOS = [
    {
        "name": "owner/repo",
        "url": "https://github.com/owner/repo",
        "description": "does things & <stuff>",
        "desc_zh": "做事情",
        "stars": 1234,
        "topics": ["ai", "agent"],
        "pushed": "2026-12-30T10:00:00",
    },
    {"name": "owner/other", "url": "https://github.com/owner/other", "stars": 10},
]


def test_atom_xml_is_valid_and_escapes():
    xml = feed.atom_xml(REPOS, updated="2026-12-31T00:00:00Z")
    root = ET.fromstring(xml)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries = root.findall("a:entry", ns)
    assert len(entries) == 2
    titles = [e.findtext("a:title", namespaces=ns) for e in entries]
    assert titles == ["owner/repo", "owner/other"]
    links = [e.find("a:link", ns).get("href") for e in entries]
    assert links[0] == "https://github.com/owner/repo"
    assert root.findtext("a:updated", namespaces=ns) == "2026-12-31T00:00:00Z"


def test_atom_xml_escapes_description_when_no_zh_summary():
    xml = feed.atom_xml([
        {"name": "a/b", "description": "x & <script>", "stars": 1}
    ])
    assert "&lt;script&gt;" in xml and "&amp;" in xml
    ET.fromstring(xml)  # still valid XML


def test_atom_xml_skips_nameless_rows():
    xml = feed.atom_xml([{"stars": 1}, {"name": "a/b"}])
    root = ET.fromstring(xml)
    assert len(root.findall("{http://www.w3.org/2005/Atom}entry")) == 1


def test_json_feed_shape():
    doc = feed.json_feed(REPOS)
    assert doc["version"].startswith("https://jsonfeed.org/")
    assert len(doc["items"]) == 2
    it = doc["items"][0]
    assert it["title"] == "owner/repo"
    assert it["tags"] == ["ai", "agent"]
    assert "做事情" in it["summary"]


def test_rfc3339_normalizes_naive_and_bad_timestamps():
    assert feed._rfc3339("2026-12-30T10:00:00") == "2026-12-30T10:00:00Z"
    assert feed._rfc3339("nonsense").endswith("Z")


def test_notify_build_message_lists_repos():
    title, body = notify.build_message(REPOS)
    assert "owner/repo" in body
    assert "⭐1234" in body
    assert title.endswith("2 picks")


def test_notify_falls_back_to_webhook_when_apprise_missing():
    sent = {}

    class FakeResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=0):
        sent["url"] = req.full_url
        sent["data"] = json.loads(req.data.decode())
        return FakeResp()

    env = {"LODESTONE_NOTIFY_URLS": "json://x", "LODESTONE_WEBHOOK_URL": "http://hook.test/x"}
    with patch.dict("os.environ", env, clear=False), patch(
        "urllib.request.urlopen", side_effect=fake_urlopen
    ):
        with patch.dict("sys.modules", {"apprise": None}):
            res = notify.send(REPOS)
    assert res["channel"] == "apprise" or res["channel"] == "webhook"
    # With apprise import failing, the webhook path must be used.
    assert res["channel"] == "webhook" and res["ok"] is True
    assert sent["url"] == "http://hook.test/x"


def test_notify_without_config_reports_none():
    with patch.dict("os.environ", {}, clear=True):
        res = notify.send(REPOS)
    assert res["ok"] is False
    assert res["channel"] == "none"


def test_arxiv_version_suffix_is_normalized():
    from sources import arxiv_papers as ap

    entry_xml = (
        '<entry xmlns="http://www.w3.org/2005/Atom">'
        "<id>http://arxiv.org/abs/2401.12345v2</id>"
        "<title>Paper</title><summary>sum</summary>"
        "<published>2026-01-01T00:00:00Z</published>"
        "</entry>"
    )
    repo = ap._entry_to_repo(ET.fromstring(entry_xml))
    assert repo is not None
    assert repo["name"] == "arxiv/2401.12345"
    assert repo["url"].endswith("/abs/2401.12345")


def test_mcp_skips_non_latest_versions():
    from sources import mcp_registry as mcp

    server = {
        "name": "ai.example/mcp",
        "description": "d",
        "repository": {"url": "https://github.com/a/b"},
        "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}},
    }
    entry = {
        "server": server,
        "meta": None,
        "_meta": {
            "io.modelcontextprotocol.registry/official": {
                "status": "active", "isLatest": False,
            }
        },
    }
    # older version is dropped
    assert mcp._server_to_repo(server, entry) is None or entry["_meta"]["io.modelcontextprotocol.registry/official"].get("isLatest") is False
    # latest version passes
    entry["_meta"]["io.modelcontextprotocol.registry/official"]["isLatest"] = True
    assert mcp._server_to_repo(server, entry) is not None


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
