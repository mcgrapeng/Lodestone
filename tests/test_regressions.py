"""Regression tests for 2026-12 bug fixes (serve spawn, crawl lock, LLM cache).

Run: python3 -m tests.test_regressions
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import llm_analyze  # noqa: E402


# --------------------------------------------------------------------------
def test_web_spawns_radar_py_not_serve_module():
    """serve.py has no __main__, so `radar.py web` must spawn radar.py."""
    src = Path("radar_pkg/serve.py").read_text()
    # the spawn target must be radar.py, and must not be serve.py itself
    assert 'str(_project_root / "radar.py"), "serve"' in src
    assert 'str(Path(__file__).resolve()), "serve"' not in src


def test_serve_module_has_no_main_and_cli_does():
    serve_src = Path("radar_pkg/serve.py").read_text()
    # ignore comments — the fix note mentions the literal in prose
    code = "\n".join(
        line for line in serve_src.splitlines() if not line.strip().startswith("#")
    )
    assert 'if __name__ == "__main__"' not in code
    assert 'if __name__ == "__main__"' in Path("radar.py").read_text()


# --------------------------------------------------------------------------
def test_crawl_lock_held_path_stamps_own_pid_and_releases():
    import radar_pkg.crawl as c

    with tempfile.TemporaryDirectory() as td:
        lock = Path(td) / "crawl.lock"
        with patch.object(c, "CRAWL_LOCK", lock), patch.object(
            c, "_crawl_inner", return_value={"ok": True}
        ) as inner:
            # simulate: caller (serve) already created the lock with its pid
            lock.write_text("999999")
            out = c.crawl(lock_held=True)
            assert out == {"ok": True}
            assert inner.called
            # lock released on exit; no "already running" error even though present
            assert not lock.exists()


def test_crawl_without_lock_held_still_rejects_concurrent():
    import radar_pkg.crawl as c

    with tempfile.TemporaryDirectory() as td:
        lock = Path(td) / "crawl.lock"
        lock.write_text("999999")  # fresh lock, another owner
        with patch.object(c, "CRAWL_LOCK", lock):
            out = c.crawl(lock_held=False)
            assert out.get("ok") is False
            assert "already" in out.get("error", "")
            assert lock.exists()  # not ours to remove


# --------------------------------------------------------------------------
def test_cache_prunes_stale_prompt_version():
    with tempfile.TemporaryDirectory() as td:
        cache_file = Path(td) / "cache.json"
        cache_file.write_text(json.dumps({
            "a/repo": {"what": "old", "_prompt_version": "old-version"},
            "b/repo": {
                "what": "new",
                "_prompt_version": llm_analyze.PROMPT_VERSION,
                "_model": "whatever",
            },
        }))
        with patch.object(llm_analyze.core, "LLM_ANALYSIS_CACHE", cache_file), patch.object(
            llm_analyze, "detect_provider", return_value=None
        ):
            cache = llm_analyze._load_cache()
        assert "a/repo" not in cache
        assert "b/repo" in cache


def test_dispatch_rejects_unparseable_reply():
    with (
        patch.object(llm_analyze, "detect_provider", return_value="openai"),
        patch.object(llm_analyze, "_call_openai", return_value="not json at all"),
    ):
        assert llm_analyze._dispatch("p") is None


def test_dispatch_rejects_empty_analysis():
    with (
        patch.object(llm_analyze, "detect_provider", return_value="openai"),
        patch.object(llm_analyze, "_call_openai", return_value='{"what": ""}'),
    ):
        assert llm_analyze._dispatch("p") is None


def test_dispatch_accepts_valid_analysis():
    reply = json.dumps({
        "ai_relevant": True,
        "content_type": "tool_or_prompt",
        "axes": {"sig": 5, "nov": 5, "cred": 5, "reson": 5, "act": 5},
        "what": "x",
    })
    with (
        patch.object(llm_analyze, "detect_provider", return_value="openai"),
        patch.object(llm_analyze, "_call_openai", return_value=reply),
    ):
        out = llm_analyze._dispatch("p")
    assert out and out["attention_score"] == 50


def test_unknown_bucket_is_dropped():
    out = llm_analyze._normalize({"bucket": "not_a_bucket", "what": "x"})
    assert out["bucket"] == ""
    out2 = llm_analyze._normalize({"bucket": "agent", "what": "x"})
    assert out2["bucket"] == "agent"


def test_analyze_many_force_passes_through():
    calls = []

    def fake_one(name, **kw):
        calls.append((name, kw.get("force")))
        return {"what": "x"}

    with (
        patch.object(llm_analyze, "detect_provider", return_value="openai"),
        patch.object(llm_analyze, "_provider_model", return_value="m"),
        patch.object(llm_analyze, "analyze_one", side_effect=fake_one),
        patch.object(llm_analyze, "_load_cache", return_value={"a/b": {"what": "cached"}}),
        patch.object(llm_analyze, "_save_cache", lambda c: None),
        patch.object(llm_analyze, "_min_stars", return_value=0),
    ):
        n = llm_analyze.analyze_many(
            [{"name": "a/b", "readme": "r", "stars": 100}], force=True
        )
    assert n == 1
    assert calls == [("a/b", True)]


# --------------------------------------------------------------------------
def test_origin_check_rejects_lookalike_host():
    """`http://localhost.evil.com` must not pass the localhost allowlist."""
    src = Path("radar_pkg/serve.py").read_text()
    assert "urlparse(origin)" in src
    assert 'startswith(prefix)' not in src


def test_read_body_has_size_cap():
    src = Path("radar_pkg/serve.py").read_text()
    assert "_MAX_BODY" in src
    assert "request body too large" in src
    assert "_BadRequest" in src


def test_parse_port_honors_radar_port_env_and_cli_wins():
    """`RADAR_PORT` from .env must be the default; an explicit CLI arg still wins."""
    import os
    import radar

    with patch.object(sys, "argv", ["radar.py", "serve"]), patch.dict(
        os.environ, {"RADAR_PORT": "9100"}
    ):
        assert radar._parse_port() == 9100
    with patch.object(sys, "argv", ["radar.py", "serve", "9001"]), patch.dict(
        os.environ, {"RADAR_PORT": "9100"}
    ):
        assert radar._parse_port() == 9001
    with patch.object(sys, "argv", ["radar.py", "serve"]), patch.dict(
        os.environ, {"RADAR_PORT": ""}
    ):
        assert radar._parse_port() == 8765
    # `--port N` / `--port=N` (used by .tools/restart.sh and systemd units) used
    # to be silently ignored, falling back to the default port.
    with patch.object(sys, "argv", ["radar.py", "serve", "--port", "8812"]), patch.dict(
        os.environ, {"RADAR_PORT": ""}
    ):
        assert radar._parse_port() == 8812
    with patch.object(sys, "argv", ["radar.py", "serve", "--port=8813"]), patch.dict(
        os.environ, {"RADAR_PORT": "9100"}
    ):
        assert radar._parse_port() == 8813
    # A positional port outranks the flag.
    with patch.object(
        sys, "argv", ["radar.py", "serve", "9001", "--port", "8812"]
    ), patch.dict(os.environ, {"RADAR_PORT": "9100"}):
        assert radar._parse_port() == 9001


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
