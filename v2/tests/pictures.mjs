// Draws every lesson picture and diagram on sheets, to look at. Needs the app running.
//   node tests/pictures.mjs <folder>
import { createRequire } from 'node:module'
import { mkdirSync, readFileSync, readdirSync } from 'node:fs'
import path from 'node:path'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const out = path.resolve(process.argv[2] ?? 'test-output'), only = process.argv[3]
mkdirSync(out, { recursive: true })
const folder = new URL('../server/lessons/', import.meta.url)
let scenes = [...new Set(readdirSync(folder).flatMap(name => readFileSync(new URL(name, folder), 'utf8').split('\n').filter(row => row.startsWith('= ')).map(row => row.slice(2, row.lastIndexOf('|')).trim())))]
if (only) scenes = scenes.filter(name => name.includes(only) || !name.includes(':'))
const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge', args: ['--enable-gpu', '--ignore-gpu-blocklist'] })
const page = await browser.newPage({ viewport: { width: 1200, height: 720 } }), errors = []
page.on('pageerror', error => errors.push(error.message)); page.on('console', message => message.type() === 'error' && errors.push(message.text()))
await page.goto((process.env.V2L_URL ?? 'http://localhost:8420') + '/progress')
await page.evaluate(async () => {
  document.body.className = ''; document.body.dataset.colour = 'science'
  document.body.innerHTML = '<canvas id="matter"></canvas><div id="diagram"></div>'
  const { createMatter } = await import('/matter.js'), { createDiagram } = await import('/diagrams.js')
  window.matter = createMatter(document.getElementById('matter')); window.diagram = createDiagram(document.getElementById('diagram'))
})
console.log(await page.evaluate(() => matter.info()))
const sheet = await browser.newPage({ viewport: { width: 1500, height: 1000 } })
await sheet.setContent('<body style="margin:0;display:grid;grid-template-columns:repeat(6,250px);font:12px sans-serif">')
for (const [i, name] of scenes.entries()) {
  await page.evaluate(name => { matter.show(name); diagram.show(name); for (let i = 1; i < 6; i++) setTimeout(() => diagram.next(), 60 * i) }, name)
  await page.waitForTimeout(1500)
  const shot = (await page.screenshot({ type: 'jpeg', quality: 80, clip: { x: 640, y: 60, width: 560, height: 560 } })).toString('base64')
  await sheet.evaluate(([name, shot]) => { const d = document.createElement('div'); d.innerHTML = `<img width=250 src="data:image/jpeg;base64,${shot}">`; d.append(name); document.body.append(d) }, [name, shot])
}
await sheet.screenshot({ path: path.join(out, 'sheet.png'), fullPage: true })
console.log(`${scenes.length} pictures. Page errors: ${errors.join(' | ') || 'none'}`)
await browser.close()
