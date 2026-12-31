<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme-header-dark.svg">
    <img src="docs/readme-header-light.svg" alt="Lodestone. 你的 AI 工具罗盘。" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/mcgrapeng/Lodestone/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/mcgrapeng/Lodestone/ci.yml?branch=master&style=for-the-badge&labelColor=0B0E13&color=2EA043"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3A78FF?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0E13">
  <img alt="Node 18+" src="https://img.shields.io/badge/node-18%2B-5FA04E?style=for-the-badge&logo=nodedotjs&logoColor=white&labelColor=0B0E13">
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/github/license/mcgrapeng/Lodestone?style=for-the-badge&labelColor=0B0E13&color=0E9FD8"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>中文（简体）</b></p>

# Lodestone · 磁石

**每天 5 分钟，给 AI 工程师一份"现在值得关注"清单。**

七个数据源汇成一张中文友好仪表盘，按 27 个用途分类，并把带 `SKILL.md` 的仓库一键装进 Claude Code、Codex、opencode。没有 SaaS、没有账号、没有遥测。它跑在 `127.0.0.1`，数据进 Postgres（或 JSON 文件），一条命令启动。

[安装](#安装) · [快速上手](#快速上手) · [界面](#界面) · [它要解决的问题](#它要解决的问题) · [功能](#功能) · [横向对比](#横向对比) · [安全](#安全) · [架构](#架构) · [开发](#开发) · [参与贡献](#参与贡献)

<p align="center">
  <img src="docs/screenshots/dashboard-hot.png" width="800" alt="热门视图：1,195 个仓库聚合，四张统计卡，卡片墙带已装与 Trending 徽标。">
</p>

> **可选的 LLM 分析会把仓库名、描述与 README 片段发给你配置的模型**，那个端点可能是公网 API。不配模型时，Lodestone 就是一张纯本地仪表盘。

## 安装

需要 Python 3.10+、Node 18+、git、已登录的 `gh` CLI（`gh auth login`）。macOS 或 Linux。

```bash
git clone https://github.com/mcgrapeng/Lodestone.git ~/lodestone
cd ~/lodestone
python3 -m pip install -r requirements.txt        # 只有 pg8000，用于 Postgres 模式
(cd frontend && npm install --no-audit --no-fund)  # React 19 + Vite 6 前端
cp .env.example .env                               # 可选：填你要用的变量
./radar.py crawl                                   # 约 3–5 分钟：抓取、过滤、入库
./radar.py web                                     # 起在 127.0.0.1:8765 并打开浏览器
```

想要 Claude Code / Codex / opencode / EasyCode 里的 `/yz-ai` 斜杠命令？

```bash
./install.sh install     # 把本仓库软链接进各 CLI 的 skills 目录
./install.sh status      # 验证
```

## 快速上手

```bash
./radar.py crawl                       # 抓齐 7 个源写入 Postgres（无 PG 回退 JSON）
./radar.py today                       # 终端：Top 15 + 分类概览
./radar.py summarize                   # 5 桶 LLM 分析（需在 Settings 配好 provider）
./radar.py web                         # 仪表盘 http://127.0.0.1:8765
```

首次 crawl 会自动建库建表。完全不用 Postgres 也行，会回退到 `data/latest.json`。

### MCP（可选）

Lodestone 可以把自己暴露给任意 MCP 客户端（只读 stdio 服务）：

```bash
python3 -m pip install 'lodestone[mcp]'   # 或：pip install mcp
./radar.py mcp                            # stdio：search_repos / get_snapshot / list_local
```

在 MCP 客户端里把命令指向 `python3 radar.py mcp`（仓库根目录执行）。三个工具都是只读的 —— 不抓取、不安装。

## 界面

### 热门 · 默认视图

所有已抓取仓库按 27 个分类分流。**已装**（本机有）和 **Trending**（今日新增）徽标告诉你哪些值得动手 —— 页面顶部那张截图就是这个视图。

### 趋势 · 24 小时星增

从 GitHub Trending 拉取并按 24 小时星增量排序；在多个来源同时登榜的仓库带 **Trending** 标签。

<p>
  <img src="docs/screenshots/dashboard-trending.png" width="800" alt="趋势视图：14 张卡片按 24h 星增排序。">
</p>

### 分类 · 27 个用途桶

左侧按仓库数排好全部 27 个分类，右侧是当前分类的卡片墙，可按来源过滤。

<p>
  <img src="docs/screenshots/dashboard-cats.png" width="800" alt="分类视图：左侧分类栏，右侧卡片墙。">
</p>

### 统计 · 生态分布

全量数据的语言与主题分布。

<p>
  <img src="docs/screenshots/dashboard-stats.png" width="800" alt="统计视图：语言与主题分布。">
</p>

### 本机 · 你机器上已经装了什么

扫描各 CLI 的 skills 目录，匹配回雷达数据，并标出哪些能升级。

<p>
  <img src="docs/screenshots/dashboard-local.png" width="800" alt="本机标签页：各 CLI 已装的 skills、commands 与 plugins。">
</p>

## 它要解决的问题

GitHub Trending 每天给 25 个仓库然后忘记它们。HuggingFace 首页不主动推新模型。MCP 注册表是原始 JSON。arXiv 一天 100+ 篇论文。盯住这些要么开十几个标签页，要么手动过滤"哪些是 AI"。

Lodestone 每天替你过滤一次，把结果留在仪表盘上：

- **七个源，一张清单**：GitHub（GraphQL 搜索 + Trending）、HuggingFace Models 与 Spaces、官方 MCP Registry、arXiv、精选 awesome 列表、HackerNews。
- **27 个用途桶**，从 AI Agent 到 Doc Parsing，只看你在意的赛道。
- **星速与 24h 星增榜**：来自 Postgres 快照，而不只是绝对星数。
- **中文优先的卡片**：一句话摘要、结构化段落，以及可选的 5 桶决策摘要（是什么、解决什么、同类、优缺点、何时选）。
- **一键装 skill**：带 `SKILL.md` 的仓库会被标出，可克隆进 Claude Code、Codex、opencode 或 EasyCode。

## 功能

| 能力 | 怎么实现 |
|---|---|
| 7 源抓取 | GitHub GraphQL（204 条查询批量）+ HF ×2 + MCP 注册表 + arXiv + awesome 列表 + HackerNews；任一源失败不影响其余 |
| 4 引擎取页阶梯 | `httpx` → `cloudscraper` → `playwright_stealth` → `jina`，每级结果过质量门才升级。日常只有 `httpx` 在跑 |
| AI 过滤 | topic 与描述匹配，外加金融/新闻屏蔽，把非 AI 仓库挡在外面 |
| Postgres + JSON | 快照与 24h 星增进 Postgres；`data/latest.json` 是零配置回退 |
| 5 桶分析 | 可选，走 Settings 里配的 Anthropic / OpenAI 兼容 / Ollama；有缓存、增量跑 |
| Skill 安装 | 抓取时探测 `SKILL.md`；git clone + symlink 安装；能识别各 CLI 目标已装状态 |
| Feed 订阅 | `GET /feed.xml`（Atom）与 `/feed.json`（JSON Feed 1.1），同一份快照，可直接接 RSS 阅读器 / 飞书 RSS 机器人 / ntfy |
| 主动推送 | `radar.py notify` 或 `radar.py crawl --notify`；支持 Apprise URL（Telegram / Discord / ntfy / 邮件），无依赖时回落到普通 webhook |
| 只读 MCP 服务 | `radar.py mcp` 走 stdio 提供 `search_repos` / `get_snapshot` / `list_local`；需先 `pip install 'lodestone[mcp]'` |

## 横向对比

| | **Lodestone** | [agents-radar](https://github.com/duanyytop/agents-radar) | [discovery-one](https://github.com/bruceyan1028/discovery-one) | [TrendRadar](https://github.com/sansan0/TrendRadar) |
|---|---|---|---|---|
| 形态 | 本地仪表盘 + skill | 定时日报生成器 | AI 情报工作台 | 热点监控 |
| 自托管且带界面 | ✅ | ❌（Markdown/Pages） | ✅ | ✅ |
| GitHub 星速 / 24h 星增 | ✅ | ❌ | ❌ | ❌ |
| HuggingFace + MCP 注册表 + arXiv | ✅ | 部分 | 部分 | ❌ |
| SKILL.md 探测与一键安装 | ✅ | ❌ | ❌ | ❌ |
| 许可 | Apache-2.0 | MIT | MIT | GPL-3.0 |

## 安全

- **默认只听本机。** `radar.py serve` 绑 `127.0.0.1`。要监听外部需设 `RADAR_HOST=0.0.0.0`，此时必须设 `RADAR_TOKEN`，且每个 `/api/*` 请求都要带 bearer 头 —— 非 loopback 且没配 token 时服务器拒绝启动。
- **安装只认 GitHub。** `/api/install` 只接受 `https://github.com/<owner>/<repo>`，服务器不会拿任意 URL 去跑 git。
- **无遥测、无账号。** 一切都在你的 `data/` 目录和你的 Postgres 里。
- **可选的 LLM 调用** 只发给你配置的那家 provider，载荷是仓库文本。

## 架构

```
sources/         7 个抓取器（GitHub、HF models/spaces、MCP、arXiv、awesome、HN）
scrapers/        4 引擎分级取页阶梯，配置驱动的白名单
radar_pkg/       核心 crawl、match、detect、install、LLM 分析、serve
db/              Postgres schema + pg8000 适配，JSON 回退
frontend/        React 19 + Vite 6 + Tailwind v4 仪表盘（6 个标签页：热门 / 趋势 / 分类 / 本机 / 统计 / 搜索）
radar.py         CLI 门面：crawl | serve | web | today | summarize | restart | mcp
```

数据流：`crawl` 扇出到七个源 → AI 过滤与去重 → `SKILL.md` 探测 → README 缓存 → upsert 进 Postgres（或 JSON）→ `/api/data`、`/api/search`、`/api/gain` 提供快照 → 前端渲染。所有抓取都走 `config.toml [orchestrator].priority` 的引擎阶梯，那是唯一白名单。

## 部署

**Docker（单镜像、单端口）。** 镜像内构建前端，由同一个 Python 进程托管在 `:8765`。

```bash
cp .env.example .env          # 设置 RADAR_TOKEN 与 GH_TOKEN
docker compose up -d --build  # postgres + lodestone（另带一个每日 crawler 服务）
open http://127.0.0.1:8765    # 请求需带 Authorization: Bearer $RADAR_TOKEN
```

非 loopback 绑定必须设 `RADAR_TOKEN`，否则 `serve.py` 拒绝启动。`crawler` 服务每天跑一次
`radar.py crawl --notify`；想立刻刷新：`docker compose run --rm crawler python3 radar.py crawl`。

**uv（不用容器）。**

```bash
uv pip install -r requirements.txt   # 或 python3 -m pip install -r requirements.txt
```

**裸机 / systemd。** `.env` 里设 `RADAR_HOST=0.0.0.0`、`RADAR_TOKEN`、`PGHOST…`，
用 supervisor 跑 `python3 radar.py serve 8765`。

## 开发

```bash
python3 -m pytest -q                 # 后端测试（无 PG 时 PG 相关用例自动跳过）
(cd frontend && npm run typecheck)   # TypeScript
(cd frontend && npm run build)       # 生产构建
cd frontend && npm run dev           # Vite + 代理 API，:5174
```

目录：`radar_pkg/` 放领域逻辑；`sources/` 放抓取器；`scrapers/` 放取页引擎；`tests/` 是 pytest 套件。中文手册在 [`docs/zh/`](docs/zh/)：[安装说明](docs/zh/安装说明.md) 与 [使用手册](docs/zh/使用手册.md)。

## 参与贡献

欢迎 issue 与 PR。改动保持小而聚焦，行为变化带上测试，开 PR 前跑 `pytest` + `npm run typecheck`。

## 许可

Apache-2.0 —— 见 [LICENSE](LICENSE)。
