import { useState } from 'react'
import type { Json } from '../../types'
import { Amount, Check, Dialog, Field } from '../../ui/bits'
import type { Ctx, Up } from '../NewTest'
import { BrainPicker, num, Pairs, PeoplePicker, Section } from './shared'

const BLANK = { question: '', expected: '', must_include: [], must_not_include: [], follow_ups: 0 }
const list = (t: string) => t.split(',').map(x => x.trimStart())

export function ChatFields({ c, up, ctx }: { c: Json; up: Up; ctx: Ctx }) {
  const ep = c.endpoint, setEp = (ch: Json) => up({ endpoint: { ...ep, ...ch } }), monkey = c.brain.provider === 'monkey'
  const [paste, setPaste] = useState<string>()
  const setCase = (i: number, ch: Json) => up({ cases: c.cases.map((x: Json, j: number) => j === i ? { ...x, ...ch } : x) })
  const addPasted = () => {
    const rows = paste!.split('\n').map(l => l.split(l.includes('\t') ? '\t' : '|').map(x => x.trim())).filter(r => r[0])
    up({ cases: [...c.cases.filter((x: Json) => x.question.trim()), ...rows.map(([question, expected = '', must = '']) => ({ ...BLANK, question, expected, must_include: must ? must.split(',').map(x => x.trim()) : [] }))] })
    setPaste(undefined)
  }
  return <>
    <Section title="Where does your chatbot listen?">
      <Field label="API address">{id => <input id={id} type="url" required list="sites" placeholder="http://localhost:3000/api/chat" value={ep.url} onChange={e => setEp({ url: e.target.value.trim() })} spellCheck={false} />}</Field>
      <div className="grid2">
        <Field label="What to send" hint="{{message}} becomes the question. Also: {{session_id}}, {{history_json}}">{id => <textarea id={id} className="code" rows={4} value={ep.body_template} onChange={e => setEp({ body_template: e.target.value })} spellCheck={false} />}</Field>
        <Field label="Where the reply is" hint="The field in its JSON answer, such as answer or choices.0.message.content">{id => <input id={id} required value={ep.response_path} onChange={e => setEp({ response_path: e.target.value })} spellCheck={false} />}</Field>
      </div>
      <details><summary>Headers and method</summary><div className="grid2"><Pairs label="Headers" sep=":" placeholder="Authorization: Bearer test-key" value={ep.headers} onChange={headers => setEp({ headers })} /><Field label="Method">{id => <select id={id} value={ep.method} onChange={e => setEp({ method: e.target.value })}><option>POST</option><option>GET</option></select>}</Field></div></details>
    </Section>

    <Section title="What do you ask, and what is right?">
      <ol className="cases">{c.cases.map((q: Json, i: number) => (
        <li key={i}>
          <div className="grid2"><Field label="Question">{id => <input id={id} required={i === 0} placeholder="Which region sold the most?" value={q.question} onChange={e => setCase(i, { question: e.target.value })} />}</Field>
            <Field label="Right answer">{id => <input id={id} placeholder="East, $143,900" value={q.expected} onChange={e => setCase(i, { expected: e.target.value })} />}</Field></div>
          <div className="grid3"><Field label="Must contain">{id => <input id={id} placeholder="East, 143,900" value={q.must_include.join(', ')} onChange={e => setCase(i, { must_include: e.target.value ? list(e.target.value) : [] })} />}</Field>
            <Field label="Must not contain">{id => <input id={id} placeholder="sorry" value={q.must_not_include.join(', ')} onChange={e => setCase(i, { must_not_include: e.target.value ? list(e.target.value) : [] })} />}</Field>
            <Field label="Follow-up questions">{id => <select id={id} value={q.follow_ups} disabled={monkey} onChange={e => setCase(i, { follow_ups: +e.target.value })}>{[0, 1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n || 'None'}</option>)}</select>}</Field></div>
          {c.cases.length > 1 && <button type="button" className="text" onClick={() => up({ cases: c.cases.filter((_: Json, j: number) => j !== i) })}>Remove question {i + 1}</button>}
        </li>))}</ol>
      <div className="row"><button type="button" className="btn line small" onClick={() => up({ cases: [...c.cases, BLANK] })}>Add a question</button><button type="button" className="btn line small" onClick={() => setPaste('')}>Paste many</button></div>
    </Section>

    <Section title="Who asks?" hint={monkey ? undefined : 'The AI asks in the words of each persona.'}>
      <BrainPicker value={c.brain} up={brain => up({ brain })} ctx={ctx} judge={!c.judge} />
      <div className="grid2"><Amount label="Personas per question" value={c.personas_per_case} min={1} max={20} onChange={num(up, 'personas_per_case')} /><Amount label="Conversations at once" value={c.parallel} min={1} max={30} onChange={num(up, 'parallel')} /></div>
      {!monkey && <Check label="Ask in each persona's own words" hint="Off means your exact wording every time" checked={c.rephrase} onChange={rephrase => up({ rephrase })} />}
      <PeoplePicker personas={ctx.personas} ids={c.persona_ids} onChange={persona_ids => up({ persona_ids })} />
    </Section>

    <Section title="Who judges?">
      <Check label="Use a different AI as the judge" hint="A second opinion is fairer than an AI marking its own questions" checked={!!c.judge} onChange={on => up({ judge: on ? { provider: c.brain.provider === 'gemini' ? 'claude' : 'gemini' } : null })} />
      {c.judge && <BrainPicker value={c.judge} up={judge => up({ judge })} ctx={ctx} judge legend="Judge" />}
      {monkey && !c.judge && <p className="hint">Without AI, an answer passes when it has every "must contain" word and none of the "must not contain" ones.</p>}
    </Section>

    {paste !== undefined && <Dialog title="Paste many questions" onClose={() => setPaste(undefined)}><div className="stack">
      <p className="dim">One per line: question | right answer | must contain. Copying two or three columns from a spreadsheet works too.</p>
      <textarea className="code" rows={10} autoFocus value={paste} aria-label="Questions" placeholder={'Which region sold the most? | East, $143,900 | East\nWhat were total sales? | $450,250 | 450,250'} onChange={e => setPaste(e.target.value)} />
      <button type="button" className="btn" style={{ justifySelf: 'start' }} disabled={!paste.trim()} onClick={addPasted}>Add them</button></div></Dialog>}
  </>
}
