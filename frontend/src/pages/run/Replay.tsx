import { useEffect, useMemo, useRef, useState } from 'react'
import { useApi } from '../../api'
import { pathOf } from '../../format'
import type { Json } from '../../types'
import { Dialog } from '../../ui/bits'
import { doing } from '../RunPage'

interface Frame { shot?: string; text: string; ok: boolean; note?: string; url: string; point?: { x: number; y: number } | null }

/** A session as a film: the screen before each step, where the bot pointed, and what happened. */
export function Replay({ runId, botId, onClose }: { runId: string; botId: string; onClose(): void }) {
  const { data: bot, error } = useApi<Json>(`/runs/${runId}/bots/${botId}`)
  const [at, setAt] = useState(0), [playing, setPlaying] = useState(false), list = useRef<HTMLOListElement>(null)
  const frames = useMemo<Frame[]>(() => {
    if (!bot) return []
    let last: string | undefined
    const out: Frame[] = []
    for (const a of bot.actions as Json[]) {
      if (a.tool === 'get_page') continue
      if (a.tool === 'open') { last = a.screenshot; out.push({ shot: last, text: 'Opens the site', ok: true, url: a.url_after }); continue }
      out.push({ shot: last ?? a.screenshot, text: doing(a.tool, a.args, a.element), ok: a.ok, note: a.ok ? undefined : a.message, url: a.url_before, point: a.point })
      last = a.screenshot ?? last
    }
    if (out.length > 1) out.push({ shot: last, text: bot.summary && bot.ux_rating ? `Stops here: ${bot.summary}` : 'Stops here', ok: true, url: bot.final_url })
    return out
  }, [bot])
  const end = frames.length - 1
  useEffect(() => { if (!playing) return; if (at >= end) { setPlaying(false); return } const t = setTimeout(() => setAt(at + 1), 1300); return () => clearTimeout(t) }, [playing, at, end])
  useEffect(() => { frames.forEach(f => { if (f.shot) new Image().src = f.shot }) }, [frames])
  useEffect(() => { const li = list.current?.children[at] as HTMLElement | undefined; if (li) list.current!.scrollTo({ top: li.offsetTop - 90, behavior: 'smooth' }) }, [at])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement) return
      if (e.key === 'ArrowRight') setAt(a => Math.min(end, a + 1)); else if (e.key === 'ArrowLeft') setAt(a => Math.max(0, a - 1)); else return
      e.preventDefault(); setPlaying(false)
    }
    addEventListener('keydown', key); return () => removeEventListener('keydown', key)
  }, [end])
  const f = frames[at]
  return (
    <Dialog title={bot ? bot.persona.name : 'Session'} onClose={onClose} wide>
      {error && <p className="error">{error.message}</p>}
      {!bot && !error && <p className="dim">Loading…</p>}
      {bot && !frames.length && <p>This bot did not get to do anything. {bot.error}</p>}
      {f && <div className="replay">
        <div className="stack-s">
          <div className="film">{f.shot ? <div><img src={f.shot} alt={`Screen at step ${at + 1}`} />{f.point && <i key={at} style={{ left: `${f.point.x * 100}%`, top: `${f.point.y * 100}%` }} />}</div> : <p className="dim">Screenshots were off for this run.</p>}</div>
          <p className="say" aria-live="polite"><b>{f.text}</b>{f.note && <span className="error"> {f.note}</span>}</p><p className="dim wrap">{pathOf(f.url)}</p>
          <div className="controls"><button className="btn small" onClick={() => { if (at >= end) setAt(0); setPlaying(p => !p) }}>{playing ? 'Pause' : at >= end ? 'Play again' : 'Play'}</button><button className="btn line small" disabled={!at} onClick={() => { setPlaying(false); setAt(at - 1) }}>Back</button><button className="btn line small" disabled={at >= end} onClick={() => { setPlaying(false); setAt(at + 1) }}>Next</button>
            <input type="range" min={0} max={end} value={at} aria-label="Step" aria-valuetext={`Step ${at + 1} of ${frames.length}`} onChange={e => { setPlaying(false); setAt(+e.target.value) }} /><span className="dim num">{at + 1}/{frames.length}</span></div>
        </div>
        <ol ref={list}>{frames.map((x, i) => <li key={i}><button aria-current={i === at ? 'step' : undefined} onClick={() => { setPlaying(false); setAt(i) }} className={x.ok ? '' : 'failed'}>{x.text}{!x.ok && <small>did not work</small>}</button></li>)}</ol>
      </div>}
    </Dialog>
  )
}
