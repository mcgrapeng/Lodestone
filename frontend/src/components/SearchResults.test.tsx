import { describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach } from 'vitest'

import { SearchResults } from './SearchResults'
import { api } from '../lib/api'
import type { Repo, Snapshot } from '../lib/types'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function repo(over: Partial<Repo> = {}): Repo {
  return {
    name: 'owner/agent-kit',
    url: 'https://github.com/owner/agent-kit',
    desc: 'autonomous agents',
    desc_zh: '自主代理框架',
    stars: 120,
    topics: ['ai-agent'],
    source: 'github',
    ...over,
  }
}

const snapshot: Snapshot = {
  hot_now: [repo()],
  categories: [],
  fetched_at: '2026-12-30T00:00:00',
}

const filters = { query: 'agent', source: 'all' as const, sort: 'stars' as const }

describe('SearchResults server-side search', () => {
  it('shows server hits and total from /api/search', async () => {
    vi.spyOn(api, 'searchRepos').mockResolvedValue({
      repos: [repo({ name: 'server/hit', desc_zh: '服务端命中' })],
      total: 42,
      q: 'agent',
      source: 'pg',
    })
    const view = render(
      <SearchResults snapshot={snapshot} filters={filters} onFiltersChange={() => {}} onOpen={() => {}} />,
    )
    await waitFor(() => expect(view.container.textContent).toContain('server/hit'))
    expect(view.container.textContent).toContain('服务端检索命中 42 个')
  })

  it('falls back to the snapshot pool when /api/search fails', async () => {
    vi.spyOn(api, 'searchRepos').mockRejectedValue(new Error('offline'))
    const view = render(
      <SearchResults snapshot={snapshot} filters={filters} onFiltersChange={() => {}} onOpen={() => {}} />,
    )
    await waitFor(() => expect(view.container.textContent).toContain('全库 1 个仓库中命中'))
    expect(view.container.textContent).toContain('owner/')
  })

  it('reports the server total to the tab badge via onCount', async () => {
    vi.spyOn(api, 'searchRepos').mockResolvedValue({
      repos: [repo({ name: 'only/one' })],
      total: 99,
      q: 'agent',
      source: 'pg',
    })
    const onCount = vi.fn()
    render(
      <SearchResults
        snapshot={snapshot}
        filters={filters}
        onFiltersChange={() => {}}
        onOpen={() => {}}
        onCount={onCount}
      />,
    )
    await waitFor(() => expect(onCount).toHaveBeenCalledWith(99))
  })

  it('falls back to the client count when the server fails', async () => {
    vi.spyOn(api, 'searchRepos').mockRejectedValue(new Error('offline'))
    const onCount = vi.fn()
    render(
      <SearchResults
        snapshot={snapshot}
        filters={filters}
        onFiltersChange={() => {}}
        onOpen={() => {}}
        onCount={onCount}
      />,
    )
    await waitFor(() => expect(onCount).toHaveBeenCalledWith(1))
  })

  it('does not call /api/search for an empty query', () => {
    const spy = vi.spyOn(api, 'searchRepos').mockResolvedValue({ repos: [], total: 0, q: '' })
    render(
      <SearchResults
        snapshot={snapshot}
        filters={{ ...filters, query: '' }}
        onFiltersChange={() => {}}
        onOpen={() => {}}
      />,
    )
    expect(spy).not.toHaveBeenCalled()
  })
})
