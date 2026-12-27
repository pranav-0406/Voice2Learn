// Maths needs exact drawings. Each one is a list of steps, and a step appears as the tutor says it.
const NS = 'http://www.w3.org/2000/svg'
const make = (name, attributes = {}, ...children) => {
  const node = document.createElementNS(NS, name)
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
  node.append(...children)
  return node
}
const line = (x1, y1, x2, y2, kind = '') => make('path', { d: `M${x1} ${y1}L${x2} ${y2}`, class: `stroke ${kind}`, pathLength: 1 })
const path = (d, kind = '') => make('path', { d, class: `stroke ${kind}`, pathLength: 1 })
const arrow = (x, y, angle, kind = '') => make('path', { d: 'M-14 -9L0 0L-14 9', transform: `translate(${x} ${y}) rotate(${angle})`, class: `stroke late ${kind}`, pathLength: 1 })
const dot = (x, y, r = 8, kind = 'gold') => make('circle', { cx: x, cy: y, r, class: `fill ${kind}` })
const box = (x, y, w, h, kind = 'gold') => make('rect', { x, y, width: w, height: h, rx: 5, class: `fill ${kind}` })
const words = (x, y, text, size = 22, kind = '', anchor = 'middle') => make('text', { x, y, 'font-size': size, 'text-anchor': anchor, class: `words ${kind}` }, text)
const many = (n, draw) => Array.from({ length: n }, (_, i) => draw(i)).flat()
const shirt = (x, y, kind) => make('path', { d: `M${x - 26} ${y - 18}l16 -10q10 9 20 0l16 10l-8 14l-8 -4v32h-20v-32l-8 4z`, class: `fill ${kind}` })
const trousers = (x, y, kind) => make('path', { d: `M${x - 15} ${y - 26}h30l5 52h-14l-6 -34l-6 34h-14z`, class: `fill ${kind}` })
const cup = (x, y, kind) => [make('path', { d: `M${x - 20} ${y - 14}h40l-6 42h-28z`, class: `fill ${kind}` }), path(`M${x - 24} ${y - 34}h48l-9 62h-30z`)]
const COLOURS = ['gold', 'coral', 'sky']

const DIAGRAMS = {
  lakh: [
    [words(200, 90, '1 lakh', 28), words(200, 145, '1,00,000', 58, 'gold')],
    [...many(5, i => dot(136 + i * 32, 175, 6, 'sky')), words(200, 210, 'five zeros', 22)],
    [words(200, 275, '1 crore', 28), words(200, 330, '1,00,00,000', 58, 'gold'), ...many(7, i => dot(104 + i * 32, 360, 6, 'coral')), words(200, 395, 'seven zeros', 22)],
  ],
  million: [
    [words(200, 70, '1 million', 30, 'gold'), box(40, 90, 320, 50)],
    [...many(10, i => box(41 + i * 32, 160, 29, 50, 'sky')), words(200, 240, '10 lakhs', 28)],
    [words(200, 310, '10 million = 1 crore', 32, 'gold')],
  ],
  order: [
    [words(200, 90, '2 + 5 × 3', 62)],
    [path('M185 110v14h132v-14', 'gold'), words(252, 165, '15', 48, 'gold'), words(252, 194, 'multiply first', 20)],
    [words(136, 165, '2 +', 48), path('M96 215v14h190v-14', 'sky'), words(192, 285, '17', 64, 'sky')],
  ],
  variable: [
    [path('M120 110h160M135 110v22q-32 20 -32 60v120q0 28 28 28h138q28 0 28 -28v-120q0 -40 -32 -60v-22'), words(200, 262, 'n', 110, 'gold')],
    [words(200, 385, 'n can be any number', 24)],
    [...many(3, i => dot(64 + i * 24, 34, 9, 'coral')), words(88, 72, 'today: 3', 22), ...many(10, i => dot(250 + (i % 5) * 24, 10 + Math.floor(i / 5) * 24, 9, 'sky')), words(298, 72, 'tomorrow: 10', 22)],
  ],
  expression: [
    [box(150, 30, 100, 70), words(200, 80, 'n', 48, 'dark'), words(200, 130, 'a number', 22)],
    [words(120, 200, 'two more', 24), words(290, 205, 'n + 2', 44, 'gold')],
    [words(120, 275, 'three times', 24), words(290, 280, '3n', 44, 'coral')],
    [words(120, 350, 'four less', 24), words(290, 355, 'n − 4', 44, 'sky')],
  ],
  pattern: [1, 2, 3].map((n, row) => [
    ...many(n, i => path(`M${30 + i * 82} ${105 + row * 120}l34 -64l34 64z`, COLOURS[row])),
    words(330, 88 + row * 120, `${n * 3} sticks`, 26),
  ]),
  ratio: [
    [...many(2, i => cup(130 + i * 140, 110, 'gold')), words(200, 175, 'juice', 24)],
    [...many(3, i => cup(90 + i * 110, 250, 'sky')), words(200, 315, 'water', 24)],
    [words(200, 385, '2 : 3', 56, 'gold')],
  ],
  proportion: [
    [box(40, 60, 100, 46), box(150, 60, 210, 46, 'sky'), words(90, 135, '1', 28), words(255, 135, '2', 28)],
    [...many(2, i => box(40 + i * 51, 175, 48, 46)), ...many(4, i => box(150 + i * 53, 175, 50, 46, 'sky')), words(90, 250, '2', 28), words(255, 250, '4', 28)],
    [words(200, 330, '1 × 4 = 2 × 2', 42, 'gold'), words(200, 370, 'the same share both times', 22)],
  ],
  unit: [
    [...many(5, i => line(60 + i * 34, 50, 60 + i * 34, 120, 'thick gold')), words(320, 98, '₹35', 44)],
    [line(60, 170, 60, 240, 'thick coral'), words(180, 215, 'one pen', 24), words(320, 218, '₹7', 44, 'coral')],
    [...many(8, i => line(40 + i * 27, 290, 40 + i * 27, 360, 'thick sky')), words(320, 338, '₹56', 44, 'sky')],
  ],
  lines: [
    [dot(200, 45, 9), words(200, 85, 'point', 22)],
    [line(40, 140, 360, 140), arrow(360, 140, 0), arrow(40, 140, 180), words(200, 175, 'line', 22)],
    [line(90, 230, 310, 230, 'sky'), dot(90, 230, 8, 'sky'), dot(310, 230, 8, 'sky'), words(200, 265, 'segment', 22), line(90, 325, 360, 325, 'coral'), dot(90, 325, 8, 'coral'), arrow(360, 325, 0, 'coral'), words(200, 360, 'ray', 22)],
  ],
  parallel: [
    [...many(9, i => line(62 + i * 34, 38, 62 + i * 34, 132, 'faint')), line(30, 60, 370, 60, 'gold'), line(30, 110, 370, 110, 'gold'), arrow(370, 60, 0, 'gold'), arrow(370, 110, 0, 'gold'), words(200, 172, 'parallel: never meet', 24)],
    [line(80, 350, 320, 350, 'sky'), line(200, 350, 200, 215, 'sky'), path('M200 324h26v26', 'coral'), words(268, 312, '90°', 34, 'coral'), words(200, 392, 'perpendicular', 24)],
  ],
  angles: [[0, 90, 'right', 'gold', '90°'], [1, 45, 'acute', 'sky', 'under 90°'], [2, 130, 'obtuse', 'coral', 'over 90°'], [3, 180, 'straight', 'gold', '180°']].map(([n, degrees, name, kind, size]) => {
    const x = n % 2 ? 295 : 95, y = n < 2 ? 135 : 320, turn = degrees * Math.PI / 180, reach = 80, r = 30, start = degrees > 90 ? x : x - 30
    const tip = [start + Math.cos(turn) * reach, y - Math.sin(turn) * reach], end = [start + Math.cos(turn) * r, y - Math.sin(turn) * r]
    const mark = degrees === 90 ? `M${start + 22} ${y}v-22h-22` : `M${start + r} ${y}A${r} ${r} 0 0 0 ${end[0]} ${end[1]}`
    return [line(start, y, start + reach, y, kind), line(start, y, tip[0], tip[1], kind), path(mark), words(x, y + 32, name, 24), words(x, y + 56, size, 19)]
  }),
  data: [
    [words(200, 50, 'favourite fruit', 26), ...[['mango', 7], ['banana', 4], ['guava', 5]].flatMap(([fruit], i) => [words(40, 130 + i * 90, fruit, 28, '', 'start')])],
    [7, 4, 5].flatMap((n, row) => many(n, i => dot(170 + i * 31, 121 + row * 90, 11, COLOURS[row]))),
  ],
  tally: [
    many(4, i => line(130 + i * 40, 40, 130 + i * 40, 150)),
    [line(105, 135, 275, 55, 'gold'), words(320, 108, '5', 52, 'gold')],
    [...many(3, i => dot(125 + i * 75, 260, 27, 'coral')), words(200, 335, 'one circle stands for 5', 24), words(200, 380, '15 in all', 32, 'coral')],
  ],
  bars: [
    [line(60, 40, 60, 330), line(60, 330, 370, 330), ...[2, 4, 6].flatMap(n => [line(60, 330 - n * 42, 370, 330 - n * 42, 'faint'), words(40, 338 - n * 42, n, 22)])],
    [3, 6, 4].flatMap((n, i) => [make('rect', { x: 95 + i * 95, y: 330 - n * 42, width: 58, height: n * 42, class: `fill rise ${COLOURS[i]}` })]),
    ['Mon', 'Tue', 'Wed'].map((day, i) => words(124 + i * 95, 365, day, 22)),
  ],
  outfits: [0, 1].map(row => many(3, i => { const x = 60 + i * 140, y = 60 + row * 190; return [shirt(x, y + 20, COLOURS[row]), trousers(x, y + 80, ['', 'sky', 'dim'][i] || 'white'), words(x, y + 140, row * 3 + i + 1, 26)] })),
  tree: [
    [dot(50, 200, 9, 'white'), ...[110, 290].flatMap((y, i) => [line(50, 200, 150, y), shirt(180, y, COLOURS[i])])],
    [110, 290].flatMap((y, i) => many(3, n => [line(214, y, 300, y - 60 + n * 60), trousers(326, y - 60 + n * 60, ['white', 'sky', 'dim'][n])])),
    many(6, i => words(372, 58 + (i % 3) * 60 + Math.floor(i / 3) * 180, i + 1, 24, 'gold')),
  ],
  product: [
    [shirt(60, 160, 'gold'), shirt(60, 260, 'coral'), ...many(3, i => trousers(150 + i * 90, 70, ['white', 'sky', 'dim'][i]))],
    many(6, i => box(120 + (i % 3) * 90, 130 + Math.floor(i / 3) * 100, 64, 64, COLOURS[Math.floor(i / 3)])),
    [words(200, 375, '2 × 3 = 6', 52, 'gold')],
  ],
  liquid: [[path('M18 176h24M358 176h24M24 176a176 176 0 0 0 352 0M150 354h100', 'glass')]],
  change: [[path('M18 176h24M358 176h24M24 176a176 176 0 0 0 352 0M150 354h100', 'glass')]],
  mixed: [[path('M224 206v148q0 14 14 14h140q14 0 14 -14v-148', 'glass')]],
  orbit: [[.13, .175, .225, .27, .335, .4, .45, .495].map(r => make('circle', { cx: 200, cy: 200, r: r * 400, class: 'stroke faint', pathLength: 1 }))],
  units: [
    [words(200, 60, '1 kilometre', 30, 'gold'), line(40, 85, 360, 85, 'thick gold'), words(200, 125, '1000 metres', 24)],
    [words(200, 190, '1 metre', 30, 'sky'), line(100, 215, 300, 215, 'thick sky'), words(200, 255, '100 centimetres', 24)],
    [words(200, 320, '1 centimetre', 30, 'coral'), line(180, 345, 220, 345, 'thick coral'), words(200, 385, '10 millimetres', 24)],
  ],
}

export function createDiagram(host) {
  let steps = [], shown = 0, timer
  const reveal = () => { const step = steps[shown++]; step?.classList.add('on') }
  return {
    show(name) {
      clearInterval(timer)
      const drawing = DIAGRAMS[name.replace('draw:', '')]
      host.replaceChildren()
      if (!drawing) { steps = []; return }
      steps = drawing.map(parts => make('g', { class: 'step' }, ...parts.flat().map(part => part.cloneNode(true))))
      host.append(make('svg', { viewBox: '0 0 400 400' }, ...steps))
      shown = 0
      requestAnimationFrame(() => requestAnimationFrame(reveal))
    },
    // Called at every new sentence.
    next() { reveal() },
    names: Object.keys(DIAGRAMS),
  }
}
