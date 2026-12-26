import { useCallback, useEffect, useRef, useState } from 'react'
import type { Step } from './api'

export function navigate(path: string) {
  window.history.pushState(null, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
  window.scrollTo(0, 0)
}

export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname)
  useEffect(() => {
    const update = () => setPath(window.location.pathname)
    window.addEventListener('popstate', update)
    return () => window.removeEventListener('popstate', update)
  }, [])
  return path
}

/** Load data, keep the old data while reloading, and ignore answers that arrive late. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const latest = useRef(0)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(async () => {
    const call = ++latest.current
    try {
      const result = await load()
      if (call !== latest.current) return
      setData(result)
      setError(null)
    } catch (err) {
      if (call === latest.current) setError(err as Error)
    }
  }, deps)
  useEffect(() => {
    void reload()
    return () => {
      latest.current++
    }
  }, [reload])
  return { data, error, reload, setData }
}

const EVENT_TYPES = [
  'step_started',
  'step_finished',
  'tool_called',
  'tool_result',
  'draft_rejected',
  'waiting_human',
  'completed',
  'failed',
]

/**
 * Follow a run. The browser reconnects by itself and sends Last-Event-ID; if the server refuses the
 * connection it gives up, so we reopen from the last step we have.
 */
export function useRunSteps(runId: string | null, onStop: () => void) {
  const [steps, setSteps] = useState<Step[]>([])
  const [connection, setConnection] = useState<'connecting' | 'live' | 'reconnecting'>('connecting')
  const stopped = useRef(onStop)
  stopped.current = onStop

  useEffect(() => {
    setSteps([])
    setConnection('connecting')
    if (!runId) return
    let source: EventSource
    let timer: number | undefined
    let last = 0

    const handle = (event: MessageEvent<string>) => {
      const data = JSON.parse(event.data)
      if (data.seq <= last) return
      last = data.seq
      const type = event.type
      if (type === 'waiting_human' || type === 'completed' || type === 'failed') {
        setSteps((old) => old.filter((s) => !s.running))
        if (type !== 'waiting_human') source.close()
        stopped.current()
      } else if (type !== 'draft_rejected') {
        const running = type === 'step_started' || type === 'tool_called'
        const step: Step = {
          seq: data.seq,
          node: data.node,
          tool: data.tool,
          status: running ? 'running' : data.status,
          input: data.input,
          output: data.summary ?? '',
          duration_ms: data.duration_ms ?? 0,
          running,
        }
        setSteps((old) => [...old.filter((s) => !s.running), step])
      }
    }
    const open = () => {
      source = new EventSource(`/api/runs/${runId}/events?after=${last}`)
      source.onopen = () => setConnection('live')
      source.onerror = () => {
        setConnection('reconnecting')
        if (source.readyState === EventSource.CLOSED) timer = window.setTimeout(open, 2000)
      }
      for (const type of EVENT_TYPES) source.addEventListener(type, handle as EventListener)
    }
    open()
    return () => {
      window.clearTimeout(timer)
      source.close()
    }
  }, [runId])

  return { steps, connection }
}
