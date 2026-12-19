// Turns the stencil typeface into the small JSON that three.js needs for 3D letters.
import { readFileSync, writeFileSync } from 'node:fs'
import * as ot from 'opentype.js'

const parse = ot.parse ?? ot.default.parse
const file = 'node_modules/@fontsource/saira-stencil-one/files/saira-stencil-one-latin-400-normal.woff'
const buf = readFileSync(file)
const font = parse(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength))
const k = 1000 / font.unitsPerEm, r = v => Math.round(v * k)
const glyphs = {}
for (const ch of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ') {
  const g = font.charToGlyph(ch), b = g.getBoundingBox()
  let o = ''
  for (const c of g.path.commands) {
    if (c.type === 'M') o += `m ${r(c.x)} ${r(c.y)} `
    else if (c.type === 'L') o += `l ${r(c.x)} ${r(c.y)} `
    else if (c.type === 'Q') o += `q ${r(c.x)} ${r(c.y)} ${r(c.x1)} ${r(c.y1)} `
    else if (c.type === 'C') o += `b ${r(c.x)} ${r(c.y)} ${r(c.x1)} ${r(c.y1)} ${r(c.x2)} ${r(c.y2)} `
  }
  glyphs[ch] = { ha: r(g.advanceWidth), x_min: r(b.x1), x_max: r(b.x2), o: o.trim() }
}
writeFileSync('src/landing/stencil.json', JSON.stringify({ glyphs, familyName: 'Saira Stencil One', resolution: 1000,
  ascender: r(font.ascender), descender: r(font.descender), underlinePosition: -100, underlineThickness: 50,
  boundingBox: { xMin: 0, xMax: 1000, yMin: r(font.descender), yMax: r(font.ascender) } }))
console.log('stencil.json:', Object.keys(glyphs).length, 'glyphs, sample H:', glyphs.H.o.slice(0, 60))
