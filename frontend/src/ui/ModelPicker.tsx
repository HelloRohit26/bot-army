import { useState } from 'react'
import { useApi } from '../api'

interface Model { id: string; name: string }
const OTHER = '__other__'
// Models that answer with pictures, video, music or long research: they cannot drive a bot.
const SPECIAL = /image|banana|omni|lyria|veo|imagen|tts|audio|live|embedding|research|antigravity|robotics|computer-use/i

/** A real dropdown of the models the key can use, with a way to type any other ID.
 *  (A native <datalist> is prettier on paper, but some browsers never open its list.) */
export function ModelPicker({ id, provider, ready, value, empty, onChange }: {
  id: string; provider: 'gemini' | 'claude'; ready: boolean; value: string; empty: string; onChange(v: string): void
}) {
  const { data, error } = useApi<{ models: Model[] }>(ready ? `/providers/${provider}/models` : null)
  const [typing, setTyping] = useState(false)
  const models = data?.models ?? [], fit = models.filter(m => !SPECIAL.test(m.id)).reverse(), rest = models.filter(m => SPECIAL.test(m.id))
  if (!models.length || typing) return (
    <div className="stack-s">
      <input id={id} value={value} placeholder="Exact model ID" spellCheck={false} onChange={e => onChange(e.target.value.trim())} autoFocus={typing} />
      {typing ? <button type="button" className="text" style={{ justifySelf: 'start' }} onClick={() => setTyping(false)}>Back to the list</button>
        : error && <small className="error">The list did not load: {error.message}</small>}
    </div>
  )
  const option = (m: Model) => <option key={m.id} value={m.id}>{m.id}</option>
  return (
    <select id={id} value={value} onChange={e => e.target.value === OTHER ? setTyping(true) : onChange(e.target.value)}>
      <option value="">{empty}</option>
      {value && !models.some(m => m.id === value) && <option value={value}>{value}</option>}
      <optgroup label="Good for bots">{fit.map(option)}</optgroup>
      {rest.length > 0 && <optgroup label="Made for pictures, music or research">{rest.map(option)}</optgroup>}
      <option value={OTHER}>Type another ID…</option>
    </select>
  )
}
