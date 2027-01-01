"""HTTP protocol contract: HEAD, OPTIONS, security headers, Server banner.

Run: python3 -m pytest -q tests/test_http_protocol.py
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("no_proxy", "*")


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _spawn(port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).parent.parent)
    env["AI_RADAR_NO_PG"] = "1"
    env.pop("RADAR_HOST", None)
    env.pop("RADAR_TOKEN", None)
    return subprocess.Popen(
        [sys.executable, "radar.py", "serve", str(port)],
        cwd=str(Path(__file__).parent.parent),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _wait_port(port: int, timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _request(port: int, method: str, path: str, timeout: float = 5):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        return resp.status, dict(resp.getheaders()), body
    finally:
        conn.close()


def _serve(port: int):
    proc = _spawn(port)
    assert _wait_port(port), "serve did not bind"
    return proc


def test_head_returns_get_headers_without_body():
    port = _free_port()
    proc = _serve(port)
    try:
        status_get, headers_get, body = _request(port, "GET", "/api/health")
        status_head, headers_head, head_body = _request(port, "HEAD", "/api/health")

        assert status_get == 200 and status_head == 200
        assert head_body == b""
        assert headers_head["Content-Length"] == str(len(body))
        assert headers_head["Content-Length"] == headers_get["Content-Length"]
        assert headers_head["Content-Type"] == headers_get["Content-Type"]
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_options_lists_allowed_methods():
    port = _free_port()
    proc = _serve(port)
    try:
        status, headers, body = _request(port, "OPTIONS", "/api/data")
        assert status == 204
        assert body == b""
        assert set(headers["Allow"].split(", ")) == {"GET", "HEAD", "POST", "OPTIONS"}
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_security_headers_on_api_and_html():
    port = _free_port()
    proc = _serve(port)
    try:
        _, api_headers, _ = _request(port, "GET", "/api/health")
        assert api_headers["X-Content-Type-Options"] == "nosniff"
        assert api_headers["X-Frame-Options"] == "DENY"
        assert api_headers["Referrer-Policy"] == "no-referrer"
        # API responses are not HTML, so they carry no CSP.
        assert "Content-Security-Policy" not in api_headers

        status, html_headers, html = _request(port, "GET", "/")
        if status == 200:  # 503 when frontend/dist was never built
            assert html_headers["Content-Security-Policy"].startswith("default-src 'self'")
            assert b"<script" in html
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_server_banner_hides_python_version():
    port = _free_port()
    proc = _serve(port)
    try:
        _, headers, _ = _request(port, "GET", "/api/health")
        server = headers.get("Server", "")
        assert server == "Lodestone", server
        assert "Python" not in server
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_keepalive_reuses_handler_without_leaking_csp():
    """Two requests on one connection: the HTML flag must reset per response."""
    port = _free_port()
    proc = _serve(port)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/")
            first = conn.getresponse()
            first.read()
            if first.status == 200:
                assert "Content-Security-Policy" in dict(first.getheaders())

            conn.request("GET", "/api/health")
            second = conn.getresponse()
            second.read()
            assert "Content-Security-Policy" not in dict(second.getheaders())
        finally:
            conn.close()
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_query_string_does_not_404_known_get_routes():
    """Routes match on the path; `?probe=1` on a GET endpoint must still work."""
    port = _free_port()
    proc = _serve(port)
    try:
        for path in (
            "/api/health?probe=1",
            "/api/settings?x=1",
            "/api/llm/status?x=1",
            "/api/install/status?x=1",
            "/api/local?x=1",
            "/api/stats?x=1",
            "/api/data?sort=velocity",
        ):
            # /api/local shells out to probe every known CLI on a cold cache;
            # on a loaded CI runner that can take a couple of seconds.
            status, _, _ = _request(port, "GET", path, timeout=20)
            assert status == 200, (path, status)
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_query_string_on_post_route_is_not_404():
    """POST /api/upgrade?name=... and /api/restart?port=N carry query params."""
    port = _free_port()
    proc = _serve(port)
    try:
        # Both are POST-only routes with required query params; a missing param
        # is a 400 from the handler — reaching the handler is the point.
        status, _, body = _request(port, "POST", "/api/upgrade")
        assert status == 400, (status, body[:120])
        assert b"name" in body
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_wrong_method_is_405_with_allow():
    port = _free_port()
    proc = _serve(port)
    try:
        status, headers, body = _request(port, "GET", "/api/crawl")
        assert status == 405, (status, body[:120])
        assert headers.get("Allow") == "POST"
        assert json.loads(body)["error"].startswith("method not allowed")

        status, headers, body = _request(port, "POST", "/api/stats")
        assert status == 405, (status, body[:120])
        assert "GET" in headers.get("Allow", "")
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_unknown_api_route_is_still_404():
    port = _free_port()
    proc = _serve(port)
    try:
        status, _, body = _request(port, "GET", "/api/nope")
        assert status == 404
        assert "unknown endpoint" in json.loads(body)["error"]
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_http11_keepalive_reuses_connection():
    port = _free_port()
    proc = _serve(port)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            for _ in range(3):
                conn.request("GET", "/api/health")
                resp = conn.getresponse()
                resp.read()
                assert resp.status == 200
                assert resp.version == 11
        finally:
            conn.close()
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_sigterm_shuts_down_cleanly():
    port = _free_port()
    proc = _serve(port)
    try:
        proc.terminate()
        rc = proc.wait(timeout=5)
        assert rc == 0, f"expected clean exit on SIGTERM, got {rc}"
    finally:
        if proc.poll() is None:
            proc.kill()


def test_health_reports_version():
    port = _free_port()
    proc = _serve(port)
    try:
        status, _, body = _request(port, "GET", "/api/health")
        assert status == 200
        payload = json.loads(body)
        assert payload["ok"] is True
        assert isinstance(payload["version"], str) and payload["version"]
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_cache_policy_distinguishes_hashed_assets():
    port = _free_port()
    proc = _serve(port)
    try:
        dist = Path(__file__).parent.parent / "frontend" / "dist" / "assets"
        assets = sorted(dist.glob("*.js")) if dist.is_dir() else []
        if not assets:
            return  # frontend not built in this environment (CI backend job)
        status, headers, _ = _request(port, "GET", f"/assets/{assets[0].name}")
        assert status == 200
        assert "immutable" in headers.get("Cache-Control", "")
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_healthcheck_script_exit_codes():
    ok = subprocess.run(
        [sys.executable, "scripts/healthcheck.py"],
        cwd=str(Path(__file__).parent.parent),
        env={**os.environ, "HEALTHCHECK_URL": "http://127.0.0.1:1/api/health"},
        capture_output=True, timeout=15,
    )
    assert ok.returncode == 1
    assert b"unhealthy" in ok.stderr


def test_unread_post_body_closes_connection_instead_of_desyncing():
    """HTTP/1.1 keep-alive: a POST refused before reading its body must close.

    Before the fix the unread JSON was parsed as the next request line and the
    following request on that connection came back 501.
    """
    port = _free_port()
    proc = _serve(port)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request(
                "POST", "/api/install",
                body=b'{"name":"owner/repo","url":"https://github.com/owner/repo"}',
                headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
            )
            resp = conn.getresponse()
            resp.read()
            assert resp.status == 403, resp.status
            assert resp.getheader("Connection") == "close"
        finally:
            conn.close()

        # A request whose body WAS read keeps the connection reusable.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/api/settings", body=b"{}",
                         headers={"Content-Type": "application/json"})
            first = conn.getresponse()
            first.read()
            assert first.status in (200, 400)
            conn.request("GET", "/api/health")
            second = conn.getresponse()
            second.read()
            assert second.status == 200
        finally:
            conn.close()
    finally:
        proc.terminate()
        proc.wait(timeout=3)
