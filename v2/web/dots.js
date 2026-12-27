// The picture beside the words. The same dots become ice, water, air, a turtle or a number.
const COUNT = 620
const still = matchMedia('(prefers-reduced-motion: reduce)')

export function createDots(canvas) {
  const pen = canvas.getContext('2d')
  const dots = Array.from({ length: COUNT }, () => ({ x: Math.random(), y: Math.random(), vx: 0, vy: 0, r: 3, size: 3, tx: 0, ty: 0, seed: Math.random() }))
  let scene = 'mixed', loud = 0, box = { x: 0, y: 0, s: 1 }, width = 0, height = 0, began = 0, phase = '', placed = false

  function measure() {
    const ratio = Math.min(devicePixelRatio || 1, 2)
    width = innerWidth; height = innerHeight
    canvas.width = width * ratio; canvas.height = height * ratio
    pen.setTransform(ratio, 0, 0, ratio, 0, 0)
    if (width > 760) {
      const s = Math.min(width * .4, height * .66)
      box = { x: width * .77 - s / 2, y: height * .45 - s / 2, s }
    } else {
      const s = Math.min(width * .8, height * .27)
      box = { x: width / 2 - s / 2, y: 64, s }
    }
    arrange(phase || scene)
    if (!placed || still.matches) for (const dot of dots) { dot.x = dot.tx; dot.y = dot.ty }
    placed = true
  }

  const at = (dot, x, y, size) => { dot.tx = box.x + x * box.s; dot.ty = box.y + y * box.s; dot.size = size * box.s / 460 }
  const grid = (list, x, y, w, across, size) => list.forEach((dot, i) => at(dot, x + (i % across + .5) * w / across, y + (Math.floor(i / across) + .5) * w / across, size))
  const scatter = (list, x, y, w, h, size) => list.forEach(dot => at(dot, x + Math.random() * w, y + Math.random() * h, size))

  // Draws a picture or a number out of sight, then puts bigger dots where it is darker.
  function trace(text, picture) {
    const side = 200, page = document.createElement('canvas')
    page.width = page.height = side
    const ink = page.getContext('2d', { willReadFrequently: true })
    ink.textAlign = 'center'; ink.textBaseline = 'middle'
    let size = 165
    const face = picture ? '"Segoe UI Emoji", "Noto Color Emoji", sans-serif' : 'Bahnschrift, "Segoe UI Symbol", sans-serif'
    ink.font = `700 ${size}px ${face}`
    size = Math.min(size, size * 190 / ink.measureText(text).width)
    ink.font = `700 ${size}px ${face}`
    ink.fillText(text, side / 2, side / 2 + size * .04)
    const pixels = ink.getImageData(0, 0, side, side).data
    const collect = step => {
      const found = []
      for (let row = 0, y = step / 2; y < side; y += step, row++)
        for (let x = step / 2 + (row % 2) * step / 2; x < side; x += step) {
          const p = (Math.floor(y) * side + Math.floor(x)) * 4
          if (pixels[p + 3] < 110) continue
          const light = (pixels[p] * .3 + pixels[p + 1] * .59 + pixels[p + 2] * .11) / 255
          found.push([x / side, y / side, light])
        }
      // Spread the shades out, so the land shows against the sea on a globe.
      const shades = found.map(point => point[2]), dark = Math.min(...shades), range = Math.max(...shades) - dark
      for (const point of found) point[2] = picture && range > .08 ? .3 + .7 * (point[2] - dark) / range : .9
      return found
    }
    let step = 3.4, points = collect(step)
    while (points.length > COUNT) points = collect(step *= 1.04)
    dots.forEach((dot, i) => {
      const point = points[i]
      if (point) at(dot, point[0], point[1], step / side * 460 * .5 * point[2])
      else at(dot, .5, .5, 0)
    })
  }

  function arrange(name) {
    phase = name
    if (name.startsWith('pic:')) return trace(name.slice(4), true)
    if (name.startsWith('text:')) return trace(name.slice(5), false)
    if (name === 'solid') { grid(dots.slice(0, 600), .1, .1, .8, 25, 6); dots.slice(600).forEach(dot => at(dot, .5, .5, 0)); return }
    if (name === 'liquid') return scatter(dots, 0, .56, 1, .44, 7)
    if (name === 'gas') { dots.forEach((dot, i) => at(dot, Math.random() * 1.1 - .05, Math.random() * 1.1 - .05, i % 5 ? 0 : 6)); return }
    if (name === 'orbit') {
      dots.forEach((dot, i) => {
        if (i < 90) { const a = i * 2.4, r = Math.sqrt(i / 90) * .085; return at(dot, .5 + Math.cos(a) * r, .5 + Math.sin(a) * r, 5) }
        const ring = i % 8
        dot.ring = .14 + ring * .05
        dot.angle = i - 90 < 8 ? ring * 2.1 : Math.floor((i - 90) / 8) / 66 * Math.PI * 2
        at(dot, .5 + Math.cos(dot.angle) * dot.ring, .5 + Math.sin(dot.angle) * dot.ring, i - 90 < 8 ? 9 : 1.3)
      })
      return
    }
    if (name === 'swing') { swing(0); return }
    // mixed: a solid block, a pool and some gas
    grid(dots.slice(0, 225), .02, .5, .42, 15, 5.6)
    scatter(dots.slice(225, 440), .55, .7, .45, .22, 6)
    scatter(dots.slice(440, 490), 0, 0, 1, .4, 6)
    dots.slice(490).forEach(dot => at(dot, .5, .5, 0))
  }

  function swing(seconds) {
    const angle = still.matches ? .5 : Math.sin(seconds * 2) * .6
    dots.forEach((dot, i) => {
      if (i >= 260) return at(dot, .5, .05, 0)
      let x = 0, y = i / 60 * .66, size = 2.4
      if (i >= 60) { const a = i * 2.4, r = Math.sqrt((i - 60) / 200) * .12; x = Math.cos(a) * r; y = .78 + Math.sin(a) * r; size = 5.5 }
      at(dot, .5 + x * Math.cos(angle) + y * Math.sin(angle), .05 + y * Math.cos(angle) - x * Math.sin(angle), size)
    })
  }

  function step(dot, i, seconds) {
    if (phase === 'gas' || (phase === 'mixed' && i >= 440 && i < 490)) {
      const floor = phase === 'gas' ? 1.05 : .42
      if (Math.hypot(dot.vx, dot.vy) < 1) { const a = dot.seed * 6.28; dot.vx += Math.cos(a) * .5; dot.vy += Math.sin(a) * .5 }
      dot.x += dot.vx * .9; dot.y += dot.vy * .9
      const left = box.x - box.s * .05, right = box.x + box.s * 1.05, top = box.y - box.s * .05, bottom = box.y + box.s * floor
      if (dot.x < left) dot.vx = Math.abs(dot.vx) || 1; if (dot.x > right) dot.vx = -Math.abs(dot.vx) || -1
      if (dot.y < top) dot.vy = Math.abs(dot.vy) || 1; if (dot.y > bottom) dot.vy = -Math.abs(dot.vy) || -1
      dot.vx = Math.max(-3, Math.min(3, dot.vx)); dot.vy = Math.max(-3, Math.min(3, dot.vy))
      return
    }
    let tx = dot.tx, ty = dot.ty
    if (phase === 'liquid' || (phase === 'mixed' && i >= 225 && i < 440)) {
      tx += Math.sin(seconds * .7 + dot.seed * 40) * box.s * .06
      ty += Math.sin(seconds * 1.6 + tx / box.s * 7) * box.s * .02
    }
    if (phase === 'orbit' && i >= 90 && i < 98) {
      const angle = dot.angle + seconds * .5 / Math.pow(dot.ring * 5, 1.5)
      tx = box.x + (.5 + Math.cos(angle) * dot.ring) * box.s; ty = box.y + (.5 + Math.sin(angle) * dot.ring) * box.s
    }
    // The tutor's voice shakes the dots a little, as heat would.
    const shake = 1 + loud * 9
    dot.vx = (dot.vx + (tx - dot.x) * .035 + (Math.random() - .5) * .12 * shake) * .8
    dot.vy = (dot.vy + (ty - dot.y) * .035 + (Math.random() - .5) * .12 * shake) * .8
    dot.x += dot.vx; dot.y += dot.vy
  }

  function draw(now) {
    const seconds = now / 1000
    if (scene === 'change') {
      const wanted = ['solid', 'liquid', 'gas', 'liquid'][Math.floor((seconds - began) / 4.5) % 4]
      if (wanted !== phase && !still.matches) arrange(wanted)
    }
    if (scene === 'swing' && !still.matches) swing(seconds)
    pen.clearRect(0, 0, width, height)
    pen.fillStyle = '#ffd23f'
    dots.forEach((dot, i) => {
      if (still.matches) { dot.x = dot.tx; dot.y = dot.ty; dot.r = dot.size } else step(dot, i, seconds)
      dot.r += (dot.size - dot.r) * .08
      if (dot.r < .3) return
      pen.beginPath(); pen.arc(dot.x, dot.y, dot.r, 0, 6.29); pen.fill()
    })
    requestAnimationFrame(draw)
  }

  addEventListener('resize', measure)
  measure()
  requestAnimationFrame(draw)
  return {
    show(name) {
      if (!name || name === scene) return
      scene = name; began = performance.now() / 1000
      arrange(name === 'change' ? 'solid' : name)
    },
    voice(level) { loud = level },
  }
}
