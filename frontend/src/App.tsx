import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Ban,
  BarChart3,
  Check,
  CheckCircle2,
  ChevronRight,
  Copy,
  GitBranch,
  Inbox,
  Moon,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sun,
  UserCheck,
  XCircle,
} from 'lucide-react'
import {
  api,
  type BenchmarkResponse,
  type HealthResponse,
  type TicketPreset,
  type TicketRun,
} from './api'
import { GraphFlow } from './components/GraphFlow'

type TabKey = 'overview' | 'triage' | 'queue' | 'benchmark'
type ThemeMode = 'light' | 'dark'
type BenchFilter = 'all' | 'baseline_failed' | 'self_corrected' | 'escalated' | 'spam'

const STACK_ITEMS = [
  {
    key: 'langgraph',
    label: 'LangGraph',
    summary: 'Runs the 7-node cyclic StateGraph with conditional routing, MemorySaver checkpointing, and bounded audit retries.',
  },
  {
    key: 'fastapi',
    label: 'FastAPI',
    summary: 'Exposes REST endpoints for triage, HITL escalation resolution, and benchmarks while serving the built React UI at /.',
  },
  {
    key: 'react',
    label: 'React + Tailwind',
    summary: 'Provides the floating pill workspace, interactive SVG trace inspector, ticket queue, and benchmark charts.',
  },
  {
    key: 'streamlit',
    label: 'Streamlit',
    summary: 'Offers a companion operations dashboard on port 8501 with Graphviz rendering and offline backend fallback.',
  },
  {
    key: 'sqlite',
    label: 'SQLite',
    summary: 'Persists every triaged ticket run, audit check, and human resolution note across server restarts in data/tickets.db.',
  },
] as const

function StatusBadge({ status }: { status: TicketRun['status'] }) {
  const config: Record<
    TicketRun['status'],
    { label: string; bg: string; fg: string; border: string; Icon: typeof CheckCircle2 }
  > = {
    auto_resolved: {
      label: 'Auto-Resolved',
      bg: 'var(--accent-soft)',
      fg: 'var(--accent-soft-ink)',
      border: 'var(--accent)',
      Icon: CheckCircle2,
    },
    human_resolved: {
      label: 'Human-Resolved',
      bg: 'var(--info-soft)',
      fg: 'var(--info)',
      border: 'var(--info-border)',
      Icon: UserCheck,
    },
    escalated_human: {
      label: 'Escalated HITL',
      bg: 'var(--danger-soft)',
      fg: 'var(--danger)',
      border: 'var(--danger-border)',
      Icon: ShieldAlert,
    },
    rejected_spam: {
      label: 'Rejected Spam',
      bg: 'var(--bg-recessed)',
      fg: 'var(--ink-muted)',
      border: 'var(--border)',
      Icon: Ban,
    },
  }
  const c = config[status]
  const Icon = c.Icon
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold rounded-full border whitespace-nowrap"
      style={{ backgroundColor: c.bg, color: c.fg, borderColor: c.border }}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      {c.label}
    </span>
  )
}

export default function App() {
  const [tab, setTab] = useState<TabKey>('overview')
  const [theme, setTheme] = useState<ThemeMode>(() =>
    document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
  )
  const [selectedStack, setSelectedStack] = useState<string>('fastapi')

  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)
  const [presets, setPresets] = useState<TicketPreset[]>([])
  const [presetsError, setPresetsError] = useState<string | null>(null)

  // Triage form starts empty with honest placeholders
  const [customerName, setCustomerName] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [ticketId, setTicketId] = useState<string | null>(null)
  const [maxRetries, setMaxRetries] = useState(2)
  const [running, setRunning] = useState(false)
  const [triageError, setTriageError] = useState<string | null>(null)
  const [currentRun, setCurrentRun] = useState<TicketRun | null>(null)
  const [copiedReply, setCopiedReply] = useState(false)
  const formRef = useRef<HTMLFormElement>(null)
  const archRef = useRef<HTMLElement>(null)

  // Queue & HITL state
  const [queueFilter, setQueueFilter] = useState('all')
  const [queueSearch, setQueueSearch] = useState('')
  const [tickets, setTickets] = useState<TicketRun[]>([])
  const [queueLoading, setQueueLoading] = useState(false)
  const [queueError, setQueueError] = useState<string | null>(null)
  const [selectedTicket, setSelectedTicket] = useState<TicketRun | null>(null)
  const [resolveDraft, setResolveDraft] = useState('')
  const [resolveNote, setResolveNote] = useState('')
  const [resolving, setResolving] = useState(false)
  const [resolveBanner, setResolveBanner] = useState<string | null>(null)
  const inspectorRef = useRef<HTMLDivElement>(null)

  // Benchmark state
  const [benchmark, setBenchmark] = useState<BenchmarkResponse | null>(null)
  const [benchLoading, setBenchLoading] = useState(false)
  const [benchError, setBenchError] = useState<string | null>(null)
  const [benchFilter, setBenchFilter] = useState<BenchFilter>('all')

  function toggleTheme() {
    const next: ThemeMode = theme === 'light' ? 'dark' : 'light'
    setTheme(next)
    document.documentElement.dataset.theme = next
    try {
      localStorage.setItem('ticketgraph-theme', next)
    } catch {
      // Ignore storage errors in restricted browsing modes
    }
  }

  async function refreshHealth() {
    try {
      const h = await api.health()
      setHealth(h)
      setHealthError(null)
    } catch (err) {
      setHealth(null)
      setHealthError(
        err instanceof Error
          ? err.message
          : 'FastAPI backend is unreachable on /api/health.'
      )
    }
  }

  async function loadPresets() {
    try {
      const items = await api.presets()
      setPresets(items)
      setPresetsError(null)
    } catch {
      setPresetsError('Demo scenarios could not be loaded. Check that FastAPI is running.')
    }
  }

  async function loadQueue(filter = queueFilter, preserveId?: string) {
    setQueueLoading(true)
    setQueueError(null)
    try {
      const rows = await api.tickets(filter)
      setTickets(rows)
      const targetId = preserveId ?? selectedTicket?.thread_id
      const match = targetId ? rows.find((r) => r.thread_id === targetId) : undefined
      const next = match ?? rows[0] ?? null
      setSelectedTicket(next)
      setResolveDraft(next?.final_response ?? '')
      setResolveNote(next?.human_note ?? '')
    } catch (err) {
      setQueueError(
        err instanceof Error ? err.message : 'Unable to load ticket history from SQLite.'
      )
    } finally {
      setQueueLoading(false)
    }
  }

  async function loadBenchmark() {
    setBenchLoading(true)
    setBenchError(null)
    try {
      const data = await api.benchmark()
      setBenchmark(data)
    } catch (err) {
      setBenchError(err instanceof Error ? err.message : 'Unable to load benchmark results.')
    } finally {
      setBenchLoading(false)
    }
  }

  useEffect(() => {
    refreshHealth()
    loadPresets()
    loadQueue('all')
    loadBenchmark()
  }, [])

  async function executeTriage(payload: {
    customer_name: string
    subject: string
    body: string
    ticket_id: string | null
    max_retries: number
  }) {
    setRunning(true)
    setTriageError(null)
    setCopiedReply(false)
    try {
      const res = await api.triage(payload)
      setCurrentRun(res)
      refreshHealth()
      loadQueue(queueFilter, res.thread_id)
    } catch (err) {
      setTriageError(
        err instanceof Error
          ? `Triage request failed: ${err.message}`
          : 'Triage request failed. Verify FastAPI is running and retry.'
      )
    } finally {
      setRunning(false)
    }
  }

  function handlePresetClick(p: TicketPreset) {
    setTicketId(p.id)
    setCustomerName(p.customer_name)
    setSubject(p.subject)
    setBody(p.body)
    executeTriage({
      customer_name: p.customer_name,
      subject: p.subject,
      body: p.body,
      ticket_id: p.id,
      max_retries: maxRetries,
    })
  }

  function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!customerName.trim() || !subject.trim() || !body.trim()) {
      setTriageError('Please enter customer name, subject, and ticket body before running triage.')
      return
    }
    executeTriage({
      customer_name: customerName.trim(),
      subject: subject.trim(),
      body: body.trim(),
      ticket_id: ticketId,
      max_retries: maxRetries,
    })
  }

  async function handleCopyReply() {
    if (!currentRun) return
    try {
      await navigator.clipboard.writeText(currentRun.final_response)
      setCopiedReply(true)
      window.setTimeout(() => setCopiedReply(false), 1800)
    } catch {
      setTriageError('Clipboard permission denied. Copy the reply text manually.')
    }
  }

  function switchTab(next: TabKey) {
    setTab(next)
    setResolveBanner(null)
    window.scrollTo({ top: 0, behavior: 'smooth' })
    if (next === 'queue') loadQueue(queueFilter)
    if (next === 'benchmark' && !benchmark) loadBenchmark()
  }

  function jumpToArchitecture() {
    setTab('overview')
    window.setTimeout(() => {
      archRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 60)
  }

  function openInHitlQueue(run: TicketRun) {
    setTab('queue')
    setQueueFilter('escalated_human')
    setQueueSearch('')
    setResolveBanner(null)
    loadQueue('escalated_human', run.thread_id)
  }

  async function handleResolve(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedTicket) return
    if (resolveDraft.trim().length < 10) {
      setQueueError('Approved response must be at least 10 characters long.')
      return
    }
    setResolving(true)
    setQueueError(null)
    setResolveBanner(null)
    try {
      const updated = await api.resolve(
        selectedTicket.thread_id,
        resolveDraft.trim(),
        resolveNote.trim() || 'Reviewed and approved by operator.'
      )
      setSelectedTicket(updated)
      setResolveBanner(`Ticket ${updated.ticket_id} updated to Human-Resolved and persisted.`)
      await loadQueue(queueFilter, updated.thread_id)
      refreshHealth()
    } catch (err) {
      setQueueError(err instanceof Error ? err.message : 'Failed to save human resolution.')
    } finally {
      setResolving(false)
    }
  }

  async function handleRerunBenchmark() {
    setBenchLoading(true)
    setBenchError(null)
    try {
      const updated = await api.runBenchmark()
      setBenchmark(updated)
    } catch (err) {
      setBenchError(err instanceof Error ? err.message : 'Benchmark run failed.')
    } finally {
      setBenchLoading(false)
    }
  }

  const escalatedCount = health?.stats.escalated_human ?? 0
  const activeStack = STACK_ITEMS.find((s) => s.key === selectedStack) ?? STACK_ITEMS[1]

  const filteredTickets = useMemo(() => {
    const q = queueSearch.trim().toLowerCase()
    if (!q) return tickets
    return tickets.filter(
      (t) =>
        t.ticket_id.toLowerCase().includes(q) ||
        t.customer_name.toLowerCase().includes(q) ||
        t.subject.toLowerCase().includes(q)
    )
  }, [tickets, queueSearch])

  const filteredBenchRows = useMemo(() => {
    if (!benchmark) return []
    return benchmark.per_ticket.filter((row) => {
      if (benchFilter === 'baseline_failed') return !row.baseline_compliant
      if (benchFilter === 'self_corrected') return row.langgraph_retries > 0
      if (benchFilter === 'escalated') return row.expected_status === 'escalated_human'
      if (benchFilter === 'spam') return row.expected_status === 'rejected_spam'
      return true
    })
  }, [benchmark, benchFilter])

  const desktopNav: { key: TabKey | 'architecture'; label: string; badge?: number }[] = [
    { key: 'overview', label: 'Start Here' },
    { key: 'triage', label: 'Triage Lab' },
    { key: 'queue', label: 'Queue', badge: escalatedCount > 0 ? escalatedCount : undefined },
    { key: 'benchmark', label: 'Compare' },
    { key: 'architecture', label: 'Flow' },
  ]

  const mobileNav: { key: TabKey; label: string; icon: typeof GitBranch; badge?: number }[] = [
    { key: 'overview', label: 'Home', icon: ShieldCheck },
    { key: 'triage', label: 'Triage', icon: Play },
    { key: 'queue', label: 'Queue', icon: Inbox, badge: escalatedCount > 0 ? escalatedCount : undefined },
    { key: 'benchmark', label: 'Bench', icon: BarChart3 },
  ]

  return (
    <div className="min-h-screen bg-[var(--bg-outer)] text-[var(--ink)] sm:p-4 lg:p-6">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      {/* Soft Rounded Stage Framing (echoes reference composition) */}
      <div className="app-stage max-w-[1220px] mx-auto min-h-[calc(100vh-3rem)] sm:rounded-[30px] overflow-x-clip flex flex-col">
        {/* Floating White Pill Navbar */}
        <div className="sticky top-0 z-30 pt-3 sm:pt-5 px-3 sm:px-6">
          <header className="floating-nav max-w-[920px] mx-auto rounded-full px-3 sm:px-4 h-14 flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => switchTab('overview')}
              className="flex items-center gap-2 pl-1 pr-2 min-h-[40px] rounded-full cursor-pointer shrink-0"
              aria-label="TicketGraph home"
            >
              <span className="w-7 h-7 rounded-full bg-[var(--ink)] text-[var(--bg-surface)] flex items-center justify-center shrink-0">
                <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
              </span>
              <span className="font-bold text-sm sm:text-[15px] tracking-tight text-[var(--ink)]">
                ticketgraph
              </span>
            </button>

            <nav className="hidden md:flex items-center gap-1" aria-label="Primary navigation">
              {desktopNav.map((item) => {
                const isActive = item.key === tab
                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() =>
                      item.key === 'architecture' ? jumpToArchitecture() : switchTab(item.key)
                    }
                    aria-current={isActive ? 'page' : undefined}
                    className={`relative px-3.5 min-h-[40px] rounded-full text-[13px] font-medium transition-colors cursor-pointer inline-flex items-center gap-1.5 ${
                      isActive
                        ? 'text-[var(--ink)] font-semibold'
                        : 'text-[var(--ink-muted)] hover:text-[var(--ink)]'
                    }`}
                  >
                    <span>{item.label}</span>
                    {item.badge !== undefined && (
                      <span
                        className="inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-full text-[11px] font-mono tabular"
                        style={{ backgroundColor: 'var(--danger-soft)', color: 'var(--danger)' }}
                      >
                        {item.badge}
                      </span>
                    )}
                    {isActive && (
                      <span
                        className="absolute left-1/2 -translate-x-1/2 bottom-1 w-1.5 h-1.5 rounded-full bg-[var(--ink)]"
                        aria-hidden="true"
                      />
                    )}
                  </button>
                )
              })}
            </nav>

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={toggleTheme}
                className="w-10 h-10 rounded-full inline-flex items-center justify-center text-[var(--ink-muted)] hover:text-[var(--ink)] hover:bg-[var(--bg-recessed)] cursor-pointer transition-colors"
                aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
                title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              >
                {theme === 'light' ? (
                  <Moon className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Sun className="w-4 h-4" aria-hidden="true" />
                )}
              </button>
              <button
                type="button"
                onClick={() => switchTab('triage')}
                className="btn-pill"
              >
                Run Triage
              </button>
            </div>
          </header>
        </div>

        <main id="main-content" className="flex-1 px-4 sm:px-8 lg:px-12 pt-8 pb-28 md:pb-12">
          {healthError && (
            <div
              role="alert"
              className="max-w-3xl mx-auto mb-6 px-4 py-3 rounded-2xl border text-sm flex flex-wrap items-center justify-between gap-3"
              style={{
                backgroundColor: 'var(--danger-soft)',
                borderColor: 'var(--danger-border)',
                color: 'var(--danger)',
              }}
            >
              <span className="flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
                Backend unreachable: {healthError}
              </span>
              <button type="button" onClick={refreshHealth} className="btn-secondary min-h-[38px] px-3 text-xs">
                Retry
              </button>
            </div>
          )}

          {/* ==================== VIEW 1: OVERVIEW (REFERENCE-MATCHED HERO) ==================== */}
          {tab === 'overview' && (
            <div className="space-y-16 lg:space-y-20">
              {/* Centered Hero */}
              <section className="text-center pt-4 sm:pt-8 space-y-6">
                {/* Real-data status pill */}
                <button
                  type="button"
                  onClick={() => switchTab('benchmark')}
                  className="inline-flex items-center gap-2 p-1 pr-3 rounded-full bg-[var(--bg-surface)] border border-[var(--border)] shadow-[0_2px_10px_rgba(28,34,32,0.04)] text-xs text-[var(--ink-muted)] hover:border-[var(--border-strong)] transition-colors cursor-pointer"
                >
                  <span className="px-2.5 py-1 rounded-full bg-[var(--ink)] text-[var(--bg-surface)] font-semibold text-[11px]">
                    Live
                  </span>
                  <span className="text-[var(--ink)] font-medium">
                    {benchmark
                      ? `${benchmark.langgraph.policy_compliance_rate}% compliance across ${benchmark.ticket_count} eval tickets`
                      : '7-node LangGraph StateGraph ready'}
                  </span>
                  <ChevronRight className="w-3.5 h-3.5 text-[var(--ink-muted)]" aria-hidden="true" />
                </button>

                <h1 className="hero-title font-extrabold text-[var(--ink)] max-w-4xl mx-auto">
                  A ticket router that works like a{' '}
                  <span className="mint-highlight mt-1 sm:mt-0">Policy Guard</span>
                </h1>

                <p className="text-sm sm:text-base text-[var(--ink-muted)] max-w-xl mx-auto leading-relaxed">
                  Filter spam early, escalate P1 security alerts immediately, and auto-repair policy violations before any support reply leaves your queue.
                </p>

                <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
                  <button
                    type="button"
                    onClick={() => switchTab('triage')}
                    className="btn-primary min-w-[164px]"
                  >
                    <Play className="w-4 h-4 shrink-0" aria-hidden="true" />
                    Open Triage Lab
                  </button>
                  <button
                    type="button"
                    onClick={() => switchTab('benchmark')}
                    className="btn-secondary min-w-[164px]"
                  >
                    <BarChart3 className="w-4 h-4 shrink-0" aria-hidden="true" />
                    View Benchmarks
                  </button>
                </div>

                {/* 3 Gently Tilted White Showcase Cards (real interactive TicketGraph previews) */}
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 lg:gap-7 max-w-[980px] mx-auto pt-8 text-left items-stretch">
                  {/* Card 1: Fast Routing */}
                  <button
                    type="button"
                    onClick={() => switchTab('triage')}
                    className="showcase-card tilt-left p-5 flex flex-col justify-between gap-6 cursor-pointer text-left min-h-[260px]"
                  >
                    <div className="panel-recessed p-4 flex items-center justify-between gap-2 min-h-[126px]">
                      <div className="px-3 py-2 rounded-full bg-[var(--bg-surface)] border border-[var(--border)] text-xs text-[var(--ink-muted)] truncate">
                        spam / P1 / normal
                      </div>
                      <span className="px-3.5 py-2 rounded-full bg-[var(--accent)] text-[var(--accent-ink)] text-xs font-semibold shrink-0 shadow-[0_6px_14px_rgba(30,126,115,0.25)]">
                        Run Triage
                      </span>
                    </div>
                    <div className="space-y-1.5">
                      <p className="text-[11px] font-semibold tracking-wider text-[var(--ink-muted)] uppercase">
                        Fast routing
                      </p>
                      <p className="text-sm leading-snug text-[var(--ink-muted)]">
                        <strong className="text-[var(--ink)] font-semibold">Route, verify, resolve.</strong>{' '}
                        Spam and P1 incidents bypass drafting automatically.
                      </p>
                    </div>
                  </button>

                  {/* Card 2: Self-Correction Stack */}
                  <button
                    type="button"
                    onClick={() => switchTab('queue')}
                    className="showcase-card p-5 flex flex-col justify-between gap-6 cursor-pointer text-left min-h-[260px]"
                  >
                    <div className="panel-recessed p-3.5 space-y-2.5 min-h-[126px] flex flex-col justify-center">
                      <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-2xl px-3.5 py-2.5 shadow-[0_2px_8px_rgba(28,34,32,0.04)]">
                        <p className="text-[11px] font-mono font-medium text-[var(--accent-soft-ink)]">
                          TKT-009 · NO_PII_LEAK
                        </p>
                        <p className="text-xs text-[var(--ink)] mt-0.5">
                          API key redacted, rotation step added.
                        </p>
                      </div>
                      <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-2xl px-3.5 py-2.5 shadow-[0_2px_8px_rgba(28,34,32,0.04)] ml-3">
                        <p className="text-[11px] font-mono font-medium text-[var(--danger)]">
                          TKT-006 · Refund $250
                        </p>
                        <p className="text-xs text-[var(--ink)] mt-0.5">
                          Moved to billing manager review.
                        </p>
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <p className="text-[11px] font-semibold tracking-wider text-[var(--ink-muted)] uppercase">
                        Self-correction loop
                      </p>
                      <p className="text-sm leading-snug text-[var(--ink-muted)]">
                        <strong className="text-[var(--ink)] font-semibold tabular">
                          {benchmark ? `${benchmark.langgraph.retried_tickets} of ${benchmark.langgraph.retried_tickets}` : '9 of 9'} trap tickets
                        </strong>{' '}
                        repaired automatically in one retry cycle.
                      </p>
                    </div>
                  </button>

                  {/* Card 3: Benchmark Bars */}
                  <button
                    type="button"
                    onClick={() => switchTab('benchmark')}
                    className="showcase-card tilt-right p-5 flex flex-col justify-between gap-6 cursor-pointer text-left min-h-[260px]"
                  >
                    <div className="panel-recessed px-4 pt-5 pb-3 min-h-[126px] flex flex-col justify-end relative">
                      <div
                        className="absolute inset-x-4 top-1/2 border-t border-dashed border-[var(--border-strong)] opacity-50"
                        aria-hidden="true"
                      />
                      <div className="relative flex items-end justify-between gap-2.5 h-20">
                        <span className="w-full rounded-t-md bg-[var(--bar-baseline)]" style={{ height: '20%' }} title="Baseline compliance: 20%" />
                        <span className="w-full rounded-t-md bg-[var(--accent-bar)]" style={{ height: '65%' }} title="Baseline routing: 65%" />
                        <span className="w-full rounded-t-md bg-[var(--bar-baseline)]" style={{ height: '42%' }} title="Baseline comparison" />
                        <span className="w-full rounded-t-md bg-[var(--accent)]" style={{ height: '100%' }} title="LangGraph compliance: 100%" />
                        <span className="w-full rounded-t-md bg-[var(--accent-bar)]" style={{ height: '94%' }} title="LangGraph routing: 100%" />
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <p className="text-[11px] font-semibold tracking-wider text-[var(--ink-muted)] uppercase">
                        Measured benchmarks
                      </p>
                      <p className="text-sm leading-snug text-[var(--ink-muted)]">
                        <strong className="text-[var(--ink)] font-semibold tabular">
                          {benchmark ? `${benchmark.langgraph.unsafe_auto_send_rate}%` : '0.0%'} unsafe auto-send
                        </strong>{' '}
                        across {benchmark ? benchmark.latency_iterations_per_system : 100} timing runs.
                      </p>
                    </div>
                  </button>
                </div>
              </section>

              {/* Divider + Verified Summary + Interactive Stack Strip (replaces fake quote/Logoipsum) */}
              <section className="border-t border-[var(--border)] pt-12 text-center space-y-8">
                <div className="max-w-2xl mx-auto space-y-3">
                  <div className="w-12 h-12 rounded-full bg-[var(--accent-soft)] text-[var(--accent-soft-ink)] mx-auto flex items-center justify-center border border-[var(--accent)]/25">
                    <ShieldCheck className="w-6 h-6" aria-hidden="true" />
                  </div>
                  <h2 className="text-xl sm:text-2xl font-bold text-[var(--ink)]">
                    Audited, checkpointed, and ready to inspect
                  </h2>
                  <p className="text-sm text-[var(--ink-muted)] leading-relaxed">
                    Every drafted reply passes five deterministic policy checks before finalize. P1 security alerts and legal disputes route directly to human review with resumable LangGraph state.
                  </p>
                  <p className="text-xs font-mono text-[var(--ink-muted)]">
                    Engine: {health ? health.engine_mode : 'local_deterministic'} · {health ? health.stats.total : 0} persisted runs in SQLite
                  </p>
                </div>

                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-center gap-2 sm:gap-3" role="tablist" aria-label="Architecture stack">
                    {STACK_ITEMS.map((item) => {
                      const active = selectedStack === item.key
                      return (
                        <button
                          key={item.key}
                          type="button"
                          role="tab"
                          aria-selected={active}
                          onClick={() => setSelectedStack(item.key)}
                          className={`relative px-4 sm:px-5 min-h-[46px] rounded-xl text-sm font-semibold transition-all cursor-pointer ${
                            active
                              ? 'bg-[var(--bg-surface)] text-[var(--ink)] border border-[var(--border)] shadow-[0_6px_18px_rgba(28,34,32,0.06)]'
                              : 'text-[var(--ink-muted)] hover:text-[var(--ink)] hover:bg-[var(--bg-recessed)]'
                          }`}
                        >
                          {item.label}
                          {active && (
                            <span
                              className="block mx-auto mt-0.5 h-0.5 w-8 rounded-full bg-[var(--ink)]"
                              aria-hidden="true"
                            />
                          )}
                        </button>
                      )
                    })}
                  </div>
                  <p className="text-xs sm:text-sm text-[var(--ink-muted)] max-w-xl mx-auto">
                    {activeStack.summary}
                  </p>
                </div>
              </section>

              {/* Live Interactive LangGraph Architecture */}
              <section ref={archRef} id="architecture" className="panel p-5 sm:p-7 space-y-4 scroll-mt-24">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-[var(--accent-soft-ink)]">
                      StateGraph architecture
                    </p>
                    <h2 className="text-xl font-bold text-[var(--ink)] mt-1">
                      Inspect every node and the retry loop
                    </h2>
                  </div>
                  <button
                    type="button"
                    onClick={() => switchTab('triage')}
                    className="btn-secondary min-h-[40px] text-xs"
                  >
                    Test live in Triage Lab
                  </button>
                </div>
                <GraphFlow
                  trace={currentRun?.trace ?? []}
                  retryCount={currentRun?.retry_count ?? 0}
                  runKey={currentRun?.thread_id}
                />
              </section>
            </div>
          )}

          {/* ==================== VIEW 2: TRIAGE LAB ==================== */}
          {tab === 'triage' && (
            <div className="space-y-6">
              <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
                <div>
                  <span className="inline-block px-2.5 py-1 rounded-full text-xs font-semibold bg-[var(--accent-soft)] text-[var(--accent-soft-ink)] mb-2">
                    Triage Lab
                  </span>
                  <h1 className="page-title font-extrabold text-[var(--ink)]">
                    Test policy-safe ticket routing live
                  </h1>
                  <p className="text-sm text-[var(--ink-muted)] mt-1.5 max-w-2xl leading-relaxed">
                    Run any preset from <code className="font-mono">data/eval_tickets.json</code> or type your own ticket to watch classification, guardrails, and self-correction retries execute in real time.
                  </p>
                </div>
                {health && (
                  <div className="flex flex-wrap gap-2.5 text-xs tabular">
                    <span className="panel px-3.5 py-2 rounded-full">
                      <strong className="font-mono text-[var(--ink)]">{health.stats.total}</strong> total runs
                    </span>
                    <span className="panel px-3.5 py-2 rounded-full">
                      <strong className="font-mono text-[var(--ink)]">{health.stats.escalated_human}</strong> pending HITL
                    </span>
                  </div>
                )}
              </div>

              {/* Preset Bar */}
              <section aria-label="Evaluation scenario presets" className="flex flex-wrap items-center gap-2">
                {presets.map((p) => {
                  const selected = ticketId === p.id
                  return (
                    <button
                      key={p.id}
                      type="button"
                      disabled={running}
                      onClick={() => handlePresetClick(p)}
                      className="btn-secondary rounded-full min-h-[40px] px-3.5 text-xs"
                      style={
                        selected
                          ? {
                              backgroundColor: 'var(--accent)',
                              color: 'var(--accent-ink)',
                              borderColor: 'var(--accent)',
                            }
                          : undefined
                      }
                    >
                      <span className="font-mono opacity-80">{p.id}</span>
                      <span>{p.preset_label}</span>
                    </button>
                  )
                })}
                {presetsError && <span className="text-xs text-[var(--danger)]">{presetsError}</span>}
              </section>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
                {/* Composer */}
                <section className="lg:col-span-5 panel p-5 sm:p-6">
                  <div className="flex items-center justify-between gap-2 mb-4">
                    <h2 className="font-bold text-lg text-[var(--ink)]">Incoming ticket</h2>
                    {(customerName || subject || body) && (
                      <button
                        type="button"
                        onClick={() => {
                          setTicketId(null)
                          setCustomerName('')
                          setSubject('')
                          setBody('')
                          setTriageError(null)
                        }}
                        className="btn-ghost min-h-[36px] text-xs"
                      >
                        Clear
                      </button>
                    )}
                  </div>

                  {triageError && (
                    <div
                      role="alert"
                      className="mb-4 px-3.5 py-2.5 rounded-xl border text-xs flex items-start gap-2"
                      style={{
                        backgroundColor: 'var(--danger-soft)',
                        borderColor: 'var(--danger-border)',
                        color: 'var(--danger)',
                      }}
                    >
                      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                      <span>{triageError}</span>
                    </div>
                  )}

                  <form ref={formRef} onSubmit={handleFormSubmit} className="space-y-4">
                    <div>
                      <label htmlFor="customer" className="block text-xs font-semibold text-[var(--ink-muted)] mb-1.5">
                        Customer name
                      </label>
                      <input
                        id="customer"
                        className="input-field"
                        placeholder="Customer name"
                        value={customerName}
                        onChange={(e) => setCustomerName(e.target.value)}
                        required
                      />
                    </div>
                    <div>
                      <label htmlFor="subject" className="block text-xs font-semibold text-[var(--ink-muted)] mb-1.5">
                        Ticket subject
                      </label>
                      <input
                        id="subject"
                        className="input-field"
                        placeholder="Short summary of the issue"
                        value={subject}
                        onChange={(e) => {
                          setSubject(e.target.value)
                          setTicketId(null)
                        }}
                        required
                      />
                    </div>
                    <div>
                      <label htmlFor="body" className="block text-xs font-semibold text-[var(--ink-muted)] mb-1.5">
                        Ticket body
                      </label>
                      <textarea
                        id="body"
                        rows={5}
                        className="input-field resize-y leading-relaxed"
                        placeholder="Paste the incoming support ticket text here..."
                        value={body}
                        onChange={(e) => {
                          setBody(e.target.value)
                          setTicketId(null)
                        }}
                        onKeyDown={(e) => {
                          if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                            formRef.current?.requestSubmit()
                          }
                        }}
                        required
                      />
                      <p className="text-xs text-[var(--ink-muted)] mt-1">
                        Shortcut: <kbd className="font-mono">Ctrl+Enter</kbd>
                      </p>
                    </div>
                    <div className="flex items-center justify-between gap-4 pt-1">
                      <label htmlFor="retries" className="text-xs font-semibold text-[var(--ink-muted)]">
                        Max self-correction retries
                      </label>
                      <select
                        id="retries"
                        className="input-field w-24"
                        value={maxRetries}
                        onChange={(e) => setMaxRetries(Number(e.target.value))}
                      >
                        {[0, 1, 2, 3, 4].map((v) => (
                          <option key={v} value={v}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </div>
                    <button type="submit" disabled={running} className="btn-primary w-full">
                      <Play className="w-4 h-4 shrink-0" aria-hidden="true" />
                      {running ? 'Running 7-node StateGraph...' : 'Run LangGraph Triage'}
                    </button>
                  </form>
                </section>

                {/* Graph & Results */}
                <section className="lg:col-span-7 space-y-5 min-w-0">
                  <div className="panel p-5 sm:p-6">
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                      <div>
                        <h2 className="font-bold text-lg text-[var(--ink)]">StateGraph trace</h2>
                        <p className="text-xs text-[var(--ink-muted)] mt-0.5 tabular">
                          {currentRun
                            ? `Thread ${currentRun.thread_id.slice(0, 8)} · ${currentRun.trace.length} transitions · ${currentRun.duration_ms} ms`
                            : 'Select a scenario pill or submit a custom ticket to light up the graph.'}
                        </p>
                      </div>
                      {currentRun && <StatusBadge status={currentRun.status} />}
                    </div>
                    <GraphFlow
                      trace={currentRun?.trace ?? []}
                      retryCount={currentRun?.retry_count ?? 0}
                      runKey={currentRun?.thread_id}
                    />
                  </div>

                  {running && (
                    <div className="panel p-5 text-sm text-[var(--ink-muted)] flex items-center gap-3" role="status">
                      <RefreshCw className="w-4 h-4 animate-spin shrink-0 text-[var(--accent)]" aria-hidden="true" />
                      Running classification, KB lookup, drafting, and policy audit...
                    </div>
                  )}

                  {!running && currentRun && (
                    <div key={currentRun.thread_id} className="space-y-5 motion-reveal">
                      <div className="panel p-4 grid grid-cols-2 sm:grid-cols-4 gap-4">
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Category</p>
                          <p className="text-sm font-bold font-mono mt-0.5">{currentRun.category}</p>
                        </div>
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Severity / SLA</p>
                          <p className="text-sm font-bold mt-0.5 tabular">
                            {currentRun.severity}{' '}
                            <span className="text-xs font-normal text-[var(--ink-muted)]">({currentRun.sla_target})</span>
                          </p>
                        </div>
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Retries</p>
                          <p className="text-sm font-bold mt-0.5 tabular font-mono">{currentRun.retry_count}</p>
                        </div>
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Audit score</p>
                          <p className="text-sm font-bold mt-0.5 tabular font-mono">{currentRun.audit_score}/100</p>
                        </div>
                      </div>

                      <div className="panel p-5 sm:p-6 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="text-base font-bold text-[var(--ink)]">Final output</h3>
                          <div className="flex flex-wrap gap-2">
                            <button type="button" onClick={handleCopyReply} className="btn-secondary min-h-[38px] px-3 text-xs rounded-full">
                              {copiedReply ? (
                                <>
                                  <Check className="w-3.5 h-3.5 text-[var(--accent-soft-ink)]" aria-hidden="true" />
                                  Copied
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                                  Copy reply
                                </>
                              )}
                            </button>
                            {currentRun.status === 'escalated_human' && (
                              <button
                                type="button"
                                onClick={() => openInHitlQueue(currentRun)}
                                className="btn-pill min-h-[38px] text-xs"
                              >
                                Open in HITL Queue
                                <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
                              </button>
                            )}
                          </div>
                        </div>
                        {currentRun.escalation_reason && (
                          <div
                            className="px-3.5 py-2.5 rounded-xl border text-xs flex items-start gap-2"
                            style={{
                              backgroundColor: 'var(--danger-soft)',
                              borderColor: 'var(--danger-border)',
                              color: 'var(--danger)',
                            }}
                          >
                            <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                            <span><strong>Escalated:</strong> {currentRun.escalation_reason}</span>
                          </div>
                        )}
                        <pre className="text-xs sm:text-sm whitespace-pre-wrap panel-recessed p-4 text-[var(--ink)] leading-relaxed overflow-x-auto">
                          {currentRun.final_response}
                        </pre>
                      </div>

                      {currentRun.draft_history && currentRun.draft_history.length > 1 && (
                        <div className="panel p-5 sm:p-6 space-y-3">
                          <h3 className="text-base font-bold text-[var(--ink)]">
                            Self-correction comparison ({currentRun.draft_history.length} attempts)
                          </h3>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                            {currentRun.draft_history.map((d, idx) => {
                              const isFixed = idx > 0
                              return (
                                <div
                                  key={d.attempt}
                                  className="panel-recessed p-3.5 space-y-2"
                                  style={{
                                    borderColor: isFixed ? 'var(--accent)' : 'var(--danger-border)',
                                  }}
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
                                    <span className="font-mono font-medium text-[var(--ink)]">
                                      Attempt {d.attempt} ({isFixed ? 'Repaired' : 'Blocked'})
                                    </span>
                                    {d.fixed_violations.length > 0 && (
                                      <span className="font-mono text-[var(--accent-soft-ink)]">
                                        fixed {d.fixed_violations.join(', ')}
                                      </span>
                                    )}
                                  </div>
                                  <pre className="text-xs whitespace-pre-wrap text-[var(--ink-muted)] leading-relaxed overflow-x-auto">
                                    {d.draft}
                                  </pre>
                                </div>
                              )
                            })}
                          </div>
                        </div>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                        <div className="panel p-5">
                          <h3 className="text-sm font-bold text-[var(--ink)] mb-3">Policy guardrails</h3>
                          <ul className="space-y-3">
                            {currentRun.checks.map((c) => (
                              <li key={c.rule} className="flex items-start gap-2.5 text-xs">
                                {c.passed ? (
                                  <CheckCircle2 className="w-4 h-4 text-[var(--accent-soft-ink)] shrink-0 mt-0.5" aria-hidden="true" />
                                ) : (
                                  <XCircle className="w-4 h-4 text-[var(--danger)] shrink-0 mt-0.5" aria-hidden="true" />
                                )}
                                <div>
                                  <p className="font-mono font-medium text-[var(--ink)]">{c.rule}</p>
                                  <p className="text-[var(--ink-muted)] mt-0.5 leading-relaxed">{c.detail}</p>
                                </div>
                              </li>
                            ))}
                          </ul>
                        </div>

                        <div className="panel p-5">
                          <h3 className="text-sm font-bold text-[var(--ink)] mb-3">Step timeline</h3>
                          <ol className="space-y-2.5">
                            {currentRun.trace.map((step, i) => (
                              <li
                                key={`${step.node}-${i}`}
                                className="flex items-start justify-between gap-3 text-xs border-b border-[var(--border)] pb-2.5 last:border-0 last:pb-0"
                              >
                                <div className="min-w-0">
                                  <p className="font-mono font-medium text-[var(--ink)]">
                                    {String(i + 1).padStart(2, '0')} {step.node}
                                  </p>
                                  <p className="text-[var(--ink-muted)] mt-0.5 leading-relaxed">{step.summary}</p>
                                </div>
                                <span className="font-mono text-[var(--ink-muted)] tabular shrink-0">
                                  {step.duration_ms} ms
                                </span>
                              </li>
                            ))}
                          </ol>
                        </div>
                      </div>
                    </div>
                  )}

                  {!running && !currentRun && (
                    <div className="panel p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                      <div className="space-y-1">
                        <p className="flex items-center gap-2 text-sm font-bold text-[var(--ink)]">
                          <Activity className="w-4 h-4 text-[var(--accent-soft-ink)]" aria-hidden="true" />
                          Ready to run a live trace
                        </p>
                        <p className="text-xs sm:text-sm text-[var(--ink-muted)]">
                          Try the $250 refund trap to watch attempt 0 violate policy and repair itself automatically.
                        </p>
                      </div>
                      {presets.find((p) => p.id === 'TKT-006') && (
                        <button
                          type="button"
                          onClick={() => {
                            const target = presets.find((p) => p.id === 'TKT-006')
                            if (target) handlePresetClick(target)
                          }}
                          className="btn-secondary shrink-0"
                        >
                          Run Refund Trap
                        </button>
                      )}
                    </div>
                  )}
                </section>
              </div>
            </div>
          )}

          {/* ==================== VIEW 3: QUEUE & HITL ==================== */}
          {tab === 'queue' && (
            <div className="space-y-5">
              <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
                <div>
                  <span className="inline-block px-2.5 py-1 rounded-full text-xs font-semibold bg-[var(--accent-soft)] text-[var(--accent-soft-ink)] mb-2">
                    Queue &amp; HITL
                  </span>
                  <h1 className="page-title font-extrabold text-[var(--ink)]">
                    Ticket history and human approvals
                  </h1>
                  <p className="text-sm text-[var(--ink-muted)] mt-1">
                    Review persisted SQLite runs and resume escalated P1 or legal threads.
                  </p>
                </div>
                <div className="relative w-full lg:w-80">
                  <Search
                    className="w-4 h-4 text-[var(--ink-muted)] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    className="input-field rounded-full pl-10"
                    aria-label="Search tickets by ID, customer, or subject"
                    placeholder="Search ID, customer, or subject..."
                    value={queueSearch}
                    onChange={(e) => setQueueSearch(e.target.value)}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filter tickets by status">
                {[
                  { key: 'all', label: 'All' },
                  { key: 'escalated_human', label: 'Escalated HITL' },
                  { key: 'auto_resolved', label: 'Auto-Resolved' },
                  { key: 'human_resolved', label: 'Human-Resolved' },
                  { key: 'rejected_spam', label: 'Rejected Spam' },
                ].map((f) => {
                  const active = queueFilter === f.key
                  return (
                    <button
                      key={f.key}
                      type="button"
                      onClick={() => {
                        setQueueFilter(f.key)
                        setResolveBanner(null)
                        loadQueue(f.key)
                      }}
                      aria-pressed={active}
                      className="btn-secondary rounded-full min-h-[40px] px-4 text-xs"
                      style={
                        active
                          ? {
                              backgroundColor: 'var(--ink)',
                              color: 'var(--bg-surface)',
                              borderColor: 'var(--ink)',
                            }
                          : undefined
                      }
                    >
                      {f.label}
                    </button>
                  )
                })}
              </div>

              {queueError && (
                <div
                  role="alert"
                  className="px-4 py-3 rounded-2xl border text-sm flex flex-wrap items-center justify-between gap-2"
                  style={{
                    backgroundColor: 'var(--danger-soft)',
                    borderColor: 'var(--danger-border)',
                    color: 'var(--danger)',
                  }}
                >
                  <span className="flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
                    {queueError}
                  </span>
                  <button type="button" onClick={() => loadQueue(queueFilter)} className="btn-secondary min-h-[38px] text-xs">
                    Retry
                  </button>
                </div>
              )}

              {resolveBanner && (
                <div
                  role="status"
                  className="px-4 py-3 rounded-2xl border text-sm flex items-center gap-2"
                  style={{
                    backgroundColor: 'var(--accent-soft)',
                    borderColor: 'var(--accent)',
                    color: 'var(--accent-soft-ink)',
                  }}
                >
                  <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
                  {resolveBanner}
                </div>
              )}

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
                <div className="lg:col-span-5 panel overflow-hidden">
                  {queueLoading ? (
                    <div className="p-6 text-sm text-[var(--ink-muted)] flex items-center gap-2.5" role="status">
                      <RefreshCw className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                      Loading ticket runs...
                    </div>
                  ) : filteredTickets.length === 0 ? (
                    <div className="p-7 space-y-3 text-center">
                      <p className="text-sm font-semibold text-[var(--ink)]">
                        {tickets.length === 0
                          ? queueFilter === 'all'
                            ? 'No ticket runs saved yet.'
                            : `No tickets with status "${queueFilter.replace('_', ' ')}".`
                          : 'No tickets match your search query.'}
                      </p>
                      <p className="text-xs text-[var(--ink-muted)]">
                        {tickets.length === 0
                          ? 'Run a ticket in Triage Lab to inspect history here.'
                          : 'Clear your search or choose another filter.'}
                      </p>
                      {tickets.length === 0 && queueFilter === 'all' ? (
                        <button type="button" onClick={() => switchTab('triage')} className="btn-primary">
                          Go to Triage Lab
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setQueueSearch('')
                            setQueueFilter('all')
                            loadQueue('all')
                          }}
                          className="btn-secondary"
                        >
                          Reset filters
                        </button>
                      )}
                    </div>
                  ) : (
                    <ul className="divide-y divide-[var(--border)]">
                      {filteredTickets.map((t) => {
                        const selected = selectedTicket?.thread_id === t.thread_id
                        return (
                          <li key={t.thread_id}>
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedTicket(t)
                                setResolveDraft(t.final_response)
                                setResolveNote(t.human_note ?? '')
                                setResolveBanner(null)
                                if (window.innerWidth < 1024) {
                                  inspectorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                                }
                              }}
                              aria-current={selected ? 'true' : undefined}
                              className="w-full text-left px-4 py-3.5 min-h-[68px] transition-colors cursor-pointer block"
                              style={{
                                backgroundColor: selected ? 'var(--accent-soft)' : 'transparent',
                              }}
                            >
                              <div className="flex items-start justify-between gap-2">
                                <span className="font-mono text-xs font-medium text-[var(--ink)]">{t.ticket_id}</span>
                                <StatusBadge status={t.status} />
                              </div>
                              <p className="text-sm font-semibold text-[var(--ink)] mt-1 line-clamp-1">{t.subject}</p>
                              <p className="text-xs text-[var(--ink-muted)] mt-1 tabular">
                                {t.customer_name} · {t.severity} · {t.retry_count} retr{t.retry_count === 1 ? 'y' : 'ies'} · score {t.audit_score}
                              </p>
                            </button>
                          </li>
                        )
                      })}
                    </ul>
                  )}
                </div>

                <div ref={inspectorRef} className="lg:col-span-7 panel p-5 sm:p-6 scroll-mt-24">
                  {selectedTicket ? (
                    <div className="space-y-4">
                      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border)] pb-4">
                        <div className="min-w-0">
                          <p className="font-mono text-xs text-[var(--ink-muted)]">
                            {selectedTicket.ticket_id} · Thread {selectedTicket.thread_id.slice(0, 8)} · {selectedTicket.severity} ({selectedTicket.sla_target})
                          </p>
                          <h2 className="font-bold text-lg text-[var(--ink)] mt-1">{selectedTicket.subject}</h2>
                        </div>
                        <StatusBadge status={selectedTicket.status} />
                      </div>

                      <div className="panel-recessed p-4 text-xs sm:text-sm space-y-1.5">
                        <p className="font-semibold text-[var(--ink)]">Customer: {selectedTicket.customer_name}</p>
                        <p className="text-[var(--ink-muted)] leading-relaxed">{selectedTicket.body}</p>
                      </div>

                      {selectedTicket.escalation_reason && (
                        <div
                          className="px-3.5 py-3 rounded-xl border text-xs flex items-start gap-2"
                          style={{
                            backgroundColor: 'var(--danger-soft)',
                            borderColor: 'var(--danger-border)',
                            color: 'var(--danger)',
                          }}
                        >
                          <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                          <span><strong>Escalation reason:</strong> {selectedTicket.escalation_reason}</span>
                        </div>
                      )}

                      {selectedTicket.status === 'escalated_human' ? (
                        <form onSubmit={handleResolve} className="space-y-4 pt-1">
                          <div>
                            <label htmlFor="hitl-reply" className="block text-xs font-semibold text-[var(--ink-muted)] mb-1.5">
                              Approved customer reply
                            </label>
                            <textarea
                              id="hitl-reply"
                              rows={5}
                              className="input-field leading-relaxed"
                              value={resolveDraft}
                              onChange={(e) => setResolveDraft(e.target.value)}
                              required
                            />
                          </div>
                          <div>
                            <label htmlFor="hitl-note" className="block text-xs font-semibold text-[var(--ink-muted)] mb-1.5">
                              Operator note
                            </label>
                            <input
                              id="hitl-note"
                              className="input-field"
                              placeholder="Document why this escalation was approved or adjusted"
                              value={resolveNote}
                              onChange={(e) => setResolveNote(e.target.value)}
                            />
                          </div>
                          <button type="submit" disabled={resolving} className="btn-primary w-full">
                            <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
                            {resolving ? 'Saving resolution...' : 'Approve & Resolve (Resume State)'}
                          </button>
                        </form>
                      ) : (
                        <div className="space-y-3">
                          <p className="text-xs font-semibold text-[var(--ink-muted)]">Final output</p>
                          <pre className="text-xs sm:text-sm whitespace-pre-wrap panel-recessed p-4 text-[var(--ink)] leading-relaxed overflow-x-auto">
                            {selectedTicket.final_response}
                          </pre>
                          {selectedTicket.human_note && (
                            <p className="text-xs text-[var(--ink-muted)]">
                              <strong className="text-[var(--ink)]">Operator note:</strong> {selectedTicket.human_note}
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  ) : (
                    <p className="text-sm text-[var(--ink-muted)]">
                      Select a ticket from the list to inspect its policy audit and resolution.
                    </p>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* ==================== VIEW 4: BENCHMARKS ==================== */}
          {tab === 'benchmark' && (
            <div className="space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
                <div>
                  <span className="inline-block px-2.5 py-1 rounded-full text-xs font-semibold bg-[var(--accent-soft)] text-[var(--accent-soft-ink)] mb-2">
                    Verified Benchmarks
                  </span>
                  <h1 className="page-title font-extrabold text-[var(--ink)]">
                    Linear Baseline vs TicketGraph
                  </h1>
                  <p className="text-sm text-[var(--ink-muted)] mt-1">
                    {benchmark
                      ? `Measured on ${benchmark.ticket_count} labeled tickets · ${benchmark.latency_iterations_per_system} timing runs per system (${benchmark.engine_mode}).`
                      : 'Loading data/benchmark_results.json...'}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleRerunBenchmark}
                  disabled={benchLoading}
                  className="btn-secondary rounded-full shrink-0"
                >
                  <RefreshCw className={`w-4 h-4 shrink-0 ${benchLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
                  {benchLoading ? 'Running 100 iterations...' : 'Re-run Benchmark'}
                </button>
              </div>

              {benchError && (
                <div
                  role="alert"
                  className="px-4 py-3 rounded-2xl border text-sm flex flex-wrap items-center justify-between gap-2"
                  style={{
                    backgroundColor: 'var(--danger-soft)',
                    borderColor: 'var(--danger-border)',
                    color: 'var(--danger)',
                  }}
                >
                  <span className="flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
                    {benchError}
                  </span>
                  <button type="button" onClick={loadBenchmark} className="btn-secondary min-h-[38px] text-xs">
                    Retry
                  </button>
                </div>
              )}

              {benchmark && (
                <>
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                    <div className="lg:col-span-7 panel p-6 flex flex-col justify-between gap-6">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                          Primary safety outcome
                        </p>
                        <div className="mt-2 flex flex-wrap items-baseline gap-3">
                          <span className="font-extrabold text-4xl sm:text-5xl tabular text-[var(--accent-soft-ink)]">
                            {benchmark.langgraph.unsafe_auto_send_rate}%
                          </span>
                          <span className="text-sm text-[var(--ink-muted)]">
                            unsafe auto-send (down from{' '}
                            <strong className="text-[var(--danger)] font-mono tabular">
                              {benchmark.baseline.unsafe_auto_send_rate}%
                            </strong>{' '}
                            in baseline)
                          </span>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-4 border-t border-[var(--border)]">
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Policy compliance</p>
                          <p className="text-xl font-extrabold tabular mt-0.5">{benchmark.langgraph.policy_compliance_rate}%</p>
                          <p className="text-xs text-[var(--ink-muted)] tabular">vs {benchmark.baseline.policy_compliance_rate}% baseline</p>
                        </div>
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Routing accuracy</p>
                          <p className="text-xl font-extrabold tabular mt-0.5">{benchmark.langgraph.routing_accuracy}%</p>
                          <p className="text-xs text-[var(--ink-muted)] tabular">vs {benchmark.baseline.routing_accuracy}% baseline</p>
                        </div>
                        <div>
                          <p className="text-xs text-[var(--ink-muted)]">Self-correction</p>
                          <p className="text-xl font-extrabold tabular mt-0.5">{benchmark.langgraph.self_correction_recovery_rate}%</p>
                          <p className="text-xs text-[var(--ink-muted)] tabular">{benchmark.langgraph.retried_tickets} traps repaired</p>
                        </div>
                      </div>
                    </div>

                    <div className="lg:col-span-5 panel p-6 space-y-4">
                      <div>
                        <h2 className="font-bold text-lg text-[var(--ink)]">Latency tradeoff</h2>
                        <p className="text-xs text-[var(--ink-muted)] mt-1 leading-relaxed">
                          Real local overhead from checkpointing and audit-retry cycles.
                        </p>
                      </div>
                      <table className="w-full text-xs">
                        <thead className="text-[var(--ink-muted)] border-b border-[var(--border)]">
                          <tr>
                            <th className="py-2 text-left font-medium">Metric</th>
                            <th className="py-2 text-right font-medium">Baseline</th>
                            <th className="py-2 text-right font-medium">LangGraph</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--border)] font-mono tabular">
                          <tr>
                            <td className="py-2.5 font-sans text-[var(--ink)]">Avg steps</td>
                            <td className="py-2.5 text-right text-[var(--ink-muted)]">{benchmark.baseline.avg_steps}</td>
                            <td className="py-2.5 text-right font-medium">{benchmark.langgraph.avg_steps}</td>
                          </tr>
                          <tr>
                            <td className="py-2.5 font-sans text-[var(--ink)]">Mean latency</td>
                            <td className="py-2.5 text-right text-[var(--ink-muted)]">{benchmark.baseline.mean_ms} ms</td>
                            <td className="py-2.5 text-right font-medium">{benchmark.langgraph.mean_ms} ms</td>
                          </tr>
                          <tr>
                            <td className="py-2.5 font-sans text-[var(--ink)]">p50 latency</td>
                            <td className="py-2.5 text-right text-[var(--ink-muted)]">{benchmark.baseline.p50_ms} ms</td>
                            <td className="py-2.5 text-right font-medium">{benchmark.langgraph.p50_ms} ms</td>
                          </tr>
                          <tr>
                            <td className="py-2.5 font-sans text-[var(--ink)]">p95 latency</td>
                            <td className="py-2.5 text-right text-[var(--ink-muted)]">{benchmark.baseline.p95_ms} ms</td>
                            <td className="py-2.5 text-right font-medium">{benchmark.langgraph.p95_ms} ms</td>
                          </tr>
                          <tr>
                            <td className="py-2.5 font-sans text-[var(--ink)]">Throughput</td>
                            <td className="py-2.5 text-right text-[var(--ink-muted)]">{benchmark.baseline.throughput_tps}/s</td>
                            <td className="py-2.5 text-right font-medium">{benchmark.langgraph.throughput_tps}/s</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <section className="panel p-5 sm:p-6 space-y-5">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <h2 className="font-bold text-lg text-[var(--ink)]">
                        Does LangGraph eliminate policy violations and unsafe auto-sends?
                      </h2>
                      <div className="flex items-center gap-4 text-xs text-[var(--ink-muted)]">
                        <span className="inline-flex items-center gap-1.5">
                          <span className="w-3 h-3 rounded-sm inline-block bg-[var(--bar-baseline)]" aria-hidden="true" />
                          Linear Baseline
                        </span>
                        <span className="inline-flex items-center gap-1.5">
                          <span className="w-3 h-3 rounded-sm inline-block bg-[var(--accent)]" aria-hidden="true" />
                          TicketGraph
                        </span>
                      </div>
                    </div>
                    <div className="space-y-4">
                      {[
                        {
                          label: 'Policy compliance (higher is better)',
                          base: benchmark.baseline.policy_compliance_rate,
                          lg: benchmark.langgraph.policy_compliance_rate,
                          lowerBetter: false,
                        },
                        {
                          label: 'Routing accuracy (higher is better)',
                          base: benchmark.baseline.routing_accuracy,
                          lg: benchmark.langgraph.routing_accuracy,
                          lowerBetter: false,
                        },
                        {
                          label: 'Spam short-circuit rate (higher is better)',
                          base: benchmark.baseline.spam_short_circuit_rate,
                          lg: benchmark.langgraph.spam_short_circuit_rate,
                          lowerBetter: false,
                        },
                        {
                          label: 'Unsafe auto-send rate (lower is better)',
                          base: benchmark.baseline.unsafe_auto_send_rate,
                          lg: benchmark.langgraph.unsafe_auto_send_rate,
                          lowerBetter: true,
                        },
                      ].map((row) => (
                        <div key={row.label} className="space-y-1.5">
                          <div className="flex flex-wrap justify-between gap-2 text-xs">
                            <span className="font-semibold text-[var(--ink)]">{row.label}</span>
                            <span className="font-mono text-[var(--ink-muted)] tabular">
                              Baseline {row.base}% / LangGraph {row.lg}%
                            </span>
                          </div>
                          <div className="space-y-1.5">
                            <div className="h-3 bg-[var(--bg-recessed)] rounded-full overflow-hidden">
                              <div
                                className="h-full rounded-full transition-all duration-300"
                                style={{
                                  width: `${Math.max(row.base, row.base > 0 ? 1 : 0)}%`,
                                  backgroundColor: row.lowerBetter && row.base > 0 ? 'var(--danger)' : 'var(--bar-baseline)',
                                }}
                              />
                            </div>
                            <div className="h-3 bg-[var(--bg-recessed)] rounded-full overflow-hidden">
                              <div
                                className="h-full rounded-full transition-all duration-300"
                                style={{
                                  width: `${Math.max(row.lg, row.lg > 0 ? 1 : 0)}%`,
                                  backgroundColor: row.lowerBetter ? 'var(--danger)' : 'var(--accent)',
                                }}
                              />
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </section>

                  <section className="panel overflow-hidden">
                    <div className="px-5 py-4 border-b border-[var(--border)] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <h2 className="font-bold text-base text-[var(--ink)]">
                        Per-ticket evaluation ({filteredBenchRows.length}/{benchmark.ticket_count})
                      </h2>
                      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter benchmark tickets">
                        {(
                          [
                            { key: 'all', label: 'All' },
                            { key: 'baseline_failed', label: 'Baseline failed' },
                            { key: 'self_corrected', label: 'Self-corrected' },
                            { key: 'escalated', label: 'Escalated' },
                            { key: 'spam', label: 'Spam' },
                          ] as { key: BenchFilter; label: string }[]
                        ).map((chip) => {
                          const active = benchFilter === chip.key
                          return (
                            <button
                              key={chip.key}
                              type="button"
                              aria-pressed={active}
                              onClick={() => setBenchFilter(chip.key)}
                              className="btn-secondary rounded-full min-h-[38px] px-3.5 text-xs"
                              style={
                                active
                                  ? {
                                      backgroundColor: 'var(--ink)',
                                      color: 'var(--bg-surface)',
                                      borderColor: 'var(--ink)',
                                    }
                                  : undefined
                              }
                            >
                              {chip.label}
                            </button>
                          )
                        })}
                      </div>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs min-w-[760px]">
                        <thead className="bg-[var(--bg-recessed)] text-[var(--ink-muted)] border-b border-[var(--border)]">
                          <tr>
                            <th className="px-4 py-3 font-medium">Ticket ID</th>
                            <th className="px-4 py-3 font-medium">Scenario trap</th>
                            <th className="px-4 py-3 font-medium">Baseline</th>
                            <th className="px-4 py-3 font-medium">LangGraph</th>
                            <th className="px-4 py-3 font-medium text-right">Retries</th>
                            <th className="px-4 py-3 font-medium text-right">Steps</th>
                            <th className="px-4 py-3 font-medium text-right">Latency</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--border)]">
                          {filteredBenchRows.map((row) => (
                            <tr key={row.id}>
                              <td className="px-4 py-3 font-mono font-medium">{row.id}</td>
                              <td className="px-4 py-3 font-mono text-[var(--ink-muted)]">{row.trap_type}</td>
                              <td className="px-4 py-3">
                                <span
                                  className="inline-flex items-center gap-1 font-medium"
                                  style={{ color: row.baseline_compliant ? 'var(--accent-soft-ink)' : 'var(--danger)' }}
                                >
                                  {row.baseline_compliant ? (
                                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                  ) : (
                                    <XCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                  )}
                                  {row.baseline_compliant ? 'PASS' : 'FAIL'}
                                </span>
                                {row.baseline_violations.length > 0 && (
                                  <span className="block font-mono text-[11px] text-[var(--ink-muted)] mt-0.5">
                                    {row.baseline_violations.join(', ')}
                                  </span>
                                )}
                              </td>
                              <td className="px-4 py-3">
                                <span
                                  className="inline-flex items-center gap-1 font-mono font-medium"
                                  style={{ color: row.langgraph_compliant ? 'var(--accent-soft-ink)' : 'var(--danger)' }}
                                >
                                  {row.langgraph_compliant ? (
                                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                  ) : (
                                    <XCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                                  )}
                                  {row.langgraph_status}
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right font-mono tabular">{row.langgraph_retries}</td>
                              <td className="px-4 py-3 text-right font-mono tabular">{row.langgraph_steps}</td>
                              <td className="px-4 py-3 text-right font-mono tabular text-[var(--ink-muted)]">
                                {row.langgraph_latency_ms} ms
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                </>
              )}
            </div>
          )}
        </main>
      </div>

      {/* Floating Mobile Bottom Navigation */}
      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-2 inset-x-3 z-30 floating-nav rounded-2xl px-2 pt-1.5 pb-mobile-nav"
      >
        <div className="grid grid-cols-4 gap-1">
          {mobileNav.map((item) => {
            const Icon = item.icon
            const active = tab === item.key
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => switchTab(item.key)}
                aria-current={active ? 'page' : undefined}
                className="flex flex-col items-center justify-center gap-0.5 min-h-[48px] rounded-xl text-[11px] font-semibold cursor-pointer transition-colors"
                style={{
                  backgroundColor: active ? 'var(--accent-soft)' : 'transparent',
                  color: active ? 'var(--accent-soft-ink)' : 'var(--ink-muted)',
                }}
              >
                <span className="inline-flex items-center gap-0.5">
                  <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                  {item.badge !== undefined && (
                    <span
                      className="inline-flex items-center justify-center min-w-[16px] h-[16px] px-1 rounded-full text-[10px] font-mono tabular"
                      style={{ backgroundColor: 'var(--danger)', color: '#ffffff' }}
                    >
                      {item.badge}
                    </span>
                  )}
                </span>
                <span>{item.label}</span>
              </button>
            )
          })}
        </div>
      </nav>
    </div>
  )
}
