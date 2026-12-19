import { useState } from 'react'
import { runFreeDemo, useApi } from '../api'
import { KINDS, MODES } from '../format'
import { go } from '../router'
import type { Demo, Meta, Run, Target } from '../types'
import { Empty, Problem } from '../ui/bits'
import { Stipple } from '../ui/Stipple'
import { toast } from '../ui/toast'
import { RunTable } from './Runs'
import './overview.css'

export default function Overview() {
  const runs = useApi<Run[]>('/runs?limit=8', 3000), meta = useApi<Meta>('/meta'), sites = useApi<Target[]>('/targets'), demo = useApi<Demo>('/demo')
  const [busy, setBusy] = useState(false)
  const start = async () => {
    setBusy(true)
    try { go(`/runs/${(await runFreeDemo()).id}`) } catch (e) { toast((e as Error).message, 'bad'); setBusy(false) }
  }
  const ai = meta.data?.providers.filter(p => p.uses_ai && p.key_configured) ?? []
  return (
    <div className="stack-l">
      <div className="between">
        <h1>Send a test</h1>
        <button className="btn line" onClick={start} disabled={busy}>{busy ? 'Starting the demo…' : 'Run the free demo'}</button>
      </div>

      <nav className="launchers" aria-label="New test">
        {KINDS.map(k => (
          <a key={k} href={`#/new/${k}`} className={`mode-${k}`}>
            <Stipple figure={MODES[k].figure} accent={k === 'chat_eval' ? 'var(--red)' : k === 'hybrid' ? 'light-dark(var(--yellow), var(--red))' : 'var(--yellow)'} />
            <span><b>{MODES[k].name}</b>{MODES[k].line}</span>
          </a>))}
      </nav>

      <section className="stack">
        <div className="between"><h2>Latest runs</h2>{!!runs.data?.length && <a href="#/runs">All runs</a>}</div>
        <Problem error={runs.error?.status ? runs.error : undefined} />
        {runs.data?.length ? <RunTable runs={runs.data} /> : runs.data && (
          <Empty figure="army" title="No runs yet">
            <p className="dim">The free demo starts a practice site with planted bugs on this computer and sends four bots to it. It needs no key and takes under a minute.</p>
            <button className="btn" onClick={start} disabled={busy}>{busy ? 'Starting the demo…' : 'Run the free demo'}</button>
          </Empty>)}
      </section>

      {meta.data && (
        <section className="stack">
          <h2>Ready to go?</h2>
          <ul className="ready">
            <li className={ai.length ? 'yes' : ''}><b>AI brain</b>{ai.length ? `${ai.map(p => p.label).join(' and ')} connected` : <span>No key yet, so only Monkey bots can run. <a href="#/settings">Add a Gemini or Claude key</a></span>}</li>
            <li className={demo.data?.running ? 'yes' : ''}><b>Practice site</b>{demo.data?.running ? <a href={demo.data.url!} target="_blank" rel="noreferrer">{demo.data.url}</a> : 'Starts with the free demo'}</li>
            <li className={sites.data?.some(s => s.verified) ? 'yes' : ''}><b>Live sites</b><span>{sites.data?.filter(s => s.verified).length || 'None'} verified. Localhost always works. <a href="#/sites">Add a site</a></span></li>
          </ul>
        </section>)}
    </div>
  )
}
