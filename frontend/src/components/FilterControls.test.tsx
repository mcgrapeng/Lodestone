import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import axe from 'axe-core'

import { FilterBar } from './FilterBar'
import { SearchBar } from './SearchBar'
import { DEFAULT_FILTERS } from '../lib/filters'

afterEach(cleanup)

describe('FilterBar accessibility', () => {
  it('marks the active sort/source chips with aria-pressed', () => {
    const onChange = vi.fn()
    render(<FilterBar filters={{ ...DEFAULT_FILTERS, sort: 'stars', source: 'github' }} onChange={onChange} />)
    expect(screen.getByRole('button', { name: '最多 Star' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: '星速' }).getAttribute('aria-pressed')).toBe('false')
    expect(screen.getByRole('button', { name: 'GitHub' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: '全部来源' }).getAttribute('aria-pressed')).toBe('false')
  })

  it('reports the clicked sort/source', () => {
    const onChange = vi.fn()
    render(<FilterBar filters={DEFAULT_FILTERS} onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: '最近更新' }))
    expect(onChange).toHaveBeenCalledWith({ sort: 'recent' })
    onChange.mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'MCP' }))
    expect(onChange).toHaveBeenCalledWith({ source: 'mcp' })
  })

  it('has no axe violations', async () => {
    const view = render(<FilterBar filters={DEFAULT_FILTERS} onChange={() => {}} />)
    const res = await axe.run(view.container, { rules: { 'color-contrast': { enabled: false } } })
    expect(res.violations.map((v) => v.id)).toEqual([])
  })
})

describe('SearchBar accessibility', () => {
  it('exposes an accessible search box and a clear button', () => {
    const onChange = vi.fn()
    render(<SearchBar value="agent" onChange={onChange} totalMatched={3} />)
    const box = screen.getByRole('searchbox', { name: '搜索仓库' })
    expect((box as HTMLInputElement).value).toBe('agent')
    fireEvent.click(screen.getByRole('button', { name: '清空' }))
    expect(onChange).toHaveBeenCalledWith('')
    // result count is announced politely
    expect(screen.getByRole('status').textContent).toContain('匹配 3 个仓库')
  })

  it('has no axe violations', async () => {
    const view = render(<SearchBar value="" onChange={() => {}} />)
    const res = await axe.run(view.container, { rules: { 'color-contrast': { enabled: false } } })
    expect(res.violations.map((v) => v.id)).toEqual([])
  })
})
