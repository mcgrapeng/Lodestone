import { describe, expect, it } from 'vitest'
import { applyFilters, DEFAULT_FILTERS, matchRepo, sourceOf } from './filters'
import type { Repo } from './types'

const repo = (over: Partial<Repo> = {}): Repo => ({
  name: 'owner/agent-kit',
  url: 'https://github.com/owner/agent-kit',
  desc: 'autonomous agents',
  desc_zh: '自主代理框架',
  stars: 120,
  forks: 5,
  topics: ['ai-agent', 'mcp'],
  pushed: '2026-12-01',
  source: 'github',
  ...over,
})

describe('matchRepo', () => {
  it('matches name, desc, desc_zh and topics case-insensitively', () => {
    const r = repo()
    expect(matchRepo(r, 'AGENT-KIT')).toBe(true)
    expect(matchRepo(r, 'autonomous')).toBe(true)
    expect(matchRepo(r, '自主代理')).toBe(true)
    expect(matchRepo(r, 'MCP')).toBe(true)
    expect(matchRepo(r, 'zzz-nope')).toBe(false)
  })

  it('empty query matches everything', () => {
    expect(matchRepo(repo(), '')).toBe(true)
    expect(matchRepo(repo(), '   ')).toBe(true)
  })
})

describe('sourceOf', () => {
  it('maps each source family', () => {
    expect(sourceOf(repo({ source: 'github_search' }))).toBe('github')
    expect(sourceOf(repo({ source: 'huggingface_models' }))).toBe('huggingface')
    expect(sourceOf(repo({ source: 'mcp_registry' }))).toBe('mcp')
    expect(sourceOf(repo({ source: 'arxiv' }))).toBe('arxiv')
    expect(sourceOf(repo({ source: 'awesome_lists' }))).toBe('awesome_lists')
    expect(sourceOf(repo({ source: 'hackernews_ai' }))).toBe('hackernews_ai')
    expect(sourceOf(repo({ source: '' }))).toBe('github') // URL fallback
  })
})

describe('applyFilters', () => {
  const pool = [
    repo({ name: 'a/hot', stars: 100 }),
    repo({ name: 'b/warm', stars: 300, source: 'huggingface_models', pushed: '2026-01-01' }),
    repo({ name: 'c/cold', stars: 50, desc_zh: '别的', desc: 'other' }),
  ]

  it('sorts by stars desc by default', () => {
    const out = applyFilters(pool, DEFAULT_FILTERS)
    expect(out.map((r) => r.name)).toEqual(['b/warm', 'a/hot', 'c/cold'])
  })

  it('sorts by name and recent, missing-pushed last', () => {
    expect(applyFilters(pool, { ...DEFAULT_FILTERS, sort: 'name' }).map((r) => r.name)).toEqual([
      'a/hot', 'b/warm', 'c/cold',
    ])
    const recent = applyFilters(
      [repo({ name: 'x/no-date', pushed: undefined, updated: undefined }), repo({ name: 'y/dated', pushed: '2026-05-01' })],
      { ...DEFAULT_FILTERS, sort: 'recent' },
    )
    expect(recent.map((r) => r.name)).toEqual(['y/dated', 'x/no-date'])
  })

  it('sorts by velocity percentile then stars', () => {
    const out = applyFilters(
      [
        repo({ name: 'a/slow', stars: 1000, velocity_percentile: 0.1 }),
        repo({ name: 'b/fast', stars: 10, velocity_percentile: 0.9 }),
        repo({ name: 'c/tie-big', stars: 500, velocity_percentile: 0.9 }),
      ],
      { ...DEFAULT_FILTERS, sort: 'velocity' },
    )
    expect(out.map((r) => r.name)).toEqual(['c/tie-big', 'b/fast', 'a/slow'])
  })

  it('filters by source and query together', () => {
    const out = applyFilters(pool, { query: 'agent', source: 'huggingface', sort: 'stars' })
    expect(out.map((r) => r.name)).toEqual(['b/warm'])
  })

  it('does not mutate the input array', () => {
    const before = pool.map((r) => r.name)
    applyFilters(pool, { ...DEFAULT_FILTERS, sort: 'name' })
    expect(pool.map((r) => r.name)).toEqual(before)
  })
})
