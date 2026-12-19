import { useSyncExternalStore } from 'react'

interface Toast { id: number; text: string; tone: 'ok' | 'bad' }
let items: Toast[] = [], next = 1
const subs = new Set<() => void>()
const set = (v: Toast[]) => { items = v; subs.forEach(f => f()) }
const close = (id: number) => set(items.filter(t => t.id !== id))

/** Short message at the bottom of the screen. Errors stay longer. */
export function toast(text: string, tone: Toast['tone'] = 'ok') {
  const id = next++
  set([...items.slice(-2), { id, text, tone }])
  setTimeout(() => close(id), tone === 'bad' ? 9000 : 3500)
}

export function Toasts() {
  const list = useSyncExternalStore(f => { subs.add(f); return () => subs.delete(f) }, () => items)
  return (
    <div className="toasts" role="status" aria-live="polite">
      {list.map(t => <div key={t.id} className={t.tone}><span>{t.text}</span><button onClick={() => close(t.id)} aria-label="Close message">Close</button></div>)}
    </div>
  )
}
