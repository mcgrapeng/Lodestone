# -*- coding: utf-8 -*-
"""radar_pkg.ranking — explainable star-velocity ranking helpers.

Ported (small, MIT-licensed logic) from:
  - korbinzhao/github-trending-plus (relative velocity percentile, early signal)
  - LastRush1/Huginn (noise / star-farm heuristics)

Pure functions: no I/O, no DB. Callers pass repo dicts and read the returned
annotations. Nothing here changes the default ordering — it only adds the
`velocity_percentile`, `is_early_signal` and `noise_reason` fields.
"""

from __future__ import annotations

EARLY_SIGNAL_MAX_STARS = 5000
EARLY_SIGNAL_MIN_PERCENTILE = 0.8
FARM_MIN_STARS = 500
FARM_MIN_FORK_RATIO = 0.008


def _stars(repo: dict) -> int:
    try:
        return max(0, int(repo.get("stars") or 0))
    except (TypeError, ValueError):
        return 0


def _delta(repo: dict, delta_by_name: dict | None) -> int:
    """24h star delta: explicit field, else the name-keyed map from the caller."""
    for key in ("delta_24h", "stars_today"):
        v = repo.get(key)
        if v is not None:
            try:
                return max(0, int(v))
            except (TypeError, ValueError):
                pass
    if delta_by_name:
        v = delta_by_name.get(repo.get("name"))
        if v is not None:
            try:
                return max(0, int(v))
            except (TypeError, ValueError):
                pass
    return 0


def relative_velocity(repo: dict, delta_by_name: dict | None = None) -> float:
    """Daily gain relative to the existing base: delta / max(stars - delta, 1).

    Divides by the pre-delta star count so a 100-star repo gaining 900 stars
    scores the same 9.0 as a 1,000-star repo gaining 9,000.
    """
    stars = _stars(repo)
    delta = _delta(repo, delta_by_name)
    base = max(stars - delta, 1)
    return delta / base


def velocity_percentiles(
    repos: list[dict], delta_by_name: dict | None = None
) -> dict[str, float]:
    """Map repo name -> percentile rank (0..1) of relative velocity.

    Repos with zero velocity get 0.0. Ties share the average rank, so a
    dataset where everything is 0 stays flat instead of inventing a winner.
    """
    vel: dict[str, float] = {}
    for r in repos:
        name = r.get("name")
        if isinstance(name, str) and name:
            vel[name] = relative_velocity(r, delta_by_name)
    movers = [name for name, v in vel.items() if v > 0]
    out = {name: 0.0 for name in vel}
    if not movers:
        return out
    ordered = sorted(movers, key=lambda n: vel[n])
    n = len(movers)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vel[ordered[j + 1]] == vel[ordered[i]]:
            j += 1
        # average 0-based rank of the tie block, scaled to 0..1
        avg = (i + j) / 2
        pct = avg / (n - 1) if n > 1 else 1.0
        for k in range(i, j + 1):
            out[ordered[k]] = round(pct, 4)
        i = j + 1
    return out


def is_early_signal(stars: int, percentile: float) -> bool:
    """Small-but-surging: under the star cap and in the top velocity band."""
    return stars < EARLY_SIGNAL_MAX_STARS and percentile >= EARLY_SIGNAL_MIN_PERCENTILE


def noise_reason(repo: dict) -> str | None:
    """Why this row should not be shown as a hot pick, or None if it is clean."""
    name = (repo.get("name") or "").lower()
    topics = [str(t).lower() for t in (repo.get("topics") or [])]
    if "awesome-list" in topics or "awesome" in topics or "awesome-" in name:
        return "awesome-list"
    stars = _stars(repo)
    if stars >= FARM_MIN_STARS:
        try:
            forks = int(repo.get("forks") or 0)
        except (TypeError, ValueError):
            forks = 0
        if forks / stars < FARM_MIN_FORK_RATIO:
            return "star-farm"
    return None


def annotate_ranking(
    repos: list[dict], delta_by_name: dict | None = None
) -> list[dict]:
    """Add the three ranking fields to every repo dict in place; returns the list."""
    pcts = velocity_percentiles(repos, delta_by_name)
    for r in repos:
        pct = pcts.get(r.get("name") or "", 0.0)
        r["velocity_percentile"] = pct
        r["is_early_signal"] = is_early_signal(_stars(r), pct)
        r["noise_reason"] = noise_reason(r)
    return repos
