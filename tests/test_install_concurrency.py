# -*- coding: utf-8 -*-
"""Regression tests for the skill-install / cache-concurrency defects found 2027-01.

1. uninstall_skill(".") resolved skills_root / "." to the root and rmtree'd it —
   one request wiped every installed skill.
2. compute_upgradable only considered skills whose key contained "/", but
   detect_local_skills() and the SKILL_ORIGINS sidecar both key by bare repo
   name, so the whole "upgradable" feature silently returned {}.
3. upgrade_all held INSTALL_LOCK and then called upgrade_one(), which tried to
   take the same non-re-entrant lock → every batch upgrade reported "locked".
4. release_named_lock unlinked a lock that a different (stealing) process owned.
5. atomic_json_write used one fixed "<name>.json.tmp" temp file, so concurrent
   writers collided (FileNotFoundError / publishing a half-written file).
6. skill_probe cached inconclusive HEAD results forever and had no TTL;
   force=True dropped the entire cache instead of just re-probing.
7. readme's cache merge wrote its stale in-memory copy over newer host-LLM
   sections; crawl's analysis_5d write-back did the same.
"""

import json
import pathlib
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import core  # noqa: E402


def _tmpdir() -> pathlib.Path:
    return Path(tempfile.mkdtemp())


# ── uninstall path safety ────────────────────────────────────────────────────


def test_uninstall_rejects_dot_segment():
    from radar_pkg import detect, install

    tmp = _tmpdir()
    plat = tmp / "claude_skills"
    plat.mkdir()
    (plat / "keep-me").mkdir()
    with mock.patch.object(detect, "_SKILL_PLATFORM_PATHS", {"claude": str(plat)}), \
         mock.patch.object(core, "SKILL_ORIGINS", tmp / "origins.json"), \
         mock.patch.object(core, "SKILLS_CACHE", tmp / "cache"), \
         mock.patch.object(core, "INSTALL_LOCK", tmp / "install.lock"):
        for bad in (".", "..", "a/..", "a/.", "x\\y"):
            try:
                install.uninstall_skill(bad)
            except ValueError:
                continue
            raise AssertionError(f"{bad!r} must be rejected")
    assert plat.exists() and (plat / "keep-me").exists()


# ── upgradable detection ─────────────────────────────────────────────────────


def test_compute_upgradable_accepts_bare_skill_names():
    from radar_pkg import detect, install

    tmp = _tmpdir()
    cache_dir = tmp / "skills_cache" / "x__ecc"
    cache_dir.mkdir(parents=True)
    (cache_dir / "SKILL.md").write_text("x")
    plat = tmp / "claude_skills"
    plat.mkdir()
    (plat / "ecc").symlink_to(cache_dir)
    origins = tmp / "origins.json"
    origins.write_text(json.dumps({"skills": {"ecc": {
        "owner": "x", "repo": "ecc", "url": "https://github.com/x/ecc"}}}))

    with mock.patch.object(core, "SKILLS_CACHE", tmp / "skills_cache"), \
         mock.patch.object(core, "SKILL_ORIGINS", origins), \
         mock.patch.object(detect, "_SKILL_PLATFORM_PATHS", {"claude": str(plat)}):
        detect._local_scan_cache["data"] = None
        skills = detect.detect_local_skills(force=True)["skills"]
        with mock.patch.object(install, "_git_head_sha", return_value="aaa"), \
             mock.patch.object(install, "_git_remote_head_sha", return_value="bbb"):
            up = install.compute_upgradable(skills)
    assert "ecc" in up, "bare-name skill must be checked"
    assert up["ecc"]["upgradable"] is True


def test_upgrade_all_does_not_deadlock_on_own_lock():
    from radar_pkg import detect, install

    tmp = _tmpdir()
    cache_dir = tmp / "skills_cache" / "x__ecc"
    cache_dir.mkdir(parents=True)
    plat = tmp / "claude_skills"
    plat.mkdir()
    (plat / "ecc").symlink_to(cache_dir)
    origins = tmp / "origins.json"
    origins.write_text(json.dumps({"skills": {"x/ecc": {
        "owner": "x", "repo": "ecc", "url": "https://github.com/x/ecc",
        "targets": ["claude"]}}}))

    with mock.patch.object(core, "INSTALL_LOCK", tmp / "install.lock"), \
         mock.patch.object(core, "SKILLS_CACHE", tmp / "skills_cache"), \
         mock.patch.object(core, "SKILL_ORIGINS", origins), \
         mock.patch.object(detect, "_SKILL_PLATFORM_PATHS", {"claude": str(plat)}), \
         mock.patch.object(core, "write_install_status"), \
         mock.patch.object(install, "invalidate_local_scan"), \
         mock.patch.object(install, "_git_pull_fast_forward", return_value=(True, "ok")):
        res = install.upgrade_all({}, upgradable={"x/ecc": {"upgradable": True}})
    assert res["upgradable"] == 1, res
    assert res["failed"] == 0


# ── lock ownership ───────────────────────────────────────────────────────────


def test_release_named_lock_keeps_foreign_lock():
    lock = _tmpdir() / "install.lock"
    assert core.acquire_named_lock(lock, 1800)
    lock.write_text("1")  # a live foreign pid stole it
    core.release_named_lock(lock)
    assert lock.exists(), "must not delete a lock owned by another pid"


# ── atomic write concurrency ─────────────────────────────────────────────────


def test_atomic_json_write_concurrent_no_collision():
    p = _tmpdir() / "shared.json"
    errors: list[str] = []

    def writer(n: int) -> None:
        try:
            for _ in range(30):
                core.atomic_json_write(p, {"writer": n, "pad": "x" * 1000})
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors[:3]
    assert isinstance(json.loads(p.read_text()), dict)
    assert not [f for f in p.parent.iterdir() if f.name.endswith(".tmp")]


# ── skill_probe cache semantics ──────────────────────────────────────────────


def test_skill_probe_force_keeps_unrelated_entries():
    from radar_pkg import skill_probe as sp

    tmp = _tmpdir()
    cache_path = tmp / "probe.json"
    cache_path.write_text(json.dumps({
        "keep/me": {"is_skill": True, "probed_at": "2099-01-01T00:00:00"},
    }))
    with mock.patch.object(core, "SKILL_PROBE_CACHE", cache_path), \
         mock.patch.object(sp, "_raw_reachable", return_value=True), \
         mock.patch.object(sp, "_resolve_branch", return_value="main"), \
         mock.patch.object(sp, "_head_status", return_value="miss"):
        sp.probe_skills(["new/repo"], force=True)
        cache = json.loads(cache_path.read_text())
    assert "keep/me" in cache, "force must not drop untouched entries"
    assert cache["new/repo"]["is_skill"] is False


def test_skill_probe_reprobes_expired_entry():
    from radar_pkg import skill_probe as sp

    tmp = _tmpdir()
    cache_path = tmp / "probe.json"
    cache_path.write_text(json.dumps({
        "old/repo": {"is_skill": False, "probed_at": "2020-01-01T00:00:00"},
    }))
    calls = []

    def head(url, *_a, **_k):
        calls.append(url)
        return "hit"

    with mock.patch.object(core, "SKILL_PROBE_CACHE", cache_path), \
         mock.patch.object(sp, "_raw_reachable", return_value=True), \
         mock.patch.object(sp, "_resolve_branch", return_value="main"), \
         mock.patch.object(sp, "_head_status", side_effect=head):
        out = sp.probe_skills(["old/repo"])
    assert out["old/repo"] is True, "expired entry must be re-probed"
    assert calls, "must have issued a HEAD request"


# ── readme cache merge race ──────────────────────────────────────────────────


def test_readme_merge_preserves_concurrent_sections():
    from radar_pkg import readme

    tmp = _tmpdir()
    cache_path = tmp / "readme_zh_cache.json"
    cache_path.write_text(json.dumps({"a/b": {"sections": {"intro": "stale"}}}))

    def fake_fetch(*_a, **_k):
        # a host-LLM summary lands on disk while the README is being fetched
        cache_path.write_text(json.dumps({
            "a/b": {"sections": {"intro": "fresh from host LLM"}},
        }))
        return "# readme", "https://raw.example/a/b"

    with mock.patch.object(core, "README_ZH_CACHE", cache_path), \
         mock.patch.object(readme, "_raw_reachable", return_value=True), \
         mock.patch.object(readme, "_fetch_readme_from_github", side_effect=fake_fetch):
        readme.fetch_and_cache_readmes([{"name": "a/b", "url": "https://github.com/a/b"}])
    final = json.loads(cache_path.read_text())["a/b"]
    assert final["sections"]["intro"] == "fresh from host LLM"
    assert final["raw_md"] == "# readme"
