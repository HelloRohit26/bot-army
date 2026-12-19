// The 3D stage behind the landing page: 50,000 dots that regroup into a new figure for
// every scene, stencil letters that rise out of the deck, and a room that changes colour.
import {
  BufferAttribute, BufferGeometry, Color, ColorManagement, CylinderGeometry, EdgesGeometry, ExtrudeGeometry, Group,
  LinearSRGBColorSpace, LineSegments,
  Mesh, PerspectiveCamera, Points, Scene as World, ShaderMaterial, Vector3, WebGLRenderer,
} from 'three'
import { type Font, FontLoader } from 'three/examples/jsm/loaders/FontLoader.js'
import { DOTS, SCENES, SWARM } from './scenes'
import stencil from './stencil.json'

ColorManagement.enabled = false          // flat flag colours: what we write is what the screen shows

const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v))
const ramp = (t: number, a: number, b: number) => { const x = clamp((t - a) / (b - a)); return x * x * (3 - 2 * x) }
const outBack = (x: number) => 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2

const dotVertex = /* glsl */ `
${SCENES.map((_, i) => `attribute vec4 f${i};`).join('\n')}
attribute vec4 seed;                       // 3 random numbers + swarm rank (-1 = not a swarm dot)
uniform int uFrom, uTo;
uniform float uMix, uTime, uSize, uUsers, uLoad, uWave, uBurst, uPush;
uniform vec3 uMouse;
varying float vAccent;

vec4 figure(int i) {
  ${SCENES.map((_, i) => `if (i == ${i}) return f${i};`).join('\n  ')}
  return f0;
}
vec4 alive(vec4 p) {                       // swarm dots circle the server
  if (p.w > 1.5) {
    float r = length(p.xz), a = atan(p.z, p.x) + uTime * (.16 + .5 / (r * r));
    p.xz = vec2(cos(a), sin(a)) * (r + .06 * sin(uTime * 1.7 + seed.x * 20.));
    p.y += .05 * sin(uTime * 2.1 + seed.y * 30.);
  }
  return p;
}
void main() {
  vec4 a = alive(figure(uFrom)), b = alive(figure(uTo));
  float t = clamp(uMix * 1.55 - seed.x * .55, 0., 1.);
  t = t * t * (3. - 2. * t);
  vec3 p = mix(a.xyz, b.xyz, t);

  float mid = sin(t * 3.14159);            // on the way: lift, spread and swirl
  float ang = mid * (seed.y - .35) * 1.5;
  p.xz = mat2(cos(ang), -sin(ang), sin(ang), cos(ang)) * p.xz * (1. + mid * .28 * seed.z);
  p.y += mid * (.25 + seed.z * 1.5);

  p += (seed.xyz - .5) * .012 * sin(uTime * 1.3 + seed.y * 40.);
  p.y += uWave * .13 * max(0., sin(uTime * 3.2 - b.x * .55 - b.z * .8));
  p.x += uLoad * step(b.w, 1.5) * .022 * sin(uTime * 47. + b.y * 8.);

  vec3 away = p - uMouse; away.z *= .35;   // the pointer parts the crowd
  p += normalize(away + (seed.xyz - .5) * .3) * exp(-dot(away, away) * 5.5) * .3 * uPush;
  p += normalize(seed.xyz - vec3(.5, .25, .5)) * uBurst * (.4 + seed.y * 2.6);
  p.y = max(p.y, .01);

  vec4 mv = modelViewMatrix * vec4(p, 1.);
  gl_Position = projectionMatrix * mv;
  float kind = mix(a.w, b.w, step(.5, t));
  vAccent = step(.5, kind) * step(kind, 1.5);
  gl_PointSize = uSize * (1. + vAccent * .15 + seed.z * .25) * (13. / -mv.z);
  if (seed.w >= 0. && seed.w > uUsers) { gl_PointSize = 0.; gl_Position = vec4(2., 2., 2., 1.); }
}`
const dotFragment = /* glsl */ `
uniform vec3 uInk, uAccent;
varying float vAccent;
void main() {
  if (length(gl_PointCoord - .5) > .5) discard;
  gl_FragColor = vec4(mix(uInk, uAccent, vAccent), 1.);
}`
// letters and deck: front in ink, sides shaded towards the room colour
const solidVertex = `varying vec3 n; void main(){ n = normalize(mat3(modelMatrix) * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }`
const letterFragment = `uniform vec3 uInk, uRoom; varying vec3 n; void main(){
  float front = step(.72, n.z), up = max(0., n.y), left = max(0., -n.x);
  gl_FragColor = vec4(mix(mix(uRoom, uInk, .22 + .3 * up + .22 * left), uInk, front), 1.); }`
const deckFragment = `uniform vec3 uInk, uRoom; varying vec3 n; void main(){
  gl_FragColor = vec4(mix(uRoom, uInk, n.y > .5 ? .045 : .13 + .1 * max(0., n.z) - .07 * n.x), 1.); }`
const lineVertex = `varying float d; void main(){ vec4 w = modelMatrix * vec4(position,1.); d = length(w.xz); gl_Position = projectionMatrix * viewMatrix * w; }`
const lineFragment = `uniform vec3 uInk, uRoom; uniform float uNear, uFar, uLine; varying float d; void main(){
  gl_FragColor = vec4(mix(uRoom, uInk, uLine * (1. - smoothstep(uNear, uFar, d))), 1.); }`

export interface StageFrame { scene: number; room: string; ink: string; tags: { x: number; y: number; show: number }[][] }
export interface Stage {
  setScroll(scene: number, instant?: boolean): void
  setUsers(n: number): void
  /** phones: where the text of each scene starts (px from the top), so the stage fits above it */
  setTextTops(px: number[]): void
  /** throw the dots apart; they fall back into the figure */
  burst(power: number): void
  /** settles once every figure has been loaded */
  ready: Promise<void>
  dispose(): void
}

export function createStage(canvas: HTMLCanvasElement, opts: { calm: boolean; onFrame(f: StageFrame): void }): Stage {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' })
  renderer.outputColorSpace = LinearSRGBColorSpace
  const world = new World(), camera = new PerspectiveCamera(30, 1, .1, 80), turn = new Group()
  world.add(turn)
  const room = new Color(SCENES[0].room), ink = new Color(SCENES[0].ink), accent = new Color(SCENES[0].accent)
  const colours = SCENES.map(s => ({ room: new Color(s.room), ink: new Color(s.ink), accent: new Color(s.accent) }))
  const shared = { uInk: { value: ink }, uRoom: { value: room }, uAccent: { value: accent } }

  // ---------------------------------------------------------------- dots
  const geo = new BufferGeometry()
  geo.setAttribute('position', new BufferAttribute(new Float32Array(DOTS * 3), 3))
  const seed = new Float32Array(DOTS * 4)
  for (let i = 0; i < DOTS; i++) {
    for (let k = 0; k < 3; k++) seed[i * 4 + k] = Math.random()
    seed[i * 4 + 3] = i >= DOTS - SWARM ? i - (DOTS - SWARM) : -1
  }
  geo.setAttribute('seed', new BufferAttribute(seed, 4))
  SCENES.forEach((_, i) => geo.setAttribute(`f${i}`, new BufferAttribute(new Float32Array(DOTS * 4), 4)))
  const u = {
    ...shared, uFrom: { value: 0 }, uTo: { value: 0 }, uMix: { value: 0 }, uTime: { value: 0 }, uSize: { value: 2 },
    uUsers: { value: SWARM }, uLoad: { value: 0 }, uWave: { value: 0 }, uBurst: { value: 0 }, uPush: { value: 0 },
    uMouse: { value: new Vector3(0, 99, 0) },
  }
  const dots = new Points(geo, new ShaderMaterial({ uniforms: u, vertexShader: dotVertex, fragmentShader: dotFragment }))
  dots.frustumCulled = false
  dots.visible = false
  turn.add(dots)

  const abort = new AbortController()
  const load = async (i: number) => {
    const res = await fetch(`/figures/${SCENES[i].id}.bin`, { signal: abort.signal })
    const raw = new Int16Array(await res.arrayBuffer())
    const attr = geo.getAttribute(`f${i}`) as BufferAttribute, out = attr.array as Float32Array
    for (let k = 0; k < raw.length; k++) out[k] = k % 4 === 3 ? raw[k] : raw[k] / 4096
    attr.needsUpdate = true
  }
  const ready = load(0).then(async () => {
    dots.visible = true
    if (!opts.calm) u.uBurst.value = 1.1                // arrive as a cloud, then fall in
    await Promise.all(SCENES.slice(1).map((_, i) => load(i + 1)))
  }).catch(() => {})

  // ---------------------------------------------------------------- deck and parade ground
  const solid = (fragmentShader: string) => new ShaderMaterial({ uniforms: shared, vertexShader: solidVertex, fragmentShader })
  const line = (uLine: number, uNear: number, uFar: number) => new ShaderMaterial({
    uniforms: { ...shared, uLine: { value: uLine }, uNear: { value: uNear }, uFar: { value: uFar } },
    vertexShader: lineVertex, fragmentShader: lineFragment })
  const deckGeo = new CylinderGeometry(4.7, 4.9, .5, 8, 1).rotateY(Math.PI / 8).toNonIndexed()
  deckGeo.computeVertexNormals()
  const deck = new Mesh(deckGeo, solid(deckFragment))
  deck.position.y = -.26
  deck.scale.set(1, 1, .9)
  const rim = new LineSegments(new EdgesGeometry(deckGeo, 20), line(.5, 50, 60))
  deck.add(rim)
  world.add(deck)
  const marks: number[] = [], narrowStart = canvas.clientWidth < 820
  for (let x = -26; x <= 26; x += 1.3) for (let z = -24; z <= 9; z += 1.3) {
    if (narrowStart && z > 1) continue                 // phones: keep the text area clean
    marks.push(x - .09, -.52, z, x + .09, -.52, z, x, -.52, z - .09, x, -.52, z + .09)
  }
  const ground = new BufferGeometry().setAttribute('position', new BufferAttribute(new Float32Array(marks), 3))
  world.add(new LineSegments(ground, line(.3, 4, 24)))

  // ---------------------------------------------------------------- letters
  const font: Font = new FontLoader().parse(stencil as never)
  const glyphs = (stencil as { glyphs: Record<string, { ha: number }> }).glyphs
  const letterMat = solid(letterFragment)
  const words = SCENES.map(s => {
    const group = new Group(), track = 40
    const total = [...s.word].reduce((w, c) => w + glyphs[c].ha + track, -track)
    const size = Math.min(1.12, 5.5 / (total / 1000)), R = 7.4
    let x = -total / 2
    const letters = [...s.word].flatMap(c => {
      const w = glyphs[c].ha, a = ((x + w / 2) / 1000) * size / R
      x += w + track
      if (c === ' ') return []
      const g = new ExtrudeGeometry(font.generateShapes(c, size), { depth: .34, bevelEnabled: false, curveSegments: 6 })
      g.translate(-(w / 1000) * size / 2, 0, -.17)
      const m = new Mesh(g, letterMat)
      m.position.set(Math.sin(a) * R, 0, Math.cos(a) * R - R + 3.05)
      m.rotation.y = a
      group.add(m)
      return [m]
    })
    world.add(group)
    return { group, letters, width: total / 1000 * size }
  })

  // ---------------------------------------------------------------- layout
  const v = new Vector3()
  let w = 1, h = 1, narrow = false, floor = 0, roof = 0, dot = 2, tops: number[] = []
  const fitAbove = (top: number) => {
    const head = 54, foot = top - 14
    camera.zoom = Math.min(1.1, (foot - head) / ((roof - floor) / 2 * h))
    u.uSize.value = dot * Math.max(.5, camera.zoom)      // a smaller figure needs finer dots
    camera.setViewOffset(w, h, 0, h * (.5 - floor * camera.zoom / 2) - foot, w, h)
  }
  const resize = () => {
    w = canvas.clientWidth || 1; h = canvas.clientHeight || 1
    narrow = w < 820
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
    renderer.setSize(w, h, false)
    camera.aspect = w / h
    const fit = narrow ? 5.9 / camera.aspect : Math.max(13.1 / camera.aspect, 6.9)   // world height on screen
    const dist = fit / 2 / Math.tan(Math.PI / 12)
    camera.position.set(0, 1.2 + dist * .13, dist)
    camera.lookAt(0, 1.15, 0)
    camera.clearViewOffset()
    camera.zoom = 1
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld()
    floor = v.set(0, -.12, 3.1).project(camera).y
    roof = v.set(0, 3.75, 0).project(camera).y
    for (const { group, width } of words) {
      const k = narrow ? Math.min(1, 4 / width) : 1
      group.scale.setScalar(k)
      group.position.z = 3.05 * (1 - k)
    }
    dot = clamp(h / fit * .0172, 1.1, 2.6) * renderer.getPixelRatio()
    u.uSize.value = dot
  }
  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  resize()

  // ---------------------------------------------------------------- pointer
  const mouse = { x: 0, y: 0, tx: 0, ty: 0, on: 0 }, hit = new Vector3()
  const move = (e: PointerEvent) => {
    mouse.tx = e.clientX / w * 2 - 1; mouse.ty = 1 - e.clientY / h * 2
    mouse.on = e.pointerType === 'mouse' ? 1 : 0
  }
  const down = (e: PointerEvent) => { if (!opts.calm && !(e.target as HTMLElement).closest('a,button,input,label,form')) u.uBurst.value = .5 }
  addEventListener('pointermove', move, { passive: true })
  addEventListener('pointerdown', down, { passive: true })

  // ---------------------------------------------------------------- frame loop
  let target = 0, s = 0, users = SWARM, raf = 0, last = performance.now(), time = 0
  const frame = (now: number) => {
    raf = requestAnimationFrame(frame)
    const real = Math.min(.4, (now - last) / 1000), dt = Math.min(.05, real)   // settle in real time even on slow machines
    last = now
    if (document.hidden) return
    time += opts.calm ? 0 : dt
    s += (target - s) * (opts.calm ? 1 : 1 - Math.exp(-real * 7))
    if (Math.abs(target - s) < .0004) s = target

    const i = Math.min(SCENES.length - 2, Math.floor(s)), t = s - i
    const tint = ramp(t, .32, .62)
    for (const k of ['room', 'ink', 'accent'] as const) shared[k === 'room' ? 'uRoom' : k === 'ink' ? 'uInk' : 'uAccent'].value.lerpColors(colours[i][k], colours[i + 1][k], tint)
    renderer.setClearColor(room)
    u.uFrom.value = i; u.uTo.value = i + 1; u.uMix.value = ramp(t, .14, .9)
    u.uTime.value = time
    u.uBurst.value *= Math.exp(-real * 3.6)

    if (narrow && tops.length) fitAbove(tops[i] + (tops[i + 1] - tops[i]) * ramp(t, .2, .8))

    const near = (k: number) => clamp(1 - Math.abs(s - k) * 2.4)
    const loadNow = near(2)
    u.uUsers.value = SWARM + (users - SWARM) * loadNow
    u.uLoad.value = opts.calm ? 0 : loadNow * clamp(users / SWARM - .35) * 1.4
    u.uWave.value = near(6)

    mouse.x += (mouse.tx - mouse.x) * .08; mouse.y += (mouse.ty - mouse.y) * .08
    u.uPush.value += ((opts.calm ? 0 : mouse.on) - u.uPush.value) * .06
    hit.set(mouse.x, mouse.y, .5).unproject(camera).sub(camera.position).normalize()
    u.uMouse.value.copy(camera.position).addScaledVector(hit, (.6 - camera.position.z) / hit.z)
    turn.rotation.y = opts.calm ? 0 : mouse.x * .13 + Math.sin(time * .35) * .035
    turn.worldToLocal(u.uMouse.value)

    words.forEach((word, k) => {
      const away = s - k                                   // <0: still to come, >0: leaving
      const up = away < 0 ? ramp(1 + away, .52, 1) : 1 - ramp(away, .04, .4)
      word.group.visible = up > .001
      if (word.group.visible) word.letters.forEach((m, j) => {
        const n = word.letters.length, e = clamp(up * (1 + .45) - (j / n) * .45)
        m.position.y = -1.25 * (1 - (away < 0 ? outBack(e) : e))
        m.visible = e > .02
      })
    })
    renderer.render(world, camera)

    const tags = SCENES.map((sc, k) => {
      const show = ramp(1 - Math.abs(s - k), .72, .95)
      return sc.tags.map(([, x, y, z], j) => {
        if (show <= 0) return { x: 0, y: 0, show: 0 }
        v.set(x, y + (opts.calm ? 0 : .07 * Math.sin(time * 1.1 + j * 1.9)), z).applyMatrix4(turn.matrixWorld).project(camera)
        return { x: (v.x * .5 + .5) * w, y: (.5 - v.y * .5) * h, show }
      })
    })
    opts.onFrame({ scene: s, room: `#${room.getHexString()}`, ink: tint > .5 ? SCENES[i + 1].ink : SCENES[i].ink, tags })
  }
  raf = requestAnimationFrame(frame)

  return {
    setScroll(scene, instant) { target = clamp(scene, 0, SCENES.length - 1); if (instant) s = target },
    setUsers(n) { users = n },
    setTextTops(px) { tops = px },
    burst(power) { u.uBurst.value = power },
    ready,
    dispose() {
      cancelAnimationFrame(raf); abort.abort(); observer.disconnect()
      removeEventListener('pointermove', move); removeEventListener('pointerdown', down)
      world.traverse(o => { const m = o as Mesh; m.geometry?.dispose(); (m.material as ShaderMaterial)?.dispose?.() })
      renderer.dispose()
    },
  }
}
