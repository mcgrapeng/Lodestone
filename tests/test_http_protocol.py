"""HTTP protocol contract: HEAD, OPTIONS, security headers, Server banner.

Run: python3 -m pytest -q tests/test_http_protocol.py
"""
import http.client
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


def _request(port: int, method: str, path: str):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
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
