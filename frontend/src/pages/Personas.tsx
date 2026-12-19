import { type FormEvent, useMemo, useState } from 'react'
import { api, useApi } from '../api'
import type { Meta, Persona, Provider } from '../types'
import { Confirm, Dialog, Field, Problem, Seg } from '../ui/bits'
import { BotFace } from '../ui/BotFace'
import { toast } from '../ui/toast'

const NEW: Omit<Persona, 'id'> = {
  name: '', age: 30, occupation: '', country: 'India', language: 'English', locale: 'en-IN', timezone: 'Asia/Kolkata', device: 'android_phone', network: '4g',
  tech_skill: 3, patience: 3, reading: 'normal', chaos: 0, goals: '', behavior: '', frustrations: '', accessibility: '', tags: [], builtin: false,
}
const SKILL = ['', 'Struggles with apps', 'Basic', 'Average', 'Good', 'Expert'], PATIENCE = ['', 'Gives up fast', 'Short', 'Average', 'Patient', 'Never gives up']
const CHAOS = ['Never', 'Rarely', 'Sometimes', 'Often', 'Very often', 'All the time']

export default function Personas() {
  const { data, error, reload } = useApi<Persona[]>('/personas'), meta = useApi<Meta>('/meta').data
  const [edit, setEdit] = useState<Partial<Persona> | null>(null), [make, setMake] = useState(false)
  const [q, setQ] = useState(''), [tag, setTag] = useState('')
  const tags = useMemo(() => [...new Set(data?.flatMap(p => p.tags))].sort(), [data])
  const list = data?.filter(p => (!tag || p.tags.includes(tag)) && JSON.stringify(p).toLowerCase().includes(q.toLowerCase()))
  const done = (text: string) => { setEdit(null); setMake(false); toast(text); void reload() }
  return (
    <div className="stack">
      <div className="between"><h1>Personas</h1><div className="row"><button className="btn line" onClick={() => setMake(true)}>Write them with AI</button><button className="btn" onClick={() => setEdit(NEW)}>New persona</button></div></div>
      <p className="dim" style={{ maxWidth: '70ch' }}>Who uses your product. Each face is drawn from its traits: antennas show tech skill, heavy eyelids mean little patience, a zigzag mouth means they like to break things, and the bars are their network.</p>
      <div className="row">
        <input type="search" placeholder="Search personas" aria-label="Search personas" value={q} onChange={e => setQ(e.target.value)} style={{ width: 260 }} />
        <select aria-label="Filter by tag" value={tag} onChange={e => setTag(e.target.value)} style={{ width: 200 }}><option value="">All tags</option>{tags.map(t => <option key={t}>{t}</option>)}</select>
        <span className="dim">{list?.length} of {data?.length}</span>
      </div>
      <Problem error={error?.status ? error : undefined} />
      <ul className="people">
        {list?.map(p => (
          <li key={p.id}><button onClick={() => setEdit(p)}>
            <BotFace persona={p} size={76} />
            <span><b>{p.name}</b><span className="dim">{[p.age, p.occupation, p.country].filter(Boolean).join(', ')}</span><span>{meta?.devices[p.device]?.replace(/ [\d(].*/, '') ?? p.device}, {meta?.networks[p.network]?.replace(/ \(.*/, '') ?? p.network}{p.accessibility && `, ${p.accessibility}`}</span></span>
          </button></li>))}
      </ul>
      {list && !list.length && <p>No persona matches. <button className="text" onClick={() => { setQ(''); setTag('') }}>Show all</button></p>}
      {edit && meta && <Editor start={edit} meta={meta} onClose={() => setEdit(null)} onDone={done} />}
      {make && meta && <Generator meta={meta} onClose={() => setMake(false)} onDone={done} />}
    </div>
  )
}

function Editor({ start, meta, onClose, onDone }: { start: Partial<Persona>; meta: Meta; onClose(): void; onDone(text: string): void }) {
  const [p, set] = useState({ ...NEW, ...start } as Persona), [error, setError] = useState<Error>()
  const up = (c: Partial<Persona>) => set(x => ({ ...x, ...c }))
  const call = async (fn: () => Promise<unknown>, text: string) => { try { await fn(); onDone(text) } catch (e) { setError(e as Error) } }
  const save = (e: FormEvent) => { e.preventDefault(); void call(() => p.id ? api(`/personas/${p.id}`, p, 'PUT') : api('/personas', p), p.id ? 'Persona saved' : `${p.name} joined the army`) }
  const text = (key: 'occupation' | 'country' | 'language' | 'locale' | 'timezone' | 'accessibility', label: string, hint?: string) => <Field label={label} hint={hint}>{id => <input id={id} value={p[key]} onChange={e => up({ [key]: e.target.value })} />}</Field>
  const area = (key: 'goals' | 'behavior' | 'frustrations', label: string, hint: string) => <Field label={label}>{id => <textarea id={id} rows={2} placeholder={hint} value={p[key]} onChange={e => up({ [key]: e.target.value })} />}</Field>
  const scale = (key: 'tech_skill' | 'patience' | 'chaos', label: string, words: string[]) => (
    <Field label={label} hint={words[p[key]]}>{id => <input id={id} type="range" min={key === 'chaos' ? 0 : 1} max={5} value={p[key]} aria-valuetext={words[p[key]]} onChange={e => up({ [key]: +e.target.value })} />}</Field>)
  return (
    <Dialog title={p.id ? 'Edit persona' : 'New persona'} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <div className="row" style={{ flexWrap: 'nowrap', alignItems: 'flex-start', gap: 20 }}><BotFace persona={p} size={112} />
          <div style={{ flex: 1 }} className="grid2"><Field label="Name">{id => <input id={id} required maxLength={80} placeholder="Busy pharmacist on her phone" value={p.name} onChange={e => up({ name: e.target.value })} />}</Field>
            <Field label="Age">{id => <input id={id} type="number" min={5} max={110} required value={p.age} onChange={e => up({ age: +e.target.value })} />}</Field></div></div>
        <div className="grid3">{scale('tech_skill', 'Tech skill', SKILL)}{scale('patience', 'Patience', PATIENCE)}{scale('chaos', 'Tries to break things', CHAOS)}</div>
        <div className="grid2">
          <Field label="Device">{id => <select id={id} value={p.device} onChange={e => up({ device: e.target.value })}>{Object.entries(meta.devices).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
          <Field label="Network">{id => <select id={id} value={p.network} onChange={e => up({ network: e.target.value })}>{Object.entries(meta.networks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
          {text('occupation', 'Work')}{text('country', 'Country')}{text('language', 'Thinks and types in', 'For example: Hinglish')}{text('accessibility', 'Accessibility needs', 'For example: low vision, keyboard only')}
        </div>
        <Seg label="Reads the page" value={p.reading} options={[['skims', 'Skims'], ['normal', 'Normally'], ['careful', 'Every word']]} onChange={reading => up({ reading })} />
        {area('goals', 'What they want', 'Get the invoice paid and close the tab')}{area('behavior', 'How they behave', 'Clicks the biggest button, never reads instructions')}{area('frustrations', 'What annoys them', 'Popups, slow pages, long forms')}
        <details><summary>Locale, timezone and tags</summary><div className="grid3">{text('locale', 'Browser locale')}{text('timezone', 'Timezone')}
          <Field label="Tags" hint="Separate with commas">{id => <input id={id} value={p.tags.join(', ')} onChange={e => up({ tags: e.target.value.split(',').map(t => t.trimStart()) })} onBlur={() => up({ tags: p.tags.map(t => t.trim()).filter(Boolean) })} />}</Field></div></details>
        <Problem error={error} />
        <div className="between"><button className="btn">{p.id ? 'Save' : 'Add persona'}</button>
          {p.id && <div className="row"><button type="button" className="text" onClick={() => call(() => api('/personas', { ...p, id: null, name: `${p.name} (copy)`.slice(0, 80) }), 'Copied')}>Make a copy</button>
            <Confirm label="Delete" sure="Really delete?" onYes={() => call(() => api(`/personas/${p.id}`, undefined, 'DELETE'), 'Persona deleted')} /></div>}</div>
      </form>
    </Dialog>
  )
}

function Generator({ meta, onClose, onDone }: { meta: Meta; onClose(): void; onDone(text: string): void }) {
  const brains = meta.providers.filter(p => p.uses_ai && p.key_configured)
  const [about, setAbout] = useState(''), [count, setCount] = useState(5), [provider, setProvider] = useState<Provider>(brains[0]?.id), [found, setFound] = useState<Persona[]>(), [drop, setDrop] = useState<number[]>([])
  const [busy, setBusy] = useState(false), [error, setError] = useState<Error>()
  const write = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError(undefined)
    try { setFound((await api('/personas/generate', { description: about, count, brain: { provider } })).personas); setDrop([]) } catch (x) { setError(x as Error) } finally { setBusy(false) }
  }
  const keep = async () => {
    const chosen = found!.filter((_, i) => !drop.includes(i))
    try { for (const p of chosen) await api('/personas', p); onDone(`${chosen.length} personas added`) } catch (x) { setError(x as Error) }
  }
  return (
    <Dialog title="Write personas with AI" onClose={onClose}>
      {!brains.length ? <div className="stack"><p>This needs a Gemini or Claude key. Monkey bots cannot write.</p><a className="btn" href="#/settings" style={{ justifySelf: 'start' }}>Add a key</a></div> : (
        <form className="stack" onSubmit={write}>
          <Field label="Who uses your product?">{id => <textarea id={id} required minLength={5} rows={4} placeholder="Shop owners in small Indian towns who file GST returns on their phone, and the accountants who help them" value={about} onChange={e => setAbout(e.target.value)} />}</Field>
          <div className="row" style={{ alignItems: 'end' }}><Field label="How many">{id => <input id={id} type="number" min={1} max={30} value={count} onChange={e => setCount(+e.target.value)} style={{ width: 100 }} />}</Field>
            <Seg<Provider> label="Written by" value={provider} options={brains.map(b => [b.id, b.id === 'claude' ? 'Claude' : 'Gemini'])} onChange={setProvider} /><button className="btn" disabled={busy}>{busy ? 'Writing…' : found ? 'Write again' : 'Write'}</button></div>
          <Problem error={error} />
          {found && <><ul className="people">{found.map((p, i) => <li key={i}><label className="check"><input type="checkbox" checked={!drop.includes(i)} onChange={() => setDrop(d => d.includes(i) ? d.filter(x => x !== i) : [...d, i])} /><BotFace persona={p} size={56} /><span><b>{p.name}</b><small>{p.goals}</small></span></label></li>)}</ul>
            <button type="button" className="btn" onClick={keep} disabled={drop.length === found.length}>Add {found.length - drop.length} to my personas</button></>}
        </form>)}
    </Dialog>
  )
}
