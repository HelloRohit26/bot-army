import { type FormEvent, useState } from 'react'
import { api, useApi } from '../api'
import { ms, usd } from '../format'
import type { Json, Meta, Webhook } from '../types'
import { Check, Confirm, Field, Problem } from '../ui/bits'
import { ModelPicker } from '../ui/ModelPicker'
import { toast } from '../ui/toast'

const EVENTS: [string, string][] = [['run.completed', 'a run finishes'], ['run.failed', 'a run fails'], ['run.threshold_failed', 'a limit is broken']]

export default function Settings() {
  const { data, error, reload } = useApi<Json>('/settings'), meta = useApi<Meta>('/meta')
  const refresh = () => { void reload(); void meta.reload() }
  return (
    <div className="stack-l" style={{ maxWidth: 860 }}>
      <h1>Settings</h1>
      <Problem error={error?.status ? error : undefined} />
      {data && meta.data && <>
        <Brain id="gemini" name="Gemini" where="Google AI Studio" link="https://aistudio.google.com/apikey" env="GEMINI_API_KEY" settings={data} meta={meta.data} onSaved={refresh} />
        <Brain id="claude" name="Claude" where="Claude Console" link="https://platform.claude.com/settings/keys" env="ANTHROPIC_API_KEY" settings={data} meta={meta.data} onSaved={refresh} />
        <section className="stack"><h2>How many runs at once</h2>
          <div className="row"><input type="number" min={1} max={10} defaultValue={data.max_concurrent_runs} aria-label="Runs at the same time" style={{ width: 110 }}
            onBlur={e => { const v = Math.min(10, Math.max(1, +e.target.value || 1)); if (v !== data.max_concurrent_runs) void api('/settings', { max_concurrent_runs: v }, 'PUT').then(() => { toast('Saved. It applies after the backend restarts.'); refresh() }) }} /><span className="dim">Others wait in line.</span></div></section>
      </>}
      <Hooks />
    </div>
  )
}

function Brain({ id, name, where, link, env, settings, meta, onSaved }: { id: 'gemini' | 'claude'; name: string; where: string; link: string; env: string; settings: Json; meta: Meta; onSaved(): void }) {
  const keyName = id === 'gemini' ? 'gemini_api_key' : 'anthropic_api_key', ready = meta.providers.find(p => p.id === id)!.key_configured
  const [key, setKey] = useState(''), [model, setModel] = useState<string>(settings[`${id}_model`] ?? '')
  const [busy, setBusy] = useState(''), [result, setResult] = useState<{ ok: boolean; text: string }>()
  const fail = (e: unknown) => setResult({ ok: false, text: (e as Error).message })
  const save = async (e: FormEvent) => {
    e.preventDefault(); setBusy('save'); setResult(undefined)
    try { await api('/settings', { [`${id}_model`]: model.trim(), ...(key && { [keyName]: key.trim() }) }, 'PUT'); setKey(''); toast(`${name} settings saved`); onSaved() } catch (x) { fail(x) } finally { setBusy('') }
  }
  const test = async () => {
    setBusy('test'); setResult(undefined)
    try { const r = await api('/providers/test', { provider: id, model: model.trim() || null }); setResult({ ok: true, text: `${r.model} answered in ${ms(r.latency_ms)}. Cost of this check: ${usd(r.cost_usd)}.` }) } catch (x) { fail(x) } finally { setBusy('') }
  }
  return (
    <form className="stack" onSubmit={save}>
      <div className="row"><h2>{name}</h2><span className={`status ${ready ? 'completed' : 'cancelled'}`}>{ready ? 'Key connected' : 'No key'}</span></div>
      <div className="grid2">
        <Field label="API key" hint={<>Get one from <a href={link} target="_blank" rel="noreferrer">{where}</a>. It stays on this computer, in the data folder. You can also set {env} instead.</>}>
          {f => <input id={f} type="password" autoComplete="off" placeholder={settings[keyName] || 'Paste your key'} value={key} onChange={e => setKey(e.target.value)} />}</Field>
        <Field label="Model" hint={ready ? 'Choose one, then press Save.' : 'Save a key first and the models you can use appear here.'}>
          {f => <ModelPicker id={f} provider={id} ready={ready} value={model} empty="Choose a model" onChange={setModel} />}</Field>
      </div>
      <div className="row"><button className="btn" disabled={!!busy}>{busy === 'save' ? 'Saving…' : 'Save'}</button><button type="button" className="btn line" onClick={test} disabled={!!busy || !ready}>{busy === 'test' ? 'Asking…' : 'Test the connection'}</button>
        {settings[keyName] && <Confirm label="Forget the key" sure="Really forget it?" onYes={() => api('/settings', { [keyName]: '' }, 'PUT').then(() => { toast('Key removed'); onSaved() }).catch(fail)} />}</div>
      {result && <p className={result.ok ? 'status completed' : 'error'} role="status">{result.text}</p>}
    </form>
  )
}

function Hooks() {
  const { data, reload } = useApi<Webhook[]>('/webhooks')
  const [url, setUrl] = useState(''), [format, setFormat] = useState<Webhook['format']>('slack'), [events, setEvents] = useState(['run.failed', 'run.threshold_failed']), [error, setError] = useState<Error>()
  const add = async (e: FormEvent) => { e.preventDefault(); setError(undefined); try { await api('/webhooks', { url, format, events }); setUrl(''); void reload() } catch (x) { setError(x as Error) } }
  const test = async (h: Webhook) => { const r = await api<Webhook>(`/webhooks/${h.id}/test`, {}); const ok = r.last_status && r.last_status < 300; toast(ok ? 'Test message sent' : `It did not arrive (${r.last_status ?? r.last_error})`, ok ? 'ok' : 'bad') }
  return (
    <section className="stack">
      <div><h2>Tell me when a run ends</h2><p className="dim">Send a message to Slack, Discord or any address of yours.</p></div>
      {!!data?.length && <ul className="rows">{data.map(h => <li key={h.id}><div className="grow"><b>{{ slack: 'Slack', discord: 'Discord', generic: 'Web address' }[h.format]}</b><p className="dim wrap">{h.url.slice(0, 60)}{h.url.length > 60 && '…'}</p><p className="dim">When {h.events.map(e => EVENTS.find(x => x[0] === e)?.[1]).join(', ')}</p></div>
        <button className="text" onClick={() => test(h)}>Send a test</button><Confirm label="Remove" sure="Really remove?" onYes={() => api(`/webhooks/${h.id}`, undefined, 'DELETE').then(reload)} /></li>)}</ul>}
      <form className="stack" onSubmit={add}>
        <div className="grid2"><Field label="Send to">{id => <select id={id} value={format} onChange={e => setFormat(e.target.value as Webhook['format'])}><option value="slack">Slack</option><option value="discord">Discord</option><option value="generic">Any web address (JSON)</option></select>}</Field>
          <Field label="Webhook address">{id => <input id={id} type="url" required placeholder="https://hooks.slack.com/…" value={url} onChange={e => setUrl(e.target.value)} />}</Field></div>
        <div className="row" style={{ gap: 22 }}><b>When</b>{EVENTS.map(([k, t]) => <Check key={k} label={t} checked={events.includes(k)} onChange={on => setEvents(v => on ? [...v, k] : v.filter(x => x !== k))} />)}</div>
        <Problem error={error} /><button className="btn line" style={{ justifySelf: 'start' }} disabled={!events.length}>Add</button>
      </form>
    </section>
  )
}
