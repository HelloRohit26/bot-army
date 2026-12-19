import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { setToken, useApi } from './api'
import { useRoute } from './router'
import { Palette } from './ui/Palette'
import { Toasts } from './ui/toast'

const Landing = lazy(() => import('./landing/Landing'))
const Overview = lazy(() => import('./pages/Overview'))
const NewTest = lazy(() => import('./pages/NewTest'))
const Runs = lazy(() => import('./pages/Runs'))
const RunPage = lazy(() => import('./pages/RunPage'))
const Compare = lazy(() => import('./pages/Compare'))
const Personas = lazy(() => import('./pages/Personas'))
const Saved = lazy(() => import('./pages/Saved'))
const Sites = lazy(() => import('./pages/Sites'))
const Settings = lazy(() => import('./pages/Settings'))

const NAV: [string, string][] = [['app', 'Control room'], ['runs', 'Runs'], ['personas', 'Personas'], ['saved', 'Saved tests'], ['sites', 'Sites'], ['settings', 'Settings']]
const TITLES: Record<string, string> = { new: 'New test', compare: 'Compare runs', ...Object.fromEntries(NAV) }

const isDark = () => (document.documentElement.dataset.theme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark'

export default function App() {
  const { path, query } = useRoute()
  const [page = '', sub = ''] = path
  const [palette, setPalette] = useState(false), [, redraw] = useState(0)

  const theme = useCallback(() => {
    const next = isDark() ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    localStorage.setItem('botarmy-theme', next)
    dispatchEvent(new Event('botarmy-theme'))
    redraw(n => n + 1)
  }, [])
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette(p => !p) } }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  }, [])
  useEffect(() => { document.title = page ? `${TITLES[page] ?? 'Bot Army'} · Bot Army` : 'Bot Army'; scrollTo(0, 0) }, [page, sub])

  if (!page) return <><Suspense><Landing /></Suspense>{palette && <Palette onClose={() => setPalette(false)} onTheme={theme} />}<Toasts /></>
  const view = {
    app: <Overview />, new: <NewTest key={sub + query} kind={sub} query={query} />, runs: sub ? <RunPage key={sub} id={sub} query={query} /> : <Runs query={query} />,
    compare: <Compare query={query} />, personas: <Personas />, saved: <Saved query={query} />, sites: <Sites />, settings: <Settings />,
  }[page]
  return (
    <div className="shell">
      <header className="top">
        <a className="brand" href="#/"><img src="/favicon.svg" alt="" />Bot Army</a>
        <nav aria-label="Main">{NAV.map(([to, name]) => <a key={to} href={`#/${to}`} aria-current={page === to ? 'page' : undefined}>{name}</a>)}</nav>
        <div className="tools">
          <button onClick={() => setPalette(true)} aria-label="Search and commands">Search <kbd>Ctrl K</kbd></button>
          <button onClick={theme}>{isDark() ? 'Light mode' : 'Dark mode'}</button>
        </div>
      </header>
      <div>
        <Backend />
        <main className="page"><Suspense fallback={<p className="dim">Loading…</p>}>{view ?? <div className="stack"><h1>Not here</h1><p>This page does not exist. <a href="#/app">Go to the control room</a></p></div>}</Suspense></main>
      </div>
      {palette && <Palette onClose={() => setPalette(false)} onTheme={theme} />}
      <Toasts />
    </div>
  )
}

/** Says what to do when the backend is down or wants a token. */
function Backend() {
  const { error } = useApi('/stats', 8000)
  if (error?.status === 401) return (
    <form className="offline row" style={{ justifyContent: 'center' }} onSubmit={e => { e.preventDefault(); setToken(new FormData(e.currentTarget).get('token') as string); location.reload() }}>
      <label htmlFor="api-token">This backend needs its API token</label><input id="api-token" name="token" type="password" required style={{ width: 260 }} /><button className="btn small">Use it</button>
    </form>
  )
  if (error?.status === 0) return <div className="offline" role="alert">The backend is not running. In the project folder, run <code>python -m botarmy serve</code> and this page connects by itself.</div>
  return null
}
