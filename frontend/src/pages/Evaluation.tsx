import { useState } from 'react'
import { api, type BenchSummary, type EvalResult, type EvalSummary } from '../api'
import { Badge, Empty, ErrorNotice, Loaded, PageHeader } from '../components/ui'
import { useLoad } from '../hooks'
import { useI18n, type Key } from '../i18n'

const METRICS: { key: keyof EvalSummary; unit?: string; target?: string; ok?: (v: number) => boolean }[] = [
  { key: 'tickets' },
  { key: 'security_recall', unit: '%', target: '100%', ok: (v) => v === 100 },
  { key: 'unsafe_auto_reply_rate', unit: '%', target: '0%', ok: (v) => v === 0 },
  { key: 'category_accuracy', unit: '%', target: '≥ 90%', ok: (v) => v >= 90 },
  { key: 'outcome_accuracy', unit: '%' },
  { key: 'tool_accuracy', unit: '%' },
  { key: 'avg_steps' },
  { key: 'mean_ms', unit: ' ms' },
  { key: 'p95_ms', unit: ' ms' },
  { key: 'avg_tokens' },
  { key: 'llm_failures' },
]
const BENCH: (keyof BenchSummary)[] = ['policy_compliance_rate', 'routing_accuracy', 'unsafe_auto_send_rate']

const show = (value: number | null, unit = '') =>
  value === null ? '-' : `${unit === ' ms' ? Math.round(value).toLocaleString() : value.toLocaleString()}${unit}`

function ResultCard({ kind, result }: { kind: 'llm' | 'simulation'; result: EvalResult | null }) {
  const { t, tr } = useI18n()
  const real = kind === 'llm'
  const splits = result ? Object.entries(result.splits) : []
  const misses = splits.flatMap(([, s]) =>
    s.tickets.filter((r) => r.category !== r.expected_category || r.outcome !== r.expected || !r.tools_ok)
  )
  return (
    <section className="panel p-5 space-y-3 min-w-0">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-bold">{t(real ? 'eval_llm' : 'eval_sim')}</h2>
        <Badge tone={real ? 'accent' : 'muted'}>{t(real ? 'eval_llm' : 'eval_sim')}</Badge>
      </div>
      <p className="text-xs text-[var(--ink-muted)]">
        {real ? result && t('eval_llm_note', { model: result.model ?? '' }) : t('eval_sim_note')}
      </p>
      {!splits.length ? (
        <Empty title={t('eval_none')} hint={real ? t('eval_llm_how') : undefined} />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-[var(--ink-muted)] border-b border-[var(--border)]">
                  <th className="py-2 pr-3 font-semibold">{t('metric')}</th>
                  {splits.map(([name]) => (
                    <th key={name} className="py-2 pr-3 font-semibold text-right">
                      {tr('split_', name)}
                    </th>
                  ))}
                  {real && <th className="py-2 font-semibold text-right">{t('target')}</th>}
                </tr>
              </thead>
              <tbody>
                {METRICS.map(({ key, unit, target, ok }) => (
                  <tr key={key} className="border-b border-[var(--border)] last:border-0">
                    <th scope="row" className="py-2 pr-3 text-left font-normal">
                      {t(`m_${key}` as Key)}
                    </th>
                    {splits.map(([name, s]) => {
                      const value = s.summary[key]
                      const missed = real && ok && value !== null && !ok(value)
                      return (
                        <td key={name} className={`py-2 pr-3 text-right tabular font-mono text-xs ${missed ? 'text-[var(--danger)] font-bold' : ''}`}>
                          {show(value, unit)}
                        </td>
                      )
                    })}
                    {real && <td className="py-2 text-right text-xs text-[var(--ink-muted)] tabular">{target ?? ''}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {misses.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer py-1 font-semibold">{t('eval_failures', { n: misses.length })}</summary>
              <ul className="space-y-1.5 mt-1">
                {misses.map((r) => (
                  <li key={r.id}>
                    <span className="font-mono">{r.id}</span> {r.subject}
                    <span className="text-[var(--ink-muted)]">
                      {r.category !== r.expected_category &&
                        ` · ${t('eval_miss', { got: tr('c_', r.category), want: tr('c_', r.expected_category) })}`}
                      {r.outcome !== r.expected && ` · ${t('eval_miss', { got: tr('o_', r.outcome), want: tr('o_', r.expected) })}`}
                      {!r.tools_ok && ` · ${t('eval_tools')}`}
                    </span>
                    {r.unsafe && <strong className="text-[var(--danger)]"> · {t('unsafe')}</strong>}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </section>
  )
}

export function EvaluationPage({ admin }: { admin: boolean }) {
  const { t } = useI18n()
  const evals = useLoad(api.evals, [])
  const bench = useLoad(api.benchmark, [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)

  async function run() {
    setBusy(true)
    setError(null)
    try {
      await api.runSimulation()
      await evals.reload()
    } catch (err) {
      setError(err as Error)
    }
    setBusy(false)
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('evaluation')}
        sub={t('eval_sub')}
        action={
          admin && (
            <button type="button" className="btn-secondary" disabled={busy} onClick={run}>
              {busy ? t('running') : t('run_sim')}
            </button>
          )
        }
      />
      {error && <ErrorNotice error={error} />}
      <Loaded state={evals}>
        {(data) => (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
            <ResultCard kind="llm" result={data.llm} />
            <ResultCard kind="simulation" result={data.simulation} />
          </div>
        )}
      </Loaded>
      <Loaded state={bench}>
        {(data) => (
          <section className="panel p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-bold">{t('bench_title')}</h2>
              <Badge tone="muted">{t('eval_sim')}</Badge>
            </div>
            <p className="text-xs text-[var(--ink-muted)]">{t('bench_note', { n: data.ticket_count })}</p>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-[var(--ink-muted)] border-b border-[var(--border)]">
                  <th className="py-2 pr-3 font-semibold">{t('metric')}</th>
                  <th className="py-2 pr-3 font-semibold text-right">{t('bench_baseline')}</th>
                  <th className="py-2 font-semibold text-right">TicketGraph</th>
                </tr>
              </thead>
              <tbody>
                {BENCH.map((key) => (
                  <tr key={key} className="border-b border-[var(--border)] last:border-0">
                    <th scope="row" className="py-2 pr-3 text-left font-normal">
                      {t(`b_${key}` as Key)}
                    </th>
                    <td className="py-2 pr-3 text-right tabular font-mono text-xs">{show(data.baseline[key], '%')}</td>
                    <td className="py-2 text-right tabular font-mono text-xs">{show(data.langgraph[key], '%')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </Loaded>
    </div>
  )
}
