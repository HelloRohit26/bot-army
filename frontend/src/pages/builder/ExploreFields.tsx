import type { Json } from '../../types'
import { Amount, Check, Field, Seg } from '../../ui/bits'
import type { Ctx, Up } from '../NewTest'
import { BrainPicker, Lines, num, Pairs, PeoplePicker, Rows, Section } from './shared'

const IDEAS = ['Sign up for a free account', 'Find the price and decide if it is worth it', 'Find out how to contact support', 'Use the main feature for the first time']

export function ExploreFields({ c, up, ctx, title }: { c: Json; up: Up; ctx: Ctx; title?: string }) {
  const L = ctx.meta.limits, monkey = c.brain.provider === 'monkey', audits = (k: string) => (v: boolean) => up({ audits: { ...c.audits, [k]: v } })
  return <>
    <Section title={title ?? 'Where and what'}>
      <Field label="Site">{id => <input id={id} type="url" required list="sites" placeholder="http://localhost:3000" value={c.url} onChange={e => up({ url: e.target.value.trim() })} spellCheck={false} />}</Field>
      <Field label="What should they try to do?" hint={monkey ? 'Monkey bots do not read this, they just wander. It is kept in the report.' : undefined}>{id => <textarea id={id} required minLength={3} rows={3} placeholder="Create an account, then make your first invoice" value={c.task} onChange={e => up({ task: e.target.value })} />}</Field>
      {!c.task && <div className="row ideas">{IDEAS.map(t => <button key={t} type="button" className="btn line small" onClick={() => up({ task: t })}>{t}</button>)}</div>}
    </Section>

    <Section title="Who does the thinking?"><BrainPicker value={c.brain} up={brain => up({ brain })} ctx={ctx} /></Section>

    <Section title="Who do you send?">
      <div className="grid2">
        <Amount label="Bots" value={c.bots} min={1} max={L.max_smart_bots} curve={2.4} onChange={num(up, 'bots')} hint={monkey ? undefined : 'Each AI bot costs tokens on every step. Start small.'} />
        <Amount label="Steps each bot may take" value={c.max_steps} min={3} max={L.max_steps} curve={1.6} onChange={num(up, 'max_steps')} hint="Each tap or typing is one step. Looking at the page is free." />
      </div>
      <PeoplePicker personas={ctx.personas} ids={c.persona_ids} onChange={persona_ids => up({ persona_ids })} />
    </Section>

    <Section title="How do you know it worked?" hint="Optional. Without this, the bots decide for themselves if they finished.">
      <div className="stack-s"><h3>Finished when</h3>
        <Rows items={c.success_criteria as Json[]} blank={{ type: 'text_present', value: '' }} add="Add a sign of success" onChange={success_criteria => up({ success_criteria })}>{(x, set) => <>
          <select aria-label="Kind of sign" value={x.type} onChange={e => set({ type: e.target.value })}><option value="text_present">The page says</option><option value="url_contains">The address contains</option><option value="element_present">This element exists (CSS)</option></select>
          <input aria-label="Value" placeholder={x.type === 'url_contains' ? '/thank-you' : x.type === 'element_present' ? '#receipt' : 'Account created'} value={x.value} onChange={e => set({ value: e.target.value })} /></>}</Rows></div>
      <div className="stack-s"><h3>Steps on the way</h3><p className="hint">The report shows how many got to each one, and where the rest dropped out.</p>
        <Rows items={c.funnel as Json[]} blank={{ name: '', url_contains: '' }} add="Add a step" onChange={funnel => up({ funnel })}>{(x, set) => { const byText = x.text_present != null; return <>
          <input aria-label="Step name" placeholder="Opened pricing" value={x.name} onChange={e => set({ name: e.target.value })} />
          <select aria-label="Reached when" value={byText ? 'text' : 'url'} onChange={e => set(e.target.value === 'text' ? { text_present: x.url_contains ?? '', url_contains: null } : { url_contains: x.text_present ?? '', text_present: null })}><option value="url">address contains</option><option value="text">page says</option></select>
          <input aria-label="Value" placeholder={byText ? 'Welcome' : '/pricing'} value={(byText ? x.text_present : x.url_contains) ?? ''} onChange={e => set(byText ? { text_present: e.target.value } : { url_contains: e.target.value })} /></> }}</Rows></div>
    </Section>

    <details><summary>Device, network and browser</summary><div className="stack">
      <div className="grid2">
        <Field label="Device">{id => <select id={id} value={c.device_override ?? ''} onChange={e => up({ device_override: e.target.value || null })}><option value="">Each persona's own</option>{Object.entries(ctx.meta.devices).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        <Field label="Network">{id => <select id={id} value={c.network_override ?? ''} onChange={e => up({ network_override: e.target.value || null })}><option value="">Each persona's own</option>{Object.entries(ctx.meta.networks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        <Amount label="Browsers open at once" value={c.parallel} min={1} max={L.max_parallel_browsers} onChange={num(up, 'parallel')} hint="Each takes roughly 300 MB of memory" />
        <Field label="Browser">{id => <select id={id} value={c.browser} onChange={e => up({ browser: e.target.value })}><option value="auto">Whichever is installed</option><option value="chromium">Chromium</option><option value="msedge">Microsoft Edge</option><option value="chrome">Google Chrome</option></select>}</Field>
      </div>
      <Check label="Show the browser windows" hint="Watch the bots work on your own screen" checked={!c.headless} onChange={v => up({ headless: !v })} />
      <Check label="Type like a person" hint="Key by key, slower for personas with less tech skill" checked={c.human_typing} onChange={human_typing => up({ human_typing })} />
      <Seg label="Screenshots" value={c.screenshots} options={[['every_step', 'Every step'], ['issues_only', 'Only for problems'], ['off', 'None']]} onChange={screenshots => up({ screenshots })} />
    </div></details>

    <details><summary>What to check on every page</summary><div className="grid2">
      <Check label="Accessibility" hint="Contrast, labels, alt text, tap targets" checked={c.audits.accessibility} onChange={audits('accessibility')} />
      <Check label="Speed" hint="Loading, layout shifts, page weight" checked={c.audits.performance} onChange={audits('performance')} />
      {!monkey && <Check label="AI summary" hint="Groups the problems and says what to fix first" checked={c.ai_insights} onChange={ai_insights => up({ ai_insights })} />}
      {!monkey && <Check label="Let the AI see screenshots" hint="Better at spotting layout problems, uses more tokens" checked={!!c.brain.vision} onChange={vision => up({ brain: { ...c.brain, vision } })} />}
      <Check label="Make Playwright tests" hint="From every session that reached the goal" checked={c.generate_tests} onChange={generate_tests => up({ generate_tests })} />
    </div></details>

    <details><summary>Rules, test data and spending limit</summary><div className="stack">
      <Lines label="Rules the bots must follow" hint="One per line" placeholder={'Never click Delete account\nDo not place a real order'} value={c.rules} onChange={rules => up({ rules })} />
      <Pairs label="Test data they may use" hint="One per line. Use test accounts only, never real ones." placeholder={'email = test@example.com\npassword = Test!1234'} value={c.test_data} onChange={test_data => up({ test_data })} />
      <div className="grid2">
        <Field label="Stop at this cost (USD)" hint="Counts Claude by its list price. Other models need a price set in the backend.">{id => <input id={id} type="number" min={.01} step={.01} placeholder="No limit" value={c.budget?.max_cost_usd ?? ''} onChange={e => up({ budget: { ...c.budget, max_cost_usd: e.target.value ? +e.target.value : null } })} />}</Field>
        <Field label="Stop at this many tokens">{id => <input id={id} type="number" min={1000} step={1000} placeholder="No limit" value={c.budget?.max_total_tokens ?? ''} onChange={e => up({ budget: { ...c.budget, max_total_tokens: e.target.value ? +e.target.value : null } })} />}</Field>
        <Field label="Seed" hint="The same number sends the same squad again">{id => <input id={id} type="number" placeholder="Random" value={c.seed ?? ''} onChange={e => up({ seed: e.target.value === '' ? null : +e.target.value })} />}</Field>
        <Field label="Other addresses they may visit" hint="For example your login domain. Separate with spaces.">{id => <input id={id} value={c.extra_allowed_hosts.join(' ')} placeholder="auth.your-site.com" onChange={e => up({ extra_allowed_hosts: e.target.value ? e.target.value.split(' ') : [] })} />}</Field>
      </div>
    </div></details>
  </>
}
