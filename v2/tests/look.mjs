// Types through a short lesson and takes screenshots of the whole page, to look at.
//   node tests/look.mjs <folder>
import { createRequire } from 'node:module'
import { mkdirSync } from 'node:fs'
import path from 'node:path'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const out = path.resolve(process.argv[2] ?? 'test-output')
mkdirSync(out, { recursive: true })
const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge', args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--ignore-gpu-blocklist'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 860 }, deviceScaleFactor: 1 }), errors = []
page.on('pageerror', error => errors.push(error.message)); page.on('console', message => message.type() === 'error' && errors.push(message.text()))
const shot = async (name, wait = 2500) => { await page.waitForTimeout(wait); await page.screenshot({ path: path.join(out, `${name}.png`) }) }
const say = async text => { await page.locator('#typed').fill(text); await page.locator('#typed').press('Enter') }
await page.goto(process.env.V2L_URL ?? 'http://localhost:8420')
await shot('opening', 1200)
// The lesson may start by itself, because the microphone is already allowed here.
await page.locator('#typed').or(page.getByRole('button', { name: 'Start talking' })).first().waitFor({ timeout: 60000 })
if (!await page.locator('#typed').isVisible()) await page.getByRole('button', { name: 'Start talking' }).click()
await page.waitForTimeout(6000)
await say('Priya'); await page.waitForTimeout(3000)
if (/did you say/i.test(await page.locator('#caption').innerText())) { await say('yes'); await page.waitForTimeout(3000) }
await say('teach me about lines and angles'); await shot('maths', 7500)
await say('ask me questions'); await shot('quiz', 5000)
await say('teach me about sea turtles'); await shot('turtles', 6000)
await say('teach me about matter around us'); await shot('matter', 5000)
console.log(`Page errors: ${errors.join(' | ') || 'none'}`)
await browser.close()
