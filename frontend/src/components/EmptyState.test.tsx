import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'

import { EmptyState } from './EmptyState'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('EmptyState', () => {
  it('shows the first-run hint with the CLI command', () => {
    render(<EmptyState onCrawl={() => {}} />)
    expect(screen.getByText('还没有抓取过数据')).toBeTruthy()
    expect(screen.getByText('./radar.py crawl')).toBeTruthy()
  })

  it('fires onCrawl once when the button is clicked', () => {
    const onCrawl = vi.fn()
    render(<EmptyState onCrawl={onCrawl} />)
    fireEvent.click(screen.getByRole('button', { name: '开始爬取' }))
    expect(onCrawl).toHaveBeenCalledTimes(1)
  })

  it('disables the button while a crawl is being triggered', () => {
    const onCrawl = vi.fn()
    render(<EmptyState onCrawl={onCrawl} busy />)
    const btn = screen.getByRole('button', { name: '正在触发爬取…' }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)
    fireEvent.click(btn)
    expect(onCrawl).not.toHaveBeenCalled()
  })
})
