import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import axe from 'axe-core'

import { TabNav, type TabId } from './TabNav'

afterEach(cleanup)

function setup(active: TabId = 'hot') {
  const onChange = vi.fn()
  const view = render(
    <TabNav active={active} onChange={onChange} searchActive searchCount={3} upgradableBadge={2} />,
  )
  return { onChange, view }
}

describe('TabNav ARIA semantics', () => {
  it('exposes a tablist of tabs with aria-selected', () => {
    setup('hot')
    expect(screen.getByRole('tablist', { name: '视图切换' })).toBeTruthy()
    const tabs = screen.getAllByRole('tab')
    expect(tabs).toHaveLength(6) // 5 base + search (searchActive)
    const hot = screen.getByRole('tab', { name: /热门/ })
    expect(hot.getAttribute('aria-selected')).toBe('true')
    expect(hot.getAttribute('aria-controls')).toBe('tabpanel-hot')
    expect(screen.getByRole('tab', { name: /趋势/ }).getAttribute('aria-selected')).toBe('false')
  })

  it('links each tab to its panel id', () => {
    setup('cats')
    expect(screen.getByRole('tab', { name: /分类/ }).getAttribute('aria-controls')).toBe('tabpanel-cats')
    expect(screen.getByRole('tab', { name: /分类/ }).id).toBe('tab-cats')
  })

  it('uses roving tabIndex: only the active tab is tabbable', () => {
    setup('stats')
    const tabs = screen.getAllByRole('tab')
    const tabbable = tabs.filter((t) => t.getAttribute('tabindex') === '0')
    expect(tabbable).toHaveLength(1)
    expect(tabbable[0].textContent).toContain('统计')
  })

  it('hides the search tab when searchActive is false', () => {
    render(<TabNav active="hot" onChange={() => {}} searchActive={false} />)
    expect(screen.queryByRole('tab', { name: /搜索结果/ })).toBeNull()
  })
})

describe('TabNav keyboard model', () => {
  it('ArrowRight moves to the next tab and wraps', () => {
    const { onChange } = setup('hot')
    fireEvent.keyDown(screen.getByRole('tab', { name: /热门/ }), { key: 'ArrowRight' })
    expect(onChange).toHaveBeenCalledWith('trending')
    onChange.mockClear()
    fireEvent.keyDown(screen.getByRole('tab', { name: /热门/ }), { key: 'ArrowLeft' })
    expect(onChange).toHaveBeenCalledWith('search') // wraps to last
  })

  it('Home and End jump to first and last', () => {
    const { onChange } = setup('cats')
    fireEvent.keyDown(screen.getByRole('tab', { name: /分类/ }), { key: 'Home' })
    expect(onChange).toHaveBeenCalledWith('hot')
    onChange.mockClear()
    fireEvent.keyDown(screen.getByRole('tab', { name: /分类/ }), { key: 'End' })
    expect(onChange).toHaveBeenCalledWith('search')
  })

  it('ignores unrelated keys', () => {
    const { onChange } = setup('hot')
    fireEvent.keyDown(screen.getByRole('tab', { name: /热门/ }), { key: 'a' })
    expect(onChange).not.toHaveBeenCalled()
  })
})

describe('TabNav accessibility (axe)', () => {
  it('has no axe violations for the tablist', async () => {
    // axe checks aria-controls resolves to a real element, so render the panel
    // the way App does (the nav alone would point at a missing id).
    const onChange = vi.fn()
    const view = render(
      <div>
        <TabNav active="hot" onChange={onChange} searchActive searchCount={3} upgradableBadge={2} />
        <div role="tabpanel" id="tabpanel-hot" aria-labelledby="tab-hot">content</div>
      </div>,
    )
    const results = await axe.run(view.container, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(results.violations.map((v) => v.id)).toEqual([])
  })
})
