// Builds every dot figure of the site from simple 3D parts and saves the dots as binary files.
//
//   1. scatter dots over the parts (more on big or important parts)
//   2. light: keep more dots where light falls (white dots) or where shade is (black dots)
//   3. drop dots hidden behind something, as seen from the camera
//   4. write x, y, z, kind as int16 (1 unit = 4096)
//
// kind: 0 normal, 1 accent colour, 2 swarm (moves on its own)
import { mkdirSync, writeFileSync } from 'node:fs'
import * as THREE from 'three'
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js'

const N = 50_000
const SMALL = 7_000
const UNIT = 4096
const { PI, sin, cos, random, floor, sqrt, max, min, abs } = Math

// ------------------------------------------------------------------ part helpers
const M = (x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, s = 1) =>
  new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz, 'YXZ')),
    typeof s === 'number' ? new THREE.Vector3(s, s, s) : new THREE.Vector3(...s))
// w: dot density, e: edge density, k: kind, flat: ignore light
const part = (geo, m, o = {}) => ({ geo, m, w: 1, e: 0, k: 0, flat: false, ...o })
const at = (parts, m) => parts.map(p => ({ ...p, m: m.clone().multiply(p.m) }))
const dim = (parts, f) => parts.map(p => ({ ...p, w: p.w * f, e: p.e * f }))

const box = (w, h, d, m, o) => part(new THREE.BoxGeometry(w, h, d), m, { e: 1, ...o })
const rbox = (w, h, d, r, m, o) => part(new RoundedBoxGeometry(w, h, d, 4, r), m, o)
const cyl = (r1, r2, h, m, o) => part(new THREE.CylinderGeometry(r1, r2, h, 28), m, o)
const ball = (r, m, o) => part(new THREE.SphereGeometry(r, 24, 16), m, o)
const ring = (r, t, m, o, arc = PI * 2) => part(new THREE.TorusGeometry(r, t, 12, 48, arc), m, o)
const caps = (r, l, m, o) => part(new THREE.CapsuleGeometry(r, l, 8, 18), m, o)
const shape = (pts, depth, m, o) => {
  const s = pts instanceof THREE.Shape ? pts : new THREE.Shape(pts.map(p => new THREE.Vector2(...p)))
  return part(new THREE.ExtrudeGeometry(s, { depth, bevelEnabled: false, curveSegments: 16 }), m, { e: 1, ...o })
}
const roundRect = (w, h, r, tail) => {
  const s = new THREE.Shape(), x = -w / 2, y = -h / 2
  s.moveTo(x + r, y)
  if (tail) { s.lineTo(tail - .28, y); s.lineTo(tail - .42 * Math.sign(tail || 1) - .05, y - .5); s.lineTo(tail + .28, y) }
  s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r)
  s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h)
  s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r)
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y)
  return s
}
const CURSOR = [[0, 0], [0, -1], [.24, -.78], [.4, -1.14], [.56, -1.07], [.4, -.72], [.72, -.72]]
// a limb from a to b
const limb = (a, b, r, o) => {
  const A = new THREE.Vector3(...a), B = new THREE.Vector3(...b), dir = B.clone().sub(A), len = dir.length()
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize())
  return part(new THREE.CapsuleGeometry(r, len, 6, 14), new THREE.Matrix4().compose(A.add(B).multiplyScalar(.5), q, new THREE.Vector3(1, 1, 1)), o)
}

// ------------------------------------------------------------------ the bot
function bot(pose = 'stand', detail = true) {
  const p = [
    rbox(1.16, .86, .86, .22, M(0, 2.22, 0), { w: 1.2 }),                           // head
    rbox(.92, .54, .1, .05, M(0, 2.2, .42), { w: .03 }),                             // dark face screen
    ball(.1, M(-.21, 2.25, .45, 0, 0, 0, [1, 1.35, .5]), { w: 12, flat: true }),      // eyes
    ball(.1, M(.21, 2.25, .45, 0, 0, 0, [1, 1.35, .5]), { w: 12, flat: true }),
    ring(.12, .022, M(0, 2.11, .48, 0, 0, PI), { w: 9, flat: true }, PI),             // smile
    cyl(.17, .17, .14, M(-.64, 2.22, 0, 0, 0, PI / 2), { w: 1.6, e: 1 }),             // ears
    cyl(.17, .17, .14, M(.64, 2.22, 0, 0, 0, PI / 2), { w: 1.6, e: 1 }),
    cyl(.03, .03, .34, M(0, 2.8, 0), { w: 2 }),
    ball(.11, M(0, 3.02, 0), { w: 5, k: 1, flat: true }),                             // antenna light
    cyl(.18, .2, .2, M(0, 1.74, 0), { w: .6 }),
    rbox(1.02, .98, .66, .2, M(0, 1.2, 0), { w: 1.1 }),                              // body
    caps(.17, .24, M(-.25, .46, 0), {}), caps(.17, .24, M(.25, .46, 0), {}),          // legs
    rbox(.36, .2, .52, .08, M(-.25, .1, .06), { w: 1.2 }), rbox(.36, .2, .52, .08, M(.25, .1, .06), { w: 1.2 }),
  ]
  if (detail) for (const y of [1.12, 1.28, 1.44])                                      // rank chevrons
    p.push(shape([[-.24, 0], [0, .13], [.24, 0], [.24, -.07], [0, .06], [-.24, -.07]], .03, M(0, y, .33), { w: 5, k: 1, flat: true, e: 0 }))
  const arm = (s, ...pts) => {
    let a = [s * .56, 1.52, 0]
    for (const b of pts) { p.push(limb(a, b, .115, { w: 1.15 })); a = b }
    p.push(ball(.17, M(...a), { w: 1.4 }))
  }
  if (pose === 'salute') { arm(1, [1.02, 1.5, .12], [.66, 2.46, .3]); arm(-1, [-.82, 1.12, .02], [-.72, .74, .1]) }
  else if (pose === 'point') { arm(1, [.98, 1.6, .2], [1.38, 1.98, .4]); arm(-1, [-.82, 1.1, 0], [-.6, .8, .24]) }
  else if (pose === 'cheer') { arm(1, [.94, 1.9, .05], [.86, 2.62, .05]); arm(-1, [-.94, 1.9, .05], [-.86, 2.62, .05]) }
  else if (pose === 'march') { arm(1, [.74, 1.15, .28], [.66, 1.2, .62]); arm(-1, [-.74, 1.12, -.2], [-.72, .8, -.3]) }
  else { arm(1, [.8, 1.12, .02], [.72, .76, .1]); arm(-1, [-.8, 1.12, .02], [-.72, .76, .1]) }
  return p
}

function server(units = 8, accentEvery = 3) {
  const h = units * .36 + .2, p = [box(1.5, h, 1.1, M(0, h / 2 + .06, 0), { w: .5, e: 2.2 })]
  for (let i = 0; i < units; i++) {
    const y = .28 + i * .36
    p.push(box(1.32, .27, .06, M(0, y, .57), { w: .25, e: 1.5 }))
    for (let j = 0; j < 7; j++) p.push(box(.05, .15, .03, M(-.1 + j * .1, y, .61), { w: 3, e: 0, flat: true }))
    for (let j = 0; j < 3; j++) p.push(ball(.035, M(-.54 + j * .12, y, .61), { w: 22, k: (i + j) % accentEvery === 0 ? 1 : 0, flat: true }))
  }
  return p
}

function browser(w = 3.7, h = 2.5) {
  const p = [rbox(w, h, .12, .05, M(0, h / 2, 0), { w: .16 }), shape(roundRect(w, h, .1), .1, M(0, h / 2, -.02), { w: 0, e: 3.4 })]
  const b = (x, y, bw, bh, o) => p.push(box(bw, bh, .05, M(x - w / 2 + bw / 2, h - y - bh / 2, .1), { w: 2.1, e: 1.2, flat: true, ...o }))
  b(0, .33, w, .022, { w: 8, e: 0 })
  for (const x of [.16, .32, .48]) p.push(ball(.05, M(x - w / 2, h - .17, .08), { w: 14, flat: true }))
  b(.75, .1, w - 1.1, .14, { w: .5, e: 2 })
  b(.22, .55, 1.5, .18); b(.22, .82, 1.2, .18); b(.22, 1.14, 1.35, .05); b(.22, 1.26, 1.2, .05); b(.22, 1.38, 1.3, .05)
  b(.22, 1.6, .7, .24, { w: 4.5 })
  b(2.05, .55, 1.4, 1.1, { w: .5, e: 2.4 })
  for (const i of [0, 1, 2]) b(.22 + i * 1.12, 2.02, 1, .32, { w: .6, e: 2 })
  return p
}

// ------------------------------------------------------------------ scenes
const scenes = {
  squad: { ink: 'light', parts: () => {
    const p = [...dim(at(bot('salute'), M(0, 0, .95, 0, -.12, 0, 1.16)), 2.5)]
    const rows = [[.15, .58, [-2.75, -1.75, 1.75, 2.75]], [-1.05, .58, [-3, -2.2, -1.35, 1.35, 2.2, 3]], [-2.2, .6, [-2.75, -1.9, -1.05, 1.05, 1.9, 2.75]]]
    rows.forEach(([z, s, xs], r) => xs.forEach(x => p.push(...dim(at(bot('stand', true), M(x, 0, z, 0, -x * .06, 0, s)), r === 0 ? 1 : .8))))
    return p
  } },
  browser: { ink: 'light', parts: () => {
    const p = at(browser(4.1, 2.75), M(.35, .12, -.5, -.05, -.16, 0))
    p.push(...at(dim(bot('point'), 1.7), M(-2.35, 0, .9, 0, .42, 0, .68)))
    // the bug and the magnifier that found it
    const bug = [ball(.2, M(0, 0, 0, 0, 0, 0, [1, 1.35, .7]), { w: 7, k: 1 }), ball(.12, M(0, .3, .02), { w: 8, k: 1 })]
    for (const s of [-1, 1]) {
      for (const y of [-.14, .02, .17]) bug.push(limb([s * .15, y, 0], [s * .34, y + .08, .02], .018, { w: 14, k: 1, flat: true }), limb([s * .34, y + .08, .02], [s * .42, y - .06, .02], .018, { w: 14, k: 1, flat: true }))
      bug.push(limb([s * .05, .38, .02], [s * .16, .54, .02], .014, { w: 14, k: 1, flat: true }))
    }
    p.push(...at(bug, M(1.5, 1.42, .1, 0, 0, -.5)))
    p.push(...at([ring(.68, .07, M(), { w: 3.4 }), limb([.5, -.5, 0], [1.02, -1.04, .12], .1, { w: 3 })], M(1.5, 1.45, .5, 0, -.1, 0)))
    return p
  } },
  server: { ink: 'light', swarm: 20_000, parts: () => [
    ...dim(at(server(8), M(0, 0, 0, 0, -.3, 0, 1.06)), 1.2),
    ...dim(at(server(5), M(-1.95, 0, -.8, 0, .12, 0, .9)), .8), ...dim(at(server(5), M(1.85, 0, -1, 0, -.5, 0, .9)), .8)] },
  chat: { ink: 'dark', parts: () => {
    const p = []
    // bubble with the chatbot's chart: the wrong bar is marked
    const big = [shape(roundRect(2.9, 1.85, .28, -.7), .24, M(0, 0, 0), { w: .16, e: 2.6 })]
    ;[[.62, 0], [.46, 0], [.98, 1], [.4, 0]].forEach(([h, k], i) => big.push(box(.36, h, .1, M(-.92 + i * .56, -.62 + h / 2, .3), { w: 2.6, e: 2, k, flat: true })))
    big.push(box(2.3, .03, .06, M(-.06, -.65, .3), { w: 6, e: 0, flat: true }))
    for (const [y, w] of [[.68, 1.5], [.53, 1.05]]) big.push(box(w, .06, .04, M(-1.1 + w / 2, y, .28), { w: 5, e: 0, flat: true }))
    p.push(...at(big, M(-1.1, 2.05, -.35, 0, .18, 0)))
    const q = [shape(roundRect(1.7, .95, .24, .45), .2, M(), { w: .5, e: 2.4 })]
    for (const [y, w] of [[.2, 1.2], [.02, .95], [-.16, 1.1]]) q.push(box(w, .07, .04, M(-.62 + w / 2, y, .24), { w: 6, e: 0, flat: true }))
    p.push(...at(q, M(1.5, 2.65, -.5, 0, -.2, 0)))
    // the judge's gavel
    const g = [cyl(.36, .36, .95, M(0, 0, 0, 0, 0, PI / 2), { w: 2.6, e: 1.5 }), cyl(.42, .42, .14, M(-.36, 0, 0, 0, 0, PI / 2), { w: 3.4, e: 1.5 }),
      cyl(.42, .42, .14, M(.36, 0, 0, 0, 0, PI / 2), { w: 3.4, e: 1.5 }), cyl(.085, .11, 1.9, M(0, -1.1, 0), { w: 3.2, e: 1 })]
    p.push(...at(g, M(.98, 1.16, .85, 0, -.35, -1.02)))
    p.push(cyl(.66, .74, .2, M(.72, .1, .9), { w: 2.4, e: 1.6 }), cyl(.5, .5, .08, M(.72, .24, .9), { w: 2, e: 1.4 }))
    p.push(...at(dim(bot('point'), 1.6), M(-2.55, 0, .8, 0, .5, 0, .58)))
    return p
  } },
  route: { ink: 'dark', parts: () => {
    const p = [...dim(at(browser(2.5, 1.8), M(-2.35, .5, -1.1, 0, .3, 0)), 1.2), ...dim(at(server(8), M(2.55, 0, -1, 0, -.4, 0, .86)), 1.2)]
    // bots leave the page they explored and march to the server, more of them each step
    ;[[-1.75, .9], [-.75, .95], [.2, .95], [1.15, .9], [2.1, .8]].forEach(([x, z], i) => {
      p.push(...dim(at(bot('march'), M(x, .02, z, 0, .55, 0, .56)), 1.5))
      for (let j = 0; j < i - 1; j++) p.push(...dim(at(bot('march'), M(x - .32 + j * .5, .02, z - .75 - j * .12, 0, .55, 0, .5)), .9))
    })
    for (let i = 0; i < 22; i++) p.push(box(.17, .015, .05, M(-2.9 + i * .28, .012, 1.5), { w: 14, e: 0, k: 1, flat: true }))
    return p
  } },
  report: { ink: 'light', parts: () => {
    const p = [], hs = [.62, .98, 1.5, 2.12, 1.28]
    hs.forEach((h, i) => p.push(box(.62, h, .62, M(-.75 + i * .86, h / 2, -.35), { w: i === 4 ? 1.8 : 1, e: 2, k: i === 4 ? 1 : 0 })))
    const tops = hs.map((h, i) => [-.75 + i * .86, h + .42, -.35])
    tops.slice(1).forEach((b, i) => p.push(limb(tops[i], b, .022, { w: 14, flat: true })))
    tops.forEach((t, i) => p.push(ball(.085, M(...t), { w: 9, flat: true, k: i === 4 ? 1 : 0 })))
    const s = [box(1.5, 2.05, .07, M(0, 1.02, 0), { w: .2, e: 2.6 }), rbox(.56, .2, .16, .05, M(0, 2.06, .04), { w: 4 })]
    for (let i = 0; i < 5; i++) {
      const y = 1.66 - i * .31
      s.push(box(.82 - (i % 2) * .2, .06, .03, M(.14 - (i % 2) * .1, y, .06), { w: 7, e: 0, flat: true }))
      s.push(limb([-.56, y, .07], [-.5, y - .07, .07], .017, { w: 16, flat: true, k: 1 }), limb([-.5, y - .07, .07], [-.38, y + .08, .07], .017, { w: 16, flat: true, k: 1 }))
    }
    p.push(...at(s, M(-2.25, .02, .35, -.1, .4, 0)))
    return p
  } },
  army: { ink: 'light', parts: () => {
    const p = []
    for (let r = 0; r < 6; r++) { const n = r % 2 ? 8 : 7
      for (let c = 0; c < n; c++) p.push(...dim(at(bot('cheer'), M((c - (n - 1) / 2) * .92, r * .3, 1.4 - r * .72, 0, 0, 0, .5)), 1.35 - r * .06)) }
    return p
  } },
}

// ------------------------------------------------------------------ sampling
const camera = new THREE.PerspectiveCamera(30, 1.6, .1, 50)
camera.position.set(0, 2.5, 9.6); camera.lookAt(0, 1.45, 0); camera.updateMatrixWorld(); camera.updateProjectionMatrix()
const VP = new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
const LIGHT = new THREE.Vector3(-.55, .68, .62).normalize()
const GRID = 620

function triangles(parts) {
  const tris = []
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3()
  for (const p of parts) {
    const g = p.geo.index ? p.geo.toNonIndexed() : p.geo, pos = g.attributes.position
    for (let i = 0; i < pos.count; i += 3) {
      a.fromBufferAttribute(pos, i).applyMatrix4(p.m); b.fromBufferAttribute(pos, i + 1).applyMatrix4(p.m); c.fromBufferAttribute(pos, i + 2).applyMatrix4(p.m)
      const ab = b.clone().sub(a), ac = c.clone().sub(a), n = ab.clone().cross(ac), area = n.length() / 2
      if (area > 1e-9) tris.push({ a: a.clone(), ab, ac, n: n.normalize(), area, p })
    }
  }
  return tris
}
const picker = (items, weight) => {
  const acc = new Float64Array(items.length); let sum = 0
  items.forEach((t, i) => { sum += weight(t); acc[i] = sum })
  return () => { const r = random() * sum; let lo = 0, hi = acc.length - 1
    while (lo < hi) { const mid = (lo + hi) >> 1; if (acc[mid] < r) lo = mid + 1; else hi = mid } return items[lo] }
}
const onTri = (t, v) => { let u = random(), w = random(); if (u + w > 1) { u = 1 - u; w = 1 - w } return v.copy(t.a).addScaledVector(t.ab, u).addScaledVector(t.ac, w) }

function bake(scene) {
  const parts = scene.parts(), tris = triangles(parts)
  // depth map from the camera
  const depth = new Float32Array(GRID * GRID).fill(1e9), v = new THREE.Vector3(), s = new THREE.Vector4()
  const cell = q => { s.set(q.x, q.y, q.z, 1).applyMatrix4(VP); const x = floor((s.x / s.w * .5 + .5) * GRID), y = floor((s.y / s.w * .5 + .5) * GRID)
    return x < 0 || y < 0 || x >= GRID || y >= GRID ? -1 : y * GRID + x }
  const byArea = picker(tris, t => t.area)
  for (let i = 0; i < 4_000_000; i++) { const q = onTri(byArea(), v), c = cell(q); if (c >= 0 && s.w < depth[c]) depth[c] = s.w }
  const seen = (q, bias) => { const c = cell(q); return c >= 0 && s.w <= depth[c] + bias }

  const target = N - (scene.swarm || 0), out = []
  const edgeLines = []
  for (const p of parts) if (p.e > 0) {
    const pos = new THREE.EdgesGeometry(p.geo, 28).attributes.position
    for (let i = 0; i < pos.count; i += 2) { const a = new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(p.m), b = new THREE.Vector3().fromBufferAttribute(pos, i + 1).applyMatrix4(p.m)
      edgeLines.push({ a, d: b.sub(a), p }) }
  }
  const edgeCount = edgeLines.length ? target * .24 : 0
  const pickEdge = edgeLines.length ? picker(edgeLines, l => l.d.length() * l.p.e) : null
  for (let tries = 0; out.length < edgeCount && tries < 4e6; tries++) {
    const l = pickEdge(); v.copy(l.a).addScaledVector(l.d, random()); if (seen(v, .05)) out.push([v.x, v.y, v.z, l.p.k]) }
  const lit = tris.filter(t => t.p.w > 0), pick = picker(lit, t => t.area * t.p.w)
  for (let tries = 0; out.length < target && tries < 2e7; tries++) {
    const t = pick(), q = onTri(t, v); if (!seen(q, .035)) continue
    let n = t.n; const facing = n.dot(v.clone().sub(camera.position)) > 0 ? -1 : 1
    const l = max(0, n.dot(LIGHT) * facing), tone = t.p.flat ? 1 : scene.ink === 'light' ? .17 + .83 * l ** 1.25 : .1 + .9 * (1 - l) ** 1.5
    if (random() < tone) out.push([q.x, q.y, q.z, t.p.k])
  }
  for (let i = out.length - 1; i > 0; i--) { const j = floor(random() * (i + 1)); [out[i], out[j]] = [out[j], out[i]] }
  // the swarm: a funnel of users closing in on the server
  for (let i = 0; i < (scene.swarm || 0); i++) {
    const u = random(), r = 1.5 + 2.1 * sqrt(u) + random() * .12, a = random() * 2 * PI
    out.push([cos(a) * r, .04 + (1 - u) ** 2 * 2.6 * random() + random() * .16, sin(a) * r, 2])
  }
  return out
}

mkdirSync('public/figures', { recursive: true })
const pack = pts => { const a = new Int16Array(pts.length * 4); pts.forEach((p, i) => { for (let k = 0; k < 3; k++) a[i * 4 + k] = max(-32767, min(32767, Math.round(p[k] * UNIT))); a[i * 4 + 3] = p[3] }); return Buffer.from(a.buffer) }
for (const [name, scene] of Object.entries(scenes)) {
  const t = Date.now(), pts = bake(scene)
  writeFileSync(`public/figures/${name}.bin`, pack(pts))
  const solid = pts.filter(p => p[3] !== 2), swarm = pts.filter(p => p[3] === 2)
  const few = swarm.length ? [...solid.slice(0, SMALL * .7), ...swarm.slice(0, SMALL * .3)] : solid.slice(0, SMALL)
  writeFileSync(`public/figures/${name}.small.bin`, pack(few))
  console.log(name.padEnd(8), pts.length, 'dots,', pts.filter(p => p[3] === 1).length, 'accent', `${Date.now() - t} ms`)
}
