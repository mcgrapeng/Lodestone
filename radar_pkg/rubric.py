# -*- coding: utf-8 -*-
"""radar_pkg.rubric — explainable attention score for LLM-analyzed repos.

Design borrowed from bruceyan1028/discovery-one (MIT): the model does not
return an opaque number. It fills five 0-10 axes; the score is then combined
deterministically by content-type weights (each row sums to 10, so the result
is a 0-100 integer). The threshold depends on the source tier.

Pure functions, no I/O. The prompt text that asks the model for the axes lives
in radar_pkg.llm_analyze and is generated from the tables below.
"""

from __future__ import annotations

TYPES = (
    "model_release",
    "product_launch",
    "tool_or_prompt",
    "research_paper",
    "industry_event",
    "opinion_analysis",
    "tutorial_explainer",
)

TYPE_LABELS = {
    "model_release": "模型发布",
    "product_launch": "产品上线",
    "tool_or_prompt": "工具与提示词",
    "research_paper": "研究论文",
    "industry_event": "行业事件",
    "opinion_analysis": "观点分析",
    "tutorial_explainer": "教程解读",
}

AXES = ("sig", "nov", "cred", "reson", "act")

AXIS_LABELS = {
    "sig": "实质份量（是否是真实、可验证的能力或格局变化）",
    "nov": "信息增量（相对已知信息有多少新东西）",
    "cred": "证据强度（一手来源、数据、可复现性）",
    "reson": "共振面（受影响的人群有多广）",
    "act": "可用性（读者今天能否用上）",
}

# each row sums to 10
WEIGHTS: dict[str, dict[str, int]] = {
    "model_release": {"sig": 3, "nov": 2, "cred": 2, "reson": 2, "act": 1},
    "product_launch": {"sig": 2, "nov": 2, "cred": 1, "reson": 2, "act": 3},
    "tool_or_prompt": {"sig": 1, "nov": 2, "cred": 1, "reson": 2, "act": 4},
    "research_paper": {"sig": 5, "nov": 3, "cred": 1, "reson": 0, "act": 1},
    "industry_event": {"sig": 3, "nov": 1, "cred": 2, "reson": 4, "act": 0},
    "opinion_analysis": {"sig": 1, "nov": 3, "cred": 1, "reson": 4, "act": 1},
    "tutorial_explainer": {"sig": 1, "nov": 1, "cred": 1, "reson": 3, "act": 4},
}

# source tier -> minimum attention score for a "top pick"
TIER_THRESHOLDS = {
    "official": 55,
    "research": 55,
    "media": 60,
    "community": 65,
    "social": 70,
}
DEFAULT_TIER_THRESHOLD = 60
BROWSE_FLOOR = 40
PUSH_FLOOR = 55

# where each Lodestone source family sits on the trust ladder
_SOURCE_TIERS = {
    "github": "community",
    "arxiv": "research",
    "huggingface": "official",
    "mcp_registry": "official",
    "awesome_lists": "social",
    "hackernews_ai": "social",
}


def weight_table_text() -> str:
    """Human/prompt-readable weight table, one line per content type."""
    return "\n".join(
        f"- {name}: sig {w['sig']} / nov {w['nov']} / cred {w['cred']} / reson {w['reson']} / act {w['act']}"
        for name, w in WEIGHTS.items()
    )


def normalize_type(content_type: str | None) -> str:
    """Unknown or missing content type falls back to industry_event."""
    t = (content_type or "").strip()
    return t if t in WEIGHTS else "industry_event"


def normalize_axes(axes: dict | None) -> dict[str, int]:
    """Coerce a model's axes dict to ints clamped to 0..10."""
    out: dict[str, int] = {}
    src = axes if isinstance(axes, dict) else {}
    for axis in AXES:
        try:
            v = int(src.get(axis, 0))
        except (TypeError, ValueError):
            v = 0
        out[axis] = max(0, min(10, v))
    return out


def combine(axes: dict | None, content_type: str | None) -> int:
    """Weighted 0-100 attention score. Deterministic; the model never adds."""
    ct = normalize_type(content_type)
    w = WEIGHTS[ct]
    a = normalize_axes(axes)
    total = sum(a[axis] * w[axis] for axis in AXES)
    return max(0, min(100, int(total)))


def tier_for_source(source: str | None) -> str:
    """Map a Lodestone source value (github/search/...) to a trust tier."""
    s = (source or "").strip().lower()
    if s.startswith("github") or s in ("gh_graphql", "github_search_html"):
        key = "github"
    elif s.startswith("huggingface") or s.startswith("hf"):
        key = "huggingface"
    else:
        key = s
    return _SOURCE_TIERS.get(key, "community")


def threshold(tier: str | None) -> int:
    return TIER_THRESHOLDS.get((tier or "").strip().lower(), DEFAULT_TIER_THRESHOLD)


def passes(score: float | int | None, tier: str | None) -> bool:
    if score is None:
        return False
    return float(score) >= threshold(tier)


def band(score: float | int | None) -> str:
    v = float(score or 0)
    if v >= 80:
        return "议程级变化，今日必读"
    if v >= 65:
        return "有实质增量，值得关注"
    if v >= BROWSE_FLOOR:
        return "圈层信号，按需阅读"
    return "噪声，可略过"


def why_for(content_type: str | None, score: float | int | None) -> str:
    """One-line explanation shown next to the score."""
    label = TYPE_LABELS.get(normalize_type(content_type), "信号")
    return f"{label} · {band(score)}"
