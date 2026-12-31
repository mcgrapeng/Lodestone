-- Lodestone: Postgres schema. Idempotent — safe to re-apply.

CREATE TABLE IF NOT EXISTS repos (
  name            TEXT PRIMARY KEY,                       -- 'owner/repo'
  full_name       TEXT NOT NULL,
  url             TEXT NOT NULL,
  description     TEXT,
  desc_zh         TEXT,
  stars           INT  NOT NULL DEFAULT 0,
  forks           INT  NOT NULL DEFAULT 0,
  lang            TEXT,
  topics          TEXT[] NOT NULL DEFAULT '{}',
  best_category   TEXT,                                   -- primary category id, NULL for top_5k+ only
  pushed_at       DATE,
  updated_at      DATE,
  is_ai_relevant  BOOLEAN NOT NULL DEFAULT FALSE,
  trending       BOOLEAN NOT NULL DEFAULT FALSE,           -- true iff repo appears on github.com/trending today
  first_seen_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_seen_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_repos_stars  ON repos(stars DESC)   WHERE is_ai_relevant;
CREATE INDEX IF NOT EXISTS idx_repos_pushed ON repos(pushed_at DESC) WHERE is_ai_relevant;
CREATE INDEX IF NOT EXISTS idx_repos_topics ON repos USING GIN(topics);

-- ponytail: incremental schema migrations — ALTER is idempotent so re-running ensure_schema() is safe.
ALTER TABLE repos ADD COLUMN IF NOT EXISTS trending BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE repos ADD COLUMN IF NOT EXISTS stars_today INT;  -- github.com/trending scrape: stars gained in last 24h
CREATE INDEX IF NOT EXISTS idx_repos_trending ON repos(trending) WHERE trending;
CREATE INDEX IF NOT EXISTS idx_repos_stars_today ON repos(stars_today DESC) WHERE stars_today IS NOT NULL;

-- ponytail: 2026-08 — comprehensive Chinese descriptions + traceability.
-- readme_zh = translated README first paragraphs; readme_zh_source = provenance
-- (GitHub raw URL + fetch timestamp + translator); readme_zh_at = last translation time.
ALTER TABLE repos ADD COLUMN IF NOT EXISTS readme_zh TEXT;
ALTER TABLE repos ADD COLUMN IF NOT EXISTS readme_zh_source TEXT;
ALTER TABLE repos ADD COLUMN IF NOT EXISTS readme_zh_at TIMESTAMPTZ;

-- ponytail: 2026-09 — SKILL.md 探测 + 结构化中文摘要。
-- is_skill = 仓库根或子目录含 SKILL.md / skill.md / SKILL.yaml（前端据此门控安装）。
-- summary_sections_json = README 拆分的中文 5 桶（无 LLM 也可用）:
--   {intro, can_do, problem, competitive, when_to_use}
--   intro / can_do / problem 来自 README heading 关键词分类翻译.
--   competitive = 同类竞品列表（来自快照同 topic 仓库匹配）.
--   when_to_use = 决策建议.
-- analysis_5d_json = LLM 生成的同 schema 5 桶（含 alternatives 带 pros/cons）.
-- 前端 detail drawer 优先读 analysis_5d_json，回退 summary_sections_json.
ALTER TABLE repos ADD COLUMN IF NOT EXISTS is_skill BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE repos ADD COLUMN IF NOT EXISTS summary_sections_json JSONB;
ALTER TABLE repos ADD COLUMN IF NOT EXISTS analysis_5d_json JSONB;

CREATE TABLE IF NOT EXISTS repo_categories (
  repo_name    TEXT NOT NULL REFERENCES repos(name) ON DELETE CASCADE,
  category_id  TEXT NOT NULL,
  PRIMARY KEY (repo_name, category_id)
);

-- ponytail: append-only stars snapshot — one row per (repo, crawl)
CREATE TABLE IF NOT EXISTS repo_stars_history (
  repo_name    TEXT NOT NULL REFERENCES repos(name) ON DELETE CASCADE,
  snapshot_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  stars        INT  NOT NULL,
  PRIMARY KEY (repo_name, snapshot_at)
);
CREATE INDEX IF NOT EXISTS idx_stars_history_recent
  ON repo_stars_history(snapshot_at DESC, repo_name);

CREATE TABLE IF NOT EXISTS crawl_log (
  id            SERIAL PRIMARY KEY,
  started_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  finished_at   TIMESTAMPTZ,
  repos_seen    INT,
  repos_added   INT,
  repos_updated INT,
  queries_failed INT DEFAULT 0    -- GitHub queries that errored/timed out this run (data-quality signal)
);

ALTER TABLE crawl_log ADD COLUMN IF NOT EXISTS queries_failed INT DEFAULT 0;

-- ─────────────────────────────────────────
-- 2026-09 数据修复迁移(幂等;ensure_schema 每次 crawl 前重放,无重复时零效果)

-- P2:合并大小写变体行 — GitHub 仓库改名/大小写归一后,同一仓库会出现
-- owner/Repo 与 owner/repo 两行(应用层合并键已统一小写,此处清历史存量)。
-- 每组保留 stars 最大(平星标比 last_seen_at,再比 name 保证确定性);
-- 子表行随 ON DELETE CASCADE 级联删除,分类关联下次 crawl 重建。
DELETE FROM repos a
USING repos b
WHERE a.name <> b.name
  AND lower(a.name) = lower(b.name)
  AND (a.stars, a.last_seen_at, a.name) < (b.stars, b.last_seen_at, b.name);

-- P3:stars 快照按天去重 — (repo, snapshot_at) 秒级主键使同日多次 crawl 产生
-- 多行;先保每天最新一行,再把 snapshot_at 归一到当天零点(query_gain 语义不变)。
DELETE FROM repo_stars_history a
USING repo_stars_history b
WHERE a.repo_name = b.repo_name
  AND date_trunc('day', a.snapshot_at) = date_trunc('day', b.snapshot_at)
  AND a.snapshot_at < b.snapshot_at;
UPDATE repo_stars_history
SET snapshot_at = date_trunc('day', snapshot_at)
WHERE snapshot_at <> date_trunc('day', snapshot_at);

-- ─────────────────────────────────────────
-- 2026-12: full-text search for /api/search.
--
-- A generated column cannot reference `topics` (array_to_string is STABLE, and
-- PostgreSQL requires IMMUTABLE in generation expressions), so the tsvector is
-- maintained by a BEFORE trigger instead. `simple` is the config on purpose:
-- it needs no dictionary files and keeps Chinese terms as single tokens; the
-- query layer ALSO runs ILIKE, because `simple` does not segment Chinese
-- substrings (verified on PG16).
ALTER TABLE repos ADD COLUMN IF NOT EXISTS search_tsv tsvector;

-- 2026-12: per-repo provenance ("gh_graphql" | "github_trending" | "huggingface_models_trending"
-- | "mcp_registry" | "arxiv" | "awesome_lists" | "hackernews_ai"). The frontend's sourceOf()
-- could only guess from the URL before this column existed, so MCP / Awesome / HN rows were
-- misclassified as GitHub in PG mode. NULL on pre-existing rows → sourceOf() URL fallback.
ALTER TABLE repos ADD COLUMN IF NOT EXISTS source TEXT;
CREATE INDEX IF NOT EXISTS idx_repos_source ON repos(source);

CREATE OR REPLACE FUNCTION lodestone_search_tsv(
  p_name text, p_description text, p_desc_zh text, p_topics text[]
) RETURNS tsvector LANGUAGE sql IMMUTABLE AS $$
  SELECT setweight(to_tsvector('simple', coalesce(p_name, '')), 'A')
      || setweight(to_tsvector('simple', coalesce(p_description, '')), 'B')
      || setweight(to_tsvector('simple', coalesce(p_desc_zh, '')), 'B')
      || setweight(to_tsvector('simple', coalesce(array_to_string(p_topics, ' '), '')), 'C')
$$;

CREATE OR REPLACE FUNCTION lodestone_search_tsv_trigger() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.search_tsv := lodestone_search_tsv(NEW.name, NEW.description, NEW.desc_zh, NEW.topics);
  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS trg_lodestone_search_tsv ON repos;
CREATE TRIGGER trg_lodestone_search_tsv
  BEFORE INSERT OR UPDATE OF name, description, desc_zh, topics ON repos
  FOR EACH ROW EXECUTE FUNCTION lodestone_search_tsv_trigger();

CREATE INDEX IF NOT EXISTS idx_repos_search_tsv ON repos USING GIN(search_tsv);

-- backfill rows written before the trigger existed (idempotent)
UPDATE repos
SET search_tsv = lodestone_search_tsv(name, description, desc_zh, topics)
WHERE search_tsv IS NULL;
