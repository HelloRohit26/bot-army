import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { api, ApiError, startRun, useApi } from '../api'
import { int, MODES, plural } from '../format'
import { go } from '../router'
import type { Demo, Json, Kind, Meta, Persona, Plan, Run, Target } from '../types'
import { Copy, Dialog, Field } from '../ui/bits'
import { BotFace } from '../ui/BotFace'
import { Stipple } from '../ui/Stipple'
import { toast } from '../ui/toast'
import { ChatFields } from './builder/ChatFields'
import { ExploreFields } from './builder/ExploreFields'
import { LoadFields, TrafficShape } from './builder/LoadFields'

export interface Ctx { meta: Meta; personas: Persona[]; ai: boolean }
export type Up = (change: Json) => void

const brainFor = (meta: Meta) => {
  const ready = (['gemini', 'claude'] as const).find(id => { const p = meta.providers.find(x => x.id === id)!; return p.key_configured && (id === 'claude' || p.default_model) })
  return { provider: ready ?? 'monkey' }
}
const explore = (meta: Meta) => ({
  url: '', task: '', bots: 5, persona_ids: [], distribution: 'even', brain: brainFor(meta), max_steps: 25, parallel: 3, headless: true, browser: 'auto',
  device_override: null, network_override: null, human_typing: false, screenshots: 'every_step', audits: { accessibility: true, performance: true, console_errors: true, broken_links: true },
  success_criteria: [], funnel: [], test_data: {}, rules: [], extra_allowed_hosts: [], budget: {}, ai_insights: true, generate_tests: true, seed: null,
})
const load = () => ({
  url: '', pattern: 'ramp', users: 100, duration_s: 60, ramp_s: 20, stages: [{ duration_s: 20, users: 50 }, { duration_s: 40, users: 100 }], workers: 1, timeout_s: 30, paths: ['/'], scenarios: [], scenario_ids: [], data_rows: [],
  thresholds: [{ metric: 'p95_ms', op: '<', value: 1000 }, { metric: 'error_rate', op: '<', value: .01 }], auto_stop: { enabled: true, server_failure_rate: .5, sustained_s: 10 },
  breaking_point_failure_rate: .05, breaking_point_p95_ms: 2000, follow_redirects: true,
})
const DEFAULTS: Record<Kind, (m: Meta) => Json> = {
  explore, load,
  chat_eval: m => ({ endpoint: { url: '', method: 'POST', headers: {}, body_template: '{"message": "{{message}}", "session_id": "{{session_id}}"}', response_path: 'answer' },
    cases: [{ question: '', expected: '', must_include: [], must_not_include: [], follow_ups: 0 }], persona_ids: [], personas_per_case: 2, brain: brainFor(m), judge: null, rephrase: true, parallel: 4, timeout_s: 60, seed: null }),
  hybrid: m => ({ explore: { ...explore(m), bots: 4 }, load: { ...load(), pattern: 'stress', scenarios: [], paths: [] } }),
}
/** Ready-made answers for the practice site, so a first test is one click away. */
const EXAMPLE: Record<Kind, (url: string) => Json> = {
  explore: url => ({ url, task: 'Find out which region sold the most on the Ask AI page, then create an account on the Pro plan', bots: 4, success_criteria: [{ type: 'text_present', value: 'Account created' }],
    funnel: [{ name: 'Opened Ask AI', url_contains: '/chat' }, { name: 'Reached sign-up', url_contains: '/signup' }, { name: 'Account created', text_present: 'Account created' }] }),
  load: url => ({ url, users: 120, duration_s: 40, ramp_s: 25, paths: [], scenarios: [
    { name: 'Customer', weight: 3, think_min_s: .3, think_max_s: 1, steps: [
      { name: 'log in', method: 'POST', path: '/api/login', json_body: { email: '{{random_email}}', password: 'secret' }, checks: [{ type: 'status', value: 200 }], extract: [{ var: 'token', source: 'json', path: 'token' }] },
      { name: 'orders', method: 'GET', path: '/api/orders', headers: { Authorization: 'Bearer {{token}}' }, checks: [{ type: 'status', value: 200 }], extract: [] },
      { name: 'report', method: 'GET', path: '/api/report', checks: [], extract: [] }] },
    { name: 'Visitor', weight: 1, think_min_s: .5, think_max_s: 1.5, steps: [{ name: '', method: 'GET', path: '/', checks: [], extract: [] }, { name: '', method: 'GET', path: '/pricing.html', checks: [], extract: [] }] }] }),
  chat_eval: url => ({ endpoint: { url: `${url}/api/chat`, method: 'POST', headers: {}, body_template: '{"message": "{{message}}"}', response_path: 'answer' }, cases: [
    ['Which region sold the most?', 'East, $143,900', ['East']], ['What were total sales?', '$450,250', ['450,250']], ['Which region sold the least?', 'West, $87,650', ['West']], ['How did the South region do?', '$98,300', ['98,300']],
  ].map(([question, expected, must_include]) => ({ question, expected, must_include, must_not_include: [], follow_ups: 0 })) }),
  hybrid: url => ({ explore: { url, task: 'Look around and try the main features', bots: 3, max_steps: 12 }, load: { url, users: 100, duration_s: 30 } }),
}
const merge = (a: Json, b: Json): Json => {
  const out = { ...a }
  for (const [k, v] of Object.entries(b)) out[k] = v && a[k] && typeof v === 'object' && typeof a[k] === 'object' && !Array.isArray(v) && Object.keys(a[k]).length ? merge(a[k], v) : v
  return out
}
const draftKey = (k: Kind) => `botarmy-draft-${k}`

export default function NewTest({ kind, query }: { kind: string; query: URLSearchParams }) {
  const meta = useApi<Meta>('/meta').data, personas = useApi<Persona[]>('/personas').data
  const planId = query.get('plan'), from = query.get('from')
  const plans = useApi<Plan[]>(planId ? '/plans' : null).data, run = useApi<Run>(from ? `/runs/${from}` : null).data
  if (!(kind in MODES)) return <div className="stack"><h1>Not here</h1><p><a href="#/app">Choose a kind of test</a></p></div>
  if (!meta || !personas || (planId && !plans) || (from && !run)) return <p className="dim">Loading…</p>
  const k = kind as Kind, plan = plans?.find(p => p.id === planId)
  let start = DEFAULTS[k](meta)
  const given = plan?.config ?? run?.config
  if (given) start = merge(start, given)
  else try { start = merge(start, JSON.parse(localStorage.getItem(draftKey(k)) ?? '{}')) } catch { /* an old draft is not worth an error */ }
  const url = query.get('url'), scenarios = query.get('scenarios')
  if (url) start = k === 'chat_eval' ? { ...start, endpoint: { ...start.endpoint, url } } : k === 'hybrid' ? { explore: { ...start.explore, url }, load: { ...start.load, url } } : { ...start, url }
  if (scenarios) start = { ...start, scenario_ids: scenarios.split(','), scenarios: [], paths: [] }
  return <Builder kind={k} start={start} plan={plan} startName={plan?.name ?? run?.name ?? ''} ctx={{ meta, personas, ai: meta.providers.some(p => p.uses_ai && p.key_configured) }} />
}

/** What the backend should get: drops empty rows and things that do not belong together. */
function clean(kind: Kind, c: Json): Json {
  if (kind === 'hybrid') return { explore: clean('explore', c.explore), load: clean('load', { ...c.load, url: c.explore.url }) }
  if (kind === 'explore') return { ...c, rules: c.rules.filter((r: string) => r.trim()), success_criteria: c.success_criteria.filter((x: Json) => x.value), funnel: c.funnel.filter((x: Json) => x.name && (x.url_contains || x.text_present)) }
  if (kind === 'load') return { ...c, stages: c.pattern === 'custom' ? c.stages : [], paths: c.scenarios.length || c.scenario_ids.length ? [] : c.paths.filter((p: string) => p.trim()) }
  return { ...c, cases: c.cases.filter((x: Json) => x.question.trim()) }
}

function Builder({ kind, start, plan, startName, ctx }: { kind: Kind; start: Json; plan?: Plan; startName: string; ctx: Ctx }) {
  const [cfg, set] = useState(start), [name, setName] = useState(startName), [error, setError] = useState<ApiError>(), [busy, setBusy] = useState(''), [saving, setSaving] = useState(false), [json, setJson] = useState<string>(), [version, setVersion] = useState(0)
  const sites = useApi<Target[]>('/targets').data
  const replace = (c: Json) => { set(merge(DEFAULTS[kind](ctx.meta), c)); setVersion(v => v + 1) }   // new version: fields forget their own drafts
  const up: Up = change => set(c => ({ ...c, ...change }))
  const body = useMemo(() => clean(kind, cfg), [kind, cfg])
  useEffect(() => { const t = setTimeout(() => localStorage.setItem(draftKey(kind), JSON.stringify(cfg)), 400); return () => clearTimeout(t) }, [cfg, kind])
  const fail = (e: unknown) => { setError(e as ApiError); requestAnimationFrame(() => document.querySelector('.launchpad .error')?.scrollIntoView({ block: 'center', behavior: 'smooth' })) }

  const send = async (e: FormEvent) => {
    e.preventDefault(); setBusy('run'); setError(undefined)
    try { go(`/runs/${(await startRun(kind, body, name)).id}`) } catch (x) { fail(x) } finally { setBusy('') }
  }
  const example = async () => {
    setBusy('example')
    try { const d = await api<Demo>('/demo/start', {}); replace(EXAMPLE[kind](d.url!)); setName('Practice run'); toast('Filled in for the practice site. Change anything, or just send it.') } catch (x) { fail(x) } finally { setBusy('') }
  }
  const save = async (planName: string) => {
    try { await (plan ? api(`/plans/${plan.id}`, { name: planName, kind, config: body }, 'PUT') : api('/plans', { name: planName, kind, config: body })); setSaving(false); toast('Saved'); go('/saved') } catch (x) { setSaving(false); fail(x) }
  }
  const m = MODES[kind]
  return (
    <form className={`builder mode-${kind}`} onSubmit={send}>
      <div className="stack-l" key={version}>
        <div className="between"><h1>{m.name}</h1><button type="button" className="btn line small" onClick={example} disabled={!!busy}>{busy === 'example' ? 'Starting it…' : 'Use the practice site'}</button></div>
        <datalist id="sites">{sites?.filter(s => s.verified).map(s => <option key={s.id} value={s.url} />)}</datalist>
        {kind === 'explore' && <ExploreFields c={cfg} up={up} ctx={ctx} />}
        {kind === 'load' && <LoadFields c={cfg} up={up} ctx={ctx} />}
        {kind === 'chat_eval' && <ChatFields c={cfg} up={up} ctx={ctx} />}
        {kind === 'hybrid' && <>
          <ExploreFields c={cfg.explore} up={x => set(c => ({ ...c, explore: { ...c.explore, ...x } }))} ctx={ctx} title="First, bots explore" />
          <LoadFields c={cfg.load} up={x => set(c => ({ ...c, load: { ...c.load, ...x } }))} ctx={ctx} title="Then the crowd walks their routes" routes />
        </>}
      </div>

      <aside className="launchpad">
        <div className="field-colour">
          <Preview kind={kind} cfg={cfg} personas={ctx.personas} />
        </div>
        <div className="stack">
          <Field label="Name (optional)">{id => <input id={id} value={name} placeholder={`${m.name} test`} onChange={e => setName(e.target.value)} />}</Field>
          {error && <div className="error" role="alert"><p>{error.status === 403 ? 'Bots only go to sites that are yours, and this one is not verified yet.' : error.message}</p>{error.status === 403 && <a href="#/sites">Verify this site</a>}{/key|model/i.test(error.message) && error.status === 400 && <a href="#/settings">Open settings</a>}</div>}
          <button className="btn big" disabled={!!busy}>{busy === 'run' ? 'Sending…' : m.verb}</button>
          <div className="between"><button type="button" className="text" onClick={() => setSaving(true)}>{plan ? 'Save changes' : 'Save this test'}</button><button type="button" className="text" onClick={() => setJson(JSON.stringify(body, null, 2))}>Edit as JSON</button></div>
        </div>
      </aside>

      {saving && <Dialog title={plan ? 'Save changes' : 'Save this test'} onClose={() => setSaving(false)}><SaveForm start={name || plan?.name || `${m.name} test`} onSave={save} /></Dialog>}
      {json !== undefined && <Dialog title="Edit as JSON" onClose={() => setJson(undefined)} wide><div className="stack">
        <p className="dim">The same test as a file. Use it with <code>python -m botarmy</code>, in CI, or paste one here.</p>
        <textarea className="code" rows={24} value={json} onChange={e => setJson(e.target.value)} aria-label="Test as JSON" spellCheck={false} />
        <div className="row"><button type="button" className="btn" onClick={() => { try { replace(JSON.parse(json)); setJson(undefined); toast('Applied') } catch (x) { toast(`This is not valid JSON: ${(x as Error).message}`, 'bad') } }}>Apply</button><Copy text={json} /></div></div></Dialog>}
    </form>
  )
}

function SaveForm({ start, onSave }: { start: string; onSave(name: string): void }) {
  const [name, set] = useState(start)
  return <div className="stack"><Field label="Name" hint="You can run it again with one click, or on a schedule.">{id => <input id={id} value={name} onChange={e => set(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); if (name.trim()) onSave(name.trim()) } }} />}</Field><button type="button" className="btn" style={{ justifySelf: 'start' }} disabled={!name.trim()} onClick={() => onSave(name.trim())}>Save</button></div>
}

/** The squad, the traffic or the trial you are about to start. */
function Preview({ kind, cfg, personas }: { kind: Kind; cfg: Json; personas: Persona[] }) {
  const people = (ids: string[]) => ids.length ? personas.filter(p => ids.includes(p.id)) : personas
  const squad = (c: Json, max: number) => {
    const pool = people(c.persona_ids), n = Math.min(c.bots, max)
    return <div className="squad">{pool.length > 0 && Array.from({ length: n }, (_, i) => <BotFace key={i} persona={pool[i % pool.length]} size={n > 24 ? 34 : n > 9 ? 46 : 62} />)}{c.bots > n && <b>+{int(c.bots - n)}</b>}</div>
  }
  if (kind === 'explore') return <><p className="total"><b>{int(cfg.bots)}</b>{cfg.bots === 1 ? 'bot' : 'bots'}, {cfg.brain.provider === 'monkey' ? 'no AI, free' : `thinking with ${cfg.brain.provider === 'claude' ? 'Claude' : 'Gemini'}`}</p>{squad(cfg, 48)}</>
  if (kind === 'load') return <><p className="total"><b>{int(cfg.pattern === 'custom' ? Math.max(...cfg.stages.map((s: Json) => +s.users || 0)) : cfg.users)}</b>users at the peak</p><TrafficShape c={cfg} /></>
  if (kind === 'hybrid') return <><p className="total"><b>{int(cfg.explore.bots)}</b>bots, then {int(cfg.load.users)} users</p>{squad(cfg.explore, 12)}<TrafficShape c={cfg.load} /></>
  const n = cfg.cases.filter((c: Json) => c.question.trim()).length, each = Math.min(cfg.personas_per_case, people(cfg.persona_ids).length)
  return <><p className="total"><b>{int(n * each)}</b>{n * each === 1 ? 'conversation' : 'conversations'}: {plural(n, 'question')}, {plural(each, 'persona')} each</p><Stipple figure="chat" accent="var(--red)" /></>
}
