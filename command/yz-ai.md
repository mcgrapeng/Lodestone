---
description: 刷一遍最新 AI 项目雷达（GitHub + HuggingFace + MCP Registry + arXiv 多源聚合，27 个用途分类、中文友好仪表盘）
---

使用 yz-ai skill，按其 SKILL.md 的流程执行：先调用宿主模型（OpenCode 自身）做用户意图解析与回显，再按需执行 `radar.py crawl`（约 5-8 分钟爬取+入库）→ `radar.py today`（终端看 Top 15）→ `radar.py web`（一键仪表盘）；5 桶中文介绍由用户在 Settings 里配置的 LLM（Anthropic / OpenAI 兼容 / Ollama）生成。主题/筛选参数：$ARGUMENTS。
