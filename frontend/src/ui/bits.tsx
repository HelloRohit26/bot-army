import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { int, MODES } from '../format'
import type { Kind, Run } from '../types'
import { Stipple } from './Stipple'
import { toast } from './toast'

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode }) {
  const id = useId()
  return <div className="field"><label htmlFor={id}>{label}</label>{children(id)}{hint && <small>{hint}</small>}</div>
}

/** Slider plus exact number. `curve` gives small values more room (1 = linear, 2-3 = for big ranges). */
export function Amount({ label, hint, value, min, max, step = 1, curve = 1, unit, onChange }:
  { label: string; hint?: ReactNode; value: number; min: number; max: number; step?: number; curve?: number; unit?: string; onChange(v: number): void }) {
  const toSlider = (v: number) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) ** (1 / curve) * 1000
  const fromSlider = (s: number) => {
    const raw = min + (s / 1000) ** curve * (max - min), nice = curve > 1 && raw > 200 ? 10 ** Math.floor(Math.log10(raw) - 1) : step
    return Math.min(max, Math.max(min, Math.round(raw / nice) * nice))
  }
  const [text, setText] = useState<string | null>(null)
  return (
    <Field label={unit ? `${label} (${unit})` : label} hint={hint}>{id => (
      <div className="amount">
        <input type="range" min={0} max={1000} value={toSlider(value)} aria-label={label} aria-valuetext={int(value)} onChange={e => onChange(fromSlider(+e.target.value))} />
        <input id={id} type="number" inputMode="numeric" min={min} max={max} step={step} className="num" value={text ?? value}
          onChange={e => { setText(e.target.value); const v = +e.target.value; if (e.target.value && v >= min && v <= max) onChange(v) }}
          onBlur={() => { if (text !== null && text !== '') onChange(Math.min(max, Math.max(min, +text || min))); setText(null) }} />
      </div>)}
    </Field>
  )
}

export function Seg<T extends string>({ label, value, options, onChange, hideLabel }:
  { label: string; value: T; options: [T, string][]; onChange(v: T): void; hideLabel?: boolean }) {
  const name = useId()
  return (
    <div className="field" role="radiogroup" aria-label={label}>
      {!hideLabel && <span className="label">{label}</span>}
      <div className="seg">{options.map(([v, text]) => (
        <label key={v}><input type="radio" name={name} checked={v === value} onChange={() => onChange(v)} /><span>{text}</span></label>))}
      </div>
    </div>
  )
}

export function Check({ label, hint, checked, onChange }: { label: ReactNode; hint?: string; checked: boolean; onChange(v: boolean): void }) {
  return <label className="check"><input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} /><span>{label}{hint && <small>{hint}</small>}</span></label>
}

export const Flag = ({ kind }: { kind: Kind }) => <span className={`flag mode-${kind}`}>{MODES[kind].name}</span>
const STATUS = { queued: 'Waiting', running: 'Running', completed: 'Done', failed: 'Failed', cancelled: 'Stopped' }
export const Status = ({ status }: { status: Run['status'] }) => <span className={`status ${status}`}>{STATUS[status]}</span>

export function Dialog({ title, onClose, children, wide }: { title: ReactNode; onClose(): void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { const d = ref.current!; d.showModal(); return () => d.close() }, [])
  return (
    <dialog ref={ref} style={wide ? { width: 'min(1180px, calc(100vw - 28px))' } : undefined} onCancel={e => { e.preventDefault(); onClose() }}
      onMouseDown={e => { if (e.target === ref.current) onClose() }}>
      <header><h2>{title}</h2><button className="text" onClick={onClose}>Close</button></header>
      <div className="body">{children}</div>
    </dialog>
  )
}

export function Empty({ figure, title, children }: { figure: string; title: string; children: ReactNode }) {
  return <div className="empty"><Stipple figure={figure} accent="var(--c-red)" /><div><h2>{title}</h2>{children}</div></div>
}

export function Copy({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, set] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); set(true); setTimeout(() => set(false), 1600) } catch { toast('Could not copy. Select the text and copy it by hand.', 'bad') }
  }
  return <button type="button" className="btn line small" onClick={copy}>{done ? 'Copied' : label}</button>
}

/** A button that asks once more before doing something that cannot be undone. */
export function Confirm({ label, sure, onYes, className = 'text bad' }: { label: string; sure: string; onYes(): void; className?: string }) {
  const [ask, set] = useState(false)
  useEffect(() => { if (!ask) return; const t = setTimeout(() => set(false), 4000); return () => clearTimeout(t) }, [ask])
  return <button type="button" className={className} onClick={() => ask ? onYes() : set(true)}>{ask ? sure : label}</button>
}

export const Problem = ({ error }: { error?: Error }) => error ? <p className="error" role="alert">{error.message}</p> : null
