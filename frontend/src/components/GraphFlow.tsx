import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, RefreshCw } from 'lucide-react'
import type { TraceStep } from '../api'

interface GraphFlowProps {
  trace: TraceStep[]
  retryCount: number
  runKey?: string
}

interface NodeMeta {
  id: string
  label: string
  sub: string
  role: string
  description: string
  x: number
  y: number
}

const NODES: NodeMeta[] = [
  {
    id: 'intake_classify',
    label: 'intake_classify',
    sub: 'Router',
    role: 'Conditional router',
    description: 'Classifies category, severity, refund amount, PII patterns, and legal triggers.',
    x: 20,
    y: 120,
  },
  {
    id: 'reject_spam',
    label: 'reject_spam',
    sub: 'Close Spam',
    role: 'Terminal node',
    description: 'Short-circuits promotional spam immediately without touching KB or drafting.',
    x: 200,
    y: 24,
  },
  {
    id: 'retrieve_kb',
    label: 'retrieve_kb',
    sub: 'Policy KB',
    role: 'Process node',
    description: 'Looks up matching policy rules and resolution runbooks from the local KB.',
    x: 200,
    y: 120,
  },
  {
    id: 'draft_response',
    label: 'draft_response',
    sub: 'Compose',
    role: 'Process node',
    description: 'Generates the initial reply or applies targeted fixes during self-correction retries.',
    x: 375,
    y: 120,
  },
  {
    id: 'audit_policy',
    label: 'audit_policy',
    sub: '5 Guardrails',
    role: 'Guardrail router',
    description: 'Checks refund threshold, PII leak, SLA target, actionable steps, politeness, and HITL gates.',
    x: 550,
    y: 120,
  },
  {
    id: 'escalate_human',
    label: 'escalate_human',
    sub: 'HITL Queue',
    role: 'Terminal node',
    description: 'Routes P1 security incidents, legal disputes, or exhausted retries to a human operator.',
    x: 550,
    y: 222,
  },
  {
    id: 'finalize',
    label: 'finalize',
    sub: 'Auto-Send',
    role: 'Terminal node',
    description: 'Releases the verified, policy-compliant reply and records the final execution trace.',
    x: 725,
    y: 120,
  },
]

const NODE_W = 132
const NODE_H = 54

export function GraphFlow({ trace, retryCount, runKey }: GraphFlowProps) {
  const [selectedId, setSelectedId] = useState<string>('intake_classify')

  useEffect(() => {
    if (trace.length > 0) {
      setSelectedId(trace[trace.length - 1].node)
    } else {
      setSelectedId('intake_classify')
    }
  }, [runKey, trace.length])

  const visitMap = new Map<
    string,
    { order: number; visits: number; ms: number; status: string; summaries: string[] }
  >()
  trace.forEach((step, idx) => {
    const prev = visitMap.get(step.node)
    visitMap.set(step.node, {
      order: prev ? prev.order : idx + 1,
      visits: (prev?.visits ?? 0) + 1,
      ms: Number(((prev?.ms ?? 0) + step.duration_ms).toFixed(2)),
      status: step.status,
      summaries: prev ? [...prev.summaries, step.summary] : [step.summary],
    })
  })

  const edgeVisited = (a: string, b: string) => {
    for (let i = 0; i < trace.length - 1; i++) {
      if (trace[i].node === a && trace[i + 1].node === b) return true
    }
    return false
  }

  const hasRetryEdge = retryCount > 0 || edgeVisited('audit_policy', 'draft_response')
  const hasSpamEdge = edgeVisited('intake_classify', 'reject_spam')
  const hasFastEscalate = edgeVisited('intake_classify', 'escalate_human')
  const hasAuditEscalate = edgeVisited('audit_policy', 'escalate_human')

  const edgeStroke = (active: boolean, isAlert = false) => {
    if (active && isAlert) return 'var(--danger)'
    if (active) return 'var(--accent)'
    return 'var(--border-strong)'
  }

  const selectedMeta = NODES.find((n) => n.id === selectedId) ?? NODES[0]
  const selectedVisit = visitMap.get(selectedMeta.id)
  const selectedIsAlert =
    Boolean(selectedVisit) &&
    (selectedMeta.id === 'escalate_human' ||
      selectedVisit?.status === 'blocked' ||
      selectedVisit?.status === 'escalate')

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[var(--ink-muted)]">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-0.5 rounded-full inline-block bg-[var(--accent)]" aria-hidden="true" />
          Executed path
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-0.5 rounded-full inline-block bg-[var(--danger)]" aria-hidden="true" />
          Retry / escalation path
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-0.5 rounded-full inline-block bg-[var(--border-strong)]" aria-hidden="true" />
          Unvisited branch
        </span>
        <span className="sm:ml-auto text-xs">Click any node to inspect</span>
      </div>

      <div className="w-full overflow-x-auto pb-1">
        <svg
          key={runKey ?? 'idle'}
          viewBox="0 0 880 296"
          className="w-full min-w-[660px] h-auto block"
          role="group"
          aria-label="Interactive LangGraph TicketGraph execution flow"
        >
          <defs>
            <marker id="arrow-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--border-strong)" />
            </marker>
            <marker id="arrow-teal" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--accent)" />
            </marker>
            <marker id="arrow-alert" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--danger)" />
            </marker>
          </defs>

          <path
            d="M 86 120 L 86 51 L 198 51"
            fill="none"
            stroke={edgeStroke(hasSpamEdge)}
            strokeWidth={hasSpamEdge ? 2.4 : 1.3}
            markerEnd={hasSpamEdge ? 'url(#arrow-teal)' : 'url(#arrow-muted)'}
          />
          <text x="110" y="43" fontSize="10.5" fill={hasSpamEdge ? 'var(--accent-soft-ink)' : 'var(--ink-muted)'} fontFamily="IBM Plex Mono">
            spam
          </text>

          <line
            x1="152"
            y1="147"
            x2="198"
            y2="147"
            stroke={edgeStroke(edgeVisited('intake_classify', 'retrieve_kb'))}
            strokeWidth={edgeVisited('intake_classify', 'retrieve_kb') ? 2.4 : 1.3}
            markerEnd={edgeVisited('intake_classify', 'retrieve_kb') ? 'url(#arrow-teal)' : 'url(#arrow-muted)'}
          />

          <path
            d="M 86 174 L 86 249 L 548 249"
            fill="none"
            stroke={hasFastEscalate ? 'var(--danger)' : 'var(--border-strong)'}
            strokeWidth={hasFastEscalate ? 2.4 : 1.3}
            markerEnd={hasFastEscalate ? 'url(#arrow-alert)' : 'url(#arrow-muted)'}
          />
          <text x="108" y="241" fontSize="10.5" fill={hasFastEscalate ? 'var(--danger)' : 'var(--ink-muted)'} fontFamily="IBM Plex Mono">
            security / P1 fast-path
          </text>

          <line
            x1="332"
            y1="147"
            x2="373"
            y2="147"
            stroke={edgeStroke(edgeVisited('retrieve_kb', 'draft_response'))}
            strokeWidth={edgeVisited('retrieve_kb', 'draft_response') ? 2.4 : 1.3}
            markerEnd={edgeVisited('retrieve_kb', 'draft_response') ? 'url(#arrow-teal)' : 'url(#arrow-muted)'}
          />

          <line
            x1="507"
            y1="147"
            x2="548"
            y2="147"
            stroke={edgeStroke(edgeVisited('draft_response', 'audit_policy'))}
            strokeWidth={edgeVisited('draft_response', 'audit_policy') ? 2.4 : 1.3}
            markerEnd={edgeVisited('draft_response', 'audit_policy') ? 'url(#arrow-teal)' : 'url(#arrow-muted)'}
          />

          <line
            x1="682"
            y1="147"
            x2="723"
            y2="147"
            stroke={edgeStroke(edgeVisited('audit_policy', 'finalize'))}
            strokeWidth={edgeVisited('audit_policy', 'finalize') ? 2.4 : 1.3}
            markerEnd={edgeVisited('audit_policy', 'finalize') ? 'url(#arrow-teal)' : 'url(#arrow-muted)'}
          />
          <text x="688" y="139" fontSize="10.5" fill={edgeVisited('audit_policy', 'finalize') ? 'var(--accent-soft-ink)' : 'var(--ink-muted)'} fontFamily="IBM Plex Mono">
            pass
          </text>

          <line
            x1="616"
            y1="174"
            x2="616"
            y2="220"
            stroke={hasAuditEscalate ? 'var(--danger)' : 'var(--border-strong)'}
            strokeWidth={hasAuditEscalate ? 2.4 : 1.3}
            markerEnd={hasAuditEscalate ? 'url(#arrow-alert)' : 'url(#arrow-muted)'}
          />
          <text x="624" y="201" fontSize="10.5" fill={hasAuditEscalate ? 'var(--danger)' : 'var(--ink-muted)'} fontFamily="IBM Plex Mono">
            HITL / max retry
          </text>

          <path
            d="M 616 120 C 616 56, 441 56, 441 118"
            fill="none"
            stroke={edgeStroke(hasRetryEdge, true)}
            strokeWidth={hasRetryEdge ? 2.4 : 1.3}
            strokeDasharray={hasRetryEdge ? 'none' : '5 4'}
            markerEnd={hasRetryEdge ? 'url(#arrow-alert)' : 'url(#arrow-muted)'}
          />
          <text
            x="458"
            y="62"
            fontSize="10.5"
            fontWeight={hasRetryEdge ? '600' : '400'}
            fill={hasRetryEdge ? 'var(--danger)' : 'var(--ink-muted)'}
            fontFamily="IBM Plex Mono"
          >
            self-correction retry{retryCount > 0 ? ` (${retryCount}x)` : ''}
          </text>

          {NODES.map((n) => {
            const info = visitMap.get(n.id)
            const active = Boolean(info)
            const isAlert = active && (n.id === 'escalate_human' || info?.status === 'blocked' || info?.status === 'escalate')
            const isSelected = selectedId === n.id
            const fill = !active ? 'var(--bg-recessed)' : isAlert ? 'var(--danger-soft)' : 'var(--accent-soft)'
            const stroke = isSelected
              ? 'var(--ink)'
              : !active
                ? 'var(--border-strong)'
                : isAlert
                  ? 'var(--danger)'
                  : 'var(--accent)'

            return (
              <g
                key={n.id}
                transform={`translate(${n.x}, ${n.y})`}
                role="button"
                tabIndex={0}
                aria-pressed={isSelected}
                aria-label={`${n.label}: ${info ? `visited ${info.visits} time(s), ${info.ms} ms` : 'not executed'}`}
                onClick={() => setSelectedId(n.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    setSelectedId(n.id)
                  }
                }}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx="14"
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={isSelected ? 2.2 : active ? 1.7 : 1.1}
                />
                <text
                  x="11"
                  y="23"
                  fontSize="11"
                  fontWeight="500"
                  fill="var(--ink)"
                  fontFamily="IBM Plex Mono"
                >
                  {n.label}
                </text>
                <text
                  x="11"
                  y="40"
                  fontSize="10.5"
                  fill="var(--ink-muted)"
                  fontFamily="Plus Jakarta Sans"
                >
                  {info ? `${info.ms} ms${info.visits > 1 ? ` · ${info.visits}x` : ''}` : n.sub}
                </text>
                {info && (
                  <g transform={`translate(${NODE_W - 22}, 9)`}>
                    <rect width="16" height="16" rx="8" fill={isAlert ? 'var(--danger)' : 'var(--accent)'} />
                    <text
                      x="8"
                      y="11.5"
                      textAnchor="middle"
                      fontSize="9.5"
                      fontWeight="600"
                      fill="var(--bg-surface)"
                      fontFamily="IBM Plex Mono"
                    >
                      {info.order}
                    </text>
                  </g>
                )}
              </g>
            )
          })}
        </svg>
      </div>

      <div
        className="panel-recessed px-4 py-3 text-xs sm:text-sm"
        style={{
          borderColor: !selectedVisit
            ? 'var(--border)'
            : selectedIsAlert
              ? 'var(--danger-border)'
              : 'var(--accent)',
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            {selectedVisit ? (
              selectedIsAlert ? (
                <AlertTriangle className="w-4 h-4 text-[var(--danger)] shrink-0" aria-hidden="true" />
              ) : selectedVisit.visits > 1 ? (
                <RefreshCw className="w-4 h-4 text-[var(--accent-soft-ink)] shrink-0" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="w-4 h-4 text-[var(--accent-soft-ink)] shrink-0" aria-hidden="true" />
              )
            ) : (
              <Info className="w-4 h-4 text-[var(--ink-muted)] shrink-0" aria-hidden="true" />
            )}
            <span className="font-mono font-medium text-[var(--ink)]">{selectedMeta.label}</span>
            <span className="text-[var(--ink-muted)]">({selectedMeta.role})</span>
          </div>
          <span className="font-mono text-xs text-[var(--ink-muted)] tabular">
            {selectedVisit
              ? `Step ${selectedVisit.order} · ${selectedVisit.visits} run${selectedVisit.visits > 1 ? 's' : ''} · ${selectedVisit.ms} ms`
              : 'Not executed in current run'}
          </span>
        </div>
        <p className="text-xs text-[var(--ink-muted)] mt-1.5 leading-relaxed">
          {selectedVisit ? selectedVisit.summaries.join(' -> ') : selectedMeta.description}
        </p>
      </div>
    </div>
  )
}
