// The living picture beside the words. Particles are simulated here and drawn as one material on
// the graphics chip: ice when solid, water when liquid, mist when gas. The same shader draws the
// slow colour of the page and the water line at the bottom, which moves with whoever is speaking.
const prefers = matchMedia('(prefers-reduced-motion: reduce)')
let calm = false // the learner's own choice, in the settings
const still = { get matches() { return calm || prefers.matches } }

const SPLAT_V = `#version 300 es
in vec4 place; in vec3 colour; in vec2 state;
uniform vec2 size;
out vec3 c; out vec2 s; out float gain;
void main() {
  gl_Position = vec4(place.x / size.x * 2. - 1., 1. - place.y / size.y * 2., 0, 1);
  gl_PointSize = max(place.z * 2., 1.);
  c = colour; s = state; gain = place.w;
}`
const SPLAT_F = `#version 300 es
precision highp float;
in vec3 c; in vec2 s; in float gain;
layout(location = 0) out vec4 paint; layout(location = 1) out vec4 kind;
void main() {
  vec2 p = gl_PointCoord * 2. - 1.;
  float r = dot(p, p);
  if (r > 1.) discard;
  float w = (1. - r) * (1. - r) * gain;
  paint = vec4(c * w, w); kind = vec4(s * w, 0, w);
}`
const PAGE_V = `#version 300 es
in vec2 corner; out vec2 uv;
void main() { uv = corner * .5 + .5; gl_Position = vec4(corner, 0, 1); }`
const PAGE_F = `#version 300 es
precision highp float;
in vec2 uv; out vec4 result;
uniform sampler2D paint, kind, picture;
uniform vec2 size, texel; uniform vec4 box, water;
uniform vec3 page, deep; uniform float time, settled, splash, dpr;

float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
// The nearest and second nearest of scattered points: the cracks and faces of ice.
vec3 crystal(vec2 p) {
  vec2 i = floor(p), f = fract(p), best; float a = 9., b = 9.;
  for (int y = -1; y < 2; y++) for (int x = -1; x < 2; x++) {
    vec2 g = vec2(x, y), q = g + vec2(hash(i + g), hash(i + g + 7.)) - f; float d = dot(q, q);
    if (d < a) { b = a; a = d; best = i + g; } else if (d < b) b = d;
  }
  return vec3(hash(best + 3.), hash(best + 11.), sqrt(b) - sqrt(a));
}
float inside(vec2 p, float blur) { return all(greaterThan(p, vec2(0))) && all(lessThan(p, vec2(1))) ? textureLod(picture, p, blur).a : 0.; }
void main() {
  vec2 px = vec2(uv.x, 1. - uv.y) * size;
  // Slow currents in the page. They only ever darken it, so white text stays readable.
  vec2 q = px / 420.;
  for (int i = 0; i < 3; i++) q += .55 * sin(q.yx * 1.6 + time * .09 + float(i) * 1.7);
  vec3 colour = mix(deep, page, .5 + .5 * sin(q.x + q.y));

  vec4 a = texture(paint, uv), k = texture(kind, uv);
  if (a.a > .004) {
    float d = a.a; vec3 c = a.rgb / d; float gas = k.r / d, ice = k.g / d;
    vec2 e = texel * 1.6;
    vec2 slope = vec2(texture(paint, uv + vec2(e.x, 0)).a - texture(paint, uv - vec2(e.x, 0)).a,
                      texture(paint, uv + vec2(0, e.y)).a - texture(paint, uv - vec2(0, e.y)).a);
    slope /= 1. + d * d * 1.6;
    // A finished picture gets the smooth, rounded edge of its own outline, not the bumps of the drops.
    if (settled > .01) {
      vec2 o = (px - box.xy) / box.z + (vec2(noise(px / 70. + time * .5), noise(px / 70. - time * .4 + 9.)) - .5) * .008, w = vec2(.012, 0);
      float depth = inside(o, 2.5);
      vec2 round = vec2(inside(o + w.xy, 3.5) - inside(o - w.xy, 3.5), inside(o - w.yx, 3.5) - inside(o + w.yx, 3.5));
      d = mix(d, depth * 1.35 , settled); slope = mix(slope, round * .7, settled);
    }
    vec2 swell = vec2(noise(px / 58. + time * .45), noise(px / 58. - time * .35 + 40.)) - .5;
    vec3 rock = crystal((px + swell * 10.) / 74.);
    vec2 lean = -slope * 1.5 + swell * .55 * (1. - ice) + (rock.xy - .5) * .6 * ice;
    vec3 n = normalize(vec3(lean, 1.));

    // Where a picture has formed, look at it through the surface.
    vec2 at = (px - box.xy) / box.z + n.xy * vec2(1, -1) * .012;
    vec4 seen = all(greaterThan(at, vec2(0))) && all(lessThan(at, vec2(1))) ? texture(picture, at) : vec4(0);
    float formed = settled * smoothstep(.2, .8, seen.a);
    c = mix(c, seen.rgb / max(seen.a, .01), formed * .85);

    float light = dot(n, normalize(vec3(-.45, .6, .75)));
    float shine = pow(max(dot(n, normalize(vec3(-.35, .5, 1.))), 0.), mix(70., 26., ice));
    float edge = smoothstep(.42, .62, d), rim = edge - smoothstep(.62, 1.35, d);
    vec3 body = c * (.5 + .58 * light) + shine * vec3(1., .98, .94) * mix(.34, .3, ice);
    body = mix(body, body * .72 + vec3(.16), rim * .6);
    // Light gathers in bright threads inside water, and along the cracks of ice.
    float thread = 1. - abs(noise(px / 44. + swell * 1.5 + vec2(time * .22, time * .1)) * 2. - 1.);
    float other = 1. - abs(noise(px / 27. - swell * 1.2 - vec2(time * .15, time * .19)) * 2. - 1.);
    float wetness = smoothstep(.2, .45, c.b - c.r) * (1. - ice) * (1. - formed);
    body *= 1. + wetness * (.3 - .62 * clamp((px.y - box.y) / box.z, 0., 1.));
    body += vec3(.75, .95, 1) * (pow(thread, 5.) * .16 + pow(other, 6.) * .1) * wetness;
    body *= 1. + ice * .16;
    body = mix(body, vec3(1), ice * .42 * (1. - smoothstep(0., .035, rock.z)));
    // Ice and water let some of the page through.
    vec3 wet = mix(colour, body, edge * mix(mix(.84, .97, formed), .74, ice));

    // Mist: soft layers that fold into each other.
    vec2 f = px / 150. + vec2(time * .05, -time * .035); float curl = 0., share = .5;
    f += 1.1 * vec2(noise(f * 1.3 + time * .05), noise(f * 1.3 + 9.)) ;
    for (int i = 0; i < 4; i++) { curl += share * noise(f); f = mat2(1.6, 1.2, -1.2, 1.6) * f + 5.; share *= .5; }
    float mist = (1. - exp(-d * d * .9)) * smoothstep(.22, .78, curl) * mix(.12, 1., smoothstep(70., 170., px.y)); // thin behind the links at the top
    vec3 airy = mix(colour, mix(c * .72, c * 1.05, smoothstep(.3, .75, curl)), mist * .8);
    colour = mix(wet, airy, smoothstep(.25, .75, gas));
  }

  // The water line. A quiet swell, and waves as high as the voice.
  if (water.x > 0.) {
    float x = px.x;
    float y = water.x + sin(x / 170. + time * .8) * 2.5 + sin(x / 61. - time * 1.4) * 1.5
      - water.y * (sin(x / 90. + time * 5.) * .6 + sin(x / 37. - time * 7.) * .4) * (.35 + .65 * noise(vec2(x / 120., time * 1.6)));
    float under = smoothstep(-.8, .8, px.y - y);
    vec3 ink = mix(deep * .62, deep * .5, clamp((px.y - y) / 90., 0., 1.));
    colour = mix(colour, ink, under);
    float line = smoothstep(2.6, .6, abs(px.y - y - 1.));
    colour = mix(colour, mix(vec3(1), vec3(1., .82, .25), water.z), line * (.45 + .55 * min(1., water.y / 10.)));
  }
  result = vec4(colour + (hash(px) - .5) / 255., 1);
}`

const WATER = [.45, .86, 1], ICE = [.86, .95, 1], MIST = [.93, .9, 1], GOLD = [1, .82, .25]
const FULL = 1500, LIGHT = 700

export function createMatter(canvas) {
  let count = FULL, width = 0, height = 0, scale = 1, box = { x: 0, y: 0, s: 1 }
  let scene = 'mixed', phase = '', began = 0, loud = 0, heard = 0, wave = 0, splash = 0, settled = 0, waterline = 0
  let page = [.1, .3, .72], deep = [.06, .15, .45], wantPage = page, wantDeep = deep, drawn = null, slow = 0, last = 0, frame = 0
  const dots = Array.from({ length: FULL }, () => ({ x: 0, y: 0, vx: 0, vy: 0, r: 0, tx: 0, ty: 0, size: 0, gain: 1, c: [...WATER], to: WATER, gas: 0, ice: 0, toGas: 0, toIce: 0, seed: Math.random() }))
  const data = new Float32Array(FULL * 9)
  let gl = canvas.getContext('webgl2', { alpha: false, antialias: false, powerPreference: 'low-power' })
  if (gl && !gl.getExtension('EXT_color_buffer_float') && !gl.getExtension('EXT_color_buffer_half_float')) gl = null
  // Without a graphics chip the page still gets its picture, as plain dots.
  const pen = gl ? null : canvas.getContext('2d')
  let g = gl && prepare()

  function prepare() {
    const program = (vertex, fragment) => {
      const p = gl.createProgram()
      for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const shader = gl.createShader(type)
        gl.shaderSource(shader, text); gl.compileShader(shader); gl.attachShader(p, shader)
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(shader))
      }
      gl.linkProgram(p)
      const uniforms = {}
      for (let i = 0; i < (gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) || 0); i++) { const { name } = gl.getActiveUniform(p, i); uniforms[name] = gl.getUniformLocation(p, name) }
      return { p, u: uniforms }
    }
    const splat = program(SPLAT_V, SPLAT_F), cover = program(PAGE_V, PAGE_F)
    const points = gl.createVertexArray(), buffer = gl.createBuffer()
    gl.bindVertexArray(points); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, data.byteLength, gl.DYNAMIC_DRAW)
    let offset = 0
    for (const [name, n] of [['place', 4], ['colour', 3], ['state', 2]]) {
      const at = gl.getAttribLocation(splat.p, name)
      gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, n, gl.FLOAT, false, 36, offset); offset += n * 4
    }
    const quad = gl.createVertexArray()
    gl.bindVertexArray(quad); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
    const corner = gl.getAttribLocation(cover.p, 'corner')
    gl.enableVertexAttribArray(corner); gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0)
    const texture = () => {
      const t = gl.createTexture()
      gl.bindTexture(gl.TEXTURE_2D, t)
      for (const key of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, key, gl.CLAMP_TO_EDGE)
      for (const key of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, key, gl.LINEAR)
      return t
    }
    const paint = texture(), kind = texture(), picture = texture(), target = gl.createFramebuffer()
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR) // smaller copies give the soft outline
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
    return { splat, cover, points, buffer, quad, paint, kind, picture, target, w: 0, h: 0 }
  }

  function measure() {
    width = innerWidth; height = innerHeight
    const ratio = Math.min(devicePixelRatio || 1, 1.5) * scale
    canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio)
    pen?.setTransform(ratio, 0, 0, ratio, 0, 0)
    if (gl) {
      // The particles are soft, so half the detail is enough for them.
      g.w = Math.max(1, Math.round(width * .5 * Math.max(scale, .7))); g.h = Math.max(1, Math.round(height * .5 * Math.max(scale, .7)))
      for (const t of [g.paint, g.kind]) { gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, g.w, g.h, 0, gl.RGBA, gl.HALF_FLOAT, null) }
      gl.bindFramebuffer(gl.FRAMEBUFFER, g.target)
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, g.paint, 0)
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT1, gl.TEXTURE_2D, g.kind, 0)
      gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1])
    }
    const wide = width > 760, s = wide ? Math.min(width * .4, height * .64) : Math.min(width * .8, height * .27)
    box = wide ? { x: width * .77 - s / 2, y: height * .44 - s / 2, s } : { x: width / 2 - s / 2, y: 64, s }
    arrange(phase || scene)
    if (still.matches || !last) for (const dot of dots) { dot.x = dot.tx; dot.y = dot.ty }
    wake()
  }

  const STATES = { solid: [0, 1], liquid: [0, 0], gas: [1, 0] }
  function at(dot, x, y, size, colour = GOLD, state = 'liquid', gain = 1) {
    dot.tx = box.x + x * box.s; dot.ty = box.y + y * box.s; dot.size = size * box.s; dot.to = colour; dot.gain = gain
    ;[dot.toGas, dot.toIce] = STATES[state]
  }
  const hide = dot => { dot.size = 0 }
  function block(list, x, y, w, h) {
    const across = Math.max(1, Math.round(Math.sqrt(list.length * w / h))), step = w / across
    const rows = Math.floor(list.length / across)
    list.forEach((dot, i) => i < rows * across ? at(dot, x + (i % across + .5) * step, y + (Math.floor(i / across) + .5) * step, step * 2, ICE, 'solid') : hide(dot))
  }
  // Water lies in a container: `wide(depth)` is half the width of the container at that depth.
  function pool(list, x, y, deep, wide) {
    const spots = []
    let area = 0
    for (let n = 0; n < 40; n++) area += wide((n + .5) / 40 * deep) * 2 * deep / 40
    const step = Math.sqrt(area / list.length)
    for (let row = 0; (row + .5) * step < deep; row++) { const half = wide((row + .5) * step), across = Math.max(1, Math.round(half * 2 / step)); for (let i = 0; i < across; i++) spots.push([x - half + (i + .5) * half * 2 / across, y + (row + .5) * step]) }
    list.forEach((dot, i) => spots[i] ? at(dot, spots[i][0], spots[i][1], step * 2.3, WATER) : hide(dot))
  }
  const bowl = depth => Math.sqrt(Math.max(0, .42 * .42 - depth * depth)), glass = () => .19
  const cloud = (list, x, y, w, h) => list.forEach(dot => at(dot, x + Math.random() * w, y + Math.random() * h, .16 + dot.seed * .1, MIST, 'gas', .3))

  // Draws a picture out of sight, then gives each particle a place and a colour from it.
  function trace(text, emoji) {
    const side = 320, sheet = document.createElement('canvas')
    sheet.width = sheet.height = side
    const ink = sheet.getContext('2d', { willReadFrequently: true })
    ink.textAlign = 'center'; ink.textBaseline = 'middle'; ink.fillStyle = '#ffd23f'
    const face = emoji ? '"Segoe UI Emoji", "Noto Color Emoji", "Apple Color Emoji", sans-serif' : 'Bahnschrift, "Segoe UI Symbol", sans-serif'
    let size = 250
    ink.font = `700 ${size}px ${face}`
    size = Math.min(size, size * 300 / ink.measureText(text).width)
    ink.font = `700 ${size}px ${face}`
    ink.fillText(text, side / 2, side / 2 + size * .05)
    const pixels = ink.getImageData(0, 0, side, side).data
    const collect = step => {
      const found = []
      for (let row = 0, y = step / 2; y < side; y += step * .87, row++)
        for (let x = step / 2 + (row % 2) * step / 2; x < side; x += step) {
          const p = (Math.floor(y) * side + Math.floor(x)) * 4
          if (pixels[p + 3] > 110) found.push([x / side, y / side, [pixels[p] / 255, pixels[p + 1] / 255, pixels[p + 2] / 255]])
        }
      return found
    }
    let step = 4, points = collect(step)
    while (points.length > count) points = collect(step *= 1.03)
    // Neighbours stay neighbours, so one picture flows into the next.
    const order = dots.slice(0, count).sort((a, b) => a.y - b.y)
    order.forEach((dot, i) => {
      const point = points[Math.floor(i * points.length / order.length)]
      if (points.length && (i === 0 || Math.floor((i - 1) * points.length / order.length) !== Math.floor(i * points.length / order.length))) at(dot, point[0], point[1], step / side * 1.25, point[2])
      else hide(dot)
    })
    drawn = sheet
    if (gl) { gl.bindTexture(gl.TEXTURE_2D, g.picture); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, sheet); gl.generateMipmap(gl.TEXTURE_2D) }
  }

  function arrange(name) {
    phase = name; settled = 0; drawn = null
    for (const dot of dots) dot.size = 0
    const all = dots.slice(0, count), share = (from, to) => all.slice(Math.floor(from * count), Math.floor(to * count))
    if (name.startsWith('draw:')) { for (const dot of all) hide(dot); return }
    if (name.startsWith('pic:')) return trace(name.slice(4), true)
    if (name.startsWith('text:')) return trace(name.slice(5), false)
    if (name === 'solid') return scene === 'change' ? block(share(0, .4), .26, .34, .48, .42) : block(share(0, .5), .14, .14, .72, .72)
    if (name === 'liquid') return pool(share(0, .6), .5, .44, .41, bowl)
    if (name === 'gas') return cloud(share(0, .13), .02, .02, .96, .9)
    if (name === 'orbit') return orbit(0)
    if (name === 'swing') return swing(0)
    // A block of ice, a pool and some mist: the three states together.
    block(share(0, .22), 0, .5, .42, .42)
    pool(share(.22, .5), .77, .58, .33, glass)
    cloud(share(.6, .7), .05, .02, .9, .34)
  }

  const PLANETS = [[.13, .016, [.75, .7, .66]], [.175, .024, [.95, .8, .5]], [.225, .026, [.35, .65, 1]], [.27, .02, [.95, .45, .3]], [.335, .052, [.9, .72, .5]], [.4, .044, [.95, .85, .6]], [.45, .032, [.6, .9, .95]], [.495, .031, [.35, .5, 1]]]
  function orbit(seconds) {
    const each = Math.min(12, Math.floor(count / 60))
    dots.slice(0, count).forEach((dot, i) => {
      if (i < each * 10) { const a = i * 2.4, r = Math.sqrt(i / each / 10) * .07; return at(dot, .5 + Math.cos(a + seconds * .2) * r, .5 + Math.sin(a + seconds * .2) * r, .026, [1, .78, .25]) }
      const n = Math.floor((i - each * 10) / each), planet = PLANETS[n]
      if (!planet) return hide(dot)
      const turn = n * 2.1 + seconds * .5 / Math.pow(planet[0] * 5, 1.5), b = i * 2.4, r = Math.sqrt((i % each) / each) * planet[1] * .7
      at(dot, .5 + Math.cos(turn) * planet[0] + Math.cos(b) * r, .5 + Math.sin(turn) * planet[0] + Math.sin(b) * r, planet[1] * .95 + .006, planet[2])
    })
  }
  function swing(seconds) {
    const angle = still.matches ? .5 : Math.sin(seconds * 2) * .6
    dots.slice(0, count).forEach((dot, i) => {
      if (i >= 260) return hide(dot)
      let x = 0, y = i / 90 * .66, size = .012, colour = [.9, .93, 1]
      if (i >= 90) { const a = i * 2.4, r = Math.sqrt((i - 90) / 170) * .11; x = Math.cos(a) * r; y = .78 + Math.sin(a) * r; size = .03; colour = [1, .45, .3] }
      at(dot, .5 + x * Math.cos(angle) + y * Math.sin(angle), .05 + y * Math.cos(angle) - x * Math.sin(angle), size, colour)
    })
  }

  function move(seconds, dt) {
    const speed = Math.min(dt * 60, 2.5), pull = phase === 'swing' ? .3 : .045
    let far = 0, seen = 0
    for (let i = 0; i < count; i++) {
      const dot = dots[i]
      let tx = dot.tx, ty = dot.ty
      if (dot.toGas) {
        tx += Math.sin(seconds * .21 + dot.seed * 50) * box.s * .16; ty += Math.cos(seconds * .17 + dot.seed * 90) * box.s * .13
      } else if (phase === 'liquid' || (phase === 'mixed' && !dot.toIce)) {
        const x = (tx - box.x) / box.s, depth = Math.max(0, 1 - ((ty - box.y) / box.s - (phase === 'liquid' ? .44 : .58)) * 4)
        ty += (Math.sin(x * 7 + seconds * 1.7) * .02 + Math.sin(x * 13 - seconds * 2.3) * .009) * box.s * depth * (1 + loud * 3)
        tx += Math.sin(seconds * .9 + dot.seed * 40) * box.s * .005
      }
      // On the way, particles swirl like something poured.
      const dx = tx - dot.x, dy = ty - dot.y, gap = Math.hypot(dx, dy), whirl = Math.min(gap, 160) * .012 * (dot.seed - .4)
      const shake = dot.toIce ? .1 + loud * .5 : loud * .9
      dot.vx = (dot.vx + (dx * pull - dy * whirl * .02 + (Math.random() - .5) * shake) * speed) * Math.pow(.79, speed)
      dot.vy = (dot.vy + (dy * pull + dx * whirl * .02 + (Math.random() - .5) * shake) * speed) * Math.pow(.79, speed)
      if (splash > .02 && dot.size) { const a = Math.atan2(dot.y - box.y - box.s / 2, dot.x - box.x - box.s / 2); dot.vx += Math.cos(a) * splash * 2.6; dot.vy += Math.sin(a) * splash * 2.6 }
      dot.x += dot.vx * speed; dot.y += dot.vy * speed
      const ease = 1 - Math.pow(.92, speed)
      dot.r += (dot.size - dot.r) * ease; dot.gas += (dot.toGas - dot.gas) * ease * .6; dot.ice += (dot.toIce - dot.ice) * ease * .6
      for (let n = 0; n < 3; n++) dot.c[n] += (dot.to[n] - dot.c[n]) * ease
      if (dot.size) { far += gap; seen++ }
    }
    splash *= Math.pow(.86, speed)
    settled += ((drawn && far / Math.max(seen, 1) < box.s * .02 ? 1 : 0) - settled) * (1 - Math.pow(.94, speed))
  }

  function settle() {
    for (let i = 0; i < count; i++) { const dot = dots[i]; dot.x = dot.tx; dot.y = dot.ty; dot.r = dot.size; dot.gas = dot.toGas; dot.ice = dot.toIce; dot.c = [...dot.to] }
    settled = drawn ? 1 : 0; page = wantPage; deep = wantDeep
  }

  function paint(seconds) {
    if (!gl) {
      pen.fillStyle = css(page); pen.fillRect(0, 0, width, height)
      if (waterline) { pen.fillStyle = css(deep); pen.fillRect(0, waterline, width, height) }
      for (let i = 0; i < count; i++) { const dot = dots[i]; if (dot.r < .5) continue; pen.globalAlpha = dot.gas > .5 ? .15 * Math.min(1, Math.max(.1, (dot.y - 70) / 100)) : 1; pen.fillStyle = css(dot.c); pen.beginPath(); pen.arc(dot.x, dot.y, dot.r * .55, 0, 6.29); pen.fill() }
      pen.globalAlpha = 1
      if (drawn && settled > .02) { pen.globalAlpha = settled; pen.drawImage(drawn, box.x, box.y, box.s, box.s); pen.globalAlpha = 1 }
      return
    }
    let n = 0
    for (let i = 0; i < count; i++) {
      const dot = dots[i]
      if (dot.r < .4) continue
      data.set([dot.x, dot.y, dot.r * g.w / width, dot.gain, dot.c[0], dot.c[1], dot.c[2], dot.gas, dot.ice], n++ * 9)
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, g.target); gl.viewport(0, 0, g.w, g.h)
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT)
    if (n) {
      gl.useProgram(g.splat.p); gl.bindVertexArray(g.points)
      gl.bindBuffer(gl.ARRAY_BUFFER, g.buffer); gl.bufferSubData(gl.ARRAY_BUFFER, 0, data.subarray(0, n * 9))
      gl.uniform2f(g.splat.u.size, width, height)
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.drawArrays(gl.POINTS, 0, n); gl.disable(gl.BLEND)
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, canvas.width, canvas.height)
    const u = g.cover.u
    gl.useProgram(g.cover.p); gl.bindVertexArray(g.quad)
    ;[[g.paint, u.paint], [g.kind, u.kind], [g.picture, u.picture]].forEach(([texture, where], i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, texture); gl.uniform1i(where, i) })
    gl.uniform2f(u.size, width, height); gl.uniform2f(u.texel, 1 / g.w, 1 / g.h)
    gl.uniform4f(u.box, box.x, box.y, box.s, 0); gl.uniform4f(u.water, waterline, wave * 26, heard > loud ? 1 : 0, 0)
    gl.uniform3fv(u.page, page); gl.uniform3fv(u.deep, deep)
    gl.uniform1f(u.time, seconds % 3600); gl.uniform1f(u.settled, settled)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
    gl.activeTexture(gl.TEXTURE0)
  }

  // A slow computer gets a smaller picture first, then fewer particles.
  function keepUp(dt) {
    if (dt > .2) return
    slow += ((dt > 1 / 32 ? 1 : 0) - slow) * Math.min(1, dt * 1.5)
    if (slow < .6 || seconds() - began < 2) return
    slow = 0
    if (scale > .35) { scale = scale > .8 ? .7 : scale > .6 ? .5 : .35; measure() } else if (count > LIGHT) { count = LIGHT; dots.slice(LIGHT).forEach(dot => { hide(dot); dot.r = 0 }); arrange(phase) }
  }

  const seconds = () => performance.now() / 1000
  function draw(now) {
    frame = 0
    if (still.matches) { settle(); last = now / 1000; return paint(0) }
    frame = requestAnimationFrame(draw)
    const time = now / 1000, dt = time - last
    // Thirty pictures a second are plenty while nobody speaks.
    if (dt < (wave > .02 || time - began < 3 ? .012 : .03)) return
    last = time
    if (scene === 'change') {
      const wanted = ['solid', 'liquid', 'gas', 'liquid'][Math.floor((time - began) / 4.5) % 4]
      if (wanted !== phase) arrange(wanted)
    }
    if (phase === 'swing') swing(time)
    if (phase === 'orbit') orbit(time)
    wave += (Math.min(1, Math.max(loud, heard)) - wave) * .18
    page = page.map((v, i) => v + (wantPage[i] - v) * Math.min(1, dt * 2.5)); deep = deep.map((v, i) => v + (wantDeep[i] - v) * Math.min(1, dt * 2.5))
    move(time, dt); paint(time)
    if (wave > .02 || time - began < 3) keepUp(dt)
  }
  function wake() { if (!frame) frame = requestAnimationFrame(draw) }

  const css = c => `rgb(${c.map(v => Math.round(v * 255)).join(' ')})`
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
  canvas.addEventListener('webglcontextlost', event => { event.preventDefault(); cancelAnimationFrame(frame); frame = -1 })
  canvas.addEventListener('webglcontextrestored', () => { frame = 0; g = prepare(); measure() })
  prefers.addEventListener('change', wake)
  addEventListener('resize', measure)
  measure()
  return {
    show(name) {
      if (!name || name === scene) return
      scene = name; began = seconds()
      arrange(name === 'change' ? 'solid' : name)
      wake()
    },
    colours(a, b) { wantPage = rgb(a); wantDeep = rgb(b); wake() },
    voice(level) { loud = level },
    listen(level) { heard = level },
    water(y) { if (Math.abs(y - waterline) > .5) { waterline = y; wake() } },
    splash() { if (!still.matches) splash = 1 },
    calm(on) { calm = on; settled = 0; wake() },
    info: () => ({ graphics: gl ? 'webgl2' : '2d', scale, count, texture: g && [g.w, g.h] }),
  }
}
