// Opens the app when Ollama and the voice files are missing. The app must say so and stay usable.
//   node tests/broken.mjs <address of an app started that way>
import { createRequire } from 'node:module'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge', args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })
const page = await browser.newPage(), errors = []
page.on('pageerror', error => errors.push(error.message))
let failed = 0
const check = (name, good) => { console.log(`${good ? 'ok  ' : 'FAIL'} ${name}`); failed += !good }
const shows = (selector, words) => page.locator(selector).filter({ hasText: words }).waitFor({ timeout: 20000 }).then(() => true, () => false)
await page.goto(process.argv[2])
check('the first page names Ollama', await shows('#opening-note', /ollama/i))
check('the first page names the missing voice', await shows('#opening-note', /voice is missing/i))
await page.getByRole('button', { name: 'Start talking' }).click()
await page.locator('#typed').fill('Meera'); await page.locator('#typed').press('Enter')
await page.waitForTimeout(3000)
await page.locator('#typed').fill('can we begin please'); await page.locator('#typed').press('Enter')
check('a reply that needs the language model explains the problem', await shows('#problem', /ollama/i))
check('typing still works', await page.locator('#typed').isEnabled())
await page.goto(new URL('/progress', process.argv[2]).href)
check('the progress page still opens', await page.getByRole('heading').first().isVisible())
check(`no page errors ${errors.join(' | ')}`, !errors.length)
await browser.close()
process.exit(failed ? 1 : 0)
