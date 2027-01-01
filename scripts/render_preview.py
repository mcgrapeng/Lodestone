#!/usr/bin/env python3
"""Render 3 docs to HTML preview site (uses mistune for reliable markdown).

Output:
- docs/index.html         (GitHub Pages root; served at https://user.github.io/lodestone/)
- docs/preview/index.html (local preview; same content, same path-rewriting)

Path rewriting:
- docs/preview/index.html: src="docs/..." → src="../..." (preview sits one
  level below the assets)
- docs/index.html (GitHub Pages root = docs/): src="docs/..." → src="..."
  (the prefix would otherwise 404 on Pages)

Usage:
  python3 scripts/render_preview.py
"""
from __future__ import annotations
import base64
import datetime as _dt
import re
from pathlib import Path

import mistune

DOCS = Path(__file__).resolve().parent.parent
PREVIEW_DIR = DOCS / "docs" / "preview"
GHPAGES_DIR = DOCS / "docs"   # GitHub Pages serves docs/ root
PREVIEW_DIR.mkdir(exist_ok=True, parents=True)


# mistune with GitHub-flavored features. escape=False keeps the raw HTML that
# the READMEs use on purpose (<p align="center">, <picture>, <img>, badges).
md = mistune.create_markdown(
    renderer="html",
    escape=False,
    plugins=["table", "url", "strikethrough"],
)


def _normalise_local_links(md_html: str) -> str:
    """Decode percent-encoded local href/src and strip leading ../ so the link
    rewriters below see plain repo-relative paths. mistune percent-encodes
    non-ASCII (Chinese doc names), so `[使用手册](使用手册.md)` would otherwise
    never match any rule."""
    from urllib.parse import unquote

    def _one(m):
        attr, raw = m.group(1), m.group(2)
        if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", raw) or raw.startswith("data:"):
            return m.group(0)
        val = unquote(raw)
        if raw.startswith("#"):
            # mistune percent-encodes non-ASCII fragments (`#安装` →
            # `#%E5%AE%89%E8%A3%85`); heading ids below are plain Unicode, so a
            # still-encoded TOC link would never scroll.
            return f'{attr}="{val}"'
        val = re.sub(r"^(?:\.\./)+", "", val)
        return f'{attr}="{val}"'

    return re.sub(r'(src|href)="((?:[^"]|)*?)"', _one, md_html)


def fixup(md_html: str, doc_id: str) -> str:
    """Add anchors to headings + rewrite cross-doc local links."""
    # Local paths: decode + strip ../ so docs/zh/*.md's ../../docs/X and bare
    # 使用手册.md become repo-relative and match the rules below.
    md_html = _normalise_local_links(md_html)
    # Anchor the top H1
    md_html = re.sub(
        r"<h1>(.*?)</h1>",
        rf'<h1 id="{doc_id}">\1</h1>',
        md_html,
        count=1,
    )

    # Anchor ALL headings. Each rendered doc is embedded in one page, so the id
    # carries the doc namespace (readme-*, install-*, manual-*) to keep ids
    # unique across sections and to make cross-doc anchors unambiguous.
    # The Chinese README mirrors the English one heading-for-heading, so it
    # needs its own namespace or the two sections would share ids.
    doc_ns = "readme-zh" if doc_id.startswith("readme-zh") else doc_id.split("-")[0]
    def _anch(m):
        level, txt = m.group(1), m.group(2)
        anchor_txt = re.sub(r"<[^>]+>", "", txt).lower()
        anchor = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", anchor_txt).strip("-")
        return f'<h{level} id="{doc_ns}-{anchor}">{txt}</h{level}>'
    md_html = re.sub(r"<h([1-6])>(.*?)</h\1>", _anch, md_html)

    # In-page fragment links (#install, #what-it-does) must follow the namespaced
    # heading ids above. Done before the cross-doc rewrites, while every
    # fragment-only href is still strictly intra-doc.
    md_html = re.sub(r'href="#', f'href="#{doc_ns}-', md_html)

    # Rewrite cross-doc .md links to anchors within the same preview
    md_html = re.sub(r'href="README\.md#', 'href="#readme-', md_html)
    md_html = re.sub(r'href="README\.zh-CN\.md#', 'href="#readme-zh-', md_html)
    md_html = re.sub(r'href="(?:docs/zh/)?安装说明\.md#', 'href="#install-', md_html)
    md_html = re.sub(r'href="(?:docs/zh/)?使用手册\.md#', 'href="#manual-', md_html)
    # Bare cross-doc links (no anchor) point to raw .md files that Pages would
    # serve as plain text — send them to the matching preview section instead.
    md_html = re.sub(r'href="README\.zh-CN\.md"', 'href="#readme-zh-top"', md_html)
    md_html = re.sub(r'href="README\.md"', 'href="#readme-top"', md_html)
    md_html = re.sub(r'href="(?:docs/zh/)?安装说明\.md"', 'href="#install-top"', md_html)
    md_html = re.sub(r'href="(?:docs/zh/)?使用手册\.md"', 'href="#manual-top"', md_html)
    md_html = re.sub(r'href="docs/zh/"', 'href="#manual-top"', md_html)
    # SKILL.md and LICENSE are not embedded in the single-page docs site and
    # do not exist under docs/, so point them at the repository on GitHub.
    md_html = re.sub(
        r'href="SKILL\.md"',
        'href="https://github.com/mcgrapeng/Lodestone/blob/master/SKILL.md"',
        md_html,
    )
    md_html = re.sub(
        r'href="(?:\.\./)*LICENSE"',
        'href="https://github.com/mcgrapeng/Lodestone/blob/master/LICENSE"',
        md_html,
    )
    return md_html


def rewrite_for_preview(html: str) -> str:
    """Image / link path rewrite for the docs/preview/index.html file.

    preview is at docs/preview/, assets are at docs/ — so 'docs/...' paths
    need to become '../...'. The Pages file uses rewrite_for_ghpages() instead.
    """
    # images: src/srcset="docs/X" → "../X" (preview sits directly in docs/preview/)
    html = re.sub(
        r'((?:src|srcset)=")docs/(?!preview/)([^"]+)"',
        r'\g<1>../\g<2>"',
        html,
    )
    # src/srcset="docs/preview/X" → "../preview/X"
    html = re.sub(
        r'((?:src|srcset)=")docs/preview/([^"]+)"',
        r'\g<1>../preview/\g<2>"',
        html,
    )
    return html


def rewrite_for_ghpages(html: str) -> str:
    """GitHub Pages serves docs/ as the site root, so repo-relative src="docs/X"
    must lose the prefix to resolve as /X. Without this every screenshot and
    badge on the Pages site 404s."""
    return re.sub(
        r'((?:src|srcset)=")docs/(?!preview/)([^"]+)"',
        r'\g<1>\g<2>"',
        html,
    )


LOGO_PATH = "../logo.svg"  # from docs/preview/ → docs/logo.svg
# We embed the logo via raw <img> in each doc, so we don't need to rewrite.


README_MD = (DOCS / "README.md").read_text()
README_ZH_MD = (DOCS / "README.zh-CN.md").read_text()
INSTALL_MD = (DOCS / "docs" / "zh" / "安装说明.md").read_text()
MANUAL_MD = (DOCS / "docs" / "zh" / "使用手册.md").read_text()

# Logo SVG for inline embedding
LOGO_SVG = (DOCS / "docs" / "logo.svg").read_text()
# data: URL so the logo inlines cleanly into the single-file HTML
LOGO_DATA_URI = (
    "data:image/svg+xml;base64," + base64.b64encode(LOGO_SVG.encode("utf-8")).decode("ascii")
)
LOGO_IMG = f'<img src="{LOGO_DATA_URI}" alt="Lodestone · 磁石 · 你的 AI 工程师罗盘" width="540">'

# Replace the leading <img src="docs/logo.svg" ...> in each doc with the
# data-URI version (so each HTML page is self-contained, no external fetch).
def inline_logo(html: str) -> str:
    return re.sub(
        r'<img src="docs/logo\.svg"[^>]*>',
        LOGO_IMG,
        html,
        count=1,
    )


def render(name: str, md_text: str, doc_id: str) -> str:
    h = md(md_text)
    h = fixup(h, doc_id)
    h = inline_logo(h)
    return h


README_HTML = render("README", README_MD, "readme-top")
README_ZH_HTML = render("中文 README", README_ZH_MD, "readme-zh-top")
INSTALL_HTML = render("安装说明", INSTALL_MD, "install-top")
MANUAL_HTML = render("使用手册", MANUAL_MD, "manual-top")


NAV = """
<nav class="site-nav">
  <a href="#readme-top" class="nav-item">📖 README</a>
  <a href="#readme-zh-top" class="nav-item">📘 中文 README</a>
  <a href="#install-top" class="nav-item">📦 安装说明</a>
  <a href="#manual-top" class="nav-item">🛠 使用手册</a>
  <a href="https://github.com/mcgrapeng/Lodestone" class="nav-item nav-external" target="_blank" rel="noopener">⭐ GitHub →</a>
</nav>
"""


CSS = """
:root {
  --bg: #0b0d12;
  --bg-2: #131722;
  --panel: #1a1f2e;
  --panel-2: #232a3d;
  --border: #2d3548;
  --text: #e6e9ef;
  --text-dim: #9ba4b5;
  --accent: #8b5cf6;
  --accent-2: #ec4899;
  --accent-3: #6366f1;
  --good: #10b981;
  --warn: #f59e0b;
  --bad: #ef4444;
  --code-bg: #0a0c12;
  --link: #a78bfa;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
html { scroll-behavior: smooth; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", system-ui, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.7;
  font-size: 16px;
}
.container { max-width: 920px; margin: 0 auto; padding: 32px 24px 80px; }
header.site-header {
  text-align: center;
  padding: 48px 0 32px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 32px;
}
header.site-header img { max-width: 540px; height: auto; }
header.site-header h1 {
  font-size: 36px;
  background: linear-gradient(135deg, var(--accent-3), var(--accent), var(--accent-2));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  margin: 24px 0 8px;
}
header.site-header p {
  color: var(--text-dim);
  font-size: 17px;
  max-width: 600px;
  margin: 0 auto;
  line-height: 1.5;
}
nav.site-nav {
  display: flex;
  gap: 8px;
  justify-content: center;
  flex-wrap: wrap;
  padding: 14px 16px;
  position: sticky;
  top: 0;
  background: rgba(11, 13, 18, 0.94);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  z-index: 100;
  border-bottom: 1px solid var(--border);
  margin-bottom: 48px;
}
nav.site-nav a {
  color: var(--text-dim);
  text-decoration: none;
  padding: 8px 16px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  transition: all 0.2s ease;
}
nav.site-nav a:hover {
  background: var(--panel);
  color: var(--text);
}
nav.site-nav a.nav-external {
  background: linear-gradient(135deg, var(--accent-3), var(--accent));
  color: white;
}
nav.site-nav a.nav-external:hover { opacity: 0.9; }
section.doc {
  padding-top: 48px;
  margin-top: 48px;
  border-top: 1px solid var(--border);
}
section.doc:first-of-type {
  border-top: none;
  margin-top: 0;
  padding-top: 0;
}
h1, h2, h3, h4, h5, h6 {
  color: var(--text);
  font-weight: 700;
  line-height: 1.3;
  margin: 1.8em 0 0.6em;
  scroll-margin-top: 80px;
}
h1 { font-size: 36px; margin-top: 0; }
h2 {
  font-size: 26px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
}
h3 { font-size: 20px; color: var(--accent); }
h4 { font-size: 17px; }
p { margin: 0.8em 0; color: var(--text); }
ul, ol { margin: 0.6em 0 0.6em 1.5em; }
li { margin: 0.3em 0; }
li > p { margin: 0.4em 0; }
strong { color: var(--accent); font-weight: 600; }
em { color: var(--text); font-style: italic; }
code {
  font-family: "SF Mono", "Monaco", "Cascadia Code", "Fira Code", "Consolas", monospace;
  font-size: 0.9em;
  background: var(--code-bg);
  border: 1px solid var(--border);
  padding: 2px 6px;
  border-radius: 4px;
  color: #fbbf24;
}
pre {
  background: var(--code-bg);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 16px;
  margin: 1em 0;
  overflow-x: auto;
}
pre code {
  background: none;
  border: none;
  padding: 0;
  color: var(--text);
  font-size: 13px;
  line-height: 1.5;
}
blockquote {
  border-left: 3px solid var(--accent);
  background: var(--panel);
  margin: 1em 0;
  padding: 12px 16px;
  border-radius: 0 8px 8px 0;
  color: var(--text-dim);
  font-style: italic;
}
blockquote p { margin: 0; }
table {
  border-collapse: collapse;
  width: 100%;
  margin: 1em 0;
  font-size: 14px;
}
th, td {
  text-align: left;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
}
th {
  background: var(--panel);
  font-weight: 600;
  color: var(--accent);
}
tbody tr:hover { background: var(--panel); }
img {
  max-width: 100%;
  height: auto;
  border-radius: 8px;
  margin: 1em 0;
  border: 1px solid var(--border);
}
hr {
  border: none;
  border-top: 1px solid var(--border);
  margin: 2em 0;
}
a { color: var(--link); text-decoration: none; }
a:hover { text-decoration: underline; }
footer.site-footer {
  margin-top: 80px;
  padding: 24px 0;
  border-top: 1px solid var(--border);
  text-align: center;
  color: var(--text-dim);
  font-size: 14px;
}
code.language-bash { color: #a5d6a7; }
"""


def build_html() -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Lodestone · 文档预览</title>
<style>{CSS}</style>
</head>
<body>

<div class="container">

<header class="site-header">
  {LOGO_IMG}
  <h1>Lodestone · 文档预览</h1>
  <p>完整文档嵌入自 README.md / README.zh-CN.md / docs/zh/安装说明.md / docs/zh/使用手册.md。本预览页用 mistune 渲染，挂本地 server 即可访问。</p>
</header>

{NAV}

<section class="doc">
{README_HTML}
</section>

<section class="doc">
{README_ZH_HTML}
</section>

<section class="doc">
{INSTALL_HTML}
</section>

<section class="doc">
{ MANUAL_HTML}
</section>

<footer class="site-footer">
  <p>Lodestone · Apache-2.0 · 渲染时间 {_dt.datetime.now().strftime('%Y-%m-%d %H:%M')}</p>
  <p>Regenerate: <code>python3 scripts/render_preview.py</code> · Logo: <code>docs/logo.svg</code></p>
</footer>

</div>

</body>
</html>
"""


def main():
    html_text = build_html()

    # Output 1: docs/index.html (for GitHub Pages — HTML and assets both live
    # under docs/, so repo-relative src="docs/X" becomes "X")
    ghpages_out = GHPAGES_DIR / "index.html"
    ghpages_text = rewrite_for_ghpages(html_text)
    ghpages_out.write_text(ghpages_text, encoding="utf-8")
    print(f"wrote {ghpages_out}")

    # Output 2: docs/preview/index.html (for local preview server on docs/ root)
    preview_out = PREVIEW_DIR / "index.html"
    preview_text = rewrite_for_preview(html_text)
    preview_out.write_text(preview_text, encoding="utf-8")
    print(f"wrote {preview_out}")


if __name__ == "__main__":
    main()
