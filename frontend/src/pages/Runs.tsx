import { useState } from 'react'
import { useApi } from '../api'
import { ago, dur, host, int, KINDS, MODES, ms, pct, plural } from '../format'
import { go } from '../router'
import type { Json, Kind, Run } from '../types'
import { Empty, Flag, Problem, Seg, Status } from '../ui/bits'

const issues = (h: Json) => { const c = Object.values((h.issues ?? {}) as Record<string, number>).reduce((a, b) => a + b, 0); return plural(c, 'problem') }
const limit = (users: number | null | undefined, p95: number) => users ? `gives up near ${int(users)} users` : `held up, 95% answered within ${ms(p95)}`

/** One line that says how a run went. Works on the short summary that run lists carry. */
export function outcome(run: Run): string {
  const h = run.summary as Json | null
  if (run.status === 'failed') return run.error?.split('\n')[0].slice(0, 110) ?? 'Something went wrong'
  if (!h) return ''
  if (run.kind === 'explore') return h.avg_rating == null ? `${issues(h)} found` : `${issues(h)} found, ${pct(h.completion_rate)} finished the task, rated ${h.avg_rating}/10`
  if (run.kind === 'load') return limit(h.breaking_point_users, h.p95_ms)
  if (run.kind === 'chat_eval') return `${pct(h.pass_rate)} of answers right${h.hallucinations ? `, ${h.hallucinations} made up` : ''}`
  return `${issues(h)} found${h.load_p95_ms == null ? '' : `, ${limit(h.load_breaking_point_users, h.load_p95_ms)}`}`
}

export const runTitle = (r: Run) => r.name || `${MODES[r.kind].name} on ${host(r.target)}`

export function RunTable({ runs, picked, onPick }: { runs: Run[]; picked?: string[]; onPick?(id: string): void }) {
  return (
    <ul className="runs">
      {runs.map(r => (
        <li key={r.id}>
          {onPick && <input type="checkbox" checked={picked!.includes(r.id)} onChange={() => onPick(r.id)} aria-label={`Select ${runTitle(r)} to compare`} disabled={r.status !== 'completed'} />}
          <a href={`#/runs/${r.id}`}>
            <Flag kind={r.kind} />
            <span className="what"><b>{runTitle(r)}</b><span className="dim">{host(r.target)}</span></span>
            <span className="how">{outcome(r)}</span>
            <Status status={r.status} />
            <span className="when dim num">{ago(r.created_at)}{r.finished_at && r.started_at ? `, took ${dur(r.finished_at - r.started_at)}` : ''}</span>
          </a>
        </li>))}
    </ul>
  )
}

export default function Runs({ query }: { query: URLSearchParams }) {
  const kind = (query.get('kind') ?? 'all') as Kind | 'all'
  const { data, error } = useApi<Run[]>(`/runs?limit=200${kind === 'all' ? '' : `&kind=${kind}`}`, 4000)
  const [picked, setPicked] = useState<string[]>([])
  const pair = picked.map(id => data?.find(r => r.id === id)).filter(Boolean) as Run[]
  const same = pair.length === 2 && pair[0].kind === pair[1].kind
  const [older, newer] = [...pair].sort((a, b) => a.created_at - b.created_at)
  return (
    <div className="stack">
      <div className="between"><h1>Runs</h1><a className="btn" href="#/app">New test</a></div>
      <div className="between">
        <Seg label="Kind of test" hideLabel value={kind} options={[['all', 'All'], ...KINDS.map(k => [k, MODES[k].name] as [Kind, string])]} onChange={k => go(k === 'all' ? '/runs' : `/runs?kind=${k}`, true)} />
        {picked.length > 0 && <div className="row">
          <span className="dim">{pair.length < 2 ? 'Pick one more run to compare' : same ? '' : 'Pick two runs of the same kind'}</span>
          <button className="btn small" disabled={!same} onClick={() => go(`/compare?a=${older.id}&b=${newer.id}`)}>Compare</button>
          <button className="text" onClick={() => setPicked([])}>Clear</button>
        </div>}
      </div>
      <Problem error={error?.status ? error : undefined} />
      {data?.length ? <RunTable runs={data} picked={picked} onPick={id => setPicked(p => p.includes(id) ? p.filter(x => x !== id) : [...p.slice(-1), id])} />
        : data && <Empty figure="report" title="Nothing here yet"><p className="dim">Finished tests and their reports are kept here.</p><a className="btn" href="#/app">Send a test</a></Empty>}
    </div>
  )
}
