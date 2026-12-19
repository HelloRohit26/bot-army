import { useApi } from '../api'
import { ago, int, ms, pct } from '../format'
import type { Run } from '../types'
import { Problem } from '../ui/bits'
import { runTitle } from './Runs'

interface Result { kind: string; metrics: { metric: string; a: number | null; b: number | null; delta: number | null; change: 'better' | 'worse' | 'same' }[]; improved: number; regressed: number; fixed_issues?: string[]; new_issues?: string[] }
const NAMES: Record<string, string> = {
  completion_rate: 'Finished the task', avg_rating: 'Average rating', nps: 'Would recommend (NPS)', issues_critical: 'Critical problems', issues_high: 'High problems',
  issues_medium: 'Medium problems', issues_low: 'Low problems', p50_ms: 'Typical response', p95_ms: '95% of responses within', p99_ms: '99% of responses within',
  error_rate: 'Errors', server_failure_rate: 'Server failures', rps: 'Requests per second', breaking_point_users: 'Breaking point (users)',
  pass_rate: 'Right answers', hallucinations: 'Made-up answers', correctness: 'Correct (of 5)', helpfulness: 'Helpful (of 5)', clarity: 'Clear (of 5)',
}
const show = (m: string, v: number | null) => v == null ? (m === 'breaking_point_users' ? 'not reached' : '–') : m.endsWith('_ms') ? ms(v) : m.endsWith('_rate') ? pct(v, 1) : Number.isInteger(v) ? int(v) : String(v)

export default function Compare({ query }: { query: URLSearchParams }) {
  const a = query.get('a'), b = query.get('b')
  const A = useApi<Run>(`/runs/${a}`).data, B = useApi<Run>(`/runs/${b}`).data
  const { data, error } = useApi<Result>(`/compare?a=${a}&b=${b}`)
  if (error) return <div className="stack"><h1>Compare</h1><Problem error={error} /><p><a href="#/runs">Pick two runs</a></p></div>
  if (!data || !A || !B) return <p className="dim">Loading…</p>
  const problems = (r: Run) => (r.summary?.issues as unknown[] | undefined)?.length ?? 0
  // bots wander, so for Explore say what was counted, not that the site itself got better
  const verdict = data.kind === 'explore' ? (problems(B) < problems(A) ? 'Fewer problems this time' : problems(B) > problems(A) ? 'More problems this time' : 'Same number of problems')
    : data.improved > data.regressed ? 'Better than before' : data.regressed > data.improved ? 'Worse than before' : data.improved ? 'Mixed result' : 'No change'
  return (
    <div className="stack-l">
      <div className="stack-s"><h1>{verdict}</h1><p className="dim">{data.improved} numbers got better, {data.regressed} got worse.</p></div>
      <div className="scroll"><table>
        <thead><tr><th>What</th><th className="r"><a href={`#/runs/${A.id}`}>{runTitle(A)}</a><br />{ago(A.created_at)}</th><th className="r"><a href={`#/runs/${B.id}`}>{runTitle(B)}</a><br />{ago(B.created_at)}</th><th className="r">Change</th></tr></thead>
        <tbody>{data.metrics.map(m => (
          <tr key={m.metric}><td>{NAMES[m.metric] ?? m.metric}</td><td className="r">{show(m.metric, m.a)}</td><td className="r"><b>{show(m.metric, m.b)}</b></td>
            <td className="r"><span className={`change ${m.change}`}>{m.change === 'same' ? 'same' : m.change === 'better' ? 'Better' : 'Worse'}</span></td></tr>))}
        </tbody></table></div>
      {data.kind === 'explore' && <div className="two">
        <section className="stack-s"><h2>Fixed ({data.fixed_issues!.length})</h2><ul className="plain">{data.fixed_issues!.map(t => <li key={t}>{t}</li>)}{!data.fixed_issues!.length && <li className="dim">Nothing fixed since the older run</li>}</ul></section>
        <section className="stack-s"><h2>New ({data.new_issues!.length})</h2><ul className="plain">{data.new_issues!.map(t => <li key={t}>{t}</li>)}{!data.new_issues!.length && <li className="dim">No new problems</li>}</ul></section>
      </div>}
      {data.kind === 'explore' && <p className="hint">Bots take different routes each time, so a problem can also be missing because nobody walked past it. Use the same seed for a fairer comparison.</p>}
    </div>
  )
}
