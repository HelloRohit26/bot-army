import { useState } from 'react'
import { useApi } from '../../api'
import { compact, dur } from '../../format'
import type { Json } from '../../types'
import { Amount, Check, Field, Seg } from '../../ui/bits'
import type { Ctx, Up } from '../NewTest'
import { Lines, num, Pairs, Rows, Section } from './shared'

const SHAPES: Record<string, [string, string]> = {
  ramp: ['Ramp', 'Users arrive step by step, then stay. The normal first test.'], spike: ['Spike', 'A quiet start, then everyone at once, like a sale or a viral post.'],
  soak: ['Soak', 'Steady traffic for a long time. Finds memory leaks.'], stress: ['Stress', 'Five levels, each higher. The best way to find the breaking point.'], custom: ['Custom', 'Draw your own.'],
}

/** Same maths as the backend (botarmy/load/plan.py), for the preview. */
export function stagesOf(c: Json): { duration_s: number; users: number }[] {
  const d = Math.max(1, +c.duration_s), u = +c.users, r = Math.max(Math.min(+c.ramp_s, d), .01)
  if (c.pattern === 'custom') return c.stages.map((s: Json) => ({ duration_s: Math.max(.1, +s.duration_s || 0), users: +s.users || 0 }))
  if (c.pattern === 'spike') { const base = Math.max(1, Math.floor(u / 10)), j = Math.max(1, d * .05); return [[d * .15, base], [j, u], [d * .3, u], [j, base], [Math.max(1, d - d * .45 - 2 * j), base]].map(([duration_s, users]) => ({ duration_s, users })) }
  if (c.pattern === 'stress') return [1, 2, 3, 4, 5].flatMap(k => { const users = Math.max(1, Math.round(u * k / 5)); return [{ duration_s: d / 10, users }, { duration_s: d / 10, users }] })
  return [{ duration_s: r, users: u }, ...(d - r > 0 ? [{ duration_s: d - r, users: u }] : [])]
}

export function TrafficShape({ c, bare }: { c: Json; bare?: boolean }) {
  const st = stagesOf(c), total = st.reduce((a, s) => a + s.duration_s, 0), peak = Math.max(1, ...st.map(s => s.users))
  let t = 0
  const pts = [[0, 0], ...st.map(s => { t += s.duration_s; return [t, s.users] })].map(([x, y]) => `${(x / total * 300).toFixed(1)},${(104 - y / peak * 92).toFixed(1)}`)
  const svg = <svg viewBox="0 0 300 106" preserveAspectRatio="none" aria-hidden="true"><polygon points={`0,104 ${pts.join(' ')} 300,104`} /></svg>
  return bare ? svg : <div className="shape">{svg}<p><span>0 s</span><span>{compact(peak)} users</span><span>{dur(total)}</span></p></div>
}

const STEP = { name: '', method: 'GET', path: '/', checks: [], extract: [] }
const CHECKS: [string, string, string][] = [['status', 'status is', '200'], ['status_below', 'status is below', '400'], ['body_contains', 'answer contains', 'ok'], ['body_not_contains', 'answer does not contain', 'error'], ['max_latency_ms', 'faster than (ms)', '800'], ['json_path_exists', 'JSON has', 'data.id'], ['header_exists', 'has header', 'etag']]
const NUMERIC = ['status', 'status_below', 'max_latency_ms']
const LIMITS: [string, string, number][] = [['p95_ms', '95% of responses (ms)', 1], ['p50_ms', 'typical response (ms)', 1], ['p99_ms', '99% of responses (ms)', 1], ['avg_ms', 'average response (ms)', 1], ['error_rate', 'errors (%)', 100], ['server_failure_rate', 'server failures (%)', 100], ['rps', 'requests per second', 1], ['check_pass_rate', 'checks passed (%)', 100]]

export function LoadFields({ c, up, ctx, title, routes }: { c: Json; up: Up; ctx: Ctx; title?: string; routes?: boolean }) {
  const L = ctx.meta.limits, saved = useApi<Json[]>('/scenarios').data
  const [flows, setFlows] = useState(c.scenarios.length > 0 ? 'flows' : c.scenario_ids.length > 0 ? 'saved' : 'pages')
  const choose = (v: string) => {
    setFlows(v)
    up({ scenarios: v === 'flows' ? (c.scenarios.length ? c.scenarios : [{ name: 'Visitor', weight: 1, think_min_s: .5, think_max_s: 2, steps: [STEP] }]) : [], scenario_ids: v === 'saved' ? c.scenario_ids : [], paths: v === 'pages' ? (c.paths.length ? c.paths : ['/']) : [] })
  }
  return <>
    <Section title={title ?? 'Where'}>
      {!routes && <Field label="Site">{id => <input id={id} type="url" required list="sites" placeholder="http://localhost:3000" value={c.url} onChange={e => up({ url: e.target.value.trim() })} spellCheck={false} />}</Field>}
      {routes && <p className="dim">You do not set pages here. They come from the routes the bots walked.</p>}
    </Section>

    <Section title="How does the crowd arrive?">
      <div className="choices shapes" role="radiogroup" aria-label="Traffic shape">{Object.entries(SHAPES).map(([k, [name, text]]) => (
        <label key={k}><input type="radio" name="pattern" checked={c.pattern === k} onChange={() => up({ pattern: k })} /><span><TrafficShape bare c={{ ...c, pattern: k, users: 100, duration_s: 60, ramp_s: 25 }} /><b>{name}</b>{text}</span></label>))}</div>
      {c.pattern === 'custom'
        ? <Rows items={c.stages as Json[]} blank={{ duration_s: 30, users: 100 }} add="Add a stage" onChange={stages => up({ stages })}>{(s, set) => <>
          <label>Move to <input type="number" min={0} max={L.max_load_users} value={s.users} onChange={e => set({ users: +e.target.value })} aria-label="Users" /> users</label>
          <label>over <input type="number" min={1} value={s.duration_s} onChange={e => set({ duration_s: +e.target.value })} aria-label="Seconds" /> seconds</label></>}</Rows>
        : <div className="grid2">
          <Amount label="Users" value={c.users} min={1} max={L.max_load_users} curve={3.4} onChange={num(up, 'users')} />
          <Amount label="Length" unit="seconds" value={c.duration_s} min={5} max={7200} curve={3} onChange={num(up, 'duration_s')} />
          {['ramp', 'soak'].includes(c.pattern) && <Amount label="Time until everyone is there" unit="seconds" value={c.ramp_s} min={0} max={Math.max(1, c.duration_s)} onChange={num(up, 'ramp_s')} hint={c.ramp_s === 0 ? 'Everyone at once' : undefined} />}
        </div>}
      {c.users > 3000 && c.workers < 2 && <p className="hint">For this many users, let more than one process send them: <button type="button" className="text" onClick={() => up({ workers: Math.min(L.max_load_workers, Math.ceil(c.users / 2500)) })}>use {Math.min(L.max_load_workers, Math.ceil(c.users / 2500))}</button></p>}
    </Section>

    {!routes && <Section title="What does each user do?">
      <Seg label="Kind of visit" hideLabel value={flows} options={[['pages', 'Open pages'], ['flows', 'Follow a flow'], ['saved', `Recorded routes${saved?.length ? ` (${saved.length})` : ''}`]]} onChange={choose} />
      {flows === 'pages' && <Lines label="Pages, in order" hint="One path per line" value={c.paths} onChange={paths => up({ paths })} placeholder={'/\n/pricing\n/docs'} rows={4} />}
      {flows === 'saved' && (saved?.length ? <div className="stack-s">{saved.map(s => <Check key={s.id} label={s.name} hint={`${s.steps.length} steps, weight ${s.weight}`} checked={c.scenario_ids.includes(s.id)} onChange={on => up({ scenario_ids: on ? [...c.scenario_ids, s.id] : c.scenario_ids.filter((x: string) => x !== s.id) })} />)}</div> : <p className="dim">None yet. Open a finished Explore run and choose "Load test these routes".</p>)}
      {flows === 'flows' && <Flows c={c} up={up} ctx={ctx} />}
    </Section>}

    <Section title="What counts as a pass?" hint="Break one of these and the run is marked as failed.">
      <Rows items={c.thresholds as Json[]} blank={{ metric: 'p95_ms', op: '<', value: 1000 }} add="Add a limit" onChange={thresholds => up({ thresholds })}>{(t, set) => { const k = LIMITS.find(x => x[0] === t.metric)![2]; return <>
        <select aria-label="Measure" value={t.metric} onChange={e => { const n = LIMITS.find(x => x[0] === e.target.value)!; set({ metric: n[0], value: n[2] === 100 ? .01 : 1000 }) }}>{LIMITS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select aria-label="Rule" value={t.op} onChange={e => set({ op: e.target.value })}><option value="<">below</option><option value="<=">at most</option><option value=">">above</option><option value=">=">at least</option></select>
        <input aria-label="Limit" type="number" step="any" required value={+(t.value * k).toFixed(4)} onChange={e => set({ value: +e.target.value / k })} /></> }}</Rows>
    </Section>

    <details><summary>Safety and fine tuning</summary><div className="stack">
      <Check label="Stop by itself when the server is going down" hint={`After ${c.auto_stop.sustained_s} seconds with ${Math.round(c.auto_stop.server_failure_rate * 100)}% of requests failing`} checked={c.auto_stop.enabled} onChange={enabled => up({ auto_stop: { ...c.auto_stop, enabled } })} />
      <div className="grid2">
        <Amount label="Breaking point: failures" unit="%" value={Math.round(c.breaking_point_failure_rate * 100)} min={1} max={50} onChange={v => up({ breaking_point_failure_rate: v / 100 })} />
        <Amount label="Breaking point: slower than" unit="ms" value={c.breaking_point_p95_ms} min={100} max={20000} curve={2} step={50} onChange={num(up, 'breaking_point_p95_ms')} />
        <Amount label="Processes sending traffic" value={c.workers} min={1} max={L.max_load_workers} onChange={num(up, 'workers')} hint="About one for every 2,500 users" />
        <Amount label="Give up on a request after" unit="seconds" value={c.timeout_s} min={1} max={120} onChange={num(up, 'timeout_s')} />
      </div>
      {!routes && <DataRows rows={c.data_rows} onChange={data_rows => up({ data_rows })} />}
    </div></details>
  </>
}

function Flows({ c, up, ctx }: { c: Json; up: Up; ctx: Ctx }) {
  const set = (i: number, ch: Json) => up({ scenarios: c.scenarios.map((s: Json, j: number) => j === i ? { ...s, ...ch } : s) })
  return (
    <div className="stack">
      <p className="hint wrap">In any field you can use {ctx.meta.template_variables.slice(0, 6).map(v => <code key={v}>{v} </code>)}, a column of your test data, or a value kept from an earlier answer.</p>
      {c.scenarios.map((s: Json, i: number) => (
        <fieldset className="flow" key={i}>
          <div className="grid3"><Field label="Name of this flow">{id => <input id={id} value={s.name} onChange={e => set(i, { name: e.target.value })} />}</Field>
            <Field label="Share of users" hint={`${Math.round(s.weight / c.scenarios.reduce((a: number, x: Json) => a + (+x.weight || 1), 0) * 100)}% of the crowd`}>{id => <input id={id} type="number" min={1} value={s.weight} onChange={e => set(i, { weight: Math.max(1, +e.target.value) })} />}</Field>
            <Field label="Pause between steps (s)">{id => <div className="pair"><input id={id} type="number" min={0} step={.1} value={s.think_min_s} aria-label="Shortest pause" onChange={e => set(i, { think_min_s: +e.target.value })} /><span>to</span><input type="number" min={0} step={.1} value={s.think_max_s} aria-label="Longest pause" onChange={e => set(i, { think_max_s: +e.target.value })} /></div>}</Field></div>
          <ol className="steplist">{s.steps.map((st: Json, j: number) => <StepEditor key={j} step={st} onChange={ch => set(i, { steps: s.steps.map((x: Json, k: number) => k === j ? { ...x, ...ch } : x) })} onRemove={s.steps.length > 1 ? () => set(i, { steps: s.steps.filter((_: Json, k: number) => k !== j) }) : undefined} />)}</ol>
          <div className="between"><button type="button" className="btn line small" onClick={() => set(i, { steps: [...s.steps, STEP] })}>Add a step</button>{c.scenarios.length > 1 && <button type="button" className="text" onClick={() => up({ scenarios: c.scenarios.filter((_: Json, j: number) => j !== i) })}>Remove this flow</button>}</div>
        </fieldset>))}
      <button type="button" className="btn line small" style={{ justifySelf: 'start' }} onClick={() => up({ scenarios: [...c.scenarios, { name: `Flow ${c.scenarios.length + 1}`, weight: 1, think_min_s: .5, think_max_s: 2, steps: [STEP] }] })}>Add another flow</button>
    </div>
  )
}

function StepEditor({ step: s, onChange, onRemove }: { step: Json; onChange(c: Json): void; onRemove?: () => void }) {
  const [body, setBody] = useState(s.json_body == null ? s.body ?? '' : JSON.stringify(s.json_body, null, 2))
  const bodyChange = (t: string) => { setBody(t); try { onChange({ json_body: t.trim() ? JSON.parse(t) : null, body: null }) } catch { onChange({ json_body: null, body: t }) } }
  const extras = (s.checks?.length ?? 0) + (s.extract?.length ?? 0) + Object.keys(s.headers ?? {}).length + (body ? 1 : 0)
  return (
    <li>
      <div className="line"><select aria-label="Method" value={s.method} onChange={e => onChange({ method: e.target.value })}>{['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'].map(m => <option key={m}>{m}</option>)}</select>
        <input aria-label="Path" required placeholder="/api/login" value={s.path} onChange={e => onChange({ path: e.target.value })} spellCheck={false} /><input aria-label="Step name" placeholder="Name (optional)" value={s.name} onChange={e => onChange({ name: e.target.value })} />
        {onRemove && <button type="button" className="text" onClick={onRemove}>Remove</button>}</div>
      <details><summary>Headers, body, checks{extras ? ` (${extras} set)` : ''}</summary><div className="stack">
        <div className="grid2"><Pairs label="Headers" sep=":" placeholder="Authorization: Bearer {{token}}" value={s.headers ?? {}} onChange={headers => onChange({ headers })} />
          <Field label="Body">{id => <textarea id={id} className="code" rows={3} value={body} placeholder={'{"email": "{{random_email}}"}'} onChange={e => bodyChange(e.target.value)} spellCheck={false} />}</Field></div>
        <div className="stack-s"><h3>Check the answer</h3><Rows items={(s.checks ?? []) as Json[]} blank={{ type: 'status', value: 200 }} add="Add a check" onChange={checks => onChange({ checks })}>{(x, set) => <>
          <select aria-label="Check" value={x.type} onChange={e => { const d = CHECKS.find(k => k[0] === e.target.value)![2]; set({ type: e.target.value, value: NUMERIC.includes(e.target.value) ? +d : d }) }}>{CHECKS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <input aria-label="Value" type={NUMERIC.includes(x.type) ? 'number' : 'text'} value={x.value ?? ''} onChange={e => set({ value: NUMERIC.includes(x.type) ? +e.target.value : e.target.value })} /></>}</Rows></div>
        <div className="stack-s"><h3>Keep something for later steps</h3><Rows items={(s.extract ?? []) as Json[]} blank={{ var: '', source: 'json', path: '' }} add="Keep a value" onChange={extract => onChange({ extract })}>{(x, set) => <>
          <select aria-label="From" value={x.source} onChange={e => set({ source: e.target.value })}><option value="json">JSON field</option><option value="regex">text pattern</option><option value="header">header</option><option value="cookie">cookie</option></select>
          <input aria-label="Where" placeholder={x.source === 'regex' ? 'id=(\\d+)' : 'data.token'} value={x.path} onChange={e => set({ path: e.target.value })} /><input aria-label="Keep as" placeholder="as: token" value={x.var} onChange={e => set({ var: e.target.value.replace(/\W/g, '') })} /></>}</Rows></div>
      </div></details>
    </li>
  )
}

function DataRows({ rows, onChange }: { rows: Json[]; onChange(v: Json[]): void }) {
  const [text, set] = useState(() => rows.length ? [Object.keys(rows[0]).join(','), ...rows.map(r => Object.values(r).join(','))].join('\n') : '')
  return <Field label="Test data (CSV)" hint={rows.length ? `${rows.length} rows. Use a column like {{${Object.keys(rows[0])[0]}}}. Each user takes one row.` : 'First line: column names. Each user takes one row.'}>{id => <textarea id={id} className="code" rows={4} placeholder={'email,password\na@example.com,one\nb@example.com,two'} value={text} spellCheck={false} onChange={e => {
    set(e.target.value)
    const [head, ...body] = e.target.value.split('\n').map(l => l.split(',').map(x => x.trim()))
    onChange(body.filter(r => r.some(Boolean)).map(r => Object.fromEntries(head.map((h, i) => [h, r[i] ?? '']))))
  }} />}</Field>
}
