import { useEffect, useRef } from 'react'

const cache = new Map<string, Promise<Int16Array>>()
const load = (name: string) => {
  if (!cache.has(name)) cache.set(name, fetch(`figures/${name}.small.bin`).then(r => r.arrayBuffer()).then(b => new Int16Array(b)))
  return cache.get(name)!
}

/** The landing page's dot figures, drawn flat. Uses the text colour; `accent` colours the highlights. */
export function Stipple({ figure, accent = 'var(--yellow)', label }: { figure: string; accent?: string; label?: string }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const c = ref.current!, g = c.getContext('2d')!
    let data: Int16Array | null = null
    const draw = () => {
      const w = c.clientWidth, h = c.clientHeight, dpr = Math.min(2, devicePixelRatio)
      if (!data || !w) return
      c.width = w * dpr; c.height = h * dpr
      const ink = getComputedStyle(c).color, k = Math.min(w / 7.4, h / 4.1) * 10.4 * dpr, r = Math.max(1, Math.min(w, 520) / 300) * dpr
      c.style.setProperty('outline-color', accent)
      const hot = getComputedStyle(c).outlineColor
      for (const kind of [0, 1]) {
        g.fillStyle = kind ? hot : ink
        for (let i = 0; i < data.length; i += 4) {
          if ((data[i + 3] === 1 ? 1 : 0) !== kind) continue
          const x = data[i] / 4096, y = data[i + 1] / 4096 - 1.75, z = data[i + 2] / 4096
          const yy = y * .994 - z * .109, d = 10.4 - z * .994 - y * .109
          g.fillRect(c.width / 2 + x / d * k, c.height / 2 - yy / d * k, r, r)
        }
      }
    }
    load(figure).then(d => { data = d; draw() }).catch(() => {})
    const ro = new ResizeObserver(draw)
    ro.observe(c)
    const scheme = matchMedia('(prefers-color-scheme: dark)')
    scheme.addEventListener('change', draw)
    addEventListener('botarmy-theme', draw)
    return () => { ro.disconnect(); scheme.removeEventListener('change', draw); removeEventListener('botarmy-theme', draw) }
  }, [figure, accent])
  return <canvas ref={ref} className="stipple" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true} />
}
