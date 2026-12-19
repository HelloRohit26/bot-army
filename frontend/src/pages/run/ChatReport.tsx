import { useState } from 'react'
import { int, ms, pct, plural } from '../../format'
import type { Json } from '../../types'
import { Seg } from '../../ui/bits'
import { Bars } from '../../ui/charts'
import { Stipple } from '../../ui/Stipple'

const why = (r: Json) => r.verdict?.reasoning || [r.missing?.length && `Missing: ${r.missing.join(', ')}`, r.forbidden?.length && `Said: ${r.forbidden.join(', ')}`, r.errors?.length && r.errors.join(', ')].filter(Boolean).join('. ')

export function ChatReport({ s }: { s: Json }) {
  const [show, setShow] = useState<'fail' | 'all'>(s.passed === s.conversations ? 'all' : 'fail')
  const list = (show === 'fail' ? s.failures : s.results) as Json[], judged = s.scores.correctness != null
  const score = (v: number | null) => v == null ? '–' : `${v}`
  return (
    <div className="stack-l">
      <section className="answer trial-result"><div><p>Your chatbot was right in</p><b>{pct(s.pass_rate)}</b><p>of {plural(s.conversations, 'conversation')}</p></div>
        <div className="stack-s">{judged ? <p>{s.hallucinations ? `In ${plural(s.hallucinations, 'conversation')} it made something up and said it as a fact.` : 'The judge found nothing made up.'}</p> : <p>Checked by the words you required. Use an AI judge to also mark meaning, helpfulness and made-up facts.</p>}{s.errors > 0 && <p><b>{plural(s.errors, 'conversation')} ended in an error.</b></p>}</div><Stipple figure="chat" accent="var(--red)" /></section>
      <dl className="figures">
        {judged && <><div><dt>Correct</dt><dd>{score(s.scores.correctness)}<small>out of 5</small></dd></div><div><dt>Helpful</dt><dd>{score(s.scores.helpfulness)}<small>out of 5</small></dd></div><div><dt>Clear</dt><dd>{score(s.scores.clarity)}<small>out of 5, for each persona</small></dd></div></>}
        <div><dt>95% of replies within</dt><dd>{ms(s.latency_ms.p95)}<small>typical {ms(s.latency_ms.p50)}</small></dd></div></dl>
      <div className="two">
        <section className="stack-s"><h2>By question</h2><Bars max={1} rows={(s.by_case as Json[]).map(c => ({ name: c.question, value: c.pass_rate, text: pct(c.pass_rate), note: `${c.passed} of ${c.runs} right` }))} /></section>
        <section className="stack-s"><h2>By persona</h2><Bars max={1} rows={(s.by_persona as Json[]).map(p => ({ name: p.persona, value: p.pass_rate, text: pct(p.pass_rate), note: `${p.passed} of ${p.runs} right` }))} /></section></div>
      <section className="stack">
        <div className="between"><h2>Conversations</h2><Seg<'fail' | 'all'> label="Show" hideLabel value={show} options={[['fail', `Wrong (${int(s.failures.length)})`], ['all', `All (${int(s.conversations)})`]]} onChange={setShow} /></div>
        {!list.length && <p className="dim">No wrong answers.</p>}
        <ul className="talks">{list.map((r, i) => <li key={i} className="card">
          <div className="between"><b>{r.persona}</b><span className={`status ${r.passed ? 'completed' : 'failed'}`}>{r.passed ? 'Right' : 'Wrong'}{r.verdict?.hallucination && ', made up'}</span></div>
          {(r.turns as Json[]).map((t, j) => <div key={j} className="turn"><p className="ask">{t.user}</p><p className="reply">{t.answer || t.error}<small className="dim">{ms(t.latency_ms)}</small></p></div>)}
          {why(r) && <p className="judge"><b>{r.verdict ? 'Judge' : 'Check'}</b> {why(r)}</p>}</li>)}</ul>
      </section>
    </div>
  )
}
