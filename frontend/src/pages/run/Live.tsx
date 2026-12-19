import { useEffect, useRef, useState } from 'react'
import { useApi } from '../../api'
import { compact, int, ms, plural, usd } from '../../format'
import type { Json, Persona } from '../../types'
import { BotFace } from '../../ui/BotFace'
import { TimeChart } from '../../ui/charts'
import type { Live } from '../RunPage'
import { Severity } from './ExploreReport'

const ENDED: Record<string, string> = { completed: 'Finished the task', gave_up: 'Done walking around', out_of_steps: 'Used all its steps', error: 'Hit an error', cancelled: 'Stopped', budget: 'Limit reached' }

function Progress({ live, noun }: { live: Live; noun: string }) {
  const total = live.progress?.total ?? live.info.bots ?? live.info.conversations ?? 0, done = live.progress?.done ?? 0
  return (
    <div className="progress">
      <div role="progressbar" aria-valuenow={done} aria-valuemax={total} aria-label={`${noun} done`}><i style={{ width: `${total ? done / total * 100 : 0}%` }} /></div>
      <p><b className="num">{int(done)} of {int(total)}</b> {noun} done{live.phase === 'insights' && '. The AI is writing the summary…'}{!!live.progress?.tokens && <span className="dim num">, {compact(live.progress.tokens)} tokens{live.progress.cost_usd != null && `, ${usd(live.progress.cost_usd)}`}</span>}</p>
    </div>
  )
}

export function LiveExplore({ live }: { live: Live }) {
  const personas = useApi<Persona[]>('/personas').data
  const bots = [...live.bots.values()].sort((a, b) => +(a.status !== 'running') - +(b.status !== 'running'))
  return (
    <div className="stack">
      <Progress live={live} noun="bots" />
      <div className="live">
        <ul className="screens">
          {!bots.length && <li className="dim">Opening the browsers…</li>}
          {bots.map(b => (
            <li key={b.id} className={b.status === 'running' ? 'on' : ''}>
              <div className="screen">{b.shot ? <img src={b.shot} alt={`What ${b.persona} sees now`} /> : <span className="dim">Loading the site…</span>}</div>
              <div className="who"><BotFace persona={personas?.find(p => p.name === b.persona) ?? { name: b.persona }} size={44} /><div><b>{b.persona}</b><p aria-live="off">{b.status === 'running' ? b.doing : <>{ENDED[b.status] ?? b.status}{b.rating ? `, rated it ${b.rating}/10` : ''}</>}</p></div></div>
              {b.error && <p className="error">{b.error}</p>}
            </li>))}
        </ul>
        <aside className="stack-s"><h2>Reported so far</h2>
          {live.issues.length ? <ul className="plain">{[...live.issues].reverse().slice(0, 30).map((i, n) => <li key={live.issues.length - n}><Severity level={i.severity} /> <b>{i.title}</b><p className="dim">{i.persona}</p></li>)}</ul>
            : <p className="dim">Nothing yet. Broken pages, speed and accessibility problems are counted at the end.</p>}</aside>
      </div>
    </div>
  )
}

/** Every user is a dot around the server; failing requests turn dots into sparks. */
function Crowd({ users, peak, failing }: { users: number; peak: number; failing: number }) {
  const ref = useRef<HTMLCanvasElement>(null), now = useRef({ users, failing })
  now.current = { users, failing }
  const scale = Math.max(1, Math.ceil(peak / 4000))                     // one dot = `scale` users
  useEffect(() => {
    const c = ref.current!, g = c.getContext('2d')!, calm = matchMedia('(prefers-reduced-motion: reduce)').matches
    const dots = Array.from({ length: Math.min(4000, Math.ceil(peak / scale)) }, () => ({ a: Math.random() * 6.283, r: .3 + .7 * Math.sqrt(Math.random()), v: .4 + Math.random(), z: Math.random() }))
    let raf = 0, shown = 0
    const frame = (t: number) => {
      raf = requestAnimationFrame(frame)
      const dpr = Math.min(2, devicePixelRatio), w = c.clientWidth * dpr, h = c.clientHeight * dpr
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h }
      shown += (now.current.users / scale - shown) * .06
      g.clearRect(0, 0, w, h)
      const cx = w / 2, cy = h * .56, ry = h * .34, rx = Math.min(w * .48, h * 1.25), n = Math.round(shown), bad = now.current.failing, sz = (n > 1500 ? 1.8 : n > 300 ? 2.8 : 5) * dpr
      const rack = (shake: number) => {
        const rw = h * .3, rh = h * .66, x = cx - rw / 2 + shake, y = cy - rh + h * .1
        g.fillStyle = '#d9291c'; g.fillRect(x, y, rw, rh); g.strokeStyle = '#fff'; g.lineWidth = 2 * dpr; g.strokeRect(x, y, rw, rh)
        for (let i = 0; i < 6; i++) { const uy = y + rh * (.06 + i * .155); g.strokeRect(x + rw * .08, uy, rw * .84, rh * .115); g.fillStyle = Math.random() < bad ? '#111110' : i % 2 ? '#fff' : '#ffcd1f'; g.beginPath(); g.arc(x + rw * .2, uy + rh * .057, rh * .022, 0, 7); g.fill() }
      }
      const draw = (front: boolean) => { for (let i = 0; i < n && i < dots.length; i++) { const d = dots[i], a = d.a + (calm ? 0 : t / 5200 * d.v), s = Math.sin(a); if (s > 0 !== front) continue
        g.fillStyle = i / n < bad ? '#111110' : '#fff'; g.fillRect(cx + Math.cos(a) * rx * d.r, cy + s * ry * d.r - d.z * h * .05, sz, sz) } }
      draw(false); rack(calm ? 0 : (Math.random() - .5) * bad * 14 * dpr); draw(true)
    }
    raf = requestAnimationFrame(frame)
    return () => cancelAnimationFrame(raf)
  }, [peak, scale])
  return <figure className="crowd"><canvas ref={ref} role="img" aria-label={`${int(users)} users around the server`} /><figcaption>{scale > 1 ? `Each dot is ${scale} users.` : 'Each dot is one user.'} Black means failing.</figcaption></figure>
}

export function LiveLoad({ live, cfg }: { live: Live; cfg: Json }) {
  const [hover, setHover] = useState<number | null>(null)
  const points = [...live.seconds.values()].sort((a, b) => a.second - b.second) as Record<string, number>[]
  const now = points.at(-1), peak = live.info.users ?? cfg.users ?? 1, total = ((live.info.stages ?? []) as Json[]).reduce((s, x) => s + x.duration_s, 0)
  const last3 = points.slice(-3), req = last3.reduce((s, p) => s + p.requests, 0), failing = req ? last3.reduce((s, p) => s + p.server_failures, 0) / req : 0
  return (
    <div className="stack">
      {live.stopped && <p className="error">{live.stopped}</p>}
      <div className="arena">
        <Crowd users={now?.users ?? 0} peak={peak} failing={failing} />
        <dl className="readout"><div><dt>Users now</dt><dd>{int(now?.users ?? 0)}</dd></div><div><dt>Requests per second</dt><dd>{int(now?.requests ?? 0)}</dd></div><div><dt>95% answered within</dt><dd>{now ? ms(now.p95_ms) : '–'}</dd></div><div><dt>Server failures</dt><dd>{(failing * 100).toFixed(failing && failing < .1 ? 1 : 0)}%</dd></div></dl>
      </div>
      <div className="progress"><div role="progressbar" aria-label="Time" aria-valuenow={now?.second ?? 0} aria-valuemax={Math.round(total)}><i style={{ width: `${total && now ? Math.min(100, now.second / total * 100) : 0}%` }} /></div><p className="num"><b>{int(now?.second ?? 0)} s</b> of {int(total)} s</p></div>
      <LoadCharts points={points} hover={hover} onHover={setHover} limit={cfg.breaking_point_p95_ms} />
    </div>
  )
}

export function LoadCharts({ points, hover, onHover, limit, mark }: { points: Record<string, number>[]; hover: number | null; onHover(v: number | null): void; limit?: number; mark?: { x: number; label: string } }) {
  // the very last second is the crowd leaving: not part of the story
  const rows = (points.length > 3 && !points.at(-1)!.users ? points.slice(0, -1) : points).map(p => ({ ...p, good: p.requests - p.errors }))
  const common = { points: rows, hover, onHover, mark }
  return (
    <div className="charts">
      <TimeChart {...common} title="Users" series={[{ key: 'users', name: 'Users', color: 'var(--c-blue)', area: true }]} />
      <TimeChart {...common} title="Response time" format={ms} series={[{ key: 'p95_ms', name: '95% within', color: 'var(--c-red)' }, { key: 'p50_ms', name: 'Typical', color: 'var(--c-blue)' }]} limit={limit ? { value: limit, label: `too slow: ${ms(limit)}` } : undefined} />
      <TimeChart {...common} title="Requests per second" series={[{ key: 'good', name: 'Answered', color: 'var(--c-blue)' }, { key: 'errors', name: 'Errors', color: 'var(--c-red)' }]} />
    </div>
  )
}

export function LiveChat({ live }: { live: Live }) {
  const right = live.chats.filter(c => c.passed).length
  return (
    <div className="stack">
      <Progress live={live} noun="conversations" />
      {live.chats.length > 0 && <p><b>{plural(right, 'right answer')}</b>, {plural(live.chats.length - right, 'wrong one')} so far</p>}
      <ul className="verdicts">{[...live.chats].reverse().map((c, i) => <li key={live.chats.length - i} className={c.passed ? 'pass' : 'fail'}><b>{c.passed ? 'Right' : 'Wrong'}</b><div><span className="dim">{c.persona}</span><p>{c.answer || c.errors?.join(', ')}</p></div></li>)}</ul>
    </div>
  )
}
