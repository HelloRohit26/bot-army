import { type CSSProperties, type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { runFreeDemo } from '../api'
import { int, KINDS, MODES } from '../format'
import { go } from '../router'
import type { Kind } from '../types'
import { toast } from '../ui/toast'
import { DOTS, SCENES, SWARM } from './scenes'
import type { Stage, StageFrame } from './stage'
import './landing.css'

const N = SCENES.length
const ease = (t: number) => { const x = Math.min(1, Math.max(0, (t - .2) / .6)); return x * x * (3 - 2 * x) }
const pageHeight = () => document.documentElement.scrollHeight - innerHeight
const isCalm = () => matchMedia('(prefers-reduced-motion: reduce)').matches
/** Scroll position -> scene number, resting a while on every scene. */
const sceneAt = () => { const raw = scrollY / Math.max(1, pageHeight()) * (N - 1), i = Math.floor(raw); return i + ease(raw - i) }
const scrollToScene = (i: number) => scrollTo({ top: pageHeight() * i / (N - 1), behavior: isCalm() ? 'auto' : 'smooth' })

export default function Landing() {
  const root = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null), stage = useRef<Stage>(undefined)
  const [active, setActive] = useState(0)
  const [users, setUsers] = useState(6000)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const el = root.current!
    const panels = [...el.querySelectorAll<HTMLElement>('.panel')]
    const tagEls = SCENES.map((_, i) => [...el.querySelectorAll<HTMLElement>(`[data-tags="${i}"] span`)])
    const bar = el.querySelector<HTMLElement>('.timeline i')!, themeColor = document.querySelector('meta[name=theme-color]')!
    let shown = -1, room = ''
    const paint = (f: StageFrame) => {
      if (f.room !== room) {
        room = f.room
        el.style.setProperty('--room', room)
        document.body.style.background = room
        themeColor.setAttribute('content', room)
      }
      el.style.setProperty('--ink', f.ink)
      const now = Math.round(f.scene)
      if (now !== shown) { shown = now; setActive(now) }
      panels.forEach((p, i) => {
        const d = f.scene - i, o = Math.max(0, 1 - Math.abs(d) * 3.4)
        p.style.opacity = String(o)
        p.style.visibility = o > .01 ? 'visible' : 'hidden'
        p.style.setProperty('--drift', `${-d * 60}px`)
      })
      f.tags.forEach((tags, i) => tags.forEach((t, j) => {
        const s = tagEls[i][j].style
        s.visibility = t.show > .01 ? 'visible' : 'hidden'
        if (t.show > .01) { s.opacity = String(t.show); s.transform = `translate(${t.x.toFixed(1)}px, ${t.y.toFixed(1)}px) translate(-50%, -100%)` }
      }))
      bar.style.transform = `scaleX(${(f.scene + .5) / N})`
    }
    const plain = () => { const k = Math.round(sceneAt()); paint({ scene: k, room: SCENES[k].room, ink: SCENES[k].ink, tags: [] }) }

    const measure = () => stage.current?.setTextTops(panels.map(p => innerHeight - 64 - p.offsetHeight))
    const sizes = new ResizeObserver(measure)
    panels.forEach(p => sizes.observe(p))

    let alive = true, withStage = false
    plain()
    const onScroll = () => withStage ? stage.current?.setScroll(sceneAt()) : plain()
    addEventListener('scroll', onScroll, { passive: true })
    void import('./stage').then(({ createStage }) => {
      if (!alive) return
      stage.current = createStage(canvas.current!, { calm: isCalm(), onFrame: paint })
      withStage = true
      stage.current.setScroll(sceneAt(), true)
      stage.current.setUsers(6000)
      measure()
    }).catch(() => { /* no WebGL: the page still works as text on colour */ })
    return () => {
      alive = false
      sizes.disconnect()
      removeEventListener('scroll', onScroll)
      stage.current?.dispose()
      stage.current = undefined
      document.body.style.background = ''
      scrollTo(0, 0)
    }
  }, [])

  const demo = async () => {
    setBusy(true)
    try { const run = await runFreeDemo(); go(`/runs/${run.id}`) } catch (e) { toast((e as Error).message, 'bad') } finally { setBusy(false) }
  }
  const crowd = (slider: number) => {
    const n = Math.max(50, Math.round((slider / 100) ** 2 * SWARM / 50) * 50)
    setUsers(n)
    stage.current?.setUsers(n)
  }
  const demoButton = <button className="ghost" onClick={demo} disabled={busy}>{busy ? 'Starting the demo…' : 'Run the free demo'}</button>
  const open = (kind: Kind, label: string) => <a className="pill" href={`#/new/${kind}`}>{label}</a>

  return (
    <div className="landing" ref={root} style={{ '--room': SCENES[0].room, '--ink': SCENES[0].ink, height: `${N * 125}vh` } as CSSProperties}>
      <canvas ref={canvas} aria-hidden="true" />
      {SCENES.map((s, i) => (
        <div key={s.id} data-tags={i} className="tags" aria-hidden="true">{s.tags.map(([t]) => <span key={t}>{t}</span>)}</div>
      ))}

      <header>
        <button className="brand" onClick={() => scrollToScene(0)}>Bot Army</button>
        <nav>
          <a href="/docs" target="_blank" rel="noreferrer">API docs</a>
          <a href="#/personas">Personas</a>
          <a className="solid" href="#/app">Control room</a>
        </nav>
      </header>

      <main>
        <Panel i={0} active={active} side={<>
          <h3>Four ways to test</h3>
          <ul className="links">{KINDS.map((k, j) => (
            <li key={k}><button onClick={() => scrollToScene(j + 1)}><b>{MODES[k].name}</b>{MODES[k].line}</button></li>))}
          </ul>
        </>}>
          <h1>Send a crowd to your website before real people arrive.</h1>
          <p>Bots with different ages, phones and patience use your product in a real browser. They report what breaks, grade your chatbot, and find how many users your server can take.</p>
          <div className="row"><a className="pill" href="#/app">Open the control room</a>{demoButton}</div>
          <p className="note">This stage holds {int(DOTS)} dots, as many as the users one load test can send.</p>
        </Panel>

        <Panel i={1} active={active} side={<>
          <h3>What comes back</h3>
          <ul>
            <li>Every problem with a screenshot of the moment</li>
            <li>A rating, a quote and the points of confusion from each persona</li>
            <li>Contrast, labels, broken links and slow pages, checked on every page</li>
            <li>A replay of each session, step by step</li>
            <li>Playwright tests made from the sessions that worked</li>
          </ul>
        </>}>
          <h2>Bots that behave like your users</h2>
          <p>Twenty personas are ready: a shop owner typing in Hinglish on slow 3G, a retired engineer with low vision, a tester who breaks forms for fun. Add your own, or describe your audience and let AI write them.</p>
          <p>Gemini or Claude does the thinking. Monkey mode needs no AI and costs nothing.</p>
          {open('explore', 'Set up an Explore test')}
        </Panel>

        <Panel i={2} active={active} keep side={<>
          <label className="users" htmlFor="crowd"><output>{int(users)}</output> users around your server</label>
          <input id="crowd" type="range" min={0} max={100} value={Math.round(Math.sqrt(users / SWARM) * 100)}
            aria-valuetext={`${int(users)} users`} onChange={e => crowd(+e.target.value)} />
          <p className="note">Drag it. Each moving dot is one user, and a real test goes up to {int(DOTS)}.</p>
          <ul>
            <li>Log in, keep the token, call the API: full user flows</li>
            <li>Pass or fail limits for speed and errors</li>
            <li>Stops by itself when your server is going down</li>
          </ul>
        </>}>
          <h2>Find the number where your server gives up</h2>
          <p>The crowd arrives slowly, all at once, or keeps growing until something breaks. You watch speed and errors every second, and get one clear number at the end: your breaking point.</p>
          {open('load', 'Set up a Load test')}
        </Panel>

        <Panel i={3} active={active} keep side={<>
          <h3>From the demo chatbot</h3>
          <dl className="trial">
            <dt>Question</dt><dd>Which region sold the most?</dd>
            <dt>Its answer</dt><dd>North sold the most: $120,400.</dd>
            <dt>The truth</dt><dd>East, $143,900</dd>
            <dt>Verdict</dt><dd><strong>Wrong, and sure of itself</strong></dd>
          </dl>
        </>}>
          <h2>A judge for your chatbot or data agent</h2>
          <p>Give it questions and the right answers. Each persona asks in their own words, and a second AI marks every reply: is it correct, is it helpful, did it make something up?</p>
          {open('chat_eval', 'Set up a Chat test')}
        </Panel>

        <Panel i={4} active={active} side={<>
          <h3>In order</h3>
          <ol>
            <li>A few bots explore your site and leave their routes</li>
            <li>The routes become load scenarios, the common ones weighted higher</li>
            <li>Thousands of users walk those same routes</li>
          </ol>
        </>}>
          <h2>Real routes, then real pressure</h2>
          <p>Most load tests hit one page again and again. Hybrid first learns where people actually go, then sends the crowd along those paths.</p>
          {open('hybrid', 'Set up a Hybrid test')}
        </Panel>

        <Panel i={5} active={active} side={<>
          <h3>In every report</h3>
          <ul>
            <li>Problems grouped and sorted by how bad they are</li>
            <li>Which personas and devices struggled</li>
            <li>Where people dropped out</li>
            <li>What got better or worse since the last run</li>
            <li>Export as HTML, Markdown or JSON</li>
          </ul>
        </>}>
          <h2>You get a list of fixes, not a pile of logs</h2>
          <p>Each run ends in a report you can share. Save a test to run it every night, and get a Slack or Discord message when something breaks.</p>
          <a className="pill" href="#/runs">See your reports</a>
        </Panel>

        <Panel i={6} active={active} keep side={<LaunchForm />}>
          <h2>Where should they go?</h2>
          <p>Start on your own computer with localhost. For a live site, you first prove it is yours by putting a small token file on it, so nobody can point this army at someone else.</p>
          {demoButton}
        </Panel>
      </main>

      <nav className="timeline" aria-label="Sections">
        <i />
        {SCENES.map((s, i) => <button key={s.id} aria-current={i === active ? 'true' : undefined} onClick={() => scrollToScene(i)}>{s.tab}</button>)}
      </nav>
    </div>
  )
}

function Panel({ i, active, side, keep, children }: { i: number; active: number; side: ReactNode; keep?: boolean; children: ReactNode }) {
  const s = SCENES[i]
  return (
    <section className={`panel${keep ? ' keep' : ''}`} inert={i !== active}
      style={{ color: s.ink, '--ink': s.ink, '--room': s.room, '--accent': s.accent } as CSSProperties}>
      <div>{children}</div>
      <aside>{side}</aside>
    </section>
  )
}

function LaunchForm() {
  const [url, setUrl] = useState(''), [kind, setKind] = useState<Kind>('explore')
  const submit = (e: FormEvent) => {
    e.preventDefault()
    go(`/new/${kind}?url=${encodeURIComponent(/^https?:/.test(url) ? url : `http://${url}`)}`)
  }
  return (
    <form className="launch" onSubmit={submit}>
      <label htmlFor="site">Your site</label>
      <input id="site" required placeholder="localhost:3000" value={url} onChange={e => setUrl(e.target.value.trim())} autoComplete="url" spellCheck={false} />
      <fieldset>
        <legend>Kind of test</legend>
        {KINDS.map(k => <label key={k}><input type="radio" name="kind" checked={kind === k} onChange={() => setKind(k)} /><span>{MODES[k].name}</span></label>)}
      </fieldset>
      <button className="pill">Continue</button>
    </form>
  )
}
