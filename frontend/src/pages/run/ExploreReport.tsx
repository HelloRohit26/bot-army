import { useState } from 'react'
import { useApi } from '../../api'
import { dur, int, ms, pathOf, pct, plural, tally } from '../../format'
import { go } from '../../router'
import type { Json, Meta, Persona } from '../../types'
import { BotFace } from '../../ui/BotFace'
import { Bars } from '../../ui/charts'
import { Dialog, Seg } from '../../ui/bits'
import { Stipple } from '../../ui/Stipple'
import { Heatmap } from './Heatmap'
import { Replay } from './Replay'

const LEVEL: Record<string, [string, number]> = { critical: ['Critical', 4], high: ['High', 3], medium: ['Medium', 2], low: ['Low', 1] }
/** Shape + word, so it never depends on colour alone. */
export const Severity = ({ level }: { level: string }) => <span className={`sev ${level}`}><i aria-hidden="true">{[1, 2, 3, 4].map(n => <u key={n} className={n <= (LEVEL[level]?.[1] ?? 1) ? 'on' : ''} />)}</i>{LEVEL[level]?.[0] ?? level}</span>
const AREA: Record<string, string> = { bug: 'Bugs', ux: 'Usability', content: 'Content', accessibility: 'Accessibility', performance: 'Speed', trust: 'Trust', other: 'Other' }
const STATUS: Record<string, string> = { completed: 'finished the task', gave_up: 'stopped before the goal', out_of_steps: 'used all its steps', error: 'hit an error', cancelled: 'was stopped', budget: 'hit the spending limit' }

export function ExploreReport({ s, runId, query, base }: { s: Json; runId: string; query: URLSearchParams; base: string }) {
  const tab = query.get('tab') ?? 'summary', monkey = !s.brain.uses_ai, total = s.issues.length
  const tabs: [string, string][] = [['summary', 'Summary'], ['problems', `Problems (${total})`], ['sessions', `Sessions (${s.bots_total})`], ['pages', `Pages (${s.pages.length})`], ...(s.test_scripts.length ? [['tests', `Tests (${s.test_scripts.length})`] as [string, string]] : [])]
  return (
    <div className="stack-l">
      <nav className="tabs" aria-label="Report">{tabs.map(([k, t]) => <a key={k} href={`${base}tab=${k}`} aria-current={tab === k ? 'page' : undefined}>{t}</a>)}</nav>
      {tab === 'summary' && <Summary s={s} monkey={monkey} base={base} />}
      {tab === 'problems' && <Problems issues={s.issues} bots={s.bots} />}
      {tab === 'sessions' && <Sessions s={s} runId={runId} open={query.get('bot')} base={base} />}
      {tab === 'pages' && <Pages s={s} />}
      {tab === 'tests' && <Tests scripts={s.test_scripts} bots={s.bots} />}
    </div>
  )
}

function Summary({ s, monkey, base }: { s: Json; monkey: boolean; base: string }) {
  const c = s.issue_counts, worst = (s.issues as Json[]).slice(0, 4), ai = s.insights, reached = s.criteria_met_rate ?? s.completion_rate
  const bots = s.bots as Json[], steps = bots.reduce((a, b) => a + b.steps, 0)
  return <>
    <section className="answer">
      <div><p>{monkey ? 'The monkeys found' : 'Your users ran into'}</p><b>{int(s.issues.length)}</b><p>{s.issues.length === 1 ? 'problem' : 'problems'}</p></div>
      <div className="stack-s">{ai ? <p>{ai.executive_summary}</p> : <p>{c.critical + c.high ? `${plural(c.critical + c.high, 'problem')} should be fixed soon.` : 'None of them is serious.'} {plural(s.bots_total, 'bot')} took {plural(steps, 'step')} over {plural(s.pages.length, 'page')}.</p>}
        {s.insights_error && <p>The AI summary failed: {s.insights_error}</p>}<a href={`${base}tab=problems`}>See all problems</a></div>
      <Stipple figure="browser" />
    </section>
    {!monkey || s.criteria_met_rate != null ? <dl className="figures">
      <div><dt>Reached the goal</dt><dd>{pct(reached)}<small>{s.criteria_met_rate != null ? 'by your signs of success' : 'in their own opinion'}</small></dd></div>
      {s.avg_rating != null && <div><dt>Rating</dt><dd>{s.avg_rating}<small>out of 10</small></dd></div>}
      {s.nps != null && <div><dt>Would recommend</dt><dd>{s.nps > 0 ? '+' : ''}{Math.round(s.nps)}<small>NPS, from -100 to +100</small></dd></div>}
      <div><dt>Time per bot</dt><dd>{dur(s.avg_duration_s)}<small>{Math.round(s.avg_steps)} steps</small></dd></div></dl> : null}

    {ai?.top_fixes?.length > 0 && <section className="stack-s"><h2>Fix these first</h2><ol className="fixes">{ai.top_fixes.map((f: Json, i: number) => <li key={i}><h3>{f.title}</h3><p>{f.why}</p><p className="dim">{f.how}</p></li>)}</ol></section>}
    {!ai && worst.length > 0 && <section className="stack-s"><h2>Look at these first</h2><IssueList issues={worst} bots={bots} /></section>}

    {s.funnel.length > 0 && <section className="stack-s"><h2>How far they got</h2><Bars max={s.bots_total} rows={(s.funnel as Json[]).map(f => ({ name: f.name, value: f.reached, text: `${f.reached} of ${s.bots_total}` }))} /></section>}

    <div className="two">
      <section className="stack-s"><h2>Where the problems are</h2><Bars rows={tally((s.issues as Json[]).map(i => i.category)).map(([k, v]) => ({ name: AREA[k] ?? k, value: v, text: int(v) }))} /></section>
      {!monkey ? <section className="stack-s"><h2>Who struggled</h2><Bars max={1} rows={(s.by_persona as Json[]).sort((a, b) => a.completion_rate - b.completion_rate).map(p => ({ name: p.name, value: p.completion_rate, text: pct(p.completion_rate), note: `${p.completed} of ${p.bots} finished` }))} /><p className="hint">Share of each persona that finished the task</p></section>
        : <section className="stack-s"><h2>By device</h2><Bars rows={(s.by_device as Json[]).map(d => ({ name: d.name.replace(/_/g, ' '), value: new Set((s.issues as Json[]).filter(i => i.bots.some((b: string) => bots.find(x => x.bot_id === b)?.persona.device === d.name)).map(i => i.id)).size, text: '' })).map(r => ({ ...r, text: int(r.value) }))} /><p className="hint">Problems seen on each device</p></section>}
    </div>

    {s.quotes.length > 0 && <section className="stack-s"><h2>In their words</h2><ul className="quotes">{(s.quotes as Json[]).map((q, i) => <li key={i}><blockquote>{q.quote}</blockquote><p className="dim">{q.persona}{q.rating && `, ${q.rating}/10`}</p></li>)}</ul></section>}
    {ai?.strengths?.length > 0 && <section className="stack-s"><h2>What already works</h2><ul className="plain">{ai.strengths.map((x: string) => <li key={x}>{x}</li>)}</ul></section>}
  </>
}

const samePage = (a: string, b: string) => a.split(/[?#]/)[0] === b.split(/[?#]/)[0]
const clean = (title: string) => title.replace(/ \(1x\)/, '').replace(/ \((\d+)x\)/, ', $1 times on the page').replace(/_/g, ' ')

function IssueList({ issues, bots }: { issues: Json[]; bots: Json[] }) {
  // problems found by the automatic checks have no picture of their own: show the page they are on
  const picture = (i: Json): string | undefined => i.screenshots[0] ?? (i.page && bots.filter(b => i.bots.includes(b.bot_id)).flatMap(b => b.screenshots as Json[]).find(x => samePage(x.url, i.page))?.file)
  const [shot, setShot] = useState<{ src: string; title: string }>()
  return <>
    <ul className="issues">{issues.map(i => { const title = clean(i.title), src = picture(i); return (
      <li key={i.id}>
        <Severity level={i.severity} />
        <div><h3>{title}</h3>{i.description && i.description !== i.title && <p className="wrap clamp">{i.description}</p>}
          <p className="dim wrap">{AREA[i.category] ?? i.category}{i.page && <> on <span className="num">{pathOf(i.page)}</span></>} · {i.source === 'bot' ? 'reported by' : 'seen by'} {i.personas.slice(0, 3).join(', ')}{i.personas.length > 3 && ` and ${i.personas.length - 3} more`}{i.count > 1 && ` · ${i.count} times`}</p></div>
        {src && <button onClick={() => setShot({ src, title })} className="thumb"><img src={src} loading="lazy" alt={`Screenshot: ${title}`} /></button>}
      </li>) })}</ul>
    {shot && <Dialog title={shot.title} onClose={() => setShot(undefined)} wide><img src={shot.src} alt="" className="full" /></Dialog>}
  </>
}

function Problems({ issues, bots }: { issues: Json[]; bots: Json[] }) {
  const [level, setLevel] = useState('all'), [area, setArea] = useState(''), [q, setQ] = useState('')
  const shown = issues.filter(i => (level === 'all' || i.severity === level) && (!area || i.category === area) && `${i.title} ${i.description} ${i.page}`.toLowerCase().includes(q.toLowerCase()))
  const areas = [...new Set(issues.map(i => i.category as string))]
  if (!issues.length) return <p>No problems found. Send more bots, other personas or more steps to look deeper.</p>
  return <div className="stack">
    <div className="between"><Seg label="How bad" hideLabel value={level} options={[['all', `All ${issues.length}`], ...Object.keys(LEVEL).map(k => [k, `${LEVEL[k][0]} ${issues.filter(i => i.severity === k).length}`] as [string, string])]} onChange={setLevel} />
      <div className="row"><select aria-label="Kind of problem" value={area} onChange={e => setArea(e.target.value)} style={{ width: 170 }}><option value="">All kinds</option>{areas.map(a => <option key={a} value={a}>{AREA[a] ?? a}</option>)}</select><input type="search" aria-label="Search problems" placeholder="Search" value={q} onChange={e => setQ(e.target.value)} style={{ width: 180 }} /></div></div>
    {shown.length ? <IssueList issues={shown} bots={bots} /> : <p className="dim">Nothing matches these filters.</p>}
  </div>
}

function Sessions({ s, runId, open, base }: { s: Json; runId: string; open: string | null; base: string }) {
  const personas = useApi<Persona[]>('/personas').data
  return <>
    <p className="dim">Play a session to see what the bot saw and did, step by step.</p>
    <ul className="sessions">{(s.bots as Json[]).map(b => (
      <li key={b.bot_id}><a href={`${base}tab=sessions&bot=${b.bot_id}`}>
        {b.screenshots.length ? <img src={b.screenshots.at(-1).file} loading="lazy" alt="" /> : <span className="noshot dim">No screenshots</span>}
        <div><BotFace persona={personas?.find(p => p.id === b.persona.id) ?? { name: b.persona.name, network: b.persona.network }} size={48} /><p><b>{b.persona.name}</b><span className="dim">{s.brain.uses_ai || b.status !== 'gave_up' ? STATUS[b.status] ?? b.status : 'walked around'}, {b.steps} steps{b.ux_rating ? `, ${b.ux_rating}/10` : ''}</span></p></div></a>
        {b.error && <p className="error">{b.error}</p>}</li>))}</ul>
    {open && <Replay runId={runId} botId={open} onClose={() => go(`${base.slice(1)}tab=sessions`, true)} />}
  </>
}

const GOOD: [string, string, number][] = [['lcp_ms', 'Main content', 2500], ['ttfb_ms', 'First answer', 800], ['load_ms', 'Fully loaded', 4000]]

function Pages({ s }: { s: Json }) {
  const meta = useApi<Meta>('/meta').data, [at, setAt] = useState(0), page = s.pages[Math.min(at, s.pages.length - 1)]
  if (!page) return <p>No page was opened.</p>
  return <div className="stack-l">
    <div className="scroll"><table className="pick"><thead><tr><th>Page</th><th className="r">Visits</th>{GOOD.map(g => <th key={g[0]} className="r">{g[1]}</th>)}<th className="r">Size</th><th className="r">Accessibility problems</th><th className="r">Taps</th></tr></thead>
      <tbody>{(s.pages as Json[]).map((p, i) => <tr key={p.page} aria-selected={i === at}><td className="wrap"><button className="text" onClick={() => setAt(i)}>{pathOf(p.page)}</button></td><td className="r">{p.visits}</td>{GOOD.map(([k, , max]) => <td key={k} className="r">{p.perf[k] > max ? <b className="bad-text">{ms(p.perf[k])} slow</b> : ms(p.perf[k])}</td>)}<td className="r">{p.perf.transfer_kb == null ? '–' : `${int(p.perf.transfer_kb)} KB`}</td><td className="r">{p.a11y_findings}</td><td className="r">{p.clicks.length}</td></tr>)}</tbody></table></div>
    <section className="stack"><h2>Where they tapped on {pathOf(page.page)}</h2><Heatmap key={page.page} page={page} bots={s.bots} devices={meta?.devices ?? {}} /></section>
  </div>
}

function Tests({ scripts, bots }: { scripts: string[]; bots: Json[] }) {
  return <div className="stack"><p style={{ maxWidth: '70ch' }}>Each session that reached the goal became a Playwright test. Keep them in your project and run them on every change.</p>
    <ul className="rows">{scripts.map(u => { const b = bots.find(x => x.test_script === u); return <li key={u}><div className="grow"><b>{u.split('/').pop()}</b><p className="dim">{b?.persona.name}, {b?.steps} steps</p></div><a className="btn line small" href={u} download>Download</a></li> })}</ul>
    <p className="hint">To run them: <code>pip install pytest pytest-playwright</code>, then <code>pytest</code></p></div>
}
