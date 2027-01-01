"""Hacker News top-stories AI filter + linked GitHub repo extraction.

ponytail: 2026-09 P2 — HN front page surfaces new AI tools faster than
GitHub Trending. We pull top 100, filter by AI keywords in title + body,
extract github.com URLs, enrich via _gh_repo_meta.
"""
import json
import re
import subprocess
import sys
import urllib.request
from typing import Iterator

from radar_pkg.gh import _gh_repo_meta


TOPSTORY_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{sid}.json"
TIMEOUT = 5

AI_KEYWORDS = {
    "ai", "llm", "gpt", "claude", "openai", "anthropic", "gemini",
    "agent", "embedding", "rag", "transformer", "diffusion",
    "langchain", "huggingface", "ollama", "mcp", "agentic",
    "prompt", "vector", "fine-tune", "fine tune", "finetune",
}

# Word-boundary match. Substring matching made "ai" hit "said", "daily",
# "email", "paid", "rail" — every non-AI front-page story got pulled in.
# Multi-word phrases ("fine tune") rely on the non-word boundary around
# letters; the hyphenated variant is handled by its own entry.
_AI_SIGNAL_RE = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(k) for k in sorted(AI_KEYWORDS)) + r")(?![a-z0-9])"
)


def _get_json(url: str):
    """Fetch JSON via urllib, falling back to system curl (macOS Python SSL cert fix).

    On macOS the system Python has no CA bundle, so urllib raises
    SSLCertVerificationError while curl (OS keychain) succeeds. Every other
    source already carries this fallback; without it this whole source silently
    yielded nothing on macOS.
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "lodestone/1.0"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        pass
    try:
        out = subprocess.run(
            ["curl", "-q", "-sS", "--max-time", str(TIMEOUT), "-A", "lodestone/1.0", url],
            capture_output=True,
            text=True,
            timeout=TIMEOUT + 5,
        )
        if out.returncode == 0 and out.stdout.strip():
            return json.loads(out.stdout)
    except Exception:
        pass
    return None


_GH_URL = re.compile(r"https?://github\.com/([A-Za-z0-9][\w.-]*)/([A-Za-z0-9][\w.-]*)")


_SEEN: set[str] = set()


def _get_count() -> int:
    return len(_SEEN)


def _has_ai_signal(text: str) -> bool:
    if not text:
        return False
    return bool(_AI_SIGNAL_RE.search(text.lower()))


def _extract_github_urls(text: str) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for m in _GH_URL.finditer(text or ""):
        owner, repo = m.group(1), m.group(2)
        if repo in {"issues", "pulls", "discussions", "wiki", "settings"}:
            continue
        out.add((owner, repo))
    return out


def crawl(max_stories: int = 100) -> Iterator[dict]:
    # ponytail: 2027-01 — 去重集合按「本次 crawl」作用域（同 awesome_lists）；旧实现
    # 复用模块级 _SEEN，同进程第二次 crawl 直接 yield 0 条。
    seen: set[str] = set()
    ids = _get_json(TOPSTORY_URL) or []
    if not ids:
        print(
            "  [warn] hackernews_ai: topstories fetch failed (urllib + curl both empty)",
            file=sys.stderr,
        )
        return
    for sid in ids[:max_stories]:
        item = _get_json(ITEM_URL.format(sid=sid))
        if not item:
            continue
        title = item.get("title", "") or ""
        body = item.get("text", "") or ""
        # Link posts carry the target in `url`; without it no github.com link is
        # ever seen (the item's text is empty for every link submission).
        link = item.get("url", "") or ""
        haystack = f"{title} {body} {link}"
        if not _has_ai_signal(haystack):
            continue
        for owner, repo in _extract_github_urls(haystack):
            full = f"{owner}/{repo}"
            if full in seen:
                continue
            seen.add(full)
            _SEEN.add(full)
            meta = _gh_repo_meta(full)
            if meta is None:
                continue
            yield {
                "name": full,
                "url": meta.get("url") or f"https://github.com/{full}",
                "description": meta.get("description"),
                "topics": meta.get("topics") or [],
                "stars": meta.get("stars") or 0,
                "pushed_at": meta.get("pushed_at"),
                "source": "hackernews_ai",
            }
