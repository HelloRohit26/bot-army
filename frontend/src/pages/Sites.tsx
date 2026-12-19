import { type FormEvent, useState } from 'react'
import { api, useApi } from '../api'
import type { Target } from '../types'
import { Confirm, Copy, Empty, Problem } from '../ui/bits'
import { toast } from '../ui/toast'

export default function Sites() {
  const { data, error, reload } = useApi<Target[]>('/targets')
  const [url, setUrl] = useState(''), [problem, setProblem] = useState<Error>(), [checking, setChecking] = useState('')
  const add = async (e: FormEvent) => {
    e.preventDefault(); setProblem(undefined)
    try { await api('/targets', { url: /^https?:/.test(url) ? url : `https://${url}` }); setUrl(''); void reload() } catch (x) { setProblem(x as Error) }
  }
  const verify = async (t: Target) => {
    setChecking(t.id)
    try {
      const r = await api<Target>(`/targets/${t.id}/verify`, {})
      toast(r.verified ? `${t.name} is verified. You can test it now.` : 'The token was not found there yet. Check the address below and try again.', r.verified ? 'ok' : 'bad')
      void reload()
    } catch (x) { toast((x as Error).message, 'bad') } finally { setChecking('') }
  }
  return (
    <div className="stack">
      <h1>Sites</h1>
      <p className="dim" style={{ maxWidth: '68ch' }}>Bots only go to sites that are yours. Anything on localhost works right away. For a live site, put a small token file on it once to prove you control it.</p>
      <form className="row" onSubmit={add} style={{ alignItems: 'end' }}>
        <div className="field" style={{ flex: '1 1 300px', maxWidth: 460 }}><label htmlFor="new-site">Add a site</label><input id="new-site" required placeholder="https://your-site.com" value={url} onChange={e => setUrl(e.target.value.trim())} spellCheck={false} /></div>
        <button className="btn">Add</button>
      </form>
      <Problem error={problem ?? (error?.status ? error : undefined)} />
      {data && !data.length && <Empty figure="browser" title="No sites added"><p className="dim">You do not need one to start: test a project on localhost, or run the free demo.</p></Empty>}
      <ul className="rows">
        {data?.map(t => (
          <li key={t.id}>
            <div className="grow"><b className="wrap">{t.url}</b>
              {t.verified ? <p className="status completed">Verified</p> : (
                <ol className="steps">
                  <li>Make a file with only this text in it: <span className="row"><code className="token">{t.token}</code><Copy text={t.token} /></span></li>
                  <li>Serve it at <code className="wrap">{t.url}/.well-known/botarmy-verify.txt</code></li>
                  <li>Press Check. You can delete the file afterwards.</li>
                </ol>)}
            </div>
            {!t.verified && <button className="btn small" onClick={() => verify(t)} disabled={checking === t.id}>{checking === t.id ? 'Checking…' : 'Check'}</button>}
            {t.verified && <a className="text" href={`#/new/explore?url=${encodeURIComponent(t.url)}`}>Test it</a>}
            <Confirm label="Remove" sure="Really remove?" onYes={() => api(`/targets/${t.id}`, undefined, 'DELETE').then(reload)} />
          </li>))}
      </ul>
    </div>
  )
}
