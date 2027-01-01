"""Tests for bearer auth on non-loopback binds + install url allowlist.

Run: python3 -m tests.test_serve_auth

Loopback stays free (local dev unchanged). A non-loopback RADAR_HOST must
carry RADAR_TOKEN, and every /api/* call then needs `Authorization: Bearer`.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("no_proxy", "*")


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _spawn(env_extra: dict, port: int) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).parent.parent)
    env.pop("RADAR_HOST", None)
    env.pop("RADAR_TOKEN", None)
    env.update(env_extra)
    return subprocess.Popen(
        [sys.executable, "radar.py", "serve", str(port)],
        cwd=str(Path(__file__).parent.parent),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def _wait_port(port: int, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _get(port: int, path: str, token: str = "") -> int:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_refuses_non_loopback_without_token():
    port = _free_port()
    p = _spawn({"RADAR_HOST": "0.0.0.0"}, port)
    try:
        out, _ = p.communicate(timeout=10)
        assert p.returncode != 0
        assert b"refusing to bind non-loopback" in out
    finally:
        p.kill()


def test_non_loopback_requires_bearer_on_api():
    port = _free_port()
    p = _spawn({"RADAR_HOST": "0.0.0.0", "RADAR_TOKEN": "s3cret"}, port)
    try:
        assert _wait_port(port), "serve did not bind"
        assert _get(port, "/api/health") == 401
        assert _get(port, "/api/health", token="wrong") == 401
        assert _get(port, "/api/health", token="s3cret") == 200
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def test_non_ascii_bearer_token_is_401_not_500():
    """hmac.compare_digest raises TypeError on non-ASCII str → every /api call 500.

    urllib re-encodes header values as latin-1, so send raw UTF-8 bytes over a
    socket the way curl does.
    """
    port = _free_port()
    p = _spawn({"RADAR_HOST": "0.0.0.0", "RADAR_TOKEN": "s3cret"}, port)
    try:
        assert _wait_port(port), "serve did not bind"
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(
                b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Authorization: Bearer " + "中文".encode() + b"\r\n"
                b"Connection: close\r\n\r\n"
            )
            head = s.recv(200).split(b"\r\n", 1)[0]
        assert b" 401 " in head, head
        assert _get(port, "/api/health", token="s3cret") == 200
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def test_loopback_stays_open():
    port = _free_port()
    p = _spawn({}, port)
    try:
        assert _wait_port(port), "serve did not bind"
        assert _get(port, "/api/health") == 200
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def _post_raw(port: int, path: str, body: bytes) -> int:
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _post(port: int, path: str, body: bytes, origin: str = "") -> int:
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_malformed_json_body_is_400_not_500():
    """A truncated / non-object JSON body is a client error on every POST route."""
    port = _free_port()
    p = _spawn({}, port)
    try:
        assert _wait_port(port), "serve did not bind"
        assert _post_raw(port, "/api/settings", b"{not json") == 400
        assert _post_raw(port, "/api/settings", b"[1,2]") == 400
        assert _post_raw(port, "/api/install", b"{") == 400
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def test_loopback_origin_with_port_is_allowed():
    """Browsers send Origin with the port (http://127.0.0.1:8765); POSTs from
    the app's own page must not be rejected as forbidden origin."""
    port = _free_port()
    p = _spawn({}, port)
    try:
        assert _wait_port(port), "serve did not bind"
        for origin in (
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
            f"http://[::1]:{port}",
        ):
            assert _post(port, "/api/settings", b"{not json", origin) == 400, origin
        # a lookalike host still gets 403
        assert _post(port, "/api/settings", b"{}", "http://localhost.evil.com") == 403
        assert _post(port, "/api/settings", b"{}", "https://evil.example") == 403
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def test_health_reports_db_flag():
    port = _free_port()
    p = _spawn({}, port)
    try:
        assert _wait_port(port), "serve did not bind"
        import json as _json
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
            body = _json.loads(r.read())
        assert body.get("ok") is True
        assert isinstance(body.get("db"), bool)
    finally:
        p.terminate()
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()


def test_install_rejects_non_github_url():
    from radar_pkg.install import install_skill_from_github

    for bad in (
        "https://evil.example/owner/repo",
        "http://github.com/owner/repo",
        "git@github.com:owner/repo.git",
        "https://github.com.evil.example/owner/repo",
    ):
        try:
            install_skill_from_github("owner/repo", bad)
        except ValueError as e:
            assert "github" in str(e).lower()
        else:
            raise AssertionError(f"expected ValueError for {bad!r}")


if __name__ == "__main__":
    for name, fn in sorted(
        {k: v for k, v in list(globals().items()) if k.startswith("test_")}.items()
    ):
        fn()
        print(f"✓ {name}")
    print("\nAll tests passed.")
