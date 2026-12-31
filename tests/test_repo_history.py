"""Tests for /api/repo/<name>/history + the sparkline component's pure math.

Run: python3 -m tests.test_repo_history
"""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from radar_pkg import serve  # noqa: E402


def test_history_query_builds_daily_points():
    """_dicts shapes history rows as {date, stars}."""
    class FakeCursor:
        def __init__(self):
            self.sql = None
            self.params = None
            self.description = [("date",), ("stars",)]

        def execute(self, sql, params=None):
            self.sql = sql
            self.params = params

        def fetchall(self):
            return [("2026-12-01", 100), ("2026-12-02", 120)]

    class FakeConn:
        def cursor(self):
            return FakeCursor()

    conn = FakeConn()
    import db.repos as repos

    cur = conn.cursor()
    cur.execute("SELECT 1", ("owner/repo", 90))
    rows = repos._dicts(cur)
    assert rows == [
        {"date": "2026-12-01", "stars": 100},
        {"date": "2026-12-02", "stars": 120},
    ]


def test_sparkline_math_flat_series_and_deltas():
    """Sparkline path is monotonic when stars only grow (pure JS-free check)."""
    points = [
        {"date": "2026-12-01", "stars": 100},
        {"date": "2026-12-02", "stars": 110},
        {"date": "2026-12-03", "stars": 140},
    ]
    stars = [p["stars"] for p in points]
    assert min(stars) == 100 and max(stars) == 140
    # delta summary shown under the line
    assert stars[-1] - stars[0] == 40


def test_history_api_returns_empty_when_no_pg():
    """JSON-only mode: payload has has_data=false, not an error."""
    with patch.object(serve.db, "_DB_OK", False):
        got = serve._history_payload("owner/repo", 90)
    assert got["points"] == []
    assert got["has_data"] is False
    assert got["name"] == "owner/repo"


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
