<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme-header-dark.svg">
    <img src="docs/readme-header-light.svg" alt="Lodestone. Your compass for AI tooling." width="640">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/mcgrapeng/Lodestone/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/mcgrapeng/Lodestone/ci.yml?branch=master&style=for-the-badge&labelColor=0B0E13&color=2EA043"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3A78FF?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0E13">
  <img alt="Node 22+" src="https://img.shields.io/badge/node-22%2B-5FA04E?style=for-the-badge&logo=nodedotjs&logoColor=white&labelColor=0B0E13">
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/github/license/mcgrapeng/Lodestone?style=for-the-badge&labelColor=0B0E13&color=0E9FD8"></a>
</p>

<p align="center"><b>English</b> · <a href="README.zh-CN.md">中文（简体）</a> · <a href="https://mcgrapeng.github.io/Lodestone/">Docs site</a></p>

# Lodestone

**A self-hosted radar that tells you which AI repos, models and skills are worth your next five minutes — and why.**

It reads seven sources, sorts them into 27 categories, and installs skill-ready repos into Claude Code, Codex, opencode or EasyCode in one click. No SaaS, no account, no telemetry. It listens on `127.0.0.1`, stores its data in Postgres (or a JSON file), and starts with one command.

[Install](#install) · [Quick start](#quick-start) · [Screens](#screens) · [The idea](#the-idea) · [What it does](#what-it-does) · [How it compares](#how-it-compares) · [Security](#security) · [Architecture](#architecture) · [Deploy](#deploy) · [Development](#development) · [Contributing](#contributing)

<p align="center">
  <img src="docs/screenshots/dashboard-hot.png" width="800" alt="The Hot view: aggregated repos, four stat cards, a card wall with installed and trending badges, sorted by stars.">
</p>

> **Optional LLM analysis sends repo names, descriptions and README excerpts to the model you configure**, and that endpoint may be a public API. Without a model configured, Lodestone is a plain local dashboard.

## Install

Requirements: Python 3.10+ (on 3.10 install the `tomli` backport, which `requirements.txt` pins conditionally), Node 22+ for the frontend build, git, and the `gh` CLI signed in (`gh auth login`). macOS or Linux.

```bash
git clone https://github.com/mcgrapeng/Lodestone.git ~/lodestone
cd ~/lodestone
python3 -m pip install -r requirements.txt          # pg8000 (+ tomli on 3.10)
(cd frontend && npm install --no-audit --no-fund && npm run build)  # React 19 + Vite 6 UI
cp .env.example .env                                 # optional: fill in what you use
./radar.py crawl                                     # ~3–5 min: fetch, filter, store
./radar.py web                                       # serve on 127.0.0.1:8765 + open browser
```

`radar.py web` serves the prebuilt `frontend/dist`; if you skip `npm run build`, the API still runs but the browser gets a 503 pointing at the build command.

Want the `/yz-ai` slash command in Claude Code, Codex, opencode or EasyCode?

```bash
./install.sh install     # symlink this repo into each CLI's skills directory
./install.sh status      # verify
```

## Quick start

```bash
./radar.py crawl                       # pull all 7 sources into Postgres (JSON fallback)
./radar.py today                       # terminal: top 15 + category overview
./radar.py summarize                   # 5-bucket LLM analysis (needs a provider in Settings)
./radar.py web                         # dashboard at http://127.0.0.1:8765
```

The first crawl creates the database and schema automatically. Skip Postgres entirely and Lodestone falls back to `data/latest.json` (set `AI_RADAR_NO_PG=1` to force JSON-only mode).

Every CLI subcommand:

| Command | What it does |
|---|---|
| `radar.py crawl` | Fetch all sources, probe `SKILL.md`, cache READMEs, upsert into Postgres/JSON. Add `--with-llm` to run analysis, `--notify` to push a digest |
| `radar.py serve [port]` | JSON API + static hosting of `frontend/dist` (default 8765; also honors `RADAR_PORT`) |
| `radar.py web [port]` | Start `serve` in the background if needed, then open the browser |
| `radar.py today` | Print top 15 and category counts |
| `radar.py summarize [--force]` | 5-bucket LLM analysis of stored repos (`--force` ignores cache) |
| `radar.py restart [port]` | Restart the server on that port |
| `radar.py notify [--top N]` | Push the top picks to Apprise URLs or a webhook |
| `radar.py mcp` | Read-only MCP stdio server |
| `radar.py skills verify` | Check installed skills against `data/skills-lock.json` (exit 1 on drift) |
| `radar.py audit` | Data-quality audit: dedupe, finance blocklist residue, source mix |

### MCP (optional)

Lodestone can expose its data to any MCP client as a read-only stdio server:

```bash
python3 -m pip install mcp               # the MCP Python SDK (pyproject extra: .[mcp])
./radar.py mcp                           # stdio: search_repos / get_snapshot / list_local
```

Point your MCP client at `python3 radar.py mcp` (from the repo root). All three tools are read-only — no crawl, no install. `mcp` is the dependency from `modelcontextprotocol/python-sdk`; Lodestone is not published on PyPI, so install the SDK directly.

The CLI is also reachable as `python3 -m radar_pkg <command>` once the repo root is on `PYTHONPATH`.

## Screens

### Hot — the default view

Every crawled repo, split across 27 categories. **Installed** (it is on your machine) and **Trending** (new today) badges tell you what to act on — the screenshot at the top of this page is this view.

### Trending — 24h star gain

Pulled from GitHub Trending and ordered by 24-hour star delta, with a **Trending** label when a repo appears in several sources.

<p>
  <img src="docs/screenshots/dashboard-trending.png" width="800" alt="Trending view: cards ordered by 24h star delta.">
</p>

### Categories — 27 purpose buckets

A sidebar of all 27 categories sorted by repo count; the card wall on the right, filterable by source.

<p>
  <img src="docs/screenshots/dashboard-cats.png" width="800" alt="Categories view: sidebar of categories, card wall for the selected one.">
</p>

### Stats — ecosystem distribution

Languages and topics across the whole dataset.

<p>
  <img src="docs/screenshots/dashboard-stats.png" width="800" alt="Stats view: language and topic distribution.">
</p>

### Local — what is already on your machine

Scans the skills directories of every supported CLI, matches them back to the radar, and flags what can be upgraded.

<p>
  <img src="docs/screenshots/dashboard-local.png" width="800" alt="Local tab: installed skills, commands and plugins across CLIs.">
</p>

## The idea

GitHub Trending gives you 25 repos a day and forgets them. The HuggingFace front page does not push new models. The MCP registry is raw JSON. arXiv publishes 100+ papers a day. Watching all of that means opening a dozen tabs and manually filtering for "AI".

Lodestone does the filtering once, per day, and leaves it on a dashboard:

- **Seven sources, one list**: GitHub (GraphQL search + Trending), HuggingFace Spaces, HuggingFace Models, the official MCP Registry, arXiv, curated awesome-lists and HackerNews.
- **27 purpose buckets**, from AI Agents to Doc Parsing, so you can look only at the lane you care about.
- **Star velocity and a 24h gain board** from Postgres snapshots, not just absolute star counts.
- **Chinese-first cards**: one-line summary, structured sections, and an optional five-bucket decision summary (what it is, what it solves, alternatives, pros/cons, when to pick it).
- **One-click skill install**: repos that ship a `SKILL.md` are flagged and can be cloned into Claude Code, Codex, opencode or EasyCode.

## What it does

| Capability | How |
|---|---|
| 7-source crawl | GitHub GraphQL (~420 queries batched: 202 category + 220 pool + 5 new-star) + Trending + HF Spaces + HF Models + MCP registry + arXiv + awesome lists + HackerNews; any one source failing does not stop the rest |
| 4-engine fetch ladder | `httpx` → `cloudscraper` → `playwright_stealth` → `jina`; each result passes a quality gate (length, bot-check markers, page structure) before escalation. Day to day only `httpx` runs |
| AI filter | Topic and description matching, plus a finance/news blocklist to keep non-AI repos out |
| Postgres + JSON | Snapshots and 24h star deltas in Postgres; `data/latest.json` as a zero-config fallback |
| Search | `GET /api/search` runs Postgres full-text ranking plus substring matching (works for Chinese) |
| 5-bucket analysis | Optional, via Anthropic / OpenAI-compatible / Ollama configured in Settings; cached and incremental |
| Skill install | Probes for `SKILL.md` at crawl time; installs by git clone and symlink; detects what is installed per CLI; `skills verify` checks the lockfile for drift |
| Feeds | `GET /feed.xml` (Atom) and `/feed.json` (JSON Feed 1.1) from the same snapshot — plug into any RSS reader, Feishu RSS bot or ntfy |
| Digest push | `radar.py notify` or `radar.py crawl --notify`; Apprise URLs (Telegram / Discord / ntfy / email) with a plain webhook fallback |
| Read-only MCP server | `radar.py mcp` speaks MCP over stdio: `search_repos`, `get_snapshot`, `list_local`; needs `pip install mcp` |

### API endpoints

All routes are matched on the path only (query strings are ignored for routing); unknown `/api/*` routes return JSON 404, and a known route called with the wrong method returns 405 with an `Allow` header. `HEAD` mirrors `GET` without a body; `OPTIONS` lists the allowed methods.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/health` | `{ok, version, port, pid, uptime_seconds, db}` |
| GET | `/api/data` | `{hot_now, categories, fetched_at, sources, …}` (ETag-aware) |
| GET | `/api/search?q=&limit=&offset=` | full-text + substring matches |
| GET | `/api/gain?min_delta=&page=&size=` | 24h star-gain board |
| GET | `/api/stats` | language/topic distribution |
| GET | `/api/repo/<owner/repo>/history?days=90` | daily star snapshots |
| GET | `/api/local` · `/api/install/status` · `/api/crawl/progress` | local inventory + async job status |
| GET | `/api/settings` · `/api/llm/status` | LLM settings + analysis progress |
| GET | `/feed.xml` · `/feed.json` | Atom / JSON Feed |
| POST | `/api/crawl` · `/api/llm/summarize` · `/api/llm/cancel` | background jobs (409 when already running) |
| POST | `/api/install` · `/api/update` · `/api/uninstall` | skill lifecycle (GitHub URLs only) |
| POST | `/api/install_to_target` · `/api/uninstall_from_target` | per-CLI install switches |
| POST | `/api/upgrade` · `/api/upgrade-all` | upgrade installed skills |
| POST | `/api/settings` · `/api/llm/test` | persist whitelisted settings / probe a provider |
| POST | `/api/restart` | restart the server on its current port |

## How it compares

| | **Lodestone** | [agents-radar](https://github.com/duanyytop/agents-radar) | [discovery-one](https://github.com/bruceyan1028/discovery-one) | [TrendRadar](https://github.com/sansan0/TrendRadar) |
|---|---|---|---|---|
| Shape | Local dashboard + skill | Scheduled digest generator | AI intel workbench | Hot-topic monitor |
| Self-hosted with a live UI | ✅ | Static Pages site | ✅ | ✅ |
| GitHub star velocity / 24h gains | ✅ | ❌ | ❌ | ❌ |
| HuggingFace + MCP registry + arXiv | ✅ | partial (HF + arXiv) | partial (arXiv + GitHub) | ❌ |
| SKILL.md detection and one-click install | ✅ | ❌ | ❌ | ❌ |
| License | Apache-2.0 | MIT | MIT | GPL-3.0 |

Comparison reflects the READMEs and licenses of each project as of January 2027.

## Security

- **Loopback by default.** `radar.py serve` binds `127.0.0.1`. To listen elsewhere set `RADAR_HOST=0.0.0.0`, which requires `RADAR_TOKEN` and a bearer header on every `/api/*` request — the server refuses to start non-loopback without it.
- **Browser auth on non-loopback.** Open `http://<host>:8765/?token=<RADAR_TOKEN>` once: the frontend stores the token, strips it from the URL, and sends `Authorization: Bearer` on every API call.
- **Cross-origin POSTs are rejected** unless the Origin is loopback (or listed in `RADAR_ALLOWED_ORIGINS`), so another site cannot drive-by trigger installs.
- **Install is GitHub-only.** `/api/install` accepts `https://github.com/<owner>/<repo>` matching the requested name and nothing else; the server never shells out to git with arbitrary URLs.
- **Bounded request bodies.** POST bodies over 1 MiB and malformed JSON are rejected with 400.
- **No telemetry, no accounts.** Everything lives in your `data/` directory and your Postgres.
- **Optional LLM calls** go only to the provider you configure; repo text is the payload.

## Architecture

```
sources/         7 fetchers (GitHub GraphQL + Trending, HF Spaces/Models, MCP, arXiv, awesome, HN)
scrapers/        4-engine tiered fetch ladder, config-driven allowlist
radar_pkg/       core crawl, match, detect, install, LLM analysis, feed, notify, MCP, serve
db/              Postgres schema + pg8000 adapter, JSON fallback
frontend/        React 19 + Vite 6 + Tailwind v4 dashboard (6 tabs: hot, trending, categories, local, stats, search)
radar.py         CLI facade: crawl | serve | web | today | summarize | restart | mcp | skills | notify | audit
data/            runtime snapshots, caches, settings (gitignored; seed files are tracked)
```

The flow: `crawl` fans out to the seven sources → AI filter and dedupe → `SKILL.md` probe → README cache → upsert into Postgres (or JSON) → `/api/data`, `/api/search`, `/api/gain` serve the snapshot → the dashboard renders it. Every fetch goes through the engine ladder in `config.toml [orchestrator].priority`, which is the only allowlist.

## Deploy

**Docker (single image, one port).** The image builds the frontend and serves it from the same Python process on `:8765`.

```bash
cp .env.example .env          # set RADAR_TOKEN and GH_TOKEN
docker compose up -d --build  # postgres + lodestone (+ a daily crawler service)
open http://127.0.0.1:8765    # if you bind externally, use ?token=$RADAR_TOKEN once
```

Non-loopback binds always need `RADAR_TOKEN` — `serve.py` refuses to start without it. The `crawler` service runs `radar.py crawl --notify` once a day; kick an immediate refresh with `docker compose run --rm crawler python3 radar.py crawl`.

**Bare metal / systemd.** Set `RADAR_HOST=0.0.0.0`, `RADAR_TOKEN`, `PGHOST…` in `.env` and run `python3 radar.py serve 8765` under your supervisor (put nginx/caddy in front for TLS, and add the public origin to `RADAR_ALLOWED_ORIGINS`).

Chinese deployment walkthrough: [`docs/zh/安装说明.md`](docs/zh/安装说明.md) and [`docs/zh/使用手册.md`](docs/zh/使用手册.md).

## Development

```bash
ruff check .                            # Python lint (E/F rules)
pyright                                 # Python type check (0 errors gate)
python3 -m pytest -q                    # backend tests (Postgres-backed tests skip without PG)
cd frontend && npm test                 # Vitest + Testing Library
cd frontend && npm run typecheck        # TypeScript
cd frontend && npm run build            # production bundle into frontend/dist
cd frontend && npm run dev              # Python API + Vite with hot reload on :5174
```

For Postgres-backed tests locally, point `PGHOST/PGPORT/PGUSER/PGPASSWORD` at a running Postgres (CI uses port 5432; a local instance may use another).

Layout: `radar_pkg/` holds the domain logic; `sources/` holds fetchers; `scrapers/` holds fetch engines; `tests/` holds the pytest suite. Chinese manuals live in [`docs/zh/`](docs/zh/): [安装说明](docs/zh/安装说明.md) and [使用手册](docs/zh/使用手册.md). The docs site is rendered from these files by `scripts/render_preview.py` into `docs/index.html`.

## Contributing

Issues and PRs welcome. Keep changes small, add a test where behavior changes, and run `ruff check .` + `pyright` + `pytest` + `npm test` + `npm run typecheck` before opening a PR.

## License

Apache-2.0 — see [LICENSE](LICENSE). The logo mark and wordmark outlines are part of this project; the wordmark is set in Space Grotesk (SIL Open Font License 1.1).
