import type { Persona } from '../types'

const COLOURS = [['#1c3fe0', '#f4f4f0'], ['#d9291c', '#f4f4f0'], ['#ffcd1f', '#111110'], ['#f4f4f0', '#111110'], ['#111110', '#f4f4f0']]
const hash = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7)

type Traits = Pick<Persona, 'name'> & Partial<Persona>

/** A face built from the persona: antennas = tech skill, eyelids = patience, mouth = chaos,
 *  glasses = low vision, grey top = age, bars = network speed. */
export function BotFace({ persona: p, size = 64 }: { persona: Traits; size?: number }) {
  const h = hash(p.name), [bg, fg] = COLOURS[h % COLOURS.length]
  const skill = p.tech_skill ?? 3, patience = p.patience ?? 3, chaos = p.chaos ?? 0
  const round = [10, 17, 5, 22][(h >>> 4) % 4], vision = /vision|screen reader/i.test(p.accessibility ?? ''), old = (p.age ?? 30) >= 60
  const antennas = skill <= 1 ? [] : skill <= 3 ? [50] : [34, 66]
  const bars = { slow_3g: 1, fast_3g: 2, '4g': 3, wifi: 4 }[p.network ?? 'wifi'] ?? 4
  const lid = patience <= 2 ? 5.5 : 0                             // impatient bots look half annoyed
  const r = old ? 5 : 6.5
  return (
    <svg className="face" width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <rect width="100" height="100" rx="8" fill={bg} stroke={bg === '#111110' ? '#55554e' : bg === '#f4f4f0' ? '#c9c9c0' : 'none'} />
      {antennas.map(x => <g key={x}><path d={`M${x} 30V17`} stroke={fg} strokeWidth="4" /><circle cx={x} cy="14" r="5.5" fill={fg} /></g>)}
      <rect x="10" y="46" width="80" height="17" rx="5" fill={fg} />
      <rect x="17" y="28" width="66" height="53" rx={round} fill={fg} />
      {old && <path d={`M${17 + round} 28h${66 - 2 * round}q${round * .7} 0 ${round * .9} 8h-${66 - round * .2}q${round * .2} -8 ${round * .9} -8z`} fill={bg} opacity=".35" />}
      <rect x="24" y="40" width="52" height="33" rx={Math.min(round, 12)} fill={bg} />
      {[38, 62].map(x => <g key={x}>
        <circle cx={x} cy="53" r={r} fill={fg} />
        {lid > 0 && <rect x={x - 8} y={46 - .5} width="16" height={lid} fill={bg} transform={`rotate(${x < 50 ? 12 : -12} ${x} 49)`} />}
        {vision && <circle cx={x} cy="53" r="10" fill="none" stroke={fg} strokeWidth="2.6" />}
      </g>)}
      {vision && <path d="M48 53h4" stroke={fg} strokeWidth="2.6" />}
      {chaos >= 3 ? <path d="M36 67l5-4 5 4 5-4 5 4 5-4 4 3" fill="none" stroke={fg} strokeWidth="3" strokeLinejoin="round" />
        : patience <= 2 ? <path d="M42 67h16" stroke={fg} strokeWidth="3" strokeLinecap="round" />
          : <path d="M41 64q9 7 18 0" fill="none" stroke={fg} strokeWidth="3" strokeLinecap="round" />}
      {[0, 1, 2, 3].map(i => <rect key={i} x={74 + i * 5} y={94 - (i + 1) * 2.4} width="3.400" height={(i + 1) * 2.4} fill={fg} opacity={i < bars ? 1 : .28} />)}
    </svg>
  )
}
