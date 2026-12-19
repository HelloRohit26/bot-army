// Everything the frontend knows about the backend goes through here.
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Demo, Kind, Run, RunEvent } from './types'

const TOKEN = 'botarmy-api-token'
export const getToken = () => localStorage.getItem(TOKEN) ?? ''
export const setToken = (t: string) => localStorage.setItem(TOKEN, t)

const OFFLINE = 'The backend is not running. Start it with: python -m botarmy serve'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

export async function api<T = any>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (getToken()) headers.Authorization = `Bearer ${getToken()}`
  let res: Response
  try {
    res = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch {
    throw new ApiError(0, OFFLINE)
  }
  const isJson = (res.headers.get('content-type') ?? '').includes('json')
  if (!res.ok) {
    const detail = isJson ? (await res.json()).detail : null
    if (res.status >= 500 && !detail) throw new ApiError(0, OFFLINE)
    throw new ApiError(res.status, Array.isArray(detail)
      ? detail.map(d => `${(d.loc ?? []).filter((x: unknown) => x !== 'body').join(' > ')}: ${d.msg}`).join('\n')
      : detail ?? `Request failed (${res.status})`)
  }
  return isJson ? res.json() : (res.text() as Promise<T>)
}

/** Load something and keep it fresh. `every` (ms) re-reads it while the tab is visible. */
export function useApi<T = any>(path: string | null, every = 0) {
  const [state, set] = useState<{ data?: T; error?: ApiError; path: string | null }>({ path })
  const reload = useCallback(async () => {
    if (!path) return
    try { const data = await api<T>(path); set({ data, path }) } catch (e) {
      set(s => ({ data: s.path === path ? s.data : undefined, error: e as ApiError, path }))
    }
  }, [path])
  useEffect(() => { void reload() }, [reload])
  useEffect(() => {
    if (!every) return
    const t = setInterval(() => { if (!document.hidden) void reload() }, every)
    return () => clearInterval(t)
  }, [every, reload])
  const fresh = state.path === path
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, reload }
}

/** Live events of a run over WebSocket: the history first, then new ones. Reconnects by itself. */
export function useRunEvents(runId: string, onEvents: (batch: RunEvent[]) => void) {
  const handler = useRef(onEvents)
  handler.current = onEvents
  useEffect(() => {
    let last = 0, closed = false, ws: WebSocket | undefined, retry = 0, queue: RunEvent[] = [], timer = 0
    const flush = () => { timer = 0; const q = queue; queue = []; if (q.length) handler.current(q) }
    const open = () => {
      if (closed) return
      const q = new URLSearchParams({ after: String(last) })
      if (getToken()) q.set('token', getToken())
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/runs/${runId}?${q}`)
      ws.onmessage = m => {
        const ev = JSON.parse(m.data) as RunEvent
        if (ev.type === 'ping' || ev.seq <= last) return
        last = ev.seq; retry = 0
        queue.push(ev)
        timer ||= window.setTimeout(flush, 60)            // batch: a load test sends many per second
      }
      ws.onclose = () => { if (!closed) setTimeout(open, Math.min(8000, 500 * 2 ** retry++)) }
    }
    const t = setTimeout(open)                            // lets React strict mode unmount first
    return () => { closed = true; clearTimeout(t); clearTimeout(timer); ws?.close() }
  }, [runId])
}

export const startRun = (kind: Kind, config: object, name = '') => api<Run>('/runs', { kind, config, name })

/** One click, no keys, no cost: start the demo site and send four no-AI bots to it. */
export async function runFreeDemo(): Promise<Run> {
  const demo = await api<Demo>('/demo/start', {})
  return startRun('explore', {
    url: demo.url, task: 'Explore the demo site and try its forms', bots: 4, parallel: 2, max_steps: 14,
    brain: { provider: 'monkey' }, persona_ids: ['builtin_01', 'builtin_03', 'builtin_10', 'builtin_12'],
  }, 'Free demo')
}
