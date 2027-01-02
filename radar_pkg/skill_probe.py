# -*- coding: utf-8 -*-
"""SKILL.md probe — 检测 GitHub 仓库是否为「可作为 skill 安装」的格式。

2026-09: 不是所有 GitHub 项目都支持安装为 skill。Claude Code / Codex CLI 的
skill 格式约定：仓库根或子目录有 SKILL.md（少数项目用 skill.md / SKILL.yaml）。
本模块在爬取期并发探测 GitHub raw 端点，把结果写入 data/skill_probe_cache.json 缓存；
repo 字段 is_skill 由 crawl 读缓存写入快照 / PG，前端据此门控安装按钮。

probed 策略（按优先级；L1 命中即停，否则 L2/L3 逐目录抽样）：
  1. {branch}/SKILL.md      — Claude/Codex/OpenCode 主流约定
  2. {branch}/skill.md      — 小写变体（少数项目）
  3. {branch}/SKILL.yaml    — yaml frontmatter 形式
  4. {branch}/<dir>/<name>/SKILL.md — skill catalog 约定（4 个目录 × 12 个常见名）

单 repo 最多 3 + 4*12 = 51 次 HEAD（根命中即停），全走 raw.githubusercontent.com
（无 API 速率限制，区别于 api.github.com）。只有 404 才算「确定没有」并写入缓存；
5xx / 429 / 超时 / 证书失败属于「不确定」，不写缓存，下次 crawl 会重探。

缓存键：{full_name}.lower → {is_skill: bool, probed_at, branch}。
probe_force=True 或 force=True 时全量重测。
"""

import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from radar_pkg import core

_SKILL_FILES = ("SKILL.md", "skill.md", "SKILL.yaml")

# ponytail: 2027-01 — 网络不可达熔断。raw.githubusercontent.com 不通时每次 HEAD
# 等满 timeout(8s)，单 repo 最多 51 次 → 6.8 分钟/repo，4391 个 repo 能把 crawl
# 卡死几小时且零日志。连续 3 次「不确定」即放弃该 repo；跑满一批全是「不确定」
# 就置位 _PROBE_ABORT，所有线程立刻停止发请求（不写缓存，下次 crawl 重试）。
_UNKNOWN_STREAK_ABORT = 3
_PROBE_ABORT = threading.Event()


class _ProbeAborted(Exception):
    """内部信号：本 repo 探测中遇到连续网络失败，提前放弃。"""

# ponytail: 2027-01 — 缓存 TTL。旧实现「命中即永远 True/False」:一个仓库后来加了
# SKILL.md 也永远不会被重新发现（前端「安装为 Skill」按钮永远不出现）。
# 30 天足够便宜（每 repo 最多 51 次 HEAD，raw 端点无速率限制），又能让新 skill 浮现。
CACHE_TTL_S = 30 * 24 * 3600


def _cache_expired(entry: dict) -> bool:
    """probed_at 超过 CACHE_TTL_S 视为过期。probed_at 是本地时间字符串。"""
    probed_at = entry.get("probed_at")
    if not isinstance(probed_at, str) or not probed_at:
        return True
    try:
        ts = time.mktime(time.strptime(probed_at, "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        return True
    return (time.time() - ts) > CACHE_TTL_S

# ponytail: Claude/Codex 生态的「skill 目录」约定 — repo 根没有 SKILL.md，
# 但 /skills/<name>/SKILL.md 下挂着多个技能（如 anthropics/skills）。常见命名
# 抽样探测；找不到时 catalog 形式会被判为非 skill（用户其实想装某一个具体
# skill，不是整个目录）。全走 raw 端点（无 API 速率限制）。
_SKILL_DIRS = ("skills", ".claude/skills", ".opencode/skills", ".codex/skills")

# 已知常见 skill 名（Claude 官方 + 社区）— 命中即视为 skill catalog。
# 不命中不代表非 skill，可能是命名罕见的私有 skill；catalog 形式项目误判
# 为非 skill 对用户无害（少一个「安装」按钮而已）。
_COMMON_SKILL_NAMES = (
    "pdf",
    "docx",
    "pptx",
    "xlsx",
    "canvas-design",
    "algorithmic-art",
    "frontend-design",
    "document-skills",
    "example-skills",
    "web-testing",
    "mcp-builder",
    "brand-guidelines",
)


def _raw_reachable(timeout: int = 6) -> bool:
    """raw.githubusercontent.com 是否可达（任意 HTTP 响应即视为可达）。

    ponytail: 2027-01 — 用于在探测前做一次快速预检，避免网络不通时对上千个
    repo 逐条等 8s 超时。
    """
    try:
        req = urllib.request.Request("https://raw.githubusercontent.com/", method="HEAD")
        req.add_header("User-Agent", "lodestone/1.0")
        with urllib.request.urlopen(req, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def _head_status(url: str, timeout: int = 8) -> str:
    """HEAD 请求结果的三态：'hit' (200) / 'miss' (404) / 'unknown' (其余)。

    ponytail: 只有 404 才算「这个 repo 没有 SKILL.md」。5xx / 429 / 超时 / 证书
    失败都是「不确定」——旧实现把它们一律当 False 并写进永久缓存，于是一次
    限流或断网就让这些 repo 永远显示「不可安装」，网络恢复后也不会重探。
    raw.githubusercontent.com HEAD 无响应体、无 API 速率限制。"""
    try:
        req = urllib.request.Request(url, method="HEAD")
        req.add_header("User-Agent", "lodestone/1.0")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return "hit" if resp.status == 200 else "unknown"
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return "miss"
        return "hit" if e.code == 200 else "unknown"
    except Exception:
        return "unknown"


def _head_ok(url: str, timeout: int = 8) -> bool:
    """HEAD 200 = 存在。其余（含不确定）按不存在处理 —— 保留给老调用方。"""
    return _head_status(url, timeout=timeout) == "hit"


def _probe_one(full_name: str, cache: dict) -> tuple[bool, bool]:
    """探测单个 repo 是否包含 skill 格式。返回 (is_skill, certain)。

    三级探测：
      L1 repo 根 — SKILL.md / skill.md / SKILL.yaml（单文件 skill）
      L2 skill 目录 — /skills/<name>/SKILL.md（Claude 官方 skills 约定）
      L3 多 CLI 配置 — .claude/skills/<name>/SKILL.md 等（OpenCode / Codex）
    ponytail: 单 repo 最多 3 + len(_SKILL_DIRS) * len(_COMMON_SKILL_NAMES) = 51 次
    HEAD 请求（根命中即停）；并发探测，全走 raw.githubusercontent.com
    （无 API 速率限制，可放心大批量）。certain=False 表示探测被网络/限流打断，
    结果不能当「没有」写进缓存。"""
    key = full_name.lower()
    if key in cache:
        return bool(cache[key].get("is_skill")), True

    resolved = _resolve_branch(full_name)
    # When the default branch can't be resolved (gh quota / ls-remote failure),
    # try both common names instead of assuming "main" — a master-default repo
    # would otherwise 404 everywhere and be cached as a definite "not a skill".
    branches = [resolved] if resolved else ["main", "master"]
    is_skill = False
    saw_unknown = False
    branch = resolved or "main"
    # ponytail: 2027-01 — 单 repo 内短路。网络不可达时每个 HEAD 要等满 8s
    # 超时，51 次 = 6.8 分钟/repo；连续 3 次「不确定」就直接放弃该 repo（不写缓存）。
    consecutive_unknown = 0

    for br in branches:
        if _PROBE_ABORT.is_set():
            return False, False

        def _probe(path: str, _br: str = br) -> bool:
            nonlocal saw_unknown, consecutive_unknown
            if _PROBE_ABORT.is_set():
                raise _ProbeAborted
            st = _head_status(
                f"https://raw.githubusercontent.com/{full_name}/{_br}/{path}"
            )
            if st == "hit":
                consecutive_unknown = 0
                return True
            if st == "unknown":
                saw_unknown = True
                consecutive_unknown += 1
                if consecutive_unknown >= _UNKNOWN_STREAK_ABORT:
                    raise _ProbeAborted
            else:
                consecutive_unknown = 0
            return False

        try:
            # L1: 根目录 SKILL.md / skill.md / SKILL.yaml
            for fname in _SKILL_FILES:
                if _probe(fname):
                    is_skill = True
                    break
            # L2 + L3: 目录约定（根未命中才探测 — 节省预算）
            if not is_skill:
                for d in _SKILL_DIRS:
                    for sname in _COMMON_SKILL_NAMES:
                        if _probe(f"{d}/{sname}/SKILL.md"):
                            is_skill = True
                            break
                    if is_skill:
                        break
        except _ProbeAborted:
            return False, False
        if is_skill:
            branch = br
            break

    certain = is_skill or not saw_unknown
    if certain:
        cache[key] = {
            "is_skill": is_skill,
            "probed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "branch": branch,
        }
    return is_skill, certain


def _resolve_branch(full_name: str) -> str | None:
    """取仓库 default_branch。

    ponytail: 2027-01 — 旧实现只走 `gh api`（60 req/hr 配额），失败就回退 "main"
    并继续当作「确定」探测：一次 crawl 探 800 个 repo 里 740 个会超配额，默认分支是
    master 的仓库全部 404 → 被写进缓存判成「不可安装」。现在：gh 失败退到
    `git ls-remote --symref`（无 API 配额），仍失败返回 None，由调用方尝试
    main + master 两条常见分支。
    """
    try:
        r = subprocess.run(
            ["gh", "api", f"repos/{full_name}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if r.returncode == 0:
            info = json.loads(r.stdout)
            b = info.get("default_branch")
            if isinstance(b, str) and b.strip():
                return b.strip()
    except Exception:
        pass
    try:
        r = subprocess.run(
            ["git", "ls-remote", "--symref", f"https://github.com/{full_name}", "HEAD"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                if line.startswith("ref:") and "\tHEAD" in line:
                    ref = line.split()[1]  # refs/heads/main
                    if ref.startswith("refs/heads/"):
                        return ref[len("refs/heads/"):]
    except Exception:
        pass
    return None


def _load_cache() -> dict:
    """读 data/skill_probe_cache.json — 损坏/缺失返回空 dict。"""
    if not core.SKILL_PROBE_CACHE.exists():
        return {}
    try:
        return json.loads(core.SKILL_PROBE_CACHE.read_text())
    except Exception:
        return {}


def _save_cache(cache: dict) -> None:
    """整文件写一次（dict 在 GIL 下线程安全，但写盘需要串行）。"""
    try:
        core.atomic_json_write(core.SKILL_PROBE_CACHE, cache)
    except OSError as e:
        print(f"  [warn] skill probe cache write failed: {e}", file=sys.stderr)


def probe_skills(
    full_names: list[str], max_workers: int = 8, force: bool = False
) -> dict[str, bool]:
    """探测一组 repo 是否有 SKILL.md；返回 {full_name.lower(): is_skill}。
    ponytail: 增量探测 — 缓存命中的 repo 跳过；未命中并发探测；
    每完成一批（max_workers 个）落盘一次，进程崩溃也不丢进度。

    ponytail: 2027-01 — force 只重测传入的 repo，不再把整个缓存清零（否则一次
    `--force` 把其它 repo 的结论全丢掉，下次 crawl 得重发上千次 HEAD）。
    缓存条目带 TTL：过期的条目重新探测，让「先没有 SKILL.md、后来加上的」repo 能
    重新被发现。探测不确定（409/429/超时）不写缓存。
    """
    cache = _load_cache()
    _PROBE_ABORT.clear()
    out: dict[str, bool] = {}
    todo: list[str] = []
    for n in full_names:
        if not n or "/" not in n:
            continue
        k = n.lower()
        entry = cache.get(k)
        stale = bool(entry) and _cache_expired(entry)
        if entry is not None and not force and not stale:
            out[k] = bool(entry.get("is_skill"))
        else:
            # _probe_one returns the cached verdict when the key is present, so a
            # forced / TTL-expired re-probe must drop the old entry first.
            cache.pop(k, None)
            todo.append(n)

    if todo:
        print(
            f"  · skill probe: {len(todo)} repos to check (cache: {len(out)}/{len(full_names)})"
        )
        # ponytail: 2027-01 — 预检：raw 不通就别开线程池（哪怕有熔断，96 次 HEAD
        # 也要 1.5 分钟）。预检失败直接整段跳过、不写缓存。
        if not _raw_reachable():
            print(
                "  ! skill probe: raw.githubusercontent.com unreachable — skipping "
                f"({len(todo)} repo(s) not cached, will retry next crawl)",
                flush=True,
            )
            for n in todo:
                out[n.lower()] = False
            return out
        completed = 0
        inconclusive = 0
        # ponytail: 2027-01 — 熔断。raw.githubusercontent.com 不通时每个 repo 最多
        # 51 次 HEAD × 8s 超时，4391 个 repo 能让 crawl 卡死数小时且零日志。每批
        # 跑完统计「不确定」比例，连续几批几乎全是不确定就直接停，把剩余 repo 当
        # 不确定处理（不写缓存，下次 crawl 重试）。网络正常时（批次里有 hit/miss）
        # 熔断器不会触发。
        aborted = False
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            # 分批提交，才能在批与批之间决定是否熔断。
            chunk = max(max_workers * 4, 32)
            for start in range(0, len(todo), chunk):
                batch = todo[start : start + chunk]
                futs = {ex.submit(_probe_one, n, cache): n for n in batch}
                batch_unknown = 0
                for fut in as_completed(futs):
                    n = futs[fut]
                    try:
                        is_skill, certain = fut.result()
                    except Exception:
                        is_skill, certain = False, False
                    # Inconclusive probes (rate limit / offline) still answer False
                    # for this run but were not written to the cache, so a later
                    # crawl can retry instead of inheriting the negative verdict
                    # forever.
                    out[n.lower()] = bool(is_skill)
                    if not certain:
                        inconclusive += 1
                        batch_unknown += 1
                    completed += 1
                if completed % 200 < chunk:
                    _save_cache(cache)
                    print(
                        f"    ... {completed}/{len(todo)} probed, {sum(1 for v in out.values() if v)} skills so far"
                    )
                if len(batch) >= 8 and batch_unknown == len(batch):
                    aborted = True
                    _PROBE_ABORT.set()  # 让并发线程立刻停发 HEAD
                    for rest in todo[start + len(batch) :]:
                        out[rest.lower()] = False
                        inconclusive += 1
                    print(
                        f"  ! skill probe: network unreachable — aborted after {completed}/{len(todo)} "
                        f"({inconclusive} not cached, will retry next crawl)",
                        flush=True,
                    )
                    break
        _save_cache(cache)
        if inconclusive:
            print(
                f"  ! skill probe: {inconclusive} repo(s) inconclusive (network/rate-limit) — not cached, will retry"
            )
        if aborted:
            completed = len(todo)
    n_skills = sum(1 for v in out.values() if v)
    print(f"  ✓ skill probe done: {n_skills}/{len(out)} are installable as skills")
    return out


def annotate_repos(repos: list, max_workers: int = 8) -> int:
    """便利方法：探测所有 repo 的 is_skill 字段并写回。
    repos 中 url 含 'github.com' 的才会探测；其他来源（HF/arXiv/MCP）跳过。
    返回成功标注的数量。"""
    github = [
        r["name"]
        for r in repos
        if "github.com" in (r.get("url") or "") and r.get("name")
    ]
    if not github:
        return 0
    results = probe_skills(github, max_workers=max_workers)
    n = 0
    by_name = {r["name"].lower(): r for r in repos if r.get("name")}
    for k, is_skill in results.items():
        if k in by_name:
            by_name[k]["is_skill"] = is_skill
            n += 1
    return n


if __name__ == "__main__":
    # CLI 调试：python3 -m radar_pkg.skill_probe owner/repo [owner/repo ...]
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cache = _load_cache()
    for repo in sys.argv[1:]:
        is_skill, certain = _probe_one(repo, cache)
        suffix = "" if certain else " (inconclusive)"
        print(f"  {repo}: {'SKILL' if is_skill else 'no'}{suffix}")
    _save_cache(cache)
