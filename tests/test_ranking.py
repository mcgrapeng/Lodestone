"""Tests for radar_pkg.ranking — pure star-velocity helpers.

Run: python3 -m tests.test_ranking (or pytest tests/test_ranking.py)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import ranking  # noqa: E402


def test_relative_velocity_is_delta_over_base():
    r = {"name": "a/x", "stars": 1100, "delta_24h": 100}
    assert ranking.relative_velocity(r) == 100 / 1000


def test_delta_falls_back_to_name_map():
    r = {"name": "a/x", "stars": 500}
    assert ranking.relative_velocity(r, {"a/x": 50}) == 50 / 450


def test_zero_velocity_repo_gets_zero_percentile():
    repos = [
        {"name": "a/x", "stars": 100, "delta_24h": 50},
        {"name": "b/y", "stars": 1000, "delta_24h": 0},
    ]
    pcts = ranking.velocity_percentiles(repos)
    assert pcts["a/x"] == 1.0
    assert pcts["b/y"] == 0.0


def test_all_zero_stays_flat():
    repos = [{"name": "a/x", "stars": 100}, {"name": "b/y", "stars": 200}]
    pcts = ranking.velocity_percentiles(repos)
    assert pcts == {"a/x": 0.0, "b/y": 0.0}


def test_ties_share_average_percentile():
    repos = [
        {"name": "a/x", "stars": 100, "delta_24h": 50},
        {"name": "b/y", "stars": 200, "delta_24h": 100},
        {"name": "c/z", "stars": 1000, "delta_24h": 10},
    ]
    pcts = ranking.velocity_percentiles(repos)
    # a/x and b/y both 1.0 velocity → tie block at ranks 1..2 → avg 1.5 / 2 = 0.75
    assert pcts["a/x"] == pcts["b/y"] == 0.75
    assert pcts["c/z"] == 0.0


def test_early_signal_requires_small_and_fast():
    assert ranking.is_early_signal(100, 0.9) is True
    assert ranking.is_early_signal(6000, 0.9) is False
    assert ranking.is_early_signal(100, 0.5) is False


def test_noise_reason_flags_awesome_list():
    assert ranking.noise_reason({"name": "x/awesome-ai", "stars": 1000}) == "awesome-list"
    assert ranking.noise_reason({"name": "x/y", "stars": 10, "topics": ["awesome-list"]}) == "awesome-list"


def test_noise_reason_flags_star_farm():
    assert ranking.noise_reason({"name": "x/y", "stars": 1000, "forks": 2}) == "star-farm"
    assert ranking.noise_reason({"name": "x/y", "stars": 1000, "forks": 50}) is None


def test_annotate_adds_three_fields():
    repos = [{"name": "a/x", "stars": 400, "delta_24h": 400, "forks": 40, "topics": []}]
    out = ranking.annotate_ranking(repos)
    assert out[0]["velocity_percentile"] == 1.0
    assert out[0]["is_early_signal"] is True
    assert out[0]["noise_reason"] is None


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
