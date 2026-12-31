# -*- coding: utf-8 -*-
"""radar_pkg.feed — Atom (RFC 4287) + JSON Feed output from a snapshot.

Pure stdlib. Lets any RSS reader / Feishu RSS bot / ntfy poll Lodestone
without an extra dependency: `GET /feed.xml` and `GET /feed.json`.

Design borrowed from the RSS/Atom convention used by agents-radar's
rss.xml (MIT) — one entry per repo, stable entry ids (`owner/repo`), and
the repo summarised as the feed content.
"""

from __future__ import annotations

import datetime
import html
import re


def _xml(text: str) -> str:
    return html.escape(text or "", quote=True)


def _rfc3339(ts: str | None) -> str:
    """Coerce an ISO-ish timestamp into a valid RFC 3339 string."""
    if not ts:
        return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    s = str(ts).strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entry_id(repo: dict) -> str:
    return re.sub(r"[^A-Za-z0-9._/-]+", "-", str(repo.get("name") or "repo"))


def _summary(repo: dict) -> str:
    return (
        repo.get("summary_zh")
        or repo.get("desc_zh")
        or repo.get("description")
        or repo.get("desc")
        or ""
    )


def atom_xml(repos: list[dict], *, title: str = "Lodestone", feed_url: str = "/feed.xml", updated: str | None = None) -> str:
    """Render repos as an Atom 1.0 document."""
    now = _rfc3339(updated)
    parts = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        f"  <title>{_xml(title)}</title>",
        "  <id>urn:lodestone:feed</id>",
        f'  <link href="{_xml(feed_url)}" rel="self"/>',
        f"  <updated>{now}</updated>",
    ]
    for r in repos:
        name = str(r.get("name") or "")
        if not name:
            continue
        summ = _summary(r)
        stars = r.get("stars")
        cat = r.get("best_category") or r.get("source") or ""
        body_parts = [summ]
        if stars is not None:
            body_parts.append(f"⭐ {stars}")
        if cat:
            body_parts.append(f"分类: {cat}")
        body = " · ".join(p for p in body_parts if p)
        parts.append("  <entry>")
        parts.append(f"    <title>{_xml(name)}</title>")
        parts.append(f"    <id>urn:lodestone:repo:{_xml(_entry_id(r))}</id>")
        url = r.get("url") or f"https://github.com/{name}"
        parts.append(f'    <link href="{_xml(url)}"/>')
        parts.append(f"    <updated>{_rfc3339(r.get('pushed') or r.get('updated') or updated)}</updated>")
        parts.append(f"    <summary>{_xml(body)}</summary>")
        parts.append("  </entry>")
    parts.append("</feed>")
    return "\n".join(parts) + "\n"


def json_feed(repos: list[dict], *, title: str = "Lodestone", home: str = "/", updated: str | None = None) -> dict:
    """JSON Feed 1.1 document (https://www.jsonfeed.org/version/1.1/)."""
    items = []
    for r in repos:
        name = str(r.get("name") or "")
        if not name:
            continue
        items.append(
            {
                "id": f"urn:lodestone:repo:{_entry_id(r)}",
                "url": r.get("url") or f"https://github.com/{name}",
                "title": name,
                "summary": _summary(r),
                "content_text": " · ".join(
                    p
                    for p in (
                        _summary(r),
                        f"⭐ {r.get('stars')}" if r.get("stars") is not None else "",
                    )
                    if p
                ),
                "date_published": _rfc3339(r.get("pushed") or updated),
                "tags": [t for t in (r.get("topics") or [])][:8],
            }
        )
    return {
        "version": "https://jsonfeed.org/version/1.1",
        "title": title,
        "home_page_url": home,
        "feed_url": "/feed.json",
        "date_modified": _rfc3339(updated),
        "items": items,
    }
