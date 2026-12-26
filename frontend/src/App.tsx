import { useEffect, useState } from 'react'
import { api, type User } from './api'
import { Shell } from './components/Shell'
import { Empty, Loading } from './components/ui'
import { navigate, usePath } from './hooks'
import { useI18n } from './i18n'
import { EvaluationPage } from './pages/Evaluation'
import { InboxPage } from './pages/Inbox'
import { KnowledgePage } from './pages/Knowledge'
import { LoginPage } from './pages/Login'
import { SettingsPage } from './pages/Settings'
import { TicketPage } from './pages/Ticket'

function Page({ user }: { user: User }) {
  const { t } = useI18n()
  const path = usePath()
  const ticket = path.match(/^\/tickets\/([^/]+)$/)
  if (ticket) return <TicketPage key={ticket[1]} id={decodeURIComponent(ticket[1])} />
  if (path === '/') return <InboxPage />
  if (path === '/kb') return <KnowledgePage admin={user.role === 'admin'} />
  if (path === '/evals') return <EvaluationPage admin={user.role === 'admin'} />
  if (path === '/settings') return user.role === 'admin' ? <SettingsPage /> : <Empty title={t('admin_only')} />
  return <Empty title={t('not_found')} />
}

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [checked, setChecked] = useState(false)

  useEffect(() => {
    const out = () => setUser(null)
    window.addEventListener('tg-logged-out', out)
    api
      .me()
      .then(setUser)
      .catch(() => undefined)
      .finally(() => setChecked(true))
    return () => window.removeEventListener('tg-logged-out', out)
  }, [])

  if (!checked) return <Loading />
  if (!user) return <LoginPage onLogin={setUser} />
  const logout = async () => {
    await api.logout().catch(() => undefined)
    navigate('/')
    setUser(null)
  }
  return (
    <Shell user={user} onLogout={logout}>
      <Page user={user} />
    </Shell>
  )
}
