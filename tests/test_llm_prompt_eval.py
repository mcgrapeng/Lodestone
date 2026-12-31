"""Offline fixture eval for the 5-bucket prompt + rubric.

Run: python3 -m tests.test_llm_prompt_eval

Each case in tests/fixtures/llm_golden.json carries a canned model reply. We
push it through the same normalization the real path uses and check the
expectations: filter step, bucket, and that the score computed in code lands
in the expected band. No network, no provider needed.

`scripts/llm_eval.py` reuses the same fixture against a live provider when one
is configured (promptfoo-style, without the dependency).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import llm_analyze  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "llm_golden.json"


def _cases() -> list[dict]:
    return json.loads(FIXTURE.read_text())["cases"]


def test_every_case_reply_has_expectations():
    for c in _cases():
        assert c["id"] and "input" in c and "reply" in c and "expect" in c
        assert "/" in c["input"]["name"]


def test_prompt_renders_for_every_case_without_crash():
    for c in _cases():
        inp = c["input"]
        prompt = llm_analyze._build_prompt(
            inp["name"],
            inp.get("readme") or "",
            inp.get("topics") or [],
            inp.get("lang"),
            category_hint=inp.get("category_hint") or "",
        )
        assert inp["name"] in prompt
        assert "第一步" in prompt and "第三步" in prompt


def test_normalize_meets_expectations_for_every_case():
    for c in _cases():
        inp = c["input"]
        exp = c["expect"]
        reply = c["reply"]
        has_content = any(
            str(reply.get(k) or "").strip()
            for k in ("what", "can_do", "problem", "when_to_use")
        ) or bool(reply.get("alternatives")) or reply.get("ai_relevant") is False
        if exp.get("rejected"):
            assert not has_content, f"{c['id']}: expected empty reply to be rejected"
            continue
        out = llm_analyze._normalize(reply, source=inp.get("source") or "")
        if "ai_relevant" in exp:
            assert out["ai_relevant"] is exp["ai_relevant"], c["id"]
        if "bucket" in exp:
            assert out["bucket"] == exp["bucket"], (c["id"], out["bucket"])
        if "score" in exp:
            assert out["attention_score"] == exp["score"], (
                c["id"], out["attention_score"],
            )
        if "min_score" in exp:
            assert out["attention_score"] >= exp["min_score"], (
                c["id"], out["attention_score"],
            )
        if "max_score" in exp:
            assert out["attention_score"] <= exp["max_score"], (
                c["id"], out["attention_score"],
            )
        # every usable analysis carries the explanation line
        if out["ai_relevant"] is not False:
            assert out["attention_why"], c["id"]


def test_same_axes_rank_differently_by_content_type():
    """Identical axis values score differently per type — weights do the work."""
    axes = {"sig": 9, "nov": 2, "cred": 6, "reson": 2, "act": 2}
    scores = {
        t: llm_analyze._normalize({"content_type": t, "axes": axes, "what": "x"})["attention_score"]
        for t in ("research_paper", "tool_or_prompt", "tutorial_explainer")
    }
    # research_paper weights sig 5; tool_or_prompt weights act 4 — here sig is high
    assert scores["research_paper"] > scores["tool_or_prompt"]
    assert scores["research_paper"] > scores["tutorial_explainer"]
    assert all(0 <= v <= 100 for v in scores.values())


def test_non_ai_reply_scores_zero():
    out = llm_analyze._normalize(
        {
            "ai_relevant": False,
            "content_type": "model_release",
            "axes": {"sig": 10, "nov": 10, "cred": 10, "reson": 10, "act": 10},
        },
        source="github",
    )
    assert out["attention_score"] == 0
    assert "AI 无关" in out["attention_why"]


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
