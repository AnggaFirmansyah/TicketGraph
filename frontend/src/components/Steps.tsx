import { Check, CircleDashed, RotateCcw, ShieldAlert, X } from 'lucide-react'
import type { Step } from '../api'
import { useI18n } from '../i18n'

const LOOK: Record<string, { Icon: typeof Check; color: string }> = {
  ok: { Icon: Check, color: 'var(--ok)' },
  running: { Icon: CircleDashed, color: 'var(--accent)' },
  retry: { Icon: RotateCcw, color: 'var(--info)' },
  error: { Icon: X, color: 'var(--danger)' },
  escalate: { Icon: ShieldAlert, color: 'var(--danger)' },
  blocked: { Icon: X, color: 'var(--danger)' },
}
const BAD = ['error', 'escalate', 'blocked']

function describe(step: Step, server: (text: string) => string): string {
  if (!step.tool) return server(step.output)
  try {
    const result = JSON.parse(step.output)
    if (Array.isArray(result)) return result.map((r) => r.title ?? r.subject).join(' · ') || '0'
    if (step.status === 'error') return `${result.message} (${result.code})`
    return Object.values(result).filter(Boolean).join(' · ')
  } catch {
    return step.output
  }
}

export function Steps({ steps }: { steps: Step[] }) {
  const { t, tr, server } = useI18n()
  return (
    <ol className="space-y-1" data-testid="steps">
      {steps.map((step) => {
        const { Icon, color } = LOOK[step.status] ?? LOOK.ok
        return (
          <li key={step.seq} className="flex gap-3 py-2 border-b border-[var(--border)] last:border-0">
            <Icon
              className={`w-4 h-4 mt-0.5 shrink-0 ${step.running ? 'motion-safe:animate-spin' : ''}`}
              style={{ color }}
              aria-hidden="true"
            />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold flex justify-between gap-2">
                <span>{step.tool ? tr('tool_', step.tool) : tr('n_', step.node)}</span>
                {!step.running && (
                  <span className="font-mono text-xs font-normal text-[var(--ink-muted)] tabular whitespace-nowrap">
                    {step.duration_ms >= 1000 ? `${(step.duration_ms / 1000).toFixed(1)} s` : `${Math.round(step.duration_ms)} ms`}
                  </span>
                )}
              </p>
              <p className={`text-xs mt-0.5 leading-relaxed break-words ${BAD.includes(step.status) ? 'text-[var(--danger)]' : 'text-[var(--ink-muted)]'}`}>
                {step.running ? t('in_progress') : describe(step, server)}
              </p>
              {step.tool && !step.running && (
                <details className="mt-1 text-xs">
                  <summary className="cursor-pointer text-[var(--ink-muted)] py-1">{t('details')}</summary>
                  <pre className="panel-recessed p-2.5 mt-1 whitespace-pre-wrap break-words font-mono text-[11px]">
                    {`${step.tool}\n${t('input')}: ${JSON.stringify(step.input)}\n${t('output')}: ${step.output}`}
                  </pre>
                </details>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
