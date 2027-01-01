#!/usr/bin/env python3
"""Container / systemd liveness probe: GET /api/health and exit 0 on 200.

Non-loopback binds require `Authorization: Bearer $RADAR_TOKEN`, so the probe
sends it when set. Loopback binds ignore the header.

Exit codes: 0 healthy, 1 unhealthy (connection error, timeout, non-200).
"""
from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8765/api/health"


def main() -> int:
    url = os.environ.get("HEALTHCHECK_URL", DEFAULT_URL)
    token = os.environ.get("RADAR_TOKEN", "").strip()
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    # Never route through a proxy: this is a local liveness probe.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=4) as resp:
            if resp.status == 200:
                sys.stdout.write(resp.read(200).decode("utf-8", "replace"))
                return 0
            sys.stderr.write(f"unhealthy: HTTP {resp.status}\n")
            return 1
    except urllib.error.HTTPError as e:
        sys.stderr.write(f"unhealthy: HTTP {e.code}\n")
        return 1
    except Exception as e:  # noqa: BLE001 — probe must never traceback
        sys.stderr.write(f"unhealthy: {e}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
