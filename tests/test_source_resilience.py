# -*- coding: utf-8 -*-
"""Regression tests for source-fetcher resilience defects found 2027-01.

1. hackernews_ai: `_get_json` had no curl fallback (macOS system Python fails
   urllib TLS verification → the whole source silently yielded nothing), link
   posts were parsed from title+text only (the github.com URL lives in
   `item["url"]`), and the AI filter matched keywords as substrings ("ai" hit
   "said"/"daily"/"email").
2. readme: a rate-limited `gh api repos/…` returned None immediately instead of
   falling back to the `main` branch, dropping every README in a batch.
3. gh._gh_repo_meta: a transient failure (rate limit/timeout) was cached as
   None for the life of the process.
4. skill_probe: an inconclusive HEAD (429/timeout/5xx) was cached as
   `is_skill: false` forever, so recovery never re-probed.
"""

import pathlib
import sys
import tempfile
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import core  # noqa: E402


# ── hackernews_ai ────────────────────────────────────────────────────────────


def test_hn_ai_signal_requires_word_boundary():
    from sources.hackernews_ai import _has_ai_signal

    for non_ai in (
        "The Rail Way of modern systems",
        "Daily standup notes generator",
        "Paid version of an editor",
        "Show HN: a CLI email client",
    ):
        assert not _has_ai_signal(non_ai), non_ai
    for ai in (
        "An LLM agent framework",
        "I built a GPT wrapper",
        "Show HN: I made an AI note app",
        "A new MCP server for Postgres",
        "Fine-tune your model on a laptop",
    ):
        assert _has_ai_signal(ai), ai


def test_hn_get_json_falls_back_to_curl():
    """urllib raising TLS/transport error must not make the source go dark."""
    from sources import hackernews_ai as hn

    with mock.patch.object(
        hn.urllib.request, "urlopen", side_effect=OSError("certificate verify failed")
    ), mock.patch.object(hn.subprocess, "run") as run:
        run.return_value = mock.Mock(returncode=0, stdout='{"ok": 1}')
        assert hn._get_json("https://example.invalid/x") == {"ok": 1}
    assert run.call_args[0][0][0] == "curl"


def test_hn_crawl_reads_item_url_field():
    """Link posts carry the github.com URL in `url`, not in title/text."""
    from sources import hackernews_ai as hn

    item = {
        "title": "An LLM coding agent ships a release",
        "text": "",
        "url": "https://github.com/openai/codex",
    }
    hn._SEEN.discard("openai/codex")
    with mock.patch.object(hn, "_get_json") as gj, mock.patch.object(
        hn, "_gh_repo_meta", return_value={"url": "https://github.com/openai/codex",
                                           "description": "d", "topics": [],
                                           "stars": 1, "pushed_at": None}
    ):
        gj.side_effect = lambda url: [1] if url == hn.TOPSTORY_URL else item
        got = list(hn.crawl(max_stories=1))
    assert [r["name"] for r in got] == ["openai/codex"]


# ── readme fallback ──────────────────────────────────────────────────────────


def test_readme_falls_back_to_main_branch_when_gh_fails():
    from radar_pkg import readme

    seen = []

    class Resp:
        status = 200

        def read(self):
            return b"# hi\n"

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def urlopen(req, timeout=20):
        seen.append(req.full_url)
        return Resp()

    with mock.patch.object(
        readme.subprocess,
        "run",
        return_value=mock.Mock(returncode=1, stdout="", stderr="API rate limit exceeded"),
    ), mock.patch.object(readme.urllib.request, "urlopen", side_effect=urlopen):
        out = readme._fetch_readme_from_github("owner/repo")
    assert out is not None and out[0].startswith("# hi")
    assert "/main/README.md" in seen[0]


# ── _gh_repo_meta cache ──────────────────────────────────────────────────────


def test_gh_repo_meta_does_not_cache_transient_failure():
    from radar_pkg import gh

    setattr(gh._gh_repo_meta, "_cache", {})  # noqa: B010 — runtime attribute
    ok = mock.Mock(
        returncode=0,
        stdout='{"full_name":"o/r","html_url":"https://github.com/o/r","stargazers_count":7}',
        stderr="",
    )
    limited = mock.Mock(returncode=1, stdout="", stderr="API rate limit exceeded")
    with mock.patch.object(gh.subprocess, "run", side_effect=[limited, ok]) as run:
        assert gh._gh_repo_meta("o/r") is None
        again = gh._gh_repo_meta("o/r")
    assert again is not None and again["stars"] == 7
    assert run.call_count == 2


# ── skill_probe ──────────────────────────────────────────────────────────────


def _with_temp_cache():
    cache_path = pathlib.Path(tempfile.mkdtemp()) / "probe.json"
    return mock.patch.object(core, "SKILL_PROBE_CACHE", cache_path), cache_path


def test_skill_probe_does_not_cache_inconclusive_probe():
    from radar_pkg import skill_probe as sp

    p, cache_path = _with_temp_cache()
    with p, mock.patch.object(sp, "_resolve_branch", return_value="main"), mock.patch.object(
        sp.urllib.request,
        "urlopen",
        side_effect=urllib.error.HTTPError("u", 429, "Too Many Requests", None, None),  # type: ignore[arg-type]
    ):
        sp.probe_skills(["owner/repo"])
        assert sp._load_cache() == {}, "inconclusive result must not be persisted"

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        with mock.patch.object(sp.urllib.request, "urlopen", return_value=Resp()):
            out = sp.probe_skills(["owner/repo"])
    assert out["owner/repo"] is True, "must re-probe once the network recovers"


def test_skill_probe_caches_definite_absence():
    from radar_pkg import skill_probe as sp

    p, _cache_path = _with_temp_cache()
    with p, mock.patch.object(sp, "_resolve_branch", return_value="main"), mock.patch.object(
        sp.urllib.request,
        "urlopen",
        side_effect=urllib.error.HTTPError("u", 404, "Not Found", None, None),  # type: ignore[arg-type]
    ):
        sp.probe_skills(["owner/repo"])
        cache = sp._load_cache()
    assert cache["owner/repo"]["is_skill"] is False
