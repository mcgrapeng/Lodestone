import { useMemo } from 'react'
import type { StarPoint } from '../lib/types'

export interface StarSparklineProps {
  points: StarPoint[]
  /** width in px; height derives from the fixed 12:3 aspect */
  width?: number
  height?: number
}

/**
 * Inline SVG sparkline over daily star snapshots.
 *
 * ponytail: 2026-12 — no chart library. The backend only keeps one point per
 * day (repo_stars_history), so 30-90 points is all we ever draw; borrowing the
 * star-history convention (line + gentle area fill) in ~40 lines beats adding
 * a dependency.
 */
export function StarSparkline({ points, width = 220, height = 56 }: StarSparklineProps) {
  const path = useMemo(() => {
    if (points.length < 2) return null
    const stars = points.map((p) => p.stars)
    const min = Math.min(...stars)
    const max = Math.max(...stars)
    const span = max - min || 1
    const pad = 4
    const stepX = (width - pad * 2) / (points.length - 1)
    const coords = points.map(
      (p, i) =>
        [pad + i * stepX, height - pad - ((p.stars - min) / span) * (height - pad * 2)] as const,
    )
    const line = coords
      .map(([x, yy], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${yy.toFixed(1)}`)
      .join(' ')
    const area = `${line} L${coords[coords.length - 1][0].toFixed(1)},${(height - pad).toFixed(1)} L${coords[0][0].toFixed(1)},${(height - pad).toFixed(1)} Z`
    return { line, area, first: points[0].stars, last: stars[stars.length - 1] }
  }, [points, width, height])

  if (!path) {
    return (
      <div
        className="flex items-center justify-center text-[11px] text-foreground-subtle"
        style={{ height }}
      >
        {points.length === 0 ? '暂无星史（多次 crawl 后累积）' : '星史点不足'}
      </div>
    )
  }

  const rising = path.last >= path.first
  const stroke = rising ? 'var(--success, #10b981)' : 'var(--error, #ef4444)'

  return (
    <div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width={width}
        height={height}
        role="img"
        aria-label={`星标走势：${path.first} → ${path.last}`}
      >
        <path d={path.area} fill={stroke} opacity="0.12" />
        <path d={path.line} fill="none" stroke={stroke} strokeWidth="1.5" />
      </svg>
      <div className="flex items-center justify-between text-[10px] tabular-nums text-foreground-subtle">
        <span>{points[0].date}</span>
        <span>
          {path.first} → {path.last}
        </span>
        <span>{points[points.length - 1].date}</span>
      </div>
    </div>
  )
}
