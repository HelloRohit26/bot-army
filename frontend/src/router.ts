// A tiny hash router: #/runs/run_123?tab=issues  ->  { path: ['runs', 'run_123'], query }
import { useSyncExternalStore } from 'react'

const read = () => location.hash.slice(1) || '/'

export function go(to: string, replace = false) {
  if (!replace) { location.hash = to; return }
  history.replaceState(null, '', `#${to}`)
  dispatchEvent(new HashChangeEvent('hashchange'))
}

const subscribe = (cb: () => void) => { addEventListener('hashchange', cb); return () => removeEventListener('hashchange', cb) }

export function useRoute() {
  const hash = useSyncExternalStore(subscribe, read)
  const [path, query = ''] = hash.split('?')
  return { path: path.split('/').filter(Boolean), query: new URLSearchParams(query), hash }
}
