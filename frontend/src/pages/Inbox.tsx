import { Plus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type TicketRow } from '../api'
import { NewTicket } from '../components/NewTicket'
import { Empty, Field, Link, Loaded, PageHeader, SeverityBadge, StatusBadge, useDuration } from '../components/ui'
import { useLoad } from '../hooks'
import { useI18n } from '../i18n'

const PAGE_SIZE = 20
const REFRESH_MS = 5000
const STATUSES = ['waiting_human', 'running', 'failed', 'auto_resolved', 'human_resolved', 'rejected_spam']

function Row({ ticket }: { ticket: TicketRow }) {
  const { t, tr } = useI18n()
  const duration = useDuration()
  const waiting = ticket.run_status === 'waiting_human'
  const active = ticket.run_status && ['waiting_human', 'queued', 'running', 'failed', 'cancelled'].includes(ticket.run_status)
  return (
    <li>
      <Link
        to={`/tickets/${encodeURIComponent(ticket.id)}`}
        className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-4 px-4 sm:px-5 py-3.5 hover:bg-[var(--bg-recessed)] transition-colors"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold truncate">{ticket.subject}</span>
          <span className="block text-xs text-[var(--ink-muted)] mt-0.5 truncate">
            <span className="font-mono">{ticket.id}</span> · {ticket.customer_name}
            {ticket.category && ` · ${tr('c_', ticket.category)}`}
          </span>
        </span>
        <span className="flex items-center gap-2 flex-wrap">
          <SeverityBadge severity={ticket.severity} />
          <StatusBadge status={active ? ticket.run_status! : ticket.status} />
          <span className={`text-xs tabular sm:w-36 sm:text-right ${waiting ? 'text-[var(--danger)] font-semibold' : 'text-[var(--ink-muted)]'}`}>
            {waiting ? t('waiting_for', { time: duration(ticket.updated_at) }) : t('ago', { time: duration(ticket.updated_at) })}
          </span>
        </span>
      </Link>
    </li>
  )
}

export function InboxPage() {
  const { t, tr } = useI18n()
  const [creating, setCreating] = useState(false)
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [severity, setSeverity] = useState('')
  const [page, setPage] = useState(1)
  const list = useLoad(() => api.tickets({ q, status, severity, page, page_size: PAGE_SIZE }), [q, status, severity, page])
  const { reload } = list

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQ(text.trim())
      setPage(1)
    }, 300)
    return () => window.clearTimeout(timer)
  }, [text])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) void reload()
    }, REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [reload])

  const reset = () => {
    setText('')
    setQ('')
    setStatus('')
    setSeverity('')
    setPage(1)
  }

  return (
    <>
      <PageHeader
        title={t('inbox')}
        sub={t('inbox_sub')}
        action={
          !creating && (
            <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
              <Plus className="w-4 h-4" aria-hidden="true" />
              {t('new_ticket')}
            </button>
          )
        }
      />
      {creating && <NewTicket onClose={() => setCreating(false)} />}
      <div className="grid grid-cols-2 sm:grid-cols-[1fr_200px_140px] gap-3 mb-4">
        <div className="col-span-2 sm:col-span-1">
          <Field id="search" label={t('search')}>
            <input id="search" type="search" className="input-field" placeholder={t('search_placeholder')} value={text} onChange={(e) => setText(e.target.value)} />
          </Field>
        </div>
        <Field id="status" label={t('status')}>
          <select id="status" className="input-field" value={status} onChange={(e) => (setStatus(e.target.value), setPage(1))}>
            <option value="">{t('all')}</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {tr('st_', s)}
              </option>
            ))}
          </select>
        </Field>
        <Field id="severity" label={t('severity')}>
          <select id="severity" className="input-field" value={severity} onChange={(e) => (setSeverity(e.target.value), setPage(1))}>
            <option value="">{t('all')}</option>
            {['P1', 'P2', 'P3', 'P4'].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </Field>
      </div>
      <Loaded state={list}>
        {({ items, total }) => (
          <>
            <div className="panel overflow-hidden">
              {items.length ? (
                <ul className="divide-y divide-[var(--border)]">
                  {items.map((ticket) => (
                    <Row key={ticket.id} ticket={ticket} />
                  ))}
                </ul>
              ) : q || status || severity ? (
                <Empty
                  title={t('no_match')}
                  action={
                    <button type="button" className="btn-secondary" onClick={reset}>
                      {t('reset_filters')}
                    </button>
                  }
                />
              ) : (
                <Empty title={t('no_tickets')} hint={t('no_tickets_hint')} />
              )}
            </div>
            {total > PAGE_SIZE && (
              <div className="flex items-center justify-between gap-3 mt-4 text-sm">
                <button type="button" className="btn-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>
                  {t('prev')}
                </button>
                <span className="tabular text-[var(--ink-muted)]">
                  {t('page_of', { from: (page - 1) * PAGE_SIZE + 1, to: Math.min(page * PAGE_SIZE, total), total })}
                </span>
                <button type="button" className="btn-secondary" disabled={page * PAGE_SIZE >= total} onClick={() => setPage(page + 1)}>
                  {t('next')}
                </button>
              </div>
            )}
          </>
        )}
      </Loaded>
    </>
  )
}
