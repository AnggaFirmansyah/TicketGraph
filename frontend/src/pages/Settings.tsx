import { useState, type FormEvent } from 'react'
import { api, type Settings } from '../api'
import { ErrorNotice, Field, Loaded, Notice, PageHeader } from '../components/ui'
import { useLoad } from '../hooks'
import { useI18n, type Key } from '../i18n'

const NUMBERS: { key: 'confidence_threshold' | 'max_tool_calls' | 'max_revisions' | 'timeout_seconds'; label: Key; hint?: Key; min: number; max: number; step: number }[] = [
  { key: 'confidence_threshold', label: 'threshold', hint: 'threshold_hint', min: 0, max: 1, step: 0.05 },
  { key: 'max_tool_calls', label: 'max_tools', min: 1, max: 5, step: 1 },
  { key: 'max_revisions', label: 'max_revisions', min: 0, max: 2, step: 1 },
  { key: 'timeout_seconds', label: 'timeout', min: 10, max: 60, step: 1 },
]

function Form({ initial }: { initial: Settings }) {
  const { t } = useI18n()
  const [form, setForm] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(initial).map(([k, v]) => [k, String(v)]))
  )
  const [state, setState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [error, setError] = useState<Error | null>(null)
  const set = (key: string) => (e: { target: { value: string } }) => {
    setForm({ ...form, [key]: e.target.value })
    setState('idle')
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setState('saving')
    setError(null)
    try {
      const numbers = Object.fromEntries(NUMBERS.map(({ key }) => [key, Number(form[key])]))
      await api.saveSettings({ ...initial, model: form.model.trim(), ...numbers })
      setState('saved')
    } catch (err) {
      setError(err as Error)
      setState('idle')
    }
  }

  const offline = initial.engine_mode === 'local_deterministic'
  return (
    <form onSubmit={submit} className="panel p-5 space-y-4">
      <Field id="model" label={t('model')} hint={offline ? t('model_offline') : t('model_hint', { model: initial.default_model })}>
        <input id="model" className="input-field font-mono" maxLength={100} aria-describedby="model-hint" value={form.model} onChange={set('model')} />
      </Field>
      {NUMBERS.map(({ key, label, hint, min, max, step }) => (
        <Field key={key} id={key} label={t(label)} hint={hint && t(hint)}>
          <input id={key} type="number" className="input-field" required min={min} max={max} step={step} aria-describedby={hint && `${key}-hint`} value={form[key]} onChange={set(key)} />
        </Field>
      ))}
      {error && <ErrorNotice error={error} />}
      {state === 'saved' && <Notice tone="ok">{t('saved')}</Notice>}
      <button type="submit" className="btn-primary" disabled={state === 'saving'}>
        {state === 'saving' ? t('saving') : t('save')}
      </button>
    </form>
  )
}

function Connection() {
  const { t, tr } = useI18n()
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.testConnection>> | null>(null)
  const [error, setError] = useState<Error | null>(null)
  async function test() {
    setBusy(true)
    setResult(null)
    setError(null)
    await api.testConnection().then(setResult, setError)
    setBusy(false)
  }
  return (
    <section className="panel p-5 space-y-3">
      <h2 className="font-bold">{t('connection')}</h2>
      <p className="text-xs text-[var(--ink-muted)]">{t('key_hidden')}</p>
      <button type="button" className="btn-secondary" disabled={busy} onClick={test}>
        {busy ? t('testing') : t('test')}
      </button>
      {error && <ErrorNotice error={error} />}
      {result &&
        (result.ok ? (
          <Notice tone="ok">{t('test_ok', { ms: result.duration_ms ?? 0 })}</Notice>
        ) : (
          <Notice tone="danger">{tr('e_', result.error_code ?? '')}</Notice>
        ))}
    </section>
  )
}

export function SettingsPage() {
  const { t } = useI18n()
  const settings = useLoad(api.settings, [])
  return (
    <>
      <PageHeader title={t('settings')} sub={t('settings_sub')} />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
        <Loaded state={settings}>{(data) => <Form initial={data} />}</Loaded>
        <Connection />
      </div>
    </>
  )
}
