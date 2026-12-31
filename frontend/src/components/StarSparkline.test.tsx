import { describe, expect, it } from 'vitest'
import { cleanup, render } from '@testing-library/react'
import { afterEach } from 'vitest'

import { StarSparkline } from './StarSparkline'

afterEach(cleanup)

const pts = (values: number[]) =>
  values.map((stars, i) => ({ date: `2026-12-${String(i + 1).padStart(2, '0')}`, stars }))

describe('StarSparkline', () => {
  it('renders an svg path with a rising series', () => {
    const view = render(<StarSparkline points={pts([100, 120, 150])} />)
    const svg = view.container.querySelector('svg')
    expect(svg).toBeTruthy()
    const paths = view.container.querySelectorAll('path')
    expect(paths.length).toBe(2) // line + area
    expect(view.container.textContent).toContain('100 → 150')
  })

  it('shows a hint when there is not enough history', () => {
    const one = render(<StarSparkline points={pts([100])} />)
    expect(one.container.textContent).toContain('星史点不足')
    cleanup()
    const none = render(<StarSparkline points={[]} />)
    expect(none.container.textContent).toContain('暂无星史')
  })

  it('handles a flat series (max === min) without NaN', () => {
    const view = render(<StarSparkline points={pts([50, 50, 50])} />)
    const d = view.container.querySelector('path')?.getAttribute('d') ?? ''
    expect(d).not.toContain('NaN')
    expect(view.container.textContent).toContain('50 → 50')
  })

  it('labels the range with start and end dates', () => {
    const view = render(<StarSparkline points={pts([10, 20])} />)
    expect(view.container.textContent).toContain('2026-12-01')
    expect(view.container.textContent).toContain('2026-12-02')
  })
})
