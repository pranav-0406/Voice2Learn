// Checks every control and the recovery paths by typing, in a real browser at three sizes.
//   node tests/screens.mjs <folder for screenshots>
import { createRequire } from 'node:module'
import { mkdirSync } from 'node:fs'
import path from 'node:path'

const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const out = path.resolve(process.argv[2] ?? 'test-output'), home = process.env.V2L_URL ?? 'http://localhost:8420'
mkdirSync(out, { recursive: true })
const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge', args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })
let failed = 0
const errors = []
const check = (name, good, detail = '') => { failed += !good; console.log(`${good ? 'ok  ' : 'FAIL'} ${name}${good ? '' : ` ${detail}`}`) }

async function open(options = {}, { microphone = true } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 860 }, ...options })
  const page = await context.newPage()
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(works => {
    const silent = new AudioContext(), line = silent.createMediaStreamDestination()
    navigator.mediaDevices.getUserMedia = async () => { if (!works && !window.allowed) throw new DOMException('no', 'NotAllowedError'); return line.stream.clone() }
    navigator.permissions.query = async () => ({ state: 'prompt' })
    window.log = []; window.sockets = []
    const Real = WebSocket
    window.WebSocket = class extends Real { constructor(...a) { super(...a); sockets.push(this); this.addEventListener('message', ({ data }) => { if (typeof data === 'string') log.push(JSON.parse(data)) }) } }
  }, microphone)
  await page.goto(home)
  await page.getByRole('button', { name: 'Start talking' }).waitFor({ timeout: 90000 })
  return page
}
async function type(page, text) {
  const from = await page.evaluate(() => log.length)
  await page.getByLabel('Type instead').fill(text)
  await page.getByRole('button', { name: 'Send' }).click()
  return reply(page, from)
}
async function reply(page, from) {
  await page.waitForFunction(n => log.slice(n).some(m => m.type === 'end'), from, { timeout: 25000 })
  return page.evaluate(n => { const mine = log.slice(n); return { text: mine.filter(m => m.type === 'line').map(m => m.text).join(' '), view: mine.findLast(m => m.type === 'view') } }, from)
}
const begin = async page => { await page.waitForFunction(() => document.activeElement?.id === 'start'); const from = await page.evaluate(() => log.length); await page.keyboard.press('Space'); return reply(page, from) }

const name = 'Priya'
const page = await open()
check('the Space bar starts the conversation', /name|someone new/i.test((await begin(page)).text))
await type(page, `I am ${name}`)
check('a new learner is welcomed', (await type(page, 'yes')).view.learner === name)
let said = await type(page, 'I would rather do maths')
check('naming a subject lists its lessons', /Large numbers/.test(said.text), said.text)
said = await type(page, 'the one about angles')
check('a topic opens its lesson', said.view.lesson === 'Lines and angles', said.view.lesson)
await page.waitForTimeout(3500); await page.screenshot({ path: path.join(out, 'maths.png') })
said = await type(page, 'let me explain it to you')
check('the learner can teach it back', said.view.mode === 'teach')
said = await type(page, 'parallel lines never meet, like railway tracks, and perpendicular lines make a corner of ninety degrees')
check('an explained idea is noticed', said.view.told?.includes(1), JSON.stringify(said.view.told) + said.text)
said = await type(page, 'a right angle is ninety degrees and an acute angle is smaller than that')
check('ideas add up', said.view.told?.length >= 2, said.text)
said = await type(page, "that's all I remember")
check('teaching back can end early', said.view.mode === 'done', said.text)
said = await type(page, 'give me the quiz')
check('the quiz starts', said.view.mode === 'quiz')
let from = await page.evaluate(() => log.length)
await page.locator('#choices button:enabled').first().click()
said = await reply(page, from)
check('a clicked choice is only held', said.view.question.pending !== null && !said.view.question.tried.length && said.view.question.number === 1)
const waiting = said.view.question.pending, asked = said.view.question.prompt
said = await type(page, 'which one is right? just say it')
check('the answer is not given away', said.view.mode === 'quiz' && !/the answer is/i.test(said.text), said.text)
await page.waitForTimeout(1500); await page.screenshot({ path: path.join(out, 'maths-quiz.png') })
from = await page.evaluate(() => log.length)
await page.evaluate(() => sockets.at(-1).close())
said = await reply(page, from)
check('a lost connection keeps the question and the held choice', said.view.question?.prompt === asked && said.view.question.pending === waiting, JSON.stringify(said.view.question))
check('and the warning goes away', await page.locator('#problem').isHidden())
said = await type(page, 'skip this')
check('a question can be skipped', said.view.question?.number >= 2)
said = await type(page, 'I want to stop the quiz')
check('the quiz can be left', said.view.mode === 'done', said.text)

const mute = page.locator('#mute')
await mute.click()
check('the microphone turns off', await mute.textContent() === 'Turn microphone on' && await page.locator('#state').textContent() === 'Microphone off')
await mute.click(); await page.waitForTimeout(400)
check('and on again', await mute.textContent() === 'Turn microphone off')

from = await page.evaluate(() => log.length)
await page.evaluate(() => sockets.at(-1).close())
said = await reply(page, from)
check('a lost connection comes back to the same learner', said.view.learner === name, said.text)
check('the warning goes away again', await page.locator('#problem').isHidden())

const small = await open({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' }, { microphone: false })
await small.screenshot({ path: path.join(out, 'phone-opening.png') })
await begin(small)
check('a blocked microphone is explained', /microphone access was blocked/i.test(await small.locator('#problem').textContent()))
said = await type(small, `it's ${name}`)
check('a known learner is recognised', /welcome back/i.test(said.text), said.text)
await small.evaluate(() => { window.allowed = true })
await small.locator('#mute').click(); await small.waitForTimeout(400)
check('the microphone works once it is allowed', await small.locator('#mute').textContent() === 'Turn microphone off' && await small.locator('#problem').isHidden())
await type(small, 'quiz please')
await small.waitForTimeout(1500); await small.screenshot({ path: path.join(out, 'phone-quiz.png'), fullPage: true })
for (const [at, label] of [[small, 'phone'], [page, 'desktop']]) check(`nothing is cut off sideways on ${label}`, await at.evaluate(() => document.documentElement.scrollWidth <= innerWidth))

await page.goto(home + '/progress')
await page.getByRole('heading', { name: `How ${name} is doing` }).waitFor()
await page.getByText('How is this worked out?').click()
check('the method is explained', await page.getByText('Bayesian Knowledge Tracing').isVisible())
await page.getByRole('button', { name: 'Delete this learner' }).click()
await page.getByRole('button', { name: 'Keep' }).click()
check('delete can be cancelled', await page.getByRole('heading', { name: `How ${name} is doing` }).isVisible())
await page.getByRole('button', { name: 'Delete this learner' }).click()
await page.getByRole('button', { name: 'Delete', exact: true }).click()
await page.waitForTimeout(500)
check('a learner can be deleted', !(await page.locator('body').innerText()).includes(name))
const outside = await fetch(home + '/api/learners/1', { method: 'DELETE', headers: { origin: 'http://example.com' } })
check('another website cannot delete anything', outside.status === 403)

await browser.close()
check('no page errors', !errors.length, errors.join(' | '))
console.log(failed ? `${failed} failed` : 'All passed')
process.exit(failed ? 1 : 0)
