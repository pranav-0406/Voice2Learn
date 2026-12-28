// From v2 with its Python environment active and @playwright/test installed in frontend:
// node tests/guided.mjs [screenshot-directory]. Set V2L_PYTHON or NODE_PATH for other checkouts.
// This starts and stops its own test app. No saved learners, microphone or models required.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdir } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'
import { join } from 'node:path'
const { chromium, expect } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const out = process.argv[2]

async function journey(browser, url, guest) {
  const width = guest ? 375 : 1366
  const page = await browser.newPage({
    viewport: { width, height: guest ? 812 : 768 },
    hasTouch: guest, isMobile: guest, reducedMotion: 'reduce',
  })
  page.setDefaultTimeout(5000)
  const errors = [], frames = []
  let turns = 0, connections = 0, restored = false
  page.on('pageerror', error => errors.push(error.stack ?? error.message))
  page.on('websocket', socket => {
    const connection = ++connections
    socket.on('framereceived', ({ payload }) => {
      if (typeof payload !== 'string') return errors.push('Received binary audio')
      const frame = JSON.parse(payload)
      if (connection === 2 && (frame.mode === 'quiz' || frame.view?.mode === 'quiz')) restored = true
      if (frame.type === 'end') turns++
      if (frame.type === 'problem') errors.push(frame.text)
      if (frame.type === 'line') frames.push(frame)
    })
  })
  await page.addInitScript(() => {
    // Close the real link once. The app must do all reconnect and recovery work.
    window.WebSocket = class extends WebSocket {
      constructor(...args) {
        super(...args)
        window.dropConnection = () => this.close()
      }
    }
    window.mediaAttempts = []
    navigator.mediaDevices.getUserMedia = async () => {
      window.mediaAttempts.push('microphone')
      throw new Error('Media blocked')
    }
    if (window.speechSynthesis) speechSynthesis.speak = () => window.mediaAttempts.push('speech')
  })
  const $ = selector => page.locator(selector)
  const capture = async stage => {
    const size = await page.evaluate(() => document.documentElement.scrollWidth)
    assert.ok(size <= width, stage + ' overflow at ' + width + 'px (' + size + 'px)')
    if (out) await page.screenshot({ path: join(out, width + '-' + stage + '.png'), fullPage: true })
  }
  const act = async action => {
    const start = turns
    const before = frames.length
    await action()
    await expect.poll(() => turns).toBe(start + 1)
    assert.deepEqual(errors, [])
    const reply = frames.slice(before)
    assert.ok(reply.length > 0 && reply.every(line => line.textOnly && !line.audio))
    return reply.map(line => line.text).join(' ')
  }
  const say = text => act(async () => {
    await $('#typed').fill(text)
    await $('#typed').press('Enter')
  })
  const press = button => act(() => guest ? button.tap() : button.press('Enter'))
  const learners = async () => {
    const result = await page.request.get(url + '/api/learners')
    assert.ok(result.ok())
    return result.json()
  }
  const saved = async count => {
    const people = await learners()
    assert.equal(people.length, 1)
    assert.equal(people[0].name, 'Asha')
    assert.equal(people[0].answers, count)
    return people[0].id
  }

  await page.goto(url)
  await expect($('#start-text')).toBeVisible()
  await expect($('#start')).toBeEnabled()
  await capture('start')
  await press($('#start-text'))
  await expect($('#typed')).toBeEditable()
  if (!guest) {
    assert.deepEqual(await learners(), [])
    assert.match(await say('My name is Asha'), /Asha/i)
    await say('yes')
    await saved(0)
  }
  assert.match(await say('Hello'), /\b(hello|hi|hey)\b/i)
  assert.match(await say('Open quiz'), /subject/i)
  await expect($('#choices button')).toHaveCount(0)
  const subjects = $('#subject-choices')
  await expect(subjects.locator('button')).toHaveCount(4)
  await capture('subject')
  if (guest) await press(subjects.getByRole('button', { name: /^science$/i }))
  else await say('Science')
  await expect($('#question')).toBeVisible()
  const question = await $('#question').innerText()
  const choices = $('#choices button')
  await expect(choices).toHaveCount(3)
  if (guest) await press(choices.nth(1))
  else await say('Option B')
  const offered = $('#choices button[data-offered] b')
  await expect(offered).toHaveText('B')
  await expect(choices.nth(1)).toHaveAttribute('aria-pressed', 'true')
  const atB = frames.length
  await capture('selected')
  if (!guest) {
    // Silence after selection was once enough to trigger unrelated feedback.
    await page.waitForTimeout(10000)
    assert.equal(frames.length, atB)
    await expect(offered).toHaveText('B')
    await saved(0)
  }
  if (guest) await press(choices.nth(2))
  else await say('Option C')
  await expect(offered).toHaveText('C')
  await expect(choices.nth(1)).toHaveAttribute('aria-pressed', 'false')
  await expect(choices.nth(2)).toHaveAttribute('aria-pressed', 'true')
  const choice = (await choices.nth(2).textContent()).replace(/^C\s*/, '')
  const button = name => $('#quiz-actions').getByRole('button', { name })
  if (guest) await press(button(/submit answer/i))
  else await say('Submit answer')
  await expect($('#question')).toHaveText(question)
  await expect(button(/^yes/i)).toBeVisible()
  await capture('confirm')
  if (!guest) {
    await $('#typed').fill('Unsent draft')
    await page.evaluate(() => window.dropConnection())
    await expect.poll(() => restored).toBe(true)
    await expect($('#typed')).toBeEditable()
    await expect($('#typed')).toHaveValue('Unsent draft')
    await expect($('#question')).toHaveText(question)
    await expect(offered).toHaveText('C')
    await expect(button(/^yes/i)).toHaveCount(0)
    await expect(button(/submit answer/i)).toBeVisible()
    await saved(0)
    await capture('reconnected')
    await say('yes')
    await saved(0)
    await expect(offered).toHaveText('C')
    await say('Submit answer')
    await press(button(/cancel/i))
    await expect(offered).toHaveCount(0)
    await say('yes') // An old confirmation must have no force after cancellation.
    await saved(0)
    await say('Option C')
    assert.ok((await say('Submit answer')).includes(choice), 'Read back the corrected choice')
  }
  await saved(guest ? 1 : 0)
  if (guest) await press(button(/^yes/i))
  else await say('yes')
  await capture('feedback')
  if (!guest) await say('yes') // Replay must not grade a second answer.
  const id = await saved(1)
  const csv = await page.request.get(url + '/api/learners/' + id + '/answers.csv')
  assert.ok(csv.ok())
  const rows = (await csv.text()).trim().split(/\r?\n/)
  assert.equal(rows.length, 2)
  assert.ok(rows[1].includes(',' + choice + ','), 'C must be the recorded answer')
  assert.deepEqual(await page.evaluate(() => window.mediaAttempts), [])
  assert.deepEqual(errors, [])
  assert.equal(connections, guest ? 1 : 2)
  console.log('PASS ' + width + 'px ' + (guest ? 'guest touch practice, no extra record' : 'keyboard, silence, correction, reconnect and one saved answer'))
  await page.close()
}

if (out) await mkdir(out, { recursive: true })
const fixture = spawn(process.env.V2L_PYTHON || 'python', ['-B', '-m', 'tests.guided_server'], {
  cwd: new URL('../', import.meta.url), stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true,
})
const output = createInterface({ input: fixture.stdout })
let browser
try {
  const [port] = await Promise.race([
    once(output, 'line', { signal: AbortSignal.timeout(20000) }),
    once(fixture, 'exit').then(() => { throw new Error('Fixture exited before startup') }),
  ])
  assert.match(port, /^\d+$/)
  const url = 'http://127.0.0.1:' + port
  browser = await chromium.launch({ channel: process.env.V2L_BROWSER || 'msedge', args: ['--mute-audio'] })
  await journey(browser, url, false)
  await journey(browser, url, true)
} finally {
  fixture.stdin.end()
  await browser?.close()
}
