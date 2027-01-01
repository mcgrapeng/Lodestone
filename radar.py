#!/usr/bin/env python3
"""
lodestone: AI tool radar — crawler + JSON API for the React frontend.

Commands:
  radar.py crawl          - fetch trending AI repos from GitHub, write to PG (fallback: data/latest.json)
                            2026-09 P3: 不再自动跑 LLM,需要走 --with-llm 显式打开
  radar.py crawl --with-llm  - 同上,顺带跑 5 桶 LLM 分析(走已配好的 provider)
  radar.py summarize      - 单独跑 LLM 5 桶分析(读 PG/JSON 已有 repos,跑已配好的 provider)
                            /api/llm/summarize 与前端 Settings 按钮都调它
  radar.py serve          - JSON API on http://localhost:PORT (loopback only; Vite at :5173 proxies /api/* here)
  radar.py web            - one-shot dashboard: start serve in background (if needed) + open browser
  radar.py today          - print today's top picks in terminal
  radar.py mcp            - read-only MCP stdio server (search_repos / get_snapshot / list_local)

Reuses `gh` CLI for GitHub auth (avoids token management).
Ponytail: minimum code, stdlib only, UI lives in frontend/.
"""

import json
import argparse
import sys
import os
# `time` and `Path` are re-exported for callers/tests that patch
# `radar.Path.home` and read `radar.time.time()`.
import time  # noqa: F401
from pathlib import Path  # noqa: F401


# ponytail: 2026-09 架构拆分 — radar.py 是薄 facade,实现在 radar_pkg/
from radar_pkg.core import (  # noqa: F401
    ROOT,
    DATA,
    SKILLS_CACHE,
    SKILL_ORIGINS,
    README_ZH_CACHE,
    CATEGORIES,
    TOP_5K_QUERIES,
    TOP_5K_LIMIT,
    AI_TOPIC_HARD,
    AI_TEXT_HINTS,
    CURATED_ALLOWLIST,
    AI_TOPIC_BLOCKLIST,
    NON_AI_DEV_DESC_BLOCKLIST,
    _SEARCH_PACE,
    GH_SEARCH_STATS,
    CRAWL_LOCK,
    CRAWL_LOCK_STALE_S,
    FRONTMATTER_DESC,
    MANUAL_SEED_REPOS,
    is_finance_blocked,
    is_ai_relevant,
    normalize_git_url,
    facts_for_repo,
    _parse_frontmatter_desc,
    _repo_slug_from_url,
)
from radar_pkg.match import (  # noqa: F401
    _owner_repo_from_url,
    _owner_repo_from_link_target,
    _load_repo_index,
    _repo_index_cache,
    _REPO_INDEX_TTL,
    invalidate_repo_index,
    _installed_segments,
    _annotate_local_installed,
    _build_plugin_segs,
    _per_cli_installed_map,
)
from radar_pkg.detect import (  # noqa: F401
    _SKILL_PLATFORM_PATHS,
    SKILL_PLATFORM_LABELS,
    SUPPORTED_CLIS,
    KNOWN_CLIS,
    _skills_root_for,
    _LOCAL_SCAN_TTL,
    _local_scan_cache,
    _local_scan_lock,
    invalidate_local_scan,
    detect_local_skills,
    detect_cli_tools,
)
from radar_pkg.gh import (  # noqa: F401
    _search_pace,
    _gh_repo_meta,
    gh_search,
    _parse_github_search_html,
    _gh_search_html_fallback,
    gh_fetch_repo,
    fetch_github_trending,
    fetch_recent_active_repos,
)
from radar_pkg.readme import (  # noqa: F401
    _attach_competitive,
    _fetch_readme_from_github,
    fetch_and_cache_readmes,
)
from radar_pkg.install import (  # noqa: F401
    _git_head_sha,
    _git_pull_fast_forward,
    _git_remote_head_sha,
    install_skill_from_github,
    uninstall_skill,
)
from radar_pkg.crawl import (  # noqa: F401
    acquire_crawl_lock,
    release_crawl_lock,
    crawl_lock_held,
    crawl,
    _crawl_inner,
    today,
    audit,
    fetch_huggingface_trending,
)
from radar_pkg.serve import (  # noqa: F401
    serve,
    web,
)

# ponytail: the shared mutable constants (SKILLS_CACHE, GH_SEARCH_STATS, ...)
# are re-exported by the import block above; tests patch them on the defining
# module (radar_pkg.core) so the facade keeps no second binding.


def _parse_port() -> int:
    """Shared port resolution: CLI arg > RADAR_PORT env > default 8765.

    Used by serve / restart / web. Accepts a positional port as well as
    `--port N` / `--port=N` (`.tools/restart.sh` and systemd units use the flag
    form); before this, the flag was silently ignored and the server fell back
    to 8765.
    """
    env_port = os.environ.get("RADAR_PORT", "").strip()
    default_port = 8765
    if env_port:
        try:
            parsed = int(env_port)
            if 0 < parsed < 65536:
                default_port = parsed
        except ValueError:
            pass
    parser = argparse.ArgumentParser(prog="radar.py", add_help=False)
    parser.add_argument("port", nargs="?", type=int, default=None)
    parser.add_argument("--port", dest="flag_port", type=int, default=None)
    ns = parser.parse_known_args(sys.argv[2:])[0]
    for candidate in (ns.port, ns.flag_port):
        if candidate is not None:
            if 0 < candidate < 65536:
                return candidate
            break
    return default_port


if __name__ == "__main__":
    # ponytail: 2026-09 — load project .env once at entry so every command
    # (crawl/serve/web/today/audit) sees GH_TOKEN / FIRECRAWL_API_KEY /
    # ANTHROPIC_API_KEY etc. Shell env wins (setdefault semantics in env_loader).
    from env_loader import load_env
    load_env()

    cmd = sys.argv[1] if len(sys.argv) > 1 else "today"
    # Conventional --help / -h / --version / -V must exit 0, not fall through
    # to the "unknown command" branch (which printed __doc__ and exited 1).
    if cmd in ("--help", "-h", "help"):
        print(__doc__)
        sys.exit(0)
    if cmd in ("--version", "-V", "version"):
        from radar_pkg import __version__
        print(f"lodestone {__version__}")
        sys.exit(0)
    if cmd == "crawl":
        # ponytail: 2026-09 P3 — LLM 不再随 crawl 自动跑。需要旧行为的:
        # `./radar.py crawl --with-llm`；正常用法 `./radar.py crawl` 只拉数据。
        from radar_pkg.crawl import crawl as _crawl
        # ponytail: 2026-12 — --locked: /api/crawl already holds the lock
        _crawl(
            with_llm=("--with-llm" in sys.argv),
            lock_held=("--locked" in sys.argv),
            notify=("--notify" in sys.argv),
        )
    elif cmd == "serve":
        serve(_parse_port())
    elif cmd == "restart":
        # ponytail: 2026-09 — 独立 CLI 子命令,做 kill 旧 + spawn 新 + wait alive,
        # 与 /yz:ai skill 配合(/api/restart 调用此命令).
        # 独立进程避免 fork+inherit 父 serve 监听 socket 的复杂性.
        from radar_pkg.serve import _restart_serve
        port = _parse_port()
        try:
            result = _restart_serve(port)
            print(f"[restart] OK: {result}", flush=True)
            sys.exit(0)
        except Exception as e:
            print(f"[restart] FAILED: {e}", file=sys.stderr, flush=True)
            sys.exit(1)
    elif cmd == "summarize":
        # ponytail: 2026-09 P3 — 手动跑 LLM 5 桶分析。/api/llm/summarize 也调它。
        # 配置好模型后 ./radar.py summarize 或前端 Settings 抽屉按钮触发。
        from radar_pkg.crawl import summarize_repos
        # ponytail: 2026-12 — `--force` re-analyses cached repos (new prompt/rubric)
        result = summarize_repos(force=("--force" in sys.argv))
        if not result.get("ok"):
            print(f"[summarize] FAIL: {result.get('error')}", file=sys.stderr, flush=True)
            sys.exit(1)
        sys.exit(0)
    elif cmd == "web":
        _port = _parse_port()
        web(_port)
    elif cmd == "skills":
        # ponytail: 2026-12 — `radar.py skills verify`: check lockfile drift.
        # Exit 1 when anything is missing or mismatched so CI/scripts can gate.
        import json as _json
        from radar_pkg.install import verify_skills_lock as _verify_lock
        sub = sys.argv[2] if len(sys.argv) > 2 else "verify"
        if sub != "verify":
            print("usage: radar.py skills verify", file=sys.stderr)
            sys.exit(2)
        report = _verify_lock()
        print(_json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(0 if report.get("ok") else 1)
    elif cmd == "notify":
        # ponytail: 2026-12 — push the current top picks to configured channels.
        from radar_pkg import notify as _notify
        import argparse as _ap

        _p = _ap.ArgumentParser(prog="radar.py notify")
        _p.add_argument("--top", type=int, default=12)
        _a = _p.parse_args(sys.argv[2:])
        if not _notify.configured():
            print(
                f"[notify] not configured — set {_notify.NOTIFY_URLS_ENV} or {_notify.WEBHOOK_ENV}",
                file=sys.stderr,
            )
            sys.exit(1)
        res = _notify.send(_notify.top_repos(_a.top), limit=_a.top)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res.get("ok") else 1)
    elif cmd == "mcp":
        # ponytail: 2026-12 — read-only MCP stdio server (search/snapshot/local).
        from radar_pkg.mcp import main as _mcp_main
        sys.exit(_mcp_main())
    elif cmd == "today":
        today()
    elif cmd == "audit":
        audit()
    elif cmd == "upgrade_all":
        # ponytail: 2026-09 — 批量升级 CLI 子命令,/api/upgrade-all 触发。
        # 串行跑 ls-remote + fetch,慢但不爆炸 GitHub rate limit。
        # ponytail: 2026-09 P3 修复 — 接收 --upgradable JSON 参数(handler 算过,
        # 避免 subprocess 自己再算一遍导致 total 闪烁)。用 argparse 替代手写
        # sys.argv 循环(原实现 _ua(..., upgradable=...) LSP 不识别,因为
        # import 在分支内 lazy,静态分析器看不到签名)。
        import json as _json
        from radar_pkg.detect import detect_local_skills
        from radar_pkg.install import upgrade_all as _ua
        parser = argparse.ArgumentParser(prog="radar.py upgrade_all")
        parser.add_argument(
            "--upgradable",
            type=_json.loads,
            default=None,
            help="JSON dict from /api/local upgradable field; if omitted, computes locally",
        )
        ua_args = parser.parse_args(sys.argv[2:])
        local = detect_local_skills()
        result = _ua(local.get("skills") or {}, upgradable=ua_args.upgradable)
        # ponytail: 2026-09 — 字段名是 upgradable(不是 upgraded),与 upgrade_all return dict 对齐。
        # 之前 typo 在新加的 try/finally BaseException 路径下被显形(error 路径返 upgradable=0)。
        if result.get("error"):
            print(f"[upgrade_all] FAIL: {result['error']}", file=sys.stderr, flush=True)
            sys.exit(1)
        print(
            f"[upgrade_all] upgradable={result.get('upgradable', 0)} "
            f"skipped={result.get('skipped', 0)} "
            f"failed={result.get('failed', 0)} total={result.get('total', 0)}",
            flush=True,
        )
        sys.exit(0)
    else:
        print(__doc__)
        sys.exit(1)
