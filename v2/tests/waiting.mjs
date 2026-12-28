// What the page does while it waits: the microphone question, focus, status, captions and large text.
// Start the app with a temporary database, then: node tests/waiting.mjs <address>
import { createRequire } from 'node:module'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const address = process.argv[2] ?? 'http://localhost:8430'
if (address.endsWith(':8420')) throw new Error('Use a server with its own database.')
const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge', args: ['--autoplay-policy=no-user-gesture-required'] })
let failed = 0
const errors = [], check = (name, good) => { failed += !good; console.log(`${good ? 'pass' : 'FAIL'} ${name}`) }
const open = async (viewport = { width: 1366, height: 768 }) => {
  const page = await browser.newPage({ viewport })
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => new Promise(() => {}) // the browser's question is never answered
    window.log = []
    window.WebSocket = class extends WebSocket { constructor(...args) { super(...args); this.addEventListener('message', ({ data }) => typeof data === 'string' && log.push(JSON.parse(data))) } }
  })
  await page.goto(address)
  await page.waitForFunction(() => !document.querySelector('#start').disabled, null, { timeout: 40000 })
  return page
}
const say = async (page, words) => {
  const from = await page.evaluate(() => log.length)
  await page.fill('#typed', words); await page.press('#typed', 'Enter')
  await page.waitForFunction(start => log.slice(start).some(m => m.type === 'end'), from, { timeout: 25000 })
}
const active = page => page.evaluate(() => document.activeElement.textContent.trim())

const voice = async () => {
  const page = await open()
  check('the Start button is ready for the keyboard', /start talking/i.test(await active(page)))
  for (const key of ['Control+Shift+KeyY', 'F2', 'Control+Equal', 'ArrowDown', 'KeyX']) await page.keyboard.press(key)
  check('shortcuts and other keys do not start the lesson', await page.locator('#opening').isVisible())
  await page.keyboard.press('Enter')
  const greeted = await page.waitForFunction(() => /first name/.test(document.querySelector('#caption').textContent), null, { timeout: 15000 }).then(() => true, () => false)
  check('the tutor speaks before the microphone question is answered', greeted)
  check('the status does not claim to be listening', !/^listening$/i.test(await page.locator('#state').innerText()))
  check('spoken announcements stay out of the microphone', await page.locator('#heard').getAttribute('aria-live') === 'off')
}
const keyboard = async () => {
  const page = await open()
  await page.click('#start-text')
  await page.waitForFunction(() => log.some(m => m.type === 'end'))
  await say(page, 'open quiz'); await say(page, 'science')
  const button = page.locator('#choices button').nth(1)
  await button.focus()
  await page.evaluate(() => { window.kept = document.activeElement })
  await say(page, 'say that again'); await button.focus()
  check('a repeated question does not rebuild the answers', await page.evaluate(() => kept === document.querySelectorAll('#choices button')[1]))
  for (const words of ['option B', 'submit answer', 'cancel', 'option B']) await say(page, words)
  check('the chosen answer is shown in words every time', /^B, /.test(await page.locator('#caption').innerText()))
  check('and is marked for a screen reader', await button.getAttribute('aria-pressed') === 'true')
  check('announcements are on without a microphone', await page.locator('#heard').getAttribute('aria-live') === 'polite')
  await say(page, 'option A'); await say(page, 'submit answer'); await say(page, 'yes')
  const struck = await page.locator('#choices button').evaluateAll(all => all.map(one => getComputedStyle(one).textDecorationLine === 'line-through'))
  check('only a choice already tried is crossed out', struck.filter(Boolean).length <= 1 && !struck[1] && !struck[2])
}
const large = async () => {
  const page = await open({ width: 320, height: 640 })
  await page.click('#start-text')
  await page.waitForFunction(() => log.some(m => m.type === 'end'))
  await say(page, 'open quiz'); await say(page, 'science'); await say(page, 'option B')
  await page.evaluate(() => document.documentElement.toggleAttribute('data-large', true))
  check('large text fits a 320 pixel screen', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  const reach = await page.evaluate(() => { scrollTo(0, 1e6); return document.querySelector('#quiz-actions').getBoundingClientRect().bottom <= document.querySelector('#bar').getBoundingClientRect().top + 1 })
  check('and every button can be scrolled clear of the bottom bar', reach)
}
await Promise.all([voice(), keyboard(), large()])
check('no page errors', !errors.length)
await browser.close()
console.log(failed ? `${failed} failed` : 'All passed')
process.exit(failed ? 1 : 0)
