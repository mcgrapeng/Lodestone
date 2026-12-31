import { useState } from 'react'
import { Star, GitFork, ExternalLink, Flame, Sparkles, Download, Plus } from 'lucide-react'
import type { Repo } from '../lib/types'
import { formatStars, repoOwner, repoSlug } from '../lib/format'
import { sourceOf } from '../lib/filters'
import { PlatformDot, type Cli } from './PlatformDot'
import { api } from '../lib/api'

export interface RepoCardProps {
  repo: Repo
  variant?: 'grid' | 'row'
  onOpen: (repo: Repo) => void
}

export function RepoCard({ repo, variant = 'grid', onOpen }: RepoCardProps) {
  // ponytail: 2026-09 — 三段摘要优先用 intro（最像「是什么」的段），回退 summary_zh。
  // 逐级回退：summary_sections.intro → summary_zh → desc_zh → desc。
  const intro = repo.summary_sections?.intro?.trim()
  const displayName = intro || repo.summary_zh || repo.desc_zh || repo.desc || '—'
  const topics = (repo.topics ?? []).slice(0, 3)
  // ponytail: 2026-09 — 是否是可安装的 skill(github 源 + 是 SKILL.md)。
  // 未装时 RepoCard 显示「+ 安装」按钮,让用户一眼看到可装。点开 drawer 选平台。
  const installable =
    !repo.local_installed &&
    sourceOf(repo) === 'github' &&
    repo.is_skill === true

  // ponytail: 2026-09 P2 — per-platform install click handler. busy is a Set so
  // multiple installs can be in flight concurrently without the later `finally
  // setBusy(null)` un-disabling an earlier sibling that's still mid-flight.
  const [busy, setBusy] = useState<Set<Cli>>(new Set())
  const [installError, setInstallError] = useState<string | null>(null)
  async function toggleInstall(name: string, url: string, target: Cli) {
    setBusy((prev) => new Set(prev).add(target))
    setInstallError(null)
    try {
      await api.installToTarget(name, url, target)
    } catch (e) {
      // ponytail: 2026-12 — previously console-only, so a failed one-click install
      // looked identical to a no-op. Surface it on the card.
      setInstallError((e as Error).message)
    } finally {
      setBusy((prev) => {
        const next = new Set(prev)
        next.delete(target)
        return next
      })
    }
  }

  // ponytail: 2026-12 — the card wrapper is a div with button semantics, not a
  // <button>: the 4 PlatformDot toggles are real <button>s and nesting them
  // inside a <button> is invalid HTML (and broken for assistive tech).
  const cardKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onOpen(repo)
    }
  }

  if (variant === 'row') {
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={() => onOpen(repo)}
        onKeyDown={cardKey}
        className="group card-surface flex w-full items-center gap-4 p-4 text-left transition-colors hover:border-primary/30 hover:bg-background-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 focus-visible:ring-offset-2 focus-visible:ring-offset-background"
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="min-w-0 flex-1 truncate font-mono text-sm font-medium text-primary">
              {repoOwner(repo.name)}/<span className="text-white">{repoSlug(repo.name)}</span>
            </span>
            {repo.trending && (
              <span className="chip-accent text-[10px]">
                <Flame className="h-2.5 w-2.5" /> Trending
              </span>
            )}
            {repo.local_installed && (
              <span className="chip text-[10px]">
                <Download className="h-2.5 w-2.5" /> 已装
              </span>
            )}
            {installable && (
              <span className="chip text-[10px] text-primary" title="该 skill 仓库包含 SKILL.md,可一键安装">
                <Plus className="h-2.5 w-2.5" /> 可装
              </span>
            )}
            {repo.is_early_signal && (
              <span className="chip text-[10px] text-success" title="星速处于高位且星数还不大">
                新秀
              </span>
            )}
            {repo.noise_reason && (
              <span className="chip text-[10px] text-warning" title={`排序提示：${repo.noise_reason}`}>
                噪音
              </span>
            )}
          </div>
          <p className="mt-1 line-clamp-2 text-sm text-foreground-muted">{displayName}</p>
          {topics.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {topics.map((t) => (
                <span key={t} className="chip text-[10px]">{t}</span>
              ))}
            </div>
          )}
        </div>
        <div className="hidden shrink-0 items-center gap-4 text-xs text-foreground-subtle sm:flex">
          {repo.lang && (
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-secondary" />
              {repo.lang}
            </span>
          )}
          <span className="flex items-center gap-1">
            <Star className="h-3 w-3" />
            {formatStars(repo.stars)}
          </span>
          {repo.stars_today != null && repo.stars_today > 0 && (
            <span className="flex items-center gap-1 text-success">
              <Sparkles className="h-3 w-3" />+{formatStars(repo.stars_today)}
            </span>
          )}
          <ExternalLink className="h-3.5 w-3.5 text-foreground-subtle transition group-hover:text-primary" />
        </div>
        {installError && (
          <span role="alert" className="max-w-[160px] truncate text-[10px] text-error">
            安装失败：{installError}
          </span>
        )}
        {/* ponytail: 2026-09 P2 — 4 platform dots. stopPropagation prevents the
            outer <button>'s onOpen handler from firing when a dot is clicked. */}
        <div
          className="flex shrink-0 items-center gap-1"
          onClick={(e) => e.stopPropagation()}
        >
          <PlatformDot
            cli="claude"
            installed={Boolean(repo.local_installed)}
            disabled={busy.has('claude')}
            onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
          />
          <PlatformDot
            cli="codex"
            installed={Boolean(repo.local_installed_codex)}
            disabled={busy.has('codex')}
            onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
          />
          <PlatformDot
            cli="opencode"
            installed={Boolean(repo.local_installed_opencode)}
            disabled={busy.has('opencode')}
            onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
          />
          <PlatformDot
            cli="easycode"
            installed={Boolean(repo.local_installed_easycode)}
            disabled={busy.has('easycode')}
            onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
          />
        </div>
      </div>
    )
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onOpen(repo)}
      onKeyDown={cardKey}
      className="group card-surface relative flex h-48 w-full flex-col p-4 text-left transition-all duration-200 ease-out hover:scale-[1.015] hover:-translate-y-0.5 hover:border-accent-cyan/30 hover:shadow-[0_0_0_1px_rgba(0,229,255,0.3)] hover:shadow-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60 focus-visible:ring-offset-2 focus-visible:ring-offset-background"
    >
      {/* 顶部 accent 线 — hover 时从左到右亮起 */}
      <span className="absolute inset-x-4 top-0 h-px origin-left scale-x-0 bg-gradient-to-r from-primary/60 via-secondary/40 to-transparent transition-transform duration-300 group-hover:scale-x-100" />
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <div className="truncate font-mono text-[13px] font-medium text-primary">
            {repoOwner(repo.name)}/<span className="text-white">{repoSlug(repo.name)}</span>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {repo.local_installed && (
            <span className="inline-flex items-center gap-1 rounded-full bg-success/15 px-2 py-0.5 text-[10px] font-semibold text-success ring-1 ring-success/30">
              <Download className="h-2.5 w-2.5" /> 已装
            </span>
          )}
          {installable && (
            <span className="inline-flex items-center gap-1 rounded-full bg-primary/15 px-2 py-0.5 text-[10px] font-semibold text-primary ring-1 ring-primary/30" title="该 skill 仓库包含 SKILL.md,可一键安装">
              <Plus className="h-2.5 w-2.5" /> 可装
            </span>
          )}
          {repo.trending && (
            <span className="chip-accent text-[10px]">
              <Flame className="h-2.5 w-2.5" /> Trending
            </span>
          )}
          {repo.is_early_signal && (
            <span className="chip text-[10px] text-success" title="星速处于高位且星数还不大">
              新秀
            </span>
          )}
          {repo.noise_reason && (
            <span className="chip text-[10px] text-warning" title={`排序提示：${repo.noise_reason}`}>
              噪音
            </span>
          )}
        </div>
      </div>
      <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-foreground-muted">{displayName}</p>
      {topics.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1">
          {topics.map((t) => (
            <span key={t} className="chip text-[10px]">{t}</span>
          ))}
        </div>
      )}
      <div className="mt-auto flex items-center gap-3 pt-3 text-[11px] text-foreground-subtle">
        {repo.lang && (
          <span className="flex items-center gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-secondary" />
            {repo.lang}
          </span>
        )}
        <span className="flex items-center gap-0.5">
          <Star className="h-3 w-3" />
          {formatStars(repo.stars)}
        </span>
        {repo.forks != null && (
          <span className="flex items-center gap-0.5">
            <GitFork className="h-3 w-3" />
            {formatStars(repo.forks)}
          </span>
        )}
        {repo.stars_today != null && repo.stars_today > 0 && (
          <span className="ml-auto flex items-center gap-0.5 text-success">
            <Sparkles className="h-3 w-3" />+{formatStars(repo.stars_today)}
          </span>
        )}
      </div>
      {installError && (
        <div
          role="alert"
          className="absolute inset-x-2 bottom-9 truncate rounded bg-background-muted px-2 py-1 text-[10px] text-error"
        >
          安装失败：{installError}
        </div>
      )}
      {/* ponytail: 2026-09 P2 — 4 platform dots (grid variant, pinned bottom-right
          so they don't crowd the header chips). stopPropagation keeps the card's
          onOpen from firing when a dot is clicked. */}
      <div
        className="absolute bottom-2 right-2 flex shrink-0 items-center gap-1"
        onClick={(e) => e.stopPropagation()}
      >
        <PlatformDot
          cli="claude"
          installed={Boolean(repo.local_installed)}
          disabled={busy.has('claude')}
          onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
        />
        <PlatformDot
          cli="codex"
          installed={Boolean(repo.local_installed_codex)}
          disabled={busy.has('codex')}
          onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
        />
        <PlatformDot
          cli="opencode"
          installed={Boolean(repo.local_installed_opencode)}
          disabled={busy.has('opencode')}
          onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
        />
        <PlatformDot
          cli="easycode"
          installed={Boolean(repo.local_installed_easycode)}
          disabled={busy.has('easycode')}
          onToggle={(cli) => toggleInstall(repo.name, repo.url, cli)}
        />
      </div>
    </div>
  )
}
