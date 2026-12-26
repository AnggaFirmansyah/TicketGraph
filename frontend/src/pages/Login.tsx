import { useState, type FormEvent } from 'react'
import { api, type User } from '../api'
import { Preferences } from '../components/Shell'
import { ErrorNotice, Field } from '../components/ui'
import { useI18n } from '../i18n'

export function LoginPage({ onLogin }: { onLogin: (user: User) => void }) {
  const { t } = useI18n()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onLogin(await api.login(email, password))
    } catch (err) {
      setError(err as Error)
      setBusy(false)
    }
  }

  return (
    <main className="min-h-screen bg-[var(--bg-outer)] text-[var(--ink)] flex items-center justify-center p-4">
      <form onSubmit={submit} className="panel p-6 sm:p-8 w-full max-w-md space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h1 className="font-bold text-xl">{t('login_title')}</h1>
          <div className="flex">
            <Preferences />
          </div>
        </div>
        {error && <ErrorNotice error={error} />}
        <Field id="email" label={t('email')}>
          <input id="email" type="email" className="input-field" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field id="password" label={t('password')}>
          <input id="password" type="password" className="input-field" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? t('logging_in') : t('login')}
        </button>
        <p className="text-xs text-[var(--ink-muted)]">{t('login_hint')}</p>
      </form>
    </main>
  )
}
