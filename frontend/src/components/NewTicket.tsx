import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { navigate, useLoad } from '../hooks'
import { useI18n } from '../i18n'
import { ErrorNotice, Field } from './ui'

const EMPTY = { customer_id: '', customer_name: '', subject: '', body: '' }

export function NewTicket({ onClose }: { onClose: () => void }) {
  const { t } = useI18n()
  const [form, setForm] = useState(EMPTY)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const presets = useLoad(api.presets, [])
  const set = (key: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { ticket_id } = await api.createTicket(form)
      navigate(`/tickets/${ticket_id}`)
    } catch (err) {
      setError(err as Error)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="panel p-5 mb-5 space-y-4">
      <h2 className="font-bold text-lg">{t('new_ticket')}</h2>
      {error && <ErrorNotice error={error} />}
      {presets.data && (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t('use_sample')}>
          <span className="text-xs font-semibold text-[var(--ink-muted)]">{t('use_sample')}</span>
          {presets.data.map((p) => (
            <button
              key={p.id}
              type="button"
              className="btn-ghost text-xs"
              onClick={() => setForm({ customer_id: 'andi@example.com', customer_name: p.customer_name, subject: p.subject, body: p.body })}
            >
              {p.preset_label}
            </button>
          ))}
        </div>
      )}
      <div className="grid sm:grid-cols-2 gap-4">
        <Field id="customer_id" label={t('customer_id')} hint={t('customer_id_hint')}>
          <input id="customer_id" type="email" className="input-field" aria-describedby="customer_id-hint" required maxLength={120} value={form.customer_id} onChange={set('customer_id')} />
        </Field>
        <Field id="customer_name" label={t('customer_name')}>
          <input id="customer_name" className="input-field" required maxLength={120} value={form.customer_name} onChange={set('customer_name')} />
        </Field>
      </div>
      <Field id="subject" label={t('subject')}>
        <input id="subject" className="input-field" required minLength={2} maxLength={200} value={form.subject} onChange={set('subject')} />
      </Field>
      <Field id="body" label={t('message')}>
        <textarea id="body" className="input-field" rows={5} required minLength={5} maxLength={4000} value={form.body} onChange={set('body')} />
      </Field>
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? t('creating') : t('create_run')}
        </button>
        <button type="button" className="btn-secondary" onClick={onClose}>
          {t('cancel')}
        </button>
      </div>
    </form>
  )
}
