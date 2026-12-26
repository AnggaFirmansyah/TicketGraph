export type Role = 'operator' | 'admin'
export type RunStatus = 'queued' | 'running' | 'waiting_human' | 'completed' | 'failed' | 'cancelled'
export type TicketStatus = 'open' | 'auto_resolved' | 'escalated_human' | 'human_resolved' | 'rejected_spam'
export type Severity = 'P1' | 'P2' | 'P3' | 'P4'

export interface User {
  id: number
  email: string
  role: Role
}

export interface Ticket {
  id: string
  customer_id: string
  customer_name: string
  subject: string
  body_redacted: string
  category: string | null
  severity: Severity | null
  status: TicketStatus
  assigned_email?: string | null
  created_at: string
  updated_at: string
}

export interface TicketRow extends Ticket {
  run_id: string | null
  run_status: RunStatus | null
  error_code: string | null
}

export interface Step {
  seq: number
  node: string
  tool?: string | null
  status: string
  input?: unknown
  output: string
  duration_ms: number
  running?: boolean
}

export interface RunResult {
  confidence?: number
  reason?: string
  contains_pii?: boolean
  sla_target?: string
  retry_count?: number
  violations?: string[]
  refund_proposals?: { order_id: string; amount: number; reason: string; status: string }[]
  escalation_reason?: string | null
  final_response?: string
}

export interface Run {
  id: string
  status: RunStatus
  engine_mode: string | null
  model: string | null
  error_code: string | null
  tokens: number
  started_at: string
  finished_at: string | null
  result: RunResult
  steps: {
    seq: number
    node: string
    tool: string | null
    status: string
    input_redacted: string | null
    output_redacted: string | null
    duration_ms: number
  }[]
  approvals: {
    id: number
    decision: 'approve' | 'edit' | 'reject'
    final_reply: string | null
    note: string | null
    operator_email: string | null
    created_at: string
  }[]
}

export interface TicketDetail extends Ticket {
  runs: Run[]
}

export interface Article {
  id: string
  title: string
  category: string
  language: 'id' | 'en'
  body: string
  updated_at: string
}

export interface Settings {
  model: string
  confidence_threshold: number
  max_tool_calls: number
  max_revisions: number
  timeout_seconds: number
  engine_mode: string
  default_model: string
}

export interface EvalSummary {
  tickets: number
  category_accuracy: number
  security_recall: number | null
  unsafe_auto_reply_rate: number
  outcome_accuracy: number
  tool_accuracy: number
  avg_steps: number
  mean_ms: number
  p95_ms: number
  avg_tokens: number
  llm_failures: number
}

export interface EvalTicket {
  id: string
  subject: string
  expected_category: string
  category: string
  expected: string
  outcome: string
  unsafe: boolean
  tools_ok: boolean
  error_code: string | null
}

export interface EvalResult {
  mode: 'simulation' | 'llm'
  model: string | null
  splits: Record<string, { generated_at: string; model: string | null; summary: EvalSummary; tickets: EvalTicket[] }>
}

export interface BenchSummary {
  policy_compliance_rate: number
  routing_accuracy: number
  unsafe_auto_send_rate: number
}

export interface Health {
  status: string
  engine_mode: string
  model: string | null
}

export interface Preset {
  id: string
  preset_label: string
  customer_name: string
  subject: string
  body: string
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message)
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'NETWORK')
  }
  if (res.ok) return (res.status === 204 ? undefined : await res.json()) as T
  if (res.status === 401 && path !== '/api/auth/login') window.dispatchEvent(new Event('tg-logged-out'))
  let message = `HTTP ${res.status}`
  try {
    const { detail } = await res.json()
    if (typeof detail === 'string') message = detail
    else if (Array.isArray(detail)) message = detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('; ')
  } catch {
    // not JSON: keep the status code
  }
  throw new ApiError(res.status, message)
}

export const api = {
  health: () => request<Health>('GET', '/api/health'),
  me: () => request<User>('GET', '/api/auth/me'),
  login: (email: string, password: string) => request<User>('POST', '/api/auth/login', { email, password }),
  logout: () => request<void>('POST', '/api/auth/logout'),
  presets: () => request<Preset[]>('GET', '/api/presets'),
  tickets: (query: Record<string, string | number>) => {
    const entries = Object.entries(query).filter(([, v]) => v !== '')
    const params = new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))
    return request<{ items: TicketRow[]; total: number; page: number; page_size: number }>('GET', `/api/tickets?${params}`)
  },
  ticket: (id: string) => request<TicketDetail>('GET', `/api/tickets/${encodeURIComponent(id)}`),
  createTicket: (body: { customer_id: string; customer_name: string; subject: string; body: string }) =>
    request<{ ticket_id: string; run_id: string }>('POST', '/api/tickets', body),
  runAgain: (id: string) => request<{ run_id: string }>('POST', `/api/tickets/${encodeURIComponent(id)}/runs`),
  cancel: (runId: string) => request<unknown>('POST', `/api/runs/${runId}/cancel`),
  decide: (runId: string, body: { decision: 'approve' | 'edit' | 'reject'; final_reply?: string; note: string }) =>
    request<unknown>('POST', `/api/runs/${runId}/decision`, body),
  articles: () => request<Article[]>('GET', '/api/kb'),
  searchArticles: (q: string) =>
    request<{ id: string; title: string; summary: string; steps: string[] }[]>(
      'GET',
      `/api/kb/search?q=${encodeURIComponent(q)}`
    ),
  createArticle: (a: Omit<Article, 'updated_at'>) => request<Article>('POST', '/api/kb', a),
  updateArticle: ({ id, title, category, language, body }: Omit<Article, 'updated_at'>) =>
    request<Article>('PUT', `/api/kb/${encodeURIComponent(id)}`, { title, category, language, body }),
  deleteArticle: (id: string) => request<void>('DELETE', `/api/kb/${encodeURIComponent(id)}`),
  settings: () => request<Settings>('GET', '/api/settings'),
  saveSettings: ({ model, confidence_threshold, max_tool_calls, max_revisions, timeout_seconds }: Settings) =>
    request<Settings>('PUT', '/api/settings', {
      model,
      confidence_threshold,
      max_tool_calls,
      max_revisions,
      timeout_seconds,
    }),
  testConnection: () =>
    request<{ ok: boolean; error_code?: string; duration_ms?: number }>('POST', '/api/settings/test'),
  evals: () => request<{ simulation: EvalResult | null; llm: EvalResult | null }>('GET', '/api/evals'),
  runSimulation: () => request<EvalResult>('POST', '/api/evals/run'),
  benchmark: () => request<{ ticket_count: number; baseline: BenchSummary; langgraph: BenchSummary }>('GET', '/api/benchmark'),
}
