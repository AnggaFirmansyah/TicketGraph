import { BarChart3, BookOpen, GitBranch, Inbox, Languages, LogOut, Moon, Settings, Sun } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { api, type User } from '../api'
import { useLoad, usePath } from '../hooks'
import { useI18n, type Key } from '../i18n'
import { Link, Notice } from './ui'

const NAV: { path: string; label: Key; Icon: typeof Inbox; admin?: boolean }[] = [
  { path: '/', label: 'inbox', Icon: Inbox },
  { path: '/kb', label: 'knowledge', Icon: BookOpen },
  { path: '/evals', label: 'evaluation', Icon: BarChart3 },
  { path: '/settings', label: 'settings', Icon: Settings, admin: true },
]

const ICON_BUTTON =
  'w-10 h-10 rounded-full inline-flex items-center justify-center text-[var(--ink-muted)] hover:text-[var(--ink)] hover:bg-[var(--bg-recessed)] cursor-pointer transition-colors'

export function Preferences() {
  const { t, lang, setLang } = useI18n()
  const [theme, setTheme] = useState(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light')
  const toggleTheme = () => {
    const next = theme === 'light' ? 'dark' : 'light'
    document.documentElement.dataset.theme = next
    localStorage.setItem('ticketgraph-theme', next)
    setTheme(next)
  }
  const themeLabel = t(theme === 'light' ? 'theme_dark' : 'theme_light')
  return (
    <>
      <button type="button" className={ICON_BUTTON} onClick={() => setLang(lang === 'id' ? 'en' : 'id')} aria-label={t('switch_lang')} title={t('switch_lang')}>
        <Languages className="w-4 h-4" aria-hidden="true" />
      </button>
      <button type="button" className={ICON_BUTTON} onClick={toggleTheme} aria-label={themeLabel} title={themeLabel}>
        {theme === 'light' ? <Moon className="w-4 h-4" aria-hidden="true" /> : <Sun className="w-4 h-4" aria-hidden="true" />}
      </button>
    </>
  )
}

export function Shell({ user, onLogout, children }: { user: User; onLogout: () => void; children: ReactNode }) {
  const { t } = useI18n()
  const path = usePath()
  const health = useLoad(api.health, [])
  const items = NAV.filter((item) => !item.admin || user.role === 'admin')
  const isActive = (p: string) => (p === '/' ? path === '/' || path.startsWith('/tickets') : path.startsWith(p))

  return (
    <div className="min-h-screen bg-[var(--bg-outer)] text-[var(--ink)] sm:p-4 lg:p-6">
      <a href="#main-content" className="skip-link">
        {t('skip')}
      </a>
      <div className="app-stage max-w-[1400px] mx-auto min-h-screen sm:min-h-[calc(100vh-3rem)] sm:rounded-[30px] overflow-x-clip flex flex-col">
        <div className="sticky top-0 z-30 pt-3 sm:pt-5 px-3 sm:px-6">
          <header className="floating-nav max-w-[920px] mx-auto rounded-full px-3 sm:px-4 h-14 flex items-center justify-between gap-2">
            <Link to="/" className="flex items-center gap-2 pl-1 pr-2 min-h-[40px] rounded-full shrink-0" aria-label="TicketGraph">
              <span className="w-7 h-7 rounded-full bg-[var(--ink)] text-[var(--bg-surface)] flex items-center justify-center">
                <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
              </span>
              <span className="font-bold text-[15px] tracking-tight">ticketgraph</span>
            </Link>
            <nav className="hidden md:flex items-center gap-1" aria-label={t('nav')}>
              {items.map(({ path: p, label }) => (
                <Link
                  key={p}
                  to={p}
                  aria-current={isActive(p) ? 'page' : undefined}
                  className={`relative px-3.5 min-h-[40px] rounded-full text-[13px] inline-flex items-center ${
                    isActive(p) ? 'font-semibold' : 'font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]'
                  }`}
                >
                  {t(label)}
                  {isActive(p) && (
                    <span className="absolute left-1/2 -translate-x-1/2 bottom-1 w-1.5 h-1.5 rounded-full bg-[var(--ink)]" aria-hidden="true" />
                  )}
                </Link>
              ))}
            </nav>
            <div className="flex items-center">
              <Preferences />
              <button type="button" className={ICON_BUTTON} onClick={onLogout} aria-label={t('logout')} title={`${t('logout')} (${user.email})`}>
                <LogOut className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          </header>
        </div>

        <main id="main-content" tabIndex={-1} className="flex-1 px-4 sm:px-8 pt-8 pb-28 md:pb-12 outline-none">
          {health.data?.engine_mode === 'local_deterministic' && (
            <div className="mb-5">
              <Notice tone="info">{t('offline_banner')}</Notice>
            </div>
          )}
          {children}
        </main>

        <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-[var(--bg-surface)] border-t border-[var(--border)] flex pb-mobile-nav" aria-label={t('nav')}>
          {items.map(({ path: p, label, Icon }) => (
            <Link
              key={p}
              to={p}
              aria-current={isActive(p) ? 'page' : undefined}
              className={`flex-1 min-h-[56px] flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium ${
                isActive(p) ? 'text-[var(--accent)]' : 'text-[var(--ink-muted)]'
              }`}
            >
              <Icon className="w-5 h-5" aria-hidden="true" />
              {t(label)}
            </Link>
          ))}
        </nav>
      </div>
    </div>
  )
}
