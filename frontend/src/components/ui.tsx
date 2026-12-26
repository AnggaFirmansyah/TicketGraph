import { AlertTriangle, RefreshCw } from 'lucide-react'
import type { AnchorHTMLAttributes, ReactNode } from 'react'
import { navigate } from '../hooks'
import { useI18n } from '../i18n'

type Tone = 'ok' | 'danger' | 'info' | 'muted' | 'accent'

const TONES: Record<Tone, string> = {
  ok: 'bg-[var(--ok-soft)] text-[var(--ok)] border-[var(--ok-border)]',
  danger: 'bg-[var(--danger-soft)] text-[var(--danger)] border-[var(--danger-border)]',
  info: 'bg-[var(--info-soft)] text-[var(--info)] border-[var(--info-border)]',
  muted: 'bg-[var(--bg-recessed)] text-[var(--ink-muted)] border-[var(--border)]',
  accent: 'bg-[var(--accent-soft)] text-[var(--accent-soft-ink)] border-[var(--accent)]',
}

const STATUS_TONE: Record<string, Tone> = {
  auto_resolved: 'accent',
  human_resolved: 'info',
  completed: 'accent',
  escalated_human: 'danger',
  waiting_human: 'danger',
  failed: 'danger',
  running: 'ok',
  queued: 'ok',
}

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 text-xs font-semibold rounded-full border whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const { tr } = useI18n()
  return <Badge tone={STATUS_TONE[status] ?? 'muted'}>{tr('st_', status)}</Badge>
}

export function SeverityBadge({ severity }: { severity: string | null }) {
  if (!severity) return null
  return <Badge tone={severity === 'P1' ? 'danger' : severity === 'P2' ? 'info' : 'muted'}>{severity}</Badge>
}

export function Notice({ tone, children, action }: { tone: Tone; children: ReactNode; action?: ReactNode }) {
  return (
    <div
      role={tone === 'danger' ? 'alert' : 'status'}
      className={`px-4 py-3 rounded-2xl border text-sm flex flex-wrap items-center justify-between gap-3 ${TONES[tone]}`}
    >
      <span className="flex items-start gap-2 min-w-0">
        {tone === 'danger' && <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />}
        <span className="min-w-0 break-words">{children}</span>
      </span>
      {action}
    </div>
  )
}

export function ErrorNotice({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const { t, server } = useI18n()
  return (
    <Notice
      tone="danger"
      action={
        onRetry && (
          <button type="button" className="btn-secondary text-xs" onClick={onRetry}>
            {t('retry')}
          </button>
        )
      }
    >
      {server(error.message)}
    </Notice>
  )
}

export function Loading() {
  const { t } = useI18n()
  return (
    <p role="status" className="p-6 text-sm text-[var(--ink-muted)] flex items-center gap-2.5">
      <RefreshCw className="w-4 h-4 motion-safe:animate-spin" aria-hidden="true" />
      {t('loading')}
    </p>
  )
}

export function Empty({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="p-8 text-center space-y-3">
      <p className="text-sm font-semibold">{title}</p>
      {hint && <p className="text-xs text-[var(--ink-muted)]">{hint}</p>}
      {action}
    </div>
  )
}

/** Loading, error and data in one place. Old data stays visible when a reload fails. */
export function Loaded<T>({
  state,
  children,
}: {
  state: { data: T | null; error: Error | null; reload: () => void }
  children: (data: T) => ReactNode
}) {
  return (
    <>
      {state.error && <ErrorNotice error={state.error} onRetry={state.reload} />}
      {state.data !== null ? children(state.data) : !state.error && <Loading />}
    </>
  )
}

export function PageHeader({ title, sub, action }: { title: string; sub?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 mb-5">
      <div>
        <h1 className="page-title">{title}</h1>
        {sub && <p className="text-sm text-[var(--ink-muted)] mt-1">{sub}</p>}
      </div>
      {action}
    </div>
  )
}

export function Field({ label, hint, id, children }: { label: string; hint?: string; id: string; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="block text-xs font-semibold text-[var(--ink-muted)] mb-1.5">
        {label}
      </label>
      {children}
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-[var(--ink-muted)] mt-1">
          {hint}
        </p>
      )}
    </div>
  )
}

export function Link({ to, children, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      href={to}
      onClick={(e) => {
        if (e.button || e.metaKey || e.ctrlKey || e.shiftKey) return
        e.preventDefault()
        navigate(to)
      }}
      {...rest}
    >
      {children}
    </a>
  )
}

export function useDuration() {
  const { t } = useI18n()
  return (since: string) => {
    const minutes = Math.floor((Date.now() - Date.parse(since)) / 60000)
    if (minutes < 1) return t('under_minute')
    if (minutes < 60) return t('minutes', { n: minutes })
    if (minutes < 60 * 24) return t('hours', { n: Math.floor(minutes / 60) })
    return t('days', { n: Math.floor(minutes / 60 / 24) })
  }
}
