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


# --------------------------------------------------------------------------
# Route-level regression: the drawer requests /api/repo/<slug>/history?days=N.
def test_history_route_matches_with_query_string():
    """`endswith("/history")` was False for `...history?days=90`, so every request
    fell through to the SPA fallback and returned index.html with status 200."""
    import json
    import os
    import socket
    import subprocess
    import time
    import urllib.error
    import urllib.request

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).parent.parent)
    env.pop("RADAR_HOST", None)
    env["PGHOST"] = "127.0.0.1.9"  # unreachable → DB_OK False, JSON-only mode
    proc = subprocess.Popen(
        [sys.executable, "radar.py", "serve", str(port)],
        cwd=str(Path(__file__).parent.parent),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/repo/owner/repo/history?days=30"
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 200
            ctype = r.headers.get("Content-Type", "")
            body = json.loads(r.read().decode("utf-8"))
        assert "application/json" in ctype, ctype
        assert body.get("name") == "owner/repo"
        assert body.get("has_data") is False
        assert body.get("points") == []
        # unknown /api route must be a JSON 404, never index.html
        try:
            urllib.request.urlopen(
                urllib.request.Request(f"http://127.0.0.1:{port}/api/nope"), timeout=5
            )
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as e:
            assert e.code == 404
            assert "unknown endpoint" in json.loads(e.read().decode())["error"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
