import { Radar } from 'lucide-react'

export interface EmptyStateProps {
  /** Fired when the user asks for the first crawl. */
  onCrawl: () => void
  /** True while a crawl is being triggered (disables the button). */
  busy?: boolean
}

/**
 * Shown on the Hot tab when the snapshot has neither repos nor categories —
 * i.e. a fresh install before the first `radar.py crawl`. Without it the
 * dashboard renders four zeroed stat cards and nothing else, which reads as
 * broken rather than empty.
 */
export function EmptyState({ onCrawl, busy = false }: EmptyStateProps) {
  return (
    <section className="px-6 py-12" aria-label="还没有数据">
      <div className="mx-auto max-w-xl card-surface p-8 text-center">
        <div className="mx-auto mb-4 grid h-12 w-12 place-items-center rounded-xl bg-primary/15 ring-1 ring-primary/30">
          <Radar className="h-6 w-6 text-primary" aria-hidden="true" />
        </div>
        <h2 className="text-lg font-semibold tracking-tight text-white">还没有抓取过数据</h2>
        <p className="mt-2 text-sm text-foreground-subtle">
          点下面的按钮触发第一次爬取（约 3–5 分钟），也可以在终端运行：
        </p>
        <pre className="mt-3 inline-block rounded-lg border border-border-muted bg-background-muted/60 px-3 py-1.5 text-left text-xs text-foreground">
          ./radar.py crawl
        </pre>
        <div className="mt-6">
          <button
            type="button"
            onClick={onCrawl}
            disabled={busy}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-background transition-colors hover:bg-primary/90 disabled:opacity-60"
          >
            {busy ? '正在触发爬取…' : '开始爬取'}
          </button>
        </div>
      </div>
    </section>
  )
}
