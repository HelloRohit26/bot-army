import { useEffect, useReducer, useState } from 'react'
import { api, startRun, useApi, useRunEvents } from '../api'
import { ago, dur, host, KINDS, MODES, pathOf, usd } from '../format'
import { go } from '../router'
import type { Json, Kind, Run, RunEvent } from '../types'
import { Confirm, Dialog, Flag, Problem, Status } from '../ui/bits'
import { toast } from '../ui/toast'
import { LiveChat, LiveExplore, LiveLoad } from './run/Live'
import { ChatReport } from './run/ChatReport'
import { ExploreReport } from './run/ExploreReport'
import { LoadReport } from './run/LoadReport'
import { runTitle } from './Runs'

export interface LiveBot { id: string; persona: string; device: string; network: string; status: string; step: number; doing: string; shot?: string; issues: number; rating?: number | null; error?: string }
export interface Live {
  status?: Run['status'] | 'cancelling'; phase?: string; info: Json; bots: Map<string, LiveBot>; issues: Json[]; seconds: Map<number, Json>; chats: Json[]
  progress?: { done: number; total: number; tokens: number; cost_usd: number | null }; stopped?: string; ended: boolean
}
const empty = (): Live => ({ info: {}, bots: new Map(), issues: [], seconds: new Map(), chats: [], ended: false })

/** Bot actions in plain words. */
export function doing(tool: string, args: Json, element?: Json): string {
  const name = element?.text || element?.aria || element?.label || element?.placeholder || element?.name, on = name ? ` "${name}"` : ''
  switch (tool) {
    case 'open': return 'Opens the site'
    case 'get_page': return 'Looks at the page'
    case 'click': return `Taps${on || ' something'}`
    case 'type_text': return `Types "${String(args.text ?? '').slice(0, 60)}"${name ? ` into "${name}"` : ''}`
    case 'select_option': return `Chooses "${args.label}"`
    case 'press_key': return `Presses ${args.key}`
    case 'hover': return `Points at${on || ' something'}`
    case 'go_to': return `Goes to ${args.url}`
    case 'go_back': return 'Goes back'
    case 'scroll': return `Scrolls ${args.direction ?? 'down'}`
    case 'wait': return 'Waits'
    default: return tool
  }
}

function reduce(old: Live, batch: RunEvent[]): Live {
  const s = { ...old }
  for (const { type, data: d } of batch) {
    const bot = d.bot_id ? s.bots.get(d.bot_id) : undefined
    if (type === 'status') { s.status = d.status; s.ended = ['completed', 'failed', 'cancelled'].includes(d.status) }
    else if (type === 'phase') s.phase = d.phase
    else if (type === 'run_info') s.info = { ...s.info, ...d }
    else if (type === 'progress') s.progress = d as Live['progress']
    else if (type === 'metrics') (s.seconds = new Map(s.seconds)).set(d.second, d)
    else if (type === 'auto_stop') s.stopped = d.reason
    else if (type === 'chat_result') s.chats = [...s.chats, d]
    else if (type === 'bot_started') (s.bots = new Map(s.bots)).set(d.bot_id, { id: d.bot_id, persona: d.persona, device: d.device, network: d.network, status: 'running', step: 0, doing: 'Opens the site', issues: 0 })
    else if (type === 'bot_step' && bot) (s.bots = new Map(s.bots)).set(bot.id, { ...bot, step: d.step, doing: `${doing(d.tool, d.args ?? {})}${d.ok ? '' : ', but it did not work'}`, shot: d.screenshot ?? bot.shot })
    else if (type === 'bot_issue') { s.issues = [...s.issues, d]; if (bot) (s.bots = new Map(s.bots)).set(bot.id, { ...bot, issues: bot.issues + 1 }) }
    else if (type === 'bot_finished' && bot) (s.bots = new Map(s.bots)).set(bot.id, { ...bot, status: d.status, rating: d.ux_rating, error: d.error, doing: '' })
  }
  return s
}

export default function RunPage({ id, query }: { id: string; query: URLSearchParams }) {
  const { data: run, error, reload } = useApi<Run>(`/runs/${id}`)
  const [live, push] = useReducer(reduce, undefined, empty)
  const [menu, setMenu] = useState<'compare' | ''>('')
  useRunEvents(id, push)
  useEffect(() => { if (live.ended && run && !run.finished_at) void reload() }, [live.ended, run, reload])
  if (error) return <div className="stack"><h1>Run not found</h1><Problem error={error} /><p><a href="#/runs">All runs</a></p></div>
  if (!run) return <p className="dim">Loading…</p>

  const over = !!run.finished_at, s = run.summary, part = query.get('part') ?? 'explore', attempt = async (fn: () => Promise<unknown>) => { try { await fn() } catch (e) { toast((e as Error).message, 'bad') } }
  const again = () => attempt(async () => go(`/runs/${(await startRun(run.kind, run.config!, run.name)).id}`))
  const loadRoutes = () => attempt(async () => { const list = await api<Json[]>(`/scenarios/from-run/${id}`, {}); go(`/new/load?url=${encodeURIComponent(new URL(run.target!).origin)}&scenarios=${list.map(x => x.id).join(',')}`) })
  const link = (p: string) => `#/runs/${id}?part=${p}`
  const view = (kind: Kind, sum: Json | null | undefined, which?: string) => !sum ? <p className="dim">This part did not run.</p>
    : kind === 'explore' ? <ExploreReport s={sum} runId={id} query={query} base={which ? `${link(which)}&` : `#/runs/${id}?`} />
      : kind === 'load' ? <LoadReport s={sum} cfg={(which ? run.config?.load : run.config) ?? {}} /> : <ChatReport s={sum} />
  const inLoad = live.phase === 'load' || live.seconds.size > 0

  return (
    <div className={`run stack mode-${run.kind}`}>
      <header className="stack-s">
        <div className="row"><Flag kind={run.kind} /><Status status={(over ? run.status : live.status === 'cancelling' ? 'running' : live.status ?? run.status) as Run['status']} />
          <span className="dim">{ago(run.created_at)}{over && run.started_at ? `, took ${dur(run.finished_at! - run.started_at)}` : ''}{s && usd(s.cost_usd ?? s.explore?.cost_usd) !== 'unknown' && run.kind !== 'load' ? `, cost: ${usd(s.cost_usd ?? s.explore?.cost_usd)}` : ''}</span></div>
        <div className="between">
          <div><h1 className="title">{runTitle(run)}</h1><p className="dim wrap">{host(run.target)}{pathOf(run.target ?? '') !== '/' && pathOf(run.target ?? '')}</p></div>
          {over ? <div className="row">
            <button className="btn" onClick={again}>Run again</button><a className="btn line" href={`#/new/${run.kind}?from=${id}`}>Change and run</a>
            <details className="more"><summary>More</summary><div>
              {s?.reports && <><a href={s.reports.html} target="_blank" rel="noreferrer">Report to share (HTML)</a><a href={s.reports.markdown} download={`${id}.md`}>Markdown</a><a href={s.reports.json} download={`${id}.json`}>All data (JSON)</a></>}
              {['explore', 'hybrid'].includes(run.kind) && s && <button onClick={loadRoutes}>Load test these routes</button>}
              {s && <button onClick={() => setMenu('compare')}>Compare with another run</button>}
              <Confirm label="Delete this run" sure="Click again to delete for good" onYes={() => attempt(async () => { await api(`/runs/${id}`, undefined, 'DELETE'); go('/runs') })} className="bad" />
            </div></details>
          </div> : <button className="btn bad" disabled={live.status === 'cancelling'} onClick={() => attempt(() => api(`/runs/${id}/cancel`, {}))}>{live.status === 'cancelling' ? 'Stopping…' : 'Stop'}</button>}
        </div>
      </header>

      {!over && (live.status === 'queued' || !live.status) && <p>Waiting for a free place. Other runs are going first.</p>}
      {!over && live.status !== 'queued' && <>
        {run.kind === 'hybrid' && <p className="phase"><b className={inLoad ? 'dim' : ''}>1. Bots explore</b> <b className={inLoad ? '' : 'dim'}>2. The crowd walks their routes</b></p>}
        {(run.kind === 'explore' || (run.kind === 'hybrid' && !inLoad)) && <LiveExplore live={live} />}
        {(run.kind === 'load' || (run.kind === 'hybrid' && inLoad)) && <LiveLoad live={live} cfg={(run.kind === 'hybrid' ? run.config?.load : run.config) ?? {}} />}
        {run.kind === 'chat_eval' && <LiveChat live={live} />}
      </>}

      {over && run.status === 'failed' && <div className="card stack-s"><h2>This run did not finish</h2><p className="error">{run.error}</p>{/key|model/i.test(run.error ?? '') && <a href="#/settings">Open settings</a>}</div>}
      {over && s && (run.kind === 'hybrid' ? <>
        <nav className="tabs" aria-label="Parts"><a href={link('explore')} aria-current={part === 'explore' ? 'page' : undefined}>What the bots found</a><a href={link('load')} aria-current={part === 'load' ? 'page' : undefined}>What the crowd did</a></nav>
        {part === 'load' ? view('load', s.load, 'load') : view('explore', s.explore, 'explore')}
      </> : KINDS.includes(run.kind) && view(run.kind, s))}
      {menu === 'compare' && <Dialog title="Compare with" onClose={() => setMenu('')}><Others run={run} /></Dialog>}
    </div>
  )
}

function Others({ run }: { run: Run }) {
  const list = useApi<Run[]>(`/runs?kind=${run.kind}&status=completed&limit=60`).data?.filter(r => r.id !== run.id)
  if (!list) return <p className="dim">Loading…</p>
  if (!list.length) return <p>There is no other finished {MODES[run.kind].name} run yet. Press "Run again" to make one.</p>
  return <ul className="rows">{list.map(r => { const [a, b] = r.created_at < run.created_at ? [r, run] : [run, r]; return <li key={r.id}><a className="grow" href={`#/compare?a=${a.id}&b=${b.id}`}><b>{runTitle(r)}</b></a><span className="dim">{host(r.target)}, {ago(r.created_at)}</span></li> })}</ul>
}
