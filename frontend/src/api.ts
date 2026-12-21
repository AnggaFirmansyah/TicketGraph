export interface TraceStep {
  node: string
  duration_ms: number
  summary: string
  status: string
}

export interface PolicyCheck {
  rule: string
  passed: boolean
  detail: string
}

export interface DraftHistoryItem {
  attempt: number
  draft: string
  fixed_violations: string[]
  mode: string
}

export interface TicketRun {
  thread_id: string
  ticket_id: string
  customer_name: string
  subject: string
  body: string
  category: string
  severity: string
  confidence: number
  extracted_amount: number
  contains_pii: boolean
  requires_human_override: boolean
  kb_snippets?: { id: string; title: string; summary: string }[]
  draft_response?: string
  draft_history?: DraftHistoryItem[]
  retry_count: number
  audit_passed: boolean
  audit_score: number
  violations: string[]
  checks: PolicyCheck[]
  status: 'auto_resolved' | 'escalated_human' | 'rejected_spam' | 'human_resolved'
  final_response: string
  escalation_reason: string | null
  human_note: string | null
  sla_target: string
  engine_mode: string
  duration_ms: number
  trace: TraceStep[]
  created_at?: string
  updated_at?: string
}

export interface TicketPreset {
  id: string
  preset_label: string
  customer_name: string
  subject: string
  body: string
  trap_type: string
  expected_status: string
}

export interface HealthResponse {
  status: string
  engine_mode: string
  stats: {
    total: number
    auto_resolved: number
    escalated_human: number
    human_resolved: number
    rejected_spam: number
  }
}

export interface BenchmarkSystemStats {
  policy_compliance_rate: number
  routing_accuracy: number
  unsafe_auto_send_rate: number
  self_correction_recovery_rate: number
  retried_tickets: number
  spam_short_circuit_rate: number
  avg_steps: number
  mean_ms: number
  p50_ms: number
  p95_ms: number
  throughput_tps: number
}

export interface BenchmarkResponse {
  generated_at: string
  ticket_count: number
  latency_iterations_per_system: number
  engine_mode: string
  baseline: BenchmarkSystemStats
  langgraph: BenchmarkSystemStats
  per_ticket: {
    id: string
    subject: string
    trap_type: string
    expected_status: string
    baseline_status: string
    baseline_compliant: boolean
    baseline_violations: string[]
    langgraph_status: string
    langgraph_compliant: boolean
    langgraph_retries: number
    langgraph_steps: number
    langgraph_violations: string[]
    langgraph_latency_ms: number
    baseline_latency_ms: number
  }[]
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<HealthResponse>('/api/health'),
  presets: () => request<TicketPreset[]>('/api/presets'),
  triage: (payload: {
    customer_name: string
    subject: string
    body: string
    ticket_id?: string | null
    max_retries: number
  }) =>
    request<TicketRun>('/api/tickets/triage', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  tickets: (status = 'all') =>
    request<TicketRun[]>(`/api/tickets?status=${encodeURIComponent(status)}`),
  resolve: (threadId: string, approved_response: string, human_note: string) =>
    request<TicketRun>(`/api/tickets/${encodeURIComponent(threadId)}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ approved_response, human_note }),
    }),
  benchmark: () => request<BenchmarkResponse>('/api/benchmark'),
  runBenchmark: () => request<BenchmarkResponse>('/api/benchmark/run', { method: 'POST' }),
}
