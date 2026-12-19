import { useState } from 'react'
import { compact, dur, int, ms, pct } from '../../format'
import type { Json } from '../../types'
import { Stipple } from '../../ui/Stipple'
import { LoadCharts } from './Live'

const NAMES: Record<string, string> = { p50_ms: 'Typical response', p95_ms: '95% of responses', p99_ms: '99% of responses', avg_ms: 'Average response', error_rate: 'Errors', server_failure_rate: 'Server failures', rps: 'Requests per second', check_pass_rate: 'Checks passed' }
const OPS: Record<string, string> = { '<': 'below', '<=': 'at most', '>': 'above', '>=': 'at least' }
const value = (metric: string, v: number | null) => v == null ? 'no data' : metric.endsWith('_ms') ? ms(v) : metric.endsWith('_rate') ? pct(v, 1) : String(v)

export function LoadReport({ s, cfg }: { s: Json; cfg: Json }) {
  const [hover, setHover] = useState<number | null>(null), m = s.metrics, bp = s.breaking_point
  return (
    <div className="stack-l">
      <section className={`answer ${bp ? '' : 'held'}`}>
        <div>
          <p>{bp ? 'Your server starts to struggle at' : 'Your server held up with'}</p>
          <b>{int(bp ? bp.users : s.peak_users)}</b><p>users at the same time</p>
        </div>
        <div className="stack-s">
          {bp ? <p>{bp.reason === 'slow responses' ? `From second ${bp.second}, 1 in 20 people waited longer than ${ms(bp.p95_ms)}.` : `From second ${bp.second}, ${pct(bp.server_failure_rate)} of requests failed on the server.`}{bp.last_stable_users > 0 && bp.last_stable_users < bp.users && ` It was still fine with ${int(bp.last_stable_users)}.`}</p>
            : <p>It never got slower than your limit or failed. To find the real limit, send more users with the Stress pattern.</p>}
          {s.stopped_early && <p><b>{s.stopped_early}</b></p>}
          {s.verdict && <p className="verdict"><b>{s.verdict === 'passed' ? 'All limits kept' : 'A limit was broken'}</b></p>}
        </div>
        <Stipple figure="server" />
      </section>

      <dl className="figures">
        <div><dt>95% answered within</dt><dd>{ms(m.p95_ms)}<small>typical {ms(m.p50_ms)}, slowest {ms(m.max_ms)}</small></dd></div>
        <div><dt>Requests per second</dt><dd>{compact(m.rps)}<small>{int(s.total_requests)} in {dur(s.duration_s)}</small></dd></div>
        <div><dt>Errors</dt><dd>{pct(m.error_rate, m.error_rate && m.error_rate < .1 ? 1 : 0)}<small>{pct(m.server_failure_rate, 1)} were server failures</small></dd></div>
        <div><dt>Users at the peak</dt><dd>{int(s.peak_users)}<small>{s.pattern} pattern</small></dd></div>
      </dl>

      <section className="stack"><h2>Second by second</h2><LoadCharts points={s.timeline} hover={hover} onHover={setHover} limit={cfg.breaking_point_p95_ms ?? 2000} mark={bp ? { x: bp.second, label: `struggles, ${int(bp.users)} users` } : undefined} />
        <details><summary>Show as a table</summary><div className="scroll"><table><thead><tr><th>Second</th><th className="r">Users</th><th className="r">Requests</th><th className="r">Errors</th><th className="r">Server failures</th><th className="r">Typical</th><th className="r">95%</th></tr></thead>
          <tbody>{(s.timeline as Json[]).map(t => <tr key={t.second}><td className="num">{t.second}</td><td className="r">{int(t.users)}</td><td className="r">{int(t.requests)}</td><td className="r">{int(t.errors)}</td><td className="r">{int(t.server_failures)}</td><td className="r">{ms(t.p50_ms)}</td><td className="r">{ms(t.p95_ms)}</td></tr>)}</tbody></table></div></details></section>

      {s.thresholds.length > 0 && <section className="stack-s"><h2>Your limits</h2><ul className="limits">{(s.thresholds as Json[]).map((t, i) => <li key={i} className={t.passed ? 'pass' : 'fail'}><b>{t.passed ? 'Kept' : 'Broken'}</b><span>{NAMES[t.metric]} {OPS[t.op]} {value(t.metric, t.value)}</span><span className="num">was {value(t.metric, t.actual)}</span></li>)}</ul></section>}

      <section className="stack-s"><h2>Step by step</h2><div className="scroll"><table><thead><tr><th>Request</th><th className="r">Sent</th><th className="r">Errors</th><th className="r">Typical</th><th className="r">95%</th><th className="r">Slowest</th></tr></thead>
        <tbody>{[...(s.endpoints as Json[])].sort((a, b) => b.p95_ms - a.p95_ms).map(e => <tr key={e.name}><td className="wrap">{e.name}</td><td className="r">{int(e.requests)}</td><td className="r">{e.errors ? <b className="bad-text">{pct(e.error_rate, 1)}</b> : '0%'}</td><td className="r">{ms(e.p50_ms)}</td><td className="r">{ms(e.p95_ms)}</td><td className="r">{ms(e.max_ms)}</td></tr>)}</tbody></table></div></section>

      {s.checks.length > 0 && <section className="stack-s"><h2>Checks</h2><div className="scroll"><table><thead><tr><th>Check</th><th className="r">Passed</th><th className="r">Failed</th></tr></thead><tbody>{(s.checks as Json[]).map(c => <tr key={c.name}><td className="wrap">{c.name}</td><td className="r">{int(c.passed)}</td><td className="r">{c.failed ? <b className="bad-text">{int(c.failed)}</b> : 0}</td></tr>)}</tbody></table></div></section>}
      <p className="dim">Answers by status code: {Object.entries(s.status_counts as Record<string, number>).map(([k, v]) => `${k} (${int(v)})`).join(', ')}</p>
    </div>
  )
}
