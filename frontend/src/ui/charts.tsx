import { useEffect, useRef, useState } from 'react'
import { compact } from '../format'

export interface Series { key: string; name: string; color: string; area?: boolean }
export interface Mark { x: number; label: string }
type Point = Record<string, number>

const niceMax = (v: number) => { const p = 10 ** Math.floor(Math.log10(v || 1)); return [1, 2, 2.5, 5, 10].map(k => k * p).find(k => k >= v) ?? v }

/** Line chart over time with a crosshair. One unit per chart; several charts share `hover`. */
export function TimeChart({ title, points, series, format = compact, limit, mark, hover, onHover, height = 190 }: {
  title: string; points: Point[]; series: Series[]; format?: (v: number) => string
  limit?: { value: number; label: string }; mark?: Mark; hover?: number | null; onHover?(second: number | null): void; height?: number
}) {
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(600)
  useEffect(() => { const ro = new ResizeObserver(([e]) => setW(e.contentRect.width)); ro.observe(box.current!); return () => ro.disconnect() }, [])
  const L = 52, R = 14, T = 12, B = 24, x0 = points[0]?.second ?? 0, x1 = Math.max(x0 + 1, points.at(-1)?.second ?? 1)
  const biggest = Math.max(1, ...points.flatMap(p => series.map(s => p[s.key] ?? 0)))
  const top = niceMax(Math.max(biggest, limit && limit.value < biggest * 2.2 ? limit.value * 1.05 : 0))
  const X = (s: number) => L + (s - x0) / (x1 - x0) * (w - L - R), Y = (v: number) => height - B - v / top * (height - T - B)
  const line = (key: string) => points.map((p, i) => `${i ? 'L' : 'M'}${X(p.second).toFixed(1)} ${Y(p[key] ?? 0).toFixed(1)}`).join('')
  const at = hover == null ? undefined : points.reduce<Point | undefined>((best, p) => !best || Math.abs(p.second - hover) < Math.abs(best.second - hover) ? p : best, undefined)
  const now = at ?? points.at(-1)
  const ticks = [0, .5, 1].map(k => k * top), steps = Math.max(2, Math.min(6, Math.floor(w / 130)))
  const move = (clientX: number) => onHover?.(Math.round(x0 + (clientX - box.current!.getBoundingClientRect().left - L) / (w - L - R) * (x1 - x0)))
  return (
    <figure className="chart">
      <figcaption>
        <b>{title}</b>
        <span className="legend">{series.map(s => <span key={s.key}><i style={{ background: s.color }} />{series.length > 1 && `${s.name} `}<strong className="num">{now ? format(now[s.key] ?? 0) : '–'}</strong></span>)}
          {at && <span className="dim num">at {at.second} s</span>}</span>
      </figcaption>
      <div ref={box} onPointerMove={e => move(e.clientX)} onPointerDown={e => move(e.clientX)} onPointerLeave={() => onHover?.(null)}>
        <svg width={w} height={height} role="img" aria-label={`${title}, ${points.length} seconds. Highest ${format(biggest)}.`}>
          {ticks.map(t => <g key={t}><path d={`M${L} ${Y(t)}H${w - R}`} className="grid" /><text x={L - 8} y={Y(t) + 4} textAnchor="end">{format(t)}</text></g>)}
          {Array.from({ length: steps + 1 }, (_, i) => Math.round(x0 + (x1 - x0) * i / steps)).filter((v, i, a) => a.indexOf(v) === i).map(s => (
            <text key={s} x={X(s)} y={height - 5} textAnchor={s === x0 ? 'start' : s === x1 ? 'end' : 'middle'}>{s} s</text>))}
          {series.filter(s => s.area).map(s => points.length > 1 && <path key={s.key} d={`${line(s.key)}L${X(points.at(-1)!.second)} ${Y(0)}L${X(x0)} ${Y(0)}Z`} fill={s.color} opacity=".13" />)}
          {limit && limit.value <= top && <g><path d={`M${L} ${Y(limit.value)}H${w - R}`} className="limit" /><text x={w - R} y={Y(limit.value) - 6} textAnchor="end">{limit.label}</text></g>}
          {mark && <g><path d={`M${X(mark.x)} ${T}V${height - B}`} className="limit" /><text x={X(mark.x) + (X(mark.x) > w * .6 ? -7 : 7)} y={T + 11} textAnchor={X(mark.x) > w * .6 ? 'end' : 'start'} className="strong">{mark.label}</text></g>}
          {series.map(s => <path key={s.key} d={line(s.key)} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />)}
          {at && <g><path d={`M${X(at.second)} ${T}V${height - B}`} className="cross" />{series.map(s => <circle key={s.key} cx={X(at.second)} cy={Y(at[s.key] ?? 0)} r="5" fill={s.color} className="ring" />)}</g>}
        </svg>
      </div>
    </figure>
  )
}

/** Horizontal bars with the value at the end. */
export function Bars({ rows, max, color = 'var(--c-blue)' }: { rows: { name: React.ReactNode; value: number; text: string; note?: string }[]; max?: number; color?: string }) {
  const top = max ?? Math.max(1, ...rows.map(r => r.value))
  return (
    <ul className="bars">{rows.map((r, i) => (
      <li key={i} title={r.note}><span>{r.name}</span><div><i style={{ width: `${Math.max(r.value ? 1.2 : 0, r.value / top * 100)}%`, background: color }} /><b className="num">{r.text}</b></div></li>))}
    </ul>
  )
}
