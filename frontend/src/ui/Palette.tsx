import { useEffect, useMemo, useRef, useState } from 'react'
import { runFreeDemo, useApi } from '../api'
import { host, KINDS, MODES } from '../format'
import { go } from '../router'
import type { Plan, Run } from '../types'
import { toast } from './toast'

interface Item { name: string; note: string; run(): void }

/** Ctrl+K: jump anywhere or start something by typing a few letters. */
export function Palette({ onClose, onTheme }: { onClose(): void; onTheme(): void }) {
  const ref = useRef<HTMLDialogElement>(null), list = useRef<HTMLUListElement>(null)
  const [q, setQ] = useState(''), [at, setAt] = useState(0)
  const runs = useApi<Run[]>('/runs?limit=30').data, plans = useApi<Plan[]>('/plans').data
  useEffect(() => { const d = ref.current!; d.showModal(); return () => d.close() }, [])
  const items = useMemo<Item[]>(() => [
    ...KINDS.map(k => ({ name: `New ${MODES[k].name} test`, note: MODES[k].line, run: () => go(`/new/${k}`) })),
    { name: 'Run the free demo', note: 'Four no-AI bots on the demo site', run: () => void runFreeDemo().then(r => go(`/runs/${r.id}`)).catch(e => toast(e.message, 'bad')) },
    ...[['Control room', '/app'], ['Runs', '/runs'], ['Personas', '/personas'], ['Saved tests', '/saved'], ['Sites', '/sites'], ['Settings', '/settings'], ['Front page', '/']]
      .map(([name, to]) => ({ name, note: 'Page', run: () => go(to) })),
    { name: 'Switch light / dark', note: 'Theme', run: onTheme },
    ...(plans ?? []).map(p => ({ name: `Run "${p.name}"`, note: `Saved ${MODES[p.kind].name} test`, run: () => go(`/saved?run=${p.id}`) })),
    ...(runs ?? []).map(r => ({ name: r.name || `${MODES[r.kind].name} on ${host(r.target)}`, note: `${MODES[r.kind].name} run on ${host(r.target)}, ${r.status}`, run: () => go(`/runs/${r.id}`) })),
  ], [runs, plans, onTheme])
  const words = q.toLowerCase().split(/\s+/).filter(Boolean)
  const found = items.filter(i => words.every(w => `${i.name} ${i.note}`.toLowerCase().includes(w))).slice(0, 40)
  const pick = (i?: Item) => { if (i) { onClose(); i.run() } }
  useEffect(() => { list.current?.children[at]?.scrollIntoView({ block: 'nearest' }) }, [at])
  return (
    <dialog ref={ref} className="palette" aria-label="Go to" onCancel={e => { e.preventDefault(); onClose() }} onMouseDown={e => { if (e.target === ref.current) onClose() }}>
      <input autoFocus placeholder="Type a page, a test or a run" aria-label="Search" value={q} role="combobox" aria-expanded="true" aria-controls="palette-list" aria-activedescendant={`pal-${at}`}
        onChange={e => { setQ(e.target.value); setAt(0) }}
        onKeyDown={e => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setAt(a => (a + (e.key === 'ArrowDown' ? 1 : found.length - 1)) % Math.max(1, found.length)) }
          if (e.key === 'Enter') { e.preventDefault(); pick(found[at]) }
        }} />
      <ul ref={list} id="palette-list" role="listbox">
        {found.map((i, n) => <li key={i.name + n} id={`pal-${n}`} role="option" aria-selected={n === at} onMouseMove={() => setAt(n)} onClick={() => pick(i)}><b>{i.name}</b><span>{i.note}</span></li>)}
        {!found.length && <li className="dim">Nothing matches "{q}"</li>}
      </ul>
    </dialog>
  )
}
