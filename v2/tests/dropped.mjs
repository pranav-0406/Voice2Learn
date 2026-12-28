// The connection drops at awkward moments of a quiz. Start the app with a temporary database, then:
//   node tests/dropped.mjs <address>
import { createRequire } from 'node:module'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const address = process.argv[2] ?? 'http://localhost:8430'
if (address.endsWith(':8420')) throw new Error('This test adds a learner. Use a server with its own database.')
const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge' })
const page = await browser.newPage(), errors = []
page.on('pageerror', error => errors.push(error.message))
await page.addInitScript(() => {
  window.log = []; window.blocked = false
  window.WebSocket = class extends WebSocket {
    constructor(...args) {
      super(...args)
      window.link = this
      if (window.blocked) setTimeout(() => this.close())
      this.addEventListener('message', ({ data }) => typeof data === 'string' && log.push(JSON.parse(data)))
    }
  }
})
let failed = 0
const check = (name, good) => { failed += !good; console.log(`${good ? 'pass' : 'FAIL'} ${name}`) }
const until = async (test, limit = 12000) => { for (const end = Date.now() + limit; Date.now() < end;) { if (await test().catch(() => false)) return true; await page.waitForTimeout(100) } return false }
const text = id => page.locator(id).innerText()
const say = async words => {
  const from = await page.evaluate(() => log.length)
  await page.fill('#typed', words); await page.press('#typed', 'Enter')
  await page.waitForFunction(start => log.slice(start).some(m => m.type === 'end'), from, { timeout: 25000 })
}
const drop = () => page.evaluate(() => link.close())
const back = async () => { const from = await page.evaluate(() => log.length); return until(() => page.evaluate(start => log.slice(start).some(m => m.type === 'end') && link.readyState === 1, from)) }
const saved = async () => (await (await page.request.get(address + '/api/learners')).json()).find(person => person.name === 'Meena')?.answers
const pressed = () => page.locator('#choices button[aria-pressed=true] b').allInnerTexts()

await page.goto(address)
await page.click('#start-text')
await until(() => page.evaluate(() => log.some(m => m.type === 'end')))
await say('My name is Meena'); await say('yes'); await say('open quiz'); await say('science')
const first = await text('#question')
await say('option B')
await drop(); check('it comes back by itself', await back())
check('the question is the same', await text('#question') === first)
check('the held choice is kept', (await pressed()).join() === 'B')
await say('submit answer'); await drop(); await back()
await say('yes')
check('a yes from before the drop saves nothing, and brings a new read-back', await saved() === 0 && /submit b/i.test(await text('#caption')))
await say('option A'); await say('submit answer'); await say('yes')
check('a wrong try is saved once', await saved() === 1)
await drop(); await back()
check('the used-up choice stays used up', await page.locator('#choices button').first().isDisabled() && await text('#question') === first)
await say('option B'); await say('submit answer')
await page.evaluate(() => { link.send(JSON.stringify({ type: 'text', text: 'yes' })); link.close() })
await back()
check('a drop right after yes does not save twice or lose the place', await saved() === 1 && (await text('#question') !== first || (await pressed()).join() === 'B'))
await page.evaluate(() => { blocked = true; link.close() })
await until(() => page.evaluate(() => link.readyState === 3))
await page.fill('#typed', 'option C'); await page.press('#typed', 'Enter')
check('words typed while offline stay in the box', await page.inputValue('#typed') === 'option C')
check('the page says it is connecting', /connecting/i.test(await text('#state')) && /lost|wait/i.test(await text('#problem')))
check('no answer buttons are offered meanwhile', await page.locator('#choices button, #quiz-actions:visible button').count() === 0)
await page.evaluate(() => { blocked = false })
check('it recovers after several failed tries', await back())
check('and clears the warning', await page.locator('#problem').isHidden())
await page.press('#typed', 'Enter')
check('the kept words can be sent', await until(async () => (await pressed()).join() === 'C'))
check('no page errors', !errors.length)
await browser.close()
console.log(failed ? `${failed} failed` : 'All passed')
process.exit(failed ? 1 : 0)
