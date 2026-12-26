import { ArrowLeft } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Run, type Step, type TicketDetail } from '../api'
import { Steps } from '../components/Steps'
import { Badge, ErrorNotice, Field, Link, Loaded, Notice, SeverityBadge, StatusBadge } from '../components/ui'
import { useLoad, useRunSteps } from '../hooks'
import { useI18n } from '../i18n'

const ENDED = ['completed', 'failed', 'cancelled']

function savedSteps(run: Run): Step[] {
  return run.steps.map((s) => ({
    ...s,
    output: s.output_redacted ?? '',
    input: s.input_redacted ? JSON.parse(s.input_redacted) : undefined,
  }))
}

function RefundProposals({ run }: { run: Run }) {
  const { t } = useI18n()
  const proposals = run.result.refund_proposals ?? []
  if (!proposals.length) return null
  return (
    <div className="panel-recessed p-4 text-sm space-y-1">
      <p className="font-semibold">{t('refund_proposal')}</p>
      {proposals.map((p) => (
        <p key={p.order_id + p.amount}>{t('refund_line', { amount: p.amount, order: p.order_id })}</p>
      ))}
      <p className="text-xs text-[var(--ink-muted)]">
        {t(proposals[0].status === 'approved' ? 'refund_approved' : 'refund_pending')}
      </p>
    </div>
  )
}

function DecisionForm({ run, onDecided }: { run: Run; onDecided: () => void }) {
  const { t, tr } = useI18n()
  const suggested = run.result.final_response ?? ''
  const [reply, setReply] = useState(suggested)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState<'send' | 'reject' | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const sending = useRef(false) // state updates too late to stop a fast double click
  const edited = reply.trim() !== suggested.trim()
  const violations = run.result.violations ?? []

  async function send(kind: 'send' | 'reject') {
    if (sending.current) return
    if (kind === 'reject' && !note.trim()) {
      setError(new Error(t('note_needed')))
      document.getElementById('note')?.focus()
      return
    }
    sending.current = true
    setBusy(kind)
    setError(null)
    const decision = kind === 'reject' ? 'reject' : edited ? 'edit' : 'approve'
    try {
      await api.decide(run.id, { decision, note, ...(decision === 'edit' ? { final_reply: reply } : {}) })
      onDecided()
    } catch (err) {
      setError(err as Error)
      sending.current = false
      setBusy(null)
    }
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        void send('send')
      }}
    >
      {violations.length > 0 && (
        <div className="text-xs">
          <p className="font-semibold text-[var(--danger)]">{t('broken_rules')}</p>
          <ul className="list-disc pl-4 text-[var(--ink-muted)]">
            {violations.map((v) => (
              <li key={v}>{tr('r_', v)}</li>
            ))}
          </ul>
        </div>
      )}
      <RefundProposals run={run} />
      <Field id="reply" label={t('reply_editor')}>
        <textarea id="reply" className="input-field leading-relaxed" rows={14} required minLength={10} maxLength={4000} value={reply} disabled={!!busy} onChange={(e) => setReply(e.target.value)} />
      </Field>
      <Field id="note" label={t('note')} hint={t('note_hint')}>
        <textarea id="note" className="input-field" rows={2} maxLength={1000} aria-describedby="note-hint" value={note} disabled={!!busy} onChange={(e) => setNote(e.target.value)} />
      </Field>
      {error && <ErrorNotice error={error} />}
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn-primary" disabled={!!busy}>
          {busy === 'send' ? t('sending') : t(edited ? 'approve_edit' : 'approve')}
        </button>
        <button type="button" className="btn-secondary" disabled={!!busy} onClick={() => void send('reject')}>
          {busy === 'reject' ? t('sending') : t('reject')}
        </button>
      </div>
    </form>
  )
}

function ReplyPanel({ ticket, run, reload }: { ticket: TicketDetail; run: Run; reload: () => void }) {
  const { t, tr, server } = useI18n()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)

  async function act(action: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(err as Error)
    }
    setBusy(false)
    reload()
  }

  const offline = run.error_code?.startsWith('LLM_') && !['failed', 'cancelled'].includes(run.status)
  return (
    <section className="panel p-5 space-y-4" aria-labelledby="reply-title">
      <div className="flex items-center justify-between gap-2">
        <h2 id="reply-title" className="font-bold">
          {t(run.status === 'waiting_human' ? 'needs_you' : 'reply')}
        </h2>
        <StatusBadge status={run.status} />
      </div>
      {offline && <Notice tone="info">{t('went_offline', { why: tr('e_', run.error_code!) })}</Notice>}
      {error && <ErrorNotice error={error} />}
      {(run.status === 'queued' || run.status === 'running') && (
        <>
          <p className="text-sm text-[var(--ink-muted)]">{t('agent_working')}</p>
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => act(() => api.cancel(run.id))}>
            {t('stop')}
          </button>
        </>
      )}
      {run.status === 'waiting_human' && (
        <>
          {run.result.escalation_reason && <Notice tone="danger">{server(run.result.escalation_reason)}</Notice>}
          <DecisionForm key={`${run.id}-${run.approvals.length}`} run={run} onDecided={reload} />
        </>
      )}
      {(run.status === 'failed' || run.status === 'cancelled') && (
        <>
          <Notice tone="danger">{t('run_failed', { why: tr('e_', run.error_code ?? 'INTERNAL_ERROR') })}</Notice>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => act(() => api.runAgain(ticket.id))}>
            {t('run_again')}
          </button>
        </>
      )}
      {run.status === 'completed' &&
        (ticket.status === 'rejected_spam' ? (
          <p className="text-sm text-[var(--ink-muted)]">{t('spam_closed')}</p>
        ) : (
          <>
            <RefundProposals run={run} />
            <p className="text-xs font-semibold text-[var(--ink-muted)]">{t('final_reply')}</p>
            <p className="panel-recessed p-4 text-sm whitespace-pre-wrap break-words leading-relaxed" data-testid="final-reply">
              {run.result.final_response}
            </p>
          </>
        ))}
      {run.approvals.length > 0 && (
        <div className="text-xs space-y-1.5 border-t border-[var(--border)] pt-3">
          <p className="font-semibold text-[var(--ink-muted)]">{t('decisions')}</p>
          {run.approvals.map((a) => (
            <p key={a.id}>
              <strong>{tr('decision_', a.decision)}</strong>
              {a.operator_email && ` · ${a.operator_email}`} · {new Date(a.created_at).toLocaleString()}
              {a.note && <span className="block text-[var(--ink-muted)]">{a.note}</span>}
            </p>
          ))}
        </div>
      )}
    </section>
  )
}

function StepsPanel({ run, onStop }: { run: Run; onStop: () => void }) {
  const { t } = useI18n()
  const ended = ENDED.includes(run.status)
  const live = useRunSteps(ended ? null : run.id, onStop)
  const steps = ended ? savedSteps(run) : live.steps
  const engine = !run.engine_mode || run.engine_mode === 'local_deterministic' ? t('engine_offline') : run.model
  return (
    <section className="panel p-5" aria-labelledby="steps-title">
      <div className="flex items-center justify-between gap-2 mb-2">
        <h2 id="steps-title" className="font-bold">
          {t('steps')}
        </h2>
        <span role="status">
          {!ended && live.connection === 'live' && <Badge tone="ok">{t('live')}</Badge>}
          {!ended && live.connection === 'reconnecting' && <Badge tone="danger">{t('reconnecting')}</Badge>}
        </span>
      </div>
      {steps.length ? (
        <Steps steps={steps} />
      ) : (
        <p className="text-sm text-[var(--ink-muted)] py-3">{t(ended ? 'no_steps' : 'waiting_steps')}</p>
      )}
      {run.engine_mode && (
        <p className="text-xs text-[var(--ink-muted)] mt-3 font-mono">{t('engine_line', { engine: engine ?? '', tokens: run.tokens })}</p>
      )}
    </section>
  )
}

export function TicketPage({ id }: { id: string }) {
  const { t, tr } = useI18n()
  const ticket = useLoad(() => api.ticket(id), [id])
  const { reload } = ticket
  const onStop = useCallback(() => void reload(), [reload])

  useEffect(() => {
    document.title = `${id} · TicketGraph`
    return () => {
      document.title = 'TicketGraph'
    }
  }, [id])

  return (
    <>
      <Link to="/" className="btn-ghost text-sm mb-3 inline-flex">
        <ArrowLeft className="w-4 h-4" aria-hidden="true" />
        {t('back')}
      </Link>
      <Loaded state={ticket}>
        {(data) => {
          const [run, ...earlier] = data.runs
          return (
            <>
              <div className="mb-5">
                <h1 className="page-title break-words">{data.subject}</h1>
                <div className="flex flex-wrap items-center gap-2 mt-2 text-xs text-[var(--ink-muted)]">
                  <span className="font-mono">{data.id}</span>
                  <SeverityBadge severity={data.severity} />
                  {data.category && <Badge tone="muted">{tr('c_', data.category)}</Badge>}
                  <StatusBadge status={data.status} />
                  {data.assigned_email && <span>{t('assigned', { who: data.assigned_email })}</span>}
                </div>
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
                <section className="panel p-5 space-y-3 lg:col-span-3" aria-labelledby="message-title">
                  <h2 id="message-title" className="font-bold">
                    {t('message')}
                  </h2>
                  <p className="text-xs text-[var(--ink-muted)] break-words">
                    {data.customer_name} · {data.customer_id}
                  </p>
                  <p className="text-sm whitespace-pre-wrap break-words leading-relaxed">{data.body_redacted}</p>
                  {data.body_redacted.includes('[REDACTED') && <Notice tone="info">{t('masked')}</Notice>}
                </section>
                {run && (
                  <>
                    <div className="lg:col-span-5">
                      <ReplyPanel ticket={data} run={run} reload={reload} />
                    </div>
                    <div className="lg:col-span-4 space-y-5">
                      <StepsPanel key={run.id} run={run} onStop={onStop} />
                      {earlier.length > 0 && (
                        <section className="panel p-5">
                          <h2 className="font-bold mb-2">{t('earlier_runs')}</h2>
                          {earlier.map((r) => (
                            <details key={r.id} className="border-t border-[var(--border)] py-2">
                              <summary className="cursor-pointer text-sm py-1">
                                {new Date(r.started_at).toLocaleString()} <StatusBadge status={r.status} />
                              </summary>
                              <Steps steps={savedSteps(r)} />
                            </details>
                          ))}
                        </section>
                      )}
                    </div>
                  </>
                )}
              </div>
            </>
          )
        }}
      </Loaded>
    </>
  )
}
