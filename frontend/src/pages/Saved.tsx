import { useEffect, useRef } from 'react'
import { api, useApi } from '../api'
import { ago, host } from '../format'
import { go } from '../router'
import type { Plan, Run, Schedule } from '../types'
import { Confirm, Empty, Flag, Problem } from '../ui/bits'
import { toast } from '../ui/toast'

const EVERY: [number, string][] = [[0, 'Only by hand'], [15, 'Every 15 minutes'], [60, 'Every hour'], [360, 'Every 6 hours'], [1440, 'Every day'], [10080, 'Every week']]
const until = (ts: number) => { const m = Math.max(1, Math.round((ts - Date.now() / 1000) / 60)); return m < 90 ? `${m} min` : m < 2880 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} days` }

export default function Saved({ query }: { query: URLSearchParams }) {
  const plans = useApi<Plan[]>('/plans'), schedules = useApi<Schedule[]>('/schedules', 15000)
  const attempt = async (fn: () => Promise<unknown>) => { try { await fn() } catch (e) { toast((e as Error).message, 'bad') } finally { void plans.reload(); void schedules.reload() } }
  const run = (id: string) => attempt(async () => go(`/runs/${(await api<Run>(`/plans/${id}/run`, {})).id}`))
  const asked = useRef(false)                                // from Ctrl+K: "Run <saved test>"
  useEffect(() => { const id = query.get('run'); if (id && !asked.current) { asked.current = true; void run(id) } })
  const repeat = (plan: Plan, minutes: number) => attempt(async () => {
    for (const s of schedules.data ?? []) if (s.plan_id === plan.id) await api(`/schedules/${s.id}`, undefined, 'DELETE')
    if (minutes) await api('/schedules', { plan_id: plan.id, name: plan.name, every_minutes: minutes })
    toast(minutes ? `${plan.name} now runs by itself while the backend is on` : 'Schedule removed')
  })
  const remove = (plan: Plan) => attempt(async () => {
    for (const s of schedules.data ?? []) if (s.plan_id === plan.id) await api(`/schedules/${s.id}`, undefined, 'DELETE')
    await api(`/plans/${plan.id}`, undefined, 'DELETE')
  })
  return (
    <div className="stack">
      <div className="between"><h1>Saved tests</h1><a className="btn" href="#/app">New test</a></div>
      <Problem error={plans.error?.status ? plans.error : undefined} />
      {plans.data && !plans.data.length && <Empty figure="route" title="No saved tests"><p className="dim">Set up any test and choose "Save this test". You can then run it again with one click, or let it run every night.</p><a className="btn" href="#/app">Set up a test</a></Empty>}
      <ul className="rows">
        {plans.data?.map(p => {
          const s = schedules.data?.find(x => x.plan_id === p.id)
          return (
            <li key={p.id}>
              <div className="grow"><Flag kind={p.kind} /> <b>{p.name}</b><p className="dim">{host(p.config.url ?? p.config.endpoint?.url ?? p.config.explore?.url)}{s && <> · next run in {until(s.next_run_at!)}</>}{s?.last_run_id && <> · <a href={`#/runs/${s.last_run_id}`}>last scheduled run</a></>}</p>{s?.last_error && <p className="error">{s.last_error}</p>}</div>
              <select aria-label={`Repeat ${p.name}`} value={s?.every_minutes ?? 0} onChange={e => repeat(p, +e.target.value)} style={{ width: 190 }}>
                {EVERY.map(([m, t]) => <option key={m} value={m}>{t}</option>)}{s && !EVERY.some(([m]) => m === s.every_minutes) && <option value={s.every_minutes}>Every {s.every_minutes} minutes</option>}
              </select>
              <button className="btn small" onClick={() => run(p.id)}>Run now</button>
              <a className="text" href={`#/new/${p.kind}?plan=${p.id}`}>Edit</a>
              <Confirm label="Delete" sure="Really delete?" onYes={() => remove(p)} />
            </li>)
        })}
      </ul>
      {!!schedules.data?.length && <p className="hint">Schedules run while the backend is running. Last checked {ago(Date.now() / 1000)}.</p>}
    </div>
  )
}
