#!/usr/bin/env python3
"""Optional live prompt eval against the configured LLM provider.

Mirrors the entry points record only: same fixture as tests/test_llm_prompt_eval,
but calls radar_pkg.llm_analyze._dispatch instead of using a canned reply.
Promptfoo-style gate: exit 1 when any case drifts outside its expectation band.

Usage:
    python3 scripts/llm_eval.py                 # uses configured provider
    python3 scripts/llm_eval.py --limit 2       # subset (cost control)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "llm_golden.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only run the first N cases")
    args = ap.parse_args()

    from radar_pkg import llm_analyze

    provider = llm_analyze.detect_provider()
    if not provider:
        print(
            "[eval] no provider configured — run offline tests instead "
            "(python3 -m pytest tests/test_llm_prompt_eval.py)",
            file=sys.stderr,
        )
        return 2

    cases = json.loads(FIXTURE.read_text())["cases"]
    if args.limit:
        cases = cases[: args.limit]

    failures = 0
    for c in cases:
        inp = c["input"]
        prompt = llm_analyze._build_prompt(
            inp["name"],
            inp.get("readme") or "",
            inp.get("topics") or [],
            inp.get("lang"),
            category_hint=inp.get("category_hint") or "",
        )
        out = llm_analyze._dispatch(prompt, source=inp.get("source") or "")
        exp = c["expect"]
        problems = []

        if exp.get("rejected"):
            if out is not None:
                problems.append(f"expected rejection, got {out.get('attention_score')}")
        elif out is None:
            problems.append("provider returned nothing parseable")
        else:
            if "ai_relevant" in exp and out.get("ai_relevant") is not exp["ai_relevant"]:
                problems.append(f"ai_relevant={out.get('ai_relevant')} expected {exp['ai_relevant']}")
            if "bucket" in exp and out.get("bucket") != exp["bucket"]:
                problems.append(f"bucket={out.get('bucket')} expected {exp['bucket']}")
            score = out.get("attention_score", 0)
            if "min_score" in exp and score < exp["min_score"]:
                problems.append(f"score {score} < {exp['min_score']}")
            if "max_score" in exp and score > exp["max_score"]:
                problems.append(f"score {score} > {exp['max_score']}")

        if problems:
            failures += 1
            print(f"✗ {c['id']}: {'; '.join(problems)}")
        else:
            print(f"✓ {c['id']}")

    print(f"\n[eval] provider={provider} cases={len(cases)} failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
