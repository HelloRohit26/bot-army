import { useState } from 'react'
import { tally } from '../../format'
import type { Json } from '../../types'
import { Seg } from '../../ui/bits'

/** Screen size of each device preset (botarmy/browser/presets.py). */
const VIEW: Record<string, [number, number]> = { desktop: [1440, 900], laptop: [1280, 720], tablet: [820, 1180], iphone: [390, 844], android_phone: [412, 915], low_end_android: [360, 640] }
const key = (u: string) => { try { const x = new URL(u); return x.origin + (x.pathname || '/') } catch { return u } }

/** Taps drawn over a real screenshot of the page, one device at a time. */
export function Heatmap({ page, bots, devices }: { page: Json; bots: Json[]; devices: Record<string, string> }) {
  const seen = [...new Set(bots.filter(b => b.screenshots.some((s: Json) => key(s.url) === page.page)).map(b => b.persona.device as string))]
  const taps = (d: string) => (page.clicks as Json[]).filter(c => c.device === d)
  const [device, setDevice] = useState(() => [...seen].sort((a, b) => taps(b).length - taps(a).length)[0])
  if (!device) return <p className="dim">There is no screenshot of this page.</p>
  // prefer a picture taken right after the page opened, when it is scrolled to the top
  const shots = bots.filter(b => b.persona.device === device).flatMap(b => b.screenshots as Json[]).filter(s => key(s.url) === page.page)
  const shot = shots.find(s => /start|go_to|click/.test(s.label)) ?? shots[0], [w, h] = VIEW[device] ?? VIEW.desktop, list = taps(device), inside = list.filter(c => c.y <= h)
  const labels = tally(list.map(c => c.label || 'no label')).slice(0, 8)
  return (
    <div className="stack">
      {seen.length > 1 && <Seg label="Device" hideLabel value={device} options={seen.map(d => [d, (devices[d] ?? d).replace(/ [\d(].*/, '')])} onChange={setDevice} />}
      <div className="heat">
        <div className={w < h ? 'tall' : ''}><img src={shot.file} alt={`${page.page} on ${device}`} /><svg viewBox={`0 0 ${w} ${h}`} aria-hidden="true">{inside.map((c, i) => <g key={i}><circle cx={c.x} cy={c.y} r={Math.max(w, h) / 36} /><circle cx={c.x} cy={c.y} r={Math.max(w, h) / 150} className="core" /></g>)}</svg></div>
        <div className="stack-s"><h3>{list.length ? 'Most tapped' : 'Nobody tapped anything here'}</h3><ul className="plain">{labels.map(([t, n]) => <li key={t}>{t} <b className="num">{n}</b></li>)}</ul>{list.length > inside.length && <p className="hint">{list.length - inside.length} more further down the page</p>}</div>
      </div>
    </div>
  )
}
