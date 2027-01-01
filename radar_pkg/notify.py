# -*- coding: utf-8 -*-
"""radar_pkg.notify — optional multi-channel digest push.

Borrowed pattern from caronc/apprise (BSD-2-Clause): instead of implementing
Telegram / Feishu / DingTalk / ntfy / SMTP clients one by one, hand a URL
list to Apprise and let it fan out. Apprise is OPTIONAL — without it we fall
back to a plain webhook POST so the feature works with zero extra deps.

Configuration (env, so nothing secret lands in git):
  LODESTONE_NOTIFY_URLS   comma-separated Apprise URLs
                          e.g. "tgram://token/chat_id,discord://id/token"
  LODESTONE_WEBHOOK_URL   fallback: POST {"title", "body"} JSON

Usage:
  radar.py notify [--top N]      push the current top picks
  crawl --notify                 push once the crawl finishes
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request


NOTIFY_URLS_ENV = "LODESTONE_NOTIFY_URLS"
WEBHOOK_ENV = "LODESTONE_WEBHOOK_URL"
MAX_ITEMS = 12


def configured() -> bool:
    return bool(
        os.environ.get(NOTIFY_URLS_ENV, "").strip()
        or os.environ.get(WEBHOOK_ENV, "").strip()
    )


def _digest_lines(repos: list[dict], limit: int = MAX_ITEMS) -> list[str]:
    lines = []
    for r in repos[:limit]:
        name = r.get("name") or ""
        if not name:
            continue
        stars = r.get("stars")
        delta = r.get("stars_today") or r.get("delta_24h") or 0
        bits = [name]
        if stars is not None:
            bits.append(f"⭐{stars}")
        if delta:
            bits.append(f"+{delta}/24h")
        why = r.get("desc_zh") or r.get("description") or ""
        if why:
            bits.append(str(why)[:60])
        lines.append(" · ".join(bits))
    return lines


def build_message(repos: list[dict], *, limit: int = MAX_ITEMS) -> tuple[str, str]:
    """Return (title, body) — shared by Apprise and the webhook fallback."""
    lines = _digest_lines(repos, limit)
    title = f"Lodestone · {len(lines)} picks"
    body = "\n".join(lines) if lines else "(no repos in the snapshot yet — run radar.py crawl)"
    return title, body


def _apprise_urls() -> list[str]:
    raw = os.environ.get(NOTIFY_URLS_ENV, "")
    return [u.strip() for u in raw.split(",") if u.strip()]


def send(repos: list[dict], *, limit: int = MAX_ITEMS) -> dict:
    """Push the digest. Returns {ok, channel, detail}. Never raises."""
    title, body = build_message(repos, limit=limit)
    urls = _apprise_urls()
    if urls:
        try:
            import apprise  # optional dependency
        except ImportError:
            # Only the Apprise URLs are configured but the SDK is missing — say so
            # instead of falling through to "neither ... is set" (the URLs ARE set).
            if not os.environ.get(WEBHOOK_ENV, "").strip():
                return {
                    "ok": False,
                    "channel": "apprise",
                    "detail": (
                        f"{NOTIFY_URLS_ENV} is set but the optional 'apprise' package "
                        "is not installed — run `pip install apprise`"
                    ),
                    "items": 0,
                }
        else:
            try:
                ap = apprise.Apprise()
                for u in urls:
                    ap.add(u)
                # apprise <1.10 notify() has no timeout argument (passing it would
                # TypeError); only newer releases accept it. Try with the bound,
                # fall back to the old signature.
                try:
                    ok = bool(ap.notify(body=body, title=title, timeout=15))
                except TypeError:
                    ok = bool(ap.notify(body=body, title=title))
                return {
                    "ok": ok,
                    "channel": "apprise",
                    "detail": "sent" if ok else "apprise.notify returned False",
                    "items": len(repos[:limit]),
                }
            except Exception as e:
                return {"ok": False, "channel": "apprise", "detail": str(e), "items": 0}
    hook = os.environ.get(WEBHOOK_ENV, "").strip()
    if not hook:
        return {
            "ok": False,
            "channel": "none",
            "detail": f"{NOTIFY_URLS_ENV} produced no usable channel and {WEBHOOK_ENV} is not set",
            "items": 0,
        }
    try:
        req = urllib.request.Request(
            hook,
            data=json.dumps({"title": title, "body": body}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return {
                "ok": 200 <= resp.status < 300,
                "channel": "webhook",
                "detail": f"HTTP {resp.status}",
                "items": len(repos[:limit]),
            }
    except Exception as e:
        return {"ok": False, "channel": "webhook", "detail": str(e), "items": 0}


def top_repos(limit: int = MAX_ITEMS) -> list[dict]:
    """Read the current snapshot (PG hot_now, else latest.json)."""
    try:
        import db

        if db._DB_OK:
            conn = db.connect()
            try:
                return db.query_hot_now(conn, limit=limit)
            finally:
                conn.close()
    except Exception as e:
        print(f"  [warn] notify: db read failed ({e}); trying latest.json", file=sys.stderr)
    from radar_pkg import core

    latest = core.DATA / "latest.json"
    if latest.is_file():
        try:
            return (json.loads(latest.read_text()).get("hot_now") or [])[:limit]
        except Exception:
            pass
    return []
