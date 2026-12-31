"""Tests for radar_pkg.rubric, the new prompt shape and the LLM concurrency cap.

Run: python3 -m tests.test_llm_rubric
"""
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import llm_analyze, rubric  # noqa: E402


# ---------------------------------------------------------------- rubric math
def test_every_weight_row_sums_to_ten():
    for name, w in rubric.WEIGHTS.items():
        assert sum(w.values()) == 10, f"{name}: {w}"


def test_combine_is_weighted_and_clamped():
    axes = {"sig": 10, "nov": 10, "cred": 10, "reson": 10, "act": 10}
    assert rubric.combine(axes, "tool_or_prompt") == 100
    assert rubric.combine({"sig": -5, "nov": 99}, "model_release") == (
        0 * 3 + 10 * 2
    )
    assert rubric.combine(None, "model_release") == 0


def test_unknown_content_type_falls_back_to_industry_event():
    assert rubric.normalize_type("not_a_type") == "industry_event"
    axes = {"sig": 6, "nov": 4, "cred": 5, "reson": 8, "act": 2}
    assert rubric.combine(axes, "nonsense") == rubric.combine(axes, "industry_event")


def test_source_tier_mapping():
    assert rubric.tier_for_source("github_search_html") == "community"
    assert rubric.tier_for_source("huggingface_models") == "official"
    assert rubric.tier_for_source("arxiv") == "research"
    assert rubric.tier_for_source("hackernews_ai") == "social"


def test_passes_honours_tier_threshold():
    # community threshold is 65, official 55
    assert rubric.passes(60, "official") is True
    assert rubric.passes(60, "community") is False
    assert rubric.passes(None, "official") is False


def test_why_for_names_type_and_band():
    w = rubric.why_for("tool_or_prompt", 70)
    assert "工具与提示词" in w and "值得关注" in w
    assert "必读" in rubric.why_for("model_release", 85)


# --------------------------------------------------------------- _normalize
def test_normalize_computes_score_from_axes_and_ignores_model_score():
    raw = {
        "content_type": "tool_or_prompt",
        "axes": {"sig": 5, "nov": 5, "cred": 5, "reson": 5, "act": 5},
        "attention_score": 99,  # must be ignored
        "what": "x",
        "bucket": "agent",
    }
    out = llm_analyze._normalize(raw, source="github")
    assert out["attention_score"] == 50
    assert out["attention_tier"] == "community"
    assert out["bucket"] == "agent"
    assert out["axes"]["act"] == 5


def test_normalize_handles_garbage():
    out = llm_analyze._normalize(None)
    assert out["attention_score"] == 0
    assert out["alternatives"] == []
    assert out["ai_relevant"] is None


def test_filter_step_false_zeroes_attention_score():
    out = llm_analyze._normalize({
        "ai_relevant": False,
        "content_type": "tool_or_prompt",
        "axes": {"sig": 10, "nov": 10, "cred": 10, "reson": 10, "act": 10},
    })
    assert out["ai_relevant"] is False
    assert out["attention_score"] == 0
    assert "AI 无关" in out["attention_why"]


# -------------------------------------------------------------- prompt shape
def test_prompt_has_filter_classify_axes_steps():
    p = llm_analyze._build_prompt(
        "o/r", "readme text", ["agent"], "Python", category_hint="agent"
    )
    assert "第一步" in p and "第二步" in p and "第三步" in p
    assert "ai_relevant" in p
    assert "content_type" in p
    assert '"bucket"' in p
    for axis in rubric.AXES:
        assert axis in p, axis
    assert "agent" in p  # category hint passed through
    assert "readme text" in p


def test_prompt_omits_hint_when_absent():
    p = llm_analyze._build_prompt("o/r", "", [], None)
    assert "当前分类提示" not in p


# ---------------------------------------------------------- concurrency cap
def test_process_limiter_caps_in_flight_requests():
    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_call(_prompt, *, max_tokens=0):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return "{}"

    with (
        patch.object(llm_analyze, "detect_provider", return_value="openai"),
        patch.object(llm_analyze, "_call_openai", side_effect=fake_call),
        patch.object(llm_analyze, "_SLOTS", threading.BoundedSemaphore(2)),
    ):
        threads = [
            threading.Thread(target=llm_analyze._dispatch, args=("p",))
            for _ in range(8)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert peak <= 2, f"limiter let {peak} calls run at once"


def test_post_json_retries_429_then_succeeds():
    calls = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(_req, timeout=0):
        calls.append(1)
        if len(calls) == 1:
            raise urllib_http_error()
        return FakeResp()

    import email.message
    import io
    import urllib.error

    def urllib_http_error():
        return urllib.error.HTTPError(
            "http://x", 429, "too many", email.message.Message(), io.BytesIO(b"")
        )

    with (
        patch.object(llm_analyze.urllib.request, "urlopen", side_effect=fake_urlopen),
        patch.object(llm_analyze.time, "sleep", lambda _s: None),
    ):
        out = llm_analyze._post_json("http://x", {}, {})
    assert out == {"ok": True}
    assert len(calls) == 2


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
