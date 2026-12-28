// Uses the newer screens in a real browser: topics, settings, revision, the report and the lesson maker.
// Run it against a server with its own empty database: node tests/features.mjs <folder for pictures>
import { createRequire } from 'node:module'
import { mkdirSync } from 'node:fs'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const out = process.argv[2] ?? 'pictures', address = process.env.V2L_URL ?? 'http://localhost:8430'
if (address.endsWith(':8420')) throw new Error('This test adds learners and lessons. Use a server with its own database.')
mkdirSync(out, { recursive: true })
let failed = 0
const check = (name, ok, more = '') => { if (!ok) failed++; console.log(`${ok ? 'pass' : 'FAIL'}  ${name}${ok ? '' : `  ${more}`}`) }

const browser = await chromium.launch({ channel: 'msedge', args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required'] })
const page = await (await browser.newContext({ viewport: { width: 1440, height: 860 } })).newPage()
const errors = []
page.on('pageerror', error => errors.push(error.message))
page.on('console', message => { if (message.type() === 'error' && !/40[49]|422/.test(message.text())) errors.push(message.text()) })
const shot = name => page.screenshot({ path: `${out}/${name}.png` })
const caption = () => page.locator('#caption').innerText()
const say = async text => { await page.fill('#typed', text); await page.press('#typed', 'Enter') }
const until = async (test, limit = 20000) => { const end = Date.now() + limit; while (Date.now() < end) { if (await test()) return true; await page.waitForTimeout(120) } return false }

await page.goto(address)
await until(async () => await page.locator('#typed').isVisible() || await page.locator('#start').isEnabled(), 60000)
if (await page.locator('#start').isVisible()) await page.click('#start')
// A fake microphone beeps, and the beeps must not interrupt the test.
await page.click('#mute')
await until(async () => /name/i.test(await caption()))
await say('Meera')
await until(async () => /did you say/i.test(await caption()))
await say('yes')
check('a new learner is welcomed', await until(async () => /nice to meet you/i.test(await caption())))

await page.click('#topics')
check('Topics shows all 36 lessons', await until(async () => await page.locator('#map button').count() === 36))
await page.waitForTimeout(1000); await shot('topics')
await page.keyboard.press('Escape')
check('Escape closes the topics', await page.locator('#map').isHidden())
await say('what topics are there')
check('asking for the topics shows them too', await until(() => page.locator('#map').isVisible()), await caption())
await page.locator('#map button', { hasText: 'Lines and angles' }).click()
check('choosing a topic opens it', await until(async () => /Lines and angles/.test(await page.locator('#where').innerText()) && await page.locator('#map').isHidden()))

await say('can you speak slower please')
check('speed changes by asking', await until(async () => /slowly/.test(await caption())) && await page.locator('[name=speed][value="0.8"]').evaluate(input => input.checked))
check('then the cut-off line is said again', await until(async () => !/slowly/.test(await caption())), await caption())
await page.click('#settings')
await page.waitForTimeout(300); await shot('settings')
await page.locator('label', { hasText: 'Large' }).click()
check('large words by clicking', await until(() => page.evaluate(() => document.documentElement.hasAttribute('data-large'))))
await page.locator('label', { hasText: 'Still' }).click()
check('still pictures by clicking', await until(() => page.evaluate(() => document.documentElement.hasAttribute('data-calm'))))
await page.click('#settings-box [type=submit]'); await page.waitForTimeout(400); await shot('large')
check('large words do not spill sideways', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
await say('make the text smaller'); await until(async () => /usual size/.test(await caption()))
check('words go back by asking', await page.evaluate(() => !document.documentElement.hasAttribute('data-large')))

await say('ask me some questions')
await until(() => page.locator('#choices button').first().isVisible())
const press = async name => { const button = page.getByRole('button', { name }); await until(() => button.isVisible()); await button.click() }
await page.locator('#choices button').first().click()
await press('Submit answer'); await press('Yes, submit') // only this saves the answer
check('a confirmed answer is saved', await until(async () => (await (await page.request.get(address + '/api/learners')).json()).some(one => one.name === 'Meera' && one.answers === 1)))
await say('stop the quiz'); await until(async () => await page.locator('#choices button').count() === 0)
await say("let's revise the old questions from before")
check('revision starts by asking', await until(async () => await page.locator('#choices button').count() === 3), await caption())
await shot('revision')

await page.goto(`${address}/progress`)
check('the report says when revision is due', await until(async () => /revise/.test(await page.locator('#due').innerText())))
const file = await page.request.get(address + await page.locator('#answers').getAttribute('href'))
check('answers download as a table', file.ok() && (await file.text()).includes('Lines and angles'))
await shot('report')
await page.emulateMedia({ media: 'print' }); await shot('report-print'); await page.emulateMedia({ media: 'screen' })

await page.goto(`${address}/lessons`)
await page.fill('#title', 'The water cycle')
await page.fill('#text', 'The sun heats the water in seas, rivers and lakes. Some of the water turns into water vapour and rises into the air. This is called evaporation. High in the sky the air is cold, so the vapour cools and turns into tiny drops of water. This is called condensation, and the drops make clouds. When the drops join and become heavy, they fall as rain, snow or hail. This is called precipitation. The rain runs into rivers and flows back to the sea, and the cycle starts again.')
await shot('maker')
const began = Date.now()
await page.click('#write')
const drafted = await until(() => page.locator('#check').isVisible(), 120000)
check(`the model writes a draft (${((Date.now() - began) / 1000).toFixed(0)} s)`, drafted, await page.locator('#note').innerText())
if (drafted) {
  await page.screenshot({ path: `${out}/draft.png`, fullPage: true })
  await page.click('#check button[type=submit]')
  await until(async () => await page.locator('#confirm').isVisible() || /is ready/.test(await page.locator('#note').innerText()))
  if (await page.locator('#confirm').isVisible()) await page.click('#sure')
  check('the lesson is added', await until(async () => /is ready/.test(await page.locator('#note').innerText())), await page.locator('#note').innerText())
  await page.goto(address)
  await until(async () => await page.locator('#typed').isVisible() || await page.locator('#start').isEnabled())
  if (await page.locator('#start').isVisible()) await page.click('#start')
  await page.click('#mute')
  await until(async () => /is that|name/i.test(await caption())); await say('Meera')
  check('a returning learner is known', await until(async () => /Welcome back/.test(await caption())))
  await page.waitForTimeout(800)
  await say('teach me about the water cycle')
  check('the tutor teaches the added lesson', await until(async () => /The water cycle/.test(await page.locator('#where').innerText())), await caption())
  await page.waitForTimeout(6000); await shot('own-lesson')
  await page.goto(`${address}/lessons`)
  await page.getByRole('button', { name: 'Delete The water cycle' }).click(); await page.click('#sure')
  check('an added lesson can be deleted', await until(() => page.locator('#none').isVisible()))
}
check('no errors on the pages', !errors.length, errors.join(' | '))
await browser.close()
console.log(failed ? `${failed} failed` : 'All passed')
process.exit(failed ? 1 : 0)
