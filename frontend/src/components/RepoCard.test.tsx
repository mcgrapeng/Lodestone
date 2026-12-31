import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'

import { RepoCard } from './RepoCard'
import { api } from '../lib/api'
import type { Repo } from '../lib/types'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const repo = (over: Partial<Repo> = {}): Repo => ({
  name: 'owner/agent-kit',
  url: 'https://github.com/owner/agent-kit',
  desc: 'autonomous agents',
  desc_zh: '自主代理框架',
  stars: 120,
  topics: ['ai-agent'],
  source: 'gh_graphql',
  is_skill: true,
  ...over,
})

describe('RepoCard ranking badges', () => {
  it('shows 新秀 for early-signal repos and 噪音 for flagged ones', () => {
    const view = render(
      <RepoCard repo={repo({ is_early_signal: true, noise_reason: 'star-farm' })} onOpen={() => {}} />,
    )
    expect(view.container.textContent).toContain('新秀')
    expect(view.container.textContent).toContain('噪音')
  })

  it('omits both markers for a clean repo', () => {
    const view = render(<RepoCard repo={repo({ is_early_signal: false, noise_reason: null })} onOpen={() => {}} />)
    expect(view.container.textContent).not.toContain('新秀')
    expect(view.container.textContent).not.toContain('噪音')
  })
})

describe('RepoCard install feedback', () => {
  it('surfaces a failed one-click install on the card', async () => {
    vi.spyOn(api, 'installToTarget').mockRejectedValue(new Error('boom'))
    const view = render(<RepoCard repo={repo()} onOpen={() => {}} />)
    const dot = screen.getByRole('button', { name: 'Install to Claude Code' })
    fireEvent.click(dot)
    await waitFor(() => expect(view.container.textContent).toContain('安装失败：boom'))
    expect(screen.getByRole('alert').textContent).toContain('boom')
  })
})
