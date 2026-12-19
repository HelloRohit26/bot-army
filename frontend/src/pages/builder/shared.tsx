import { type ReactNode, useState } from 'react'
import type { Json, Persona } from '../../types'
import { Field } from '../../ui/bits'
import { BotFace } from '../../ui/BotFace'
import { ModelPicker } from '../../ui/ModelPicker'
import type { Ctx, Up } from '../NewTest'

export const Section = ({ title, hint, children }: { title: string; hint?: ReactNode; children: ReactNode }) =>
  <section className="stack"><div><h2>{title}</h2>{hint && <p className="dim">{hint}</p>}</div>{children}</section>

/** An editable list: each row is drawn by `children`, with a remove button and an add button. */
export function Rows<T>({ items, blank, add, onChange, children }: { items: T[]; blank: T; add: string; onChange(v: T[]): void; children(item: T, set: (change: Partial<T>) => void, i: number): ReactNode }) {
  return (
    <div className="stack-s">
      {items.map((it, i) => (
        <div className="item" key={i}><div className="cells">{children(it, ch => onChange(items.map((x, j) => j === i ? { ...x, ...ch } : x)), i)}</div>
          <button type="button" className="text" onClick={() => onChange(items.filter((_, j) => j !== i))} aria-label={`Remove row ${i + 1}`}>Remove</button></div>))}
      <button type="button" className="btn line small" style={{ justifySelf: 'start' }} onClick={() => onChange([...items, blank])}>{add}</button>
    </div>
  )
}

/** "name = value" lines <-> object */
export function Pairs({ label, hint, value, onChange, sep = '=', placeholder }: { label: string; hint?: string; value: Record<string, string>; onChange(v: Record<string, string>): void; sep?: string; placeholder?: string }) {
  const [text, set] = useState(() => Object.entries(value ?? {}).map(([k, v]) => `${k} ${sep} ${v}`).join('\n'))
  return <Field label={label} hint={hint}>{id => <textarea id={id} className="code" rows={3} value={text} placeholder={placeholder} spellCheck={false} onChange={e => {
    set(e.target.value)
    onChange(Object.fromEntries(e.target.value.split('\n').filter(l => l.includes(sep)).map(l => { const i = l.indexOf(sep); return [l.slice(0, i).trim(), l.slice(i + 1).trim()] }).filter(([k]) => k)))
  }} />}</Field>
}

/** One entry per line <-> array */
export function Lines({ label, hint, value, onChange, placeholder, rows = 3 }: { label: string; hint?: string; value: string[]; onChange(v: string[]): void; placeholder?: string; rows?: number }) {
  return <Field label={label} hint={hint}>{id => <textarea id={id} rows={rows} value={value.join('\n')} placeholder={placeholder} onChange={e => onChange(e.target.value.split('\n'))} />}</Field>
}

const AI = { gemini: 'Reads pages and talks like a person', claude: 'Reads pages and talks like a person', monkey: 'No AI: clicks around and fills forms at random. Free.' }

export function BrainPicker({ value, up, ctx, judge, legend = 'Who does the thinking?' }: { value: Json; up(v: Json): void; ctx: Ctx; judge?: boolean; legend?: string }) {
  const b = value, set = (c: Json) => up({ ...b, ...c }), info = ctx.meta.providers.find(p => p.id === b.provider)!
  return (
    <div className="stack">
      <div className="choices" role="radiogroup" aria-label={legend}>
        {(['gemini', 'claude', 'monkey'] as const).map(id => { const p = ctx.meta.providers.find(x => x.id === id)!; return (
          <label key={id}><input type="radio" name={`brain-${legend}`} checked={b.provider === id} onChange={() => up({ provider: id })} />
            <span><b>{{ gemini: 'Gemini', claude: 'Claude', monkey: 'Monkey' }[id]}</b>{id === 'monkey' && judge ? 'No AI: only checks the words you require. Free.' : AI[id]}{!p.key_configured && <em>Needs a key</em>}</span></label>) })}
      </div>
      {!info.key_configured && <p className="error">No key for {b.provider === 'claude' ? 'Claude' : 'Gemini'} yet. <a href="#/settings">Add it in settings</a></p>}
      {b.provider !== 'monkey' && <div className="grid2">
        <Field label="Model" hint={info.default_model ? undefined : 'Choose one here, or set a default in settings'}>{id => <ModelPicker key={b.provider} id={id} provider={b.provider} ready={info.key_configured} value={b.model ?? ''} empty={info.default_model ? `From settings: ${info.default_model}` : 'Choose a model'} onChange={model => set({ model: model || null })} />}</Field>
        {b.provider === 'claude' && <Field label="How hard it thinks" hint="Lower is faster and cheaper">{id => <select id={id} value={b.effort ?? ''} onChange={e => set({ effort: e.target.value || null })}><option value="">From settings</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="xhigh">Very high</option><option value="max">Maximum</option></select>}</Field>}
        {b.provider === 'gemini' && <Field label="Temperature" hint="Higher means more varied behaviour">{id => <input id={id} type="number" min={0} max={2} step={.1} placeholder="Model default" value={b.temperature ?? ''} onChange={e => set({ temperature: e.target.value === '' ? null : +e.target.value })} />}</Field>}
      </div>}
    </div>
  )
}

/** Faces to tap. Nobody picked means everybody can be sent. */
export function PeoplePicker({ personas, ids, onChange }: { personas: Persona[]; ids: string[]; onChange(ids: string[]): void }) {
  const [tag, setTag] = useState('')
  const tags = [...new Set(personas.flatMap(p => p.tags))].sort(), shown = personas.filter(p => !tag || p.tags.includes(tag))
  return (
    <div className="stack-s">
      <div className="between"><span>{ids.length ? <b>{ids.length} picked</b> : 'Nobody picked, so everyone can be sent'}</span>
        <div className="row"><select aria-label="Show personas with tag" value={tag} onChange={e => setTag(e.target.value)} style={{ width: 170 }}><option value="">All tags</option>{tags.map(t => <option key={t}>{t}</option>)}</select>
          {tag && <button type="button" className="text" onClick={() => onChange([...new Set([...ids, ...shown.map(p => p.id)])])}>Pick these</button>}{ids.length > 0 && <button type="button" className="text" onClick={() => onChange([])}>Clear</button>}</div></div>
      <div className="faces">{shown.map(p => (
        <label key={p.id} title={`${p.name}: ${p.behavior}`}><input type="checkbox" checked={ids.includes(p.id)} onChange={() => onChange(ids.includes(p.id) ? ids.filter(x => x !== p.id) : [...ids, p.id])} /><span><BotFace persona={p} size={52} />{p.name}</span></label>))}</div>
    </div>
  )
}

export const num = (up: Up, key: string) => (v: number) => up({ [key]: v })
