import type { Kind } from './types'

export const int = (n: number | null | undefined) => n == null ? '–' : Math.round(n).toLocaleString('en-US')
export const compact = (n: number) => n >= 10_000 ? Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(n) : int(n)
export const pct = (v: number | null | undefined, digits = 0) => v == null ? '–' : `${(v * 100).toFixed(digits)}%`
export const ms = (v: number | null | undefined) => v == null ? '–' : v >= 1000 ? `${(v / 1000).toFixed(v >= 10_000 ? 0 : 1)} s` : `${Math.round(v)} ms`
export const usd = (v: number | null | undefined) => v == null ? 'unknown' : v === 0 ? 'free' : v < .01 ? 'under $0.01' : `$${v.toFixed(2)}`
export const dur = (s: number | null | undefined) => s == null ? '–' : s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${(s / 3600).toFixed(1)} h`
export const ago = (ts: number) => {
  const s = Date.now() / 1000 - ts
  if (s < 50) return 'just now'
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return new Date(ts * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}
export const host = (url: string | null | undefined) => { try { return new URL(url!).host } catch { return url ?? '' } }
export const pathOf = (url: string) => { try { const u = new URL(url); return u.pathname + u.search } catch { return url } }
export const plural = (n: number, one: string, many = `${one}s`) => `${int(n)} ${n === 1 ? one : many}`

export const MODES: Record<Kind, { name: string; verb: string; line: string; figure: string }> = {
  explore: { name: 'Explore', verb: 'Send the bots', line: 'Bots use your site like real people and report what breaks', figure: 'browser' },
  load: { name: 'Load', verb: 'Send the crowd', line: 'Find the number of users where your server gives up', figure: 'server' },
  chat_eval: { name: 'Chat test', verb: 'Start the trial', line: 'An AI judge marks the answers of your chatbot or agent', figure: 'chat' },
  hybrid: { name: 'Hybrid', verb: 'Send both', line: 'Bots find the routes, then a crowd walks them', figure: 'route' },
}
export const KINDS = Object.keys(MODES) as Kind[]

/** How often each value occurs, most common first. */
export const tally = (values: string[]): [string, number][] => {
  const m = new Map<string, number>()
  values.forEach(v => m.set(v, (m.get(v) ?? 0) + 1))
  return [...m].sort((a, b) => b[1] - a[1])
}
