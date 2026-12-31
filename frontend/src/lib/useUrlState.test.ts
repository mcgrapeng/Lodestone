import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, renderHook } from '@testing-library/react'

import { useUrlState } from './useUrlState'

afterEach(() => {
  cleanup()
  window.history.replaceState(null, '', '/')
})

describe('useUrlState', () => {
  it('restores every sort the FilterBar offers', () => {
    window.history.replaceState(null, '', '/?tab=search&q=agent&sort=velocity')
    const { result } = renderHook(() => useUrlState())
    expect(result.current[0]).toMatchObject({ tab: 'search', q: 'agent', sort: 'velocity' })
  })

  it('restores every source chip, not just the first four', () => {
    for (const src of ['awesome_lists', 'hackernews_ai', 'other', 'arxiv']) {
      window.history.replaceState(null, '', `/?src=${src}`)
      const { result } = renderHook(() => useUrlState())
      expect(result.current[0].src).toBe(src)
    }
  })

  it('rejects an unknown sort/source and writes state back to the URL', () => {
    window.history.replaceState(null, '', '/?sort=bogus&src=bogus')
    const { result } = renderHook(() => useUrlState())
    expect(result.current[0].sort).toBe('stars')
    expect(result.current[0].src).toBe('all')
    result.current[1]({ sort: 'velocity', src: 'mcp' })
    expect(window.location.search).toContain('sort=velocity')
    expect(window.location.search).toContain('src=mcp')
  })
})
