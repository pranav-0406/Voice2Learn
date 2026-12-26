import { expect, test, type BrowserContext, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * From the sign-in button to signing out, by voice alone. What the recogniser heard is scripted,
 * and the sound is synthetic. Everything between the microphone and the page is the real code,
 * with the real server and a new database.
 */
const API = process.env.V2L_E2E_API
const message = (page: Page) => page.locator('.voice-message')
const alert = (page: Page) => page.getByRole('alert')
const voiceButton = (page: Page) => page.locator('#btn-auth-voice')

async function blockInternet(context: BrowserContext) {
  const attempts: string[] = []
  await context.route(
    url => !['127.0.0.1', 'localhost'].includes(url.hostname) && /^(http|ws)/.test(url.protocol),
    route => {
      attempts.push(route.request().url())
      return route.abort('internetdisconnected')
    }
  )
  return attempts
}

/** Counts every key, click and touch from now on. */
async function countTouches(page: Page) {
  await page.evaluate(() => {
    const seen: string[] = ((window as unknown as { __touches: string[] }).__touches = [])
    for (const type of ['pointerdown', 'mousedown', 'touchstart', 'click', 'keydown', 'wheel']) {
      window.addEventListener(type, event => event.isTrusted && seen.push(type), true)
    }
  })
  // The page is never loaded again on the way, or this list would be gone.
  return () => page.evaluate(() => (window as unknown as { __touches: string[] }).__touches)
}

test('a whole session needs no touch after the sign-in button', async ({ page, context }) => {
  test.setTimeout(150_000)
  const outside = await blockInternet(context)
  const learner = new VoiceLearner(page)
  await learner.signInWithVoice()
  await expect(page).toHaveURL(/\/dashboard$/)
  const touches = await countTouches(page)
  await learner.ready()
  await expect(message(page)).toContainText('Voice is on')
  expect((await learner.spoken()).at(-1)).toContain('Voice is on')

  await test.step('help, in short parts', async () => {
    await learner.say('help')
    await expect(message(page)).toContainText('To move around')
    await learner.say('help')
    await expect(message(page)).toContainText('To learn')
  })

  await test.step('subject, chapter and lesson', async () => {
    await learner.say('open science')
    await expect(page).toHaveURL(/\/concept\/sci-/)
    await learner.say('science chapter 2')
    await expect(page).toHaveURL(/\/concept\/sci-ch02/)
    await learner.say('scroll down')
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0)
    await learner.say('go to the top')
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0)
  })

  await test.step('reading aloud, with a pause', async () => {
    await learner.say('read lesson')
    const label = page.locator('.narration-bar__label')
    await expect(label).toContainText('is next')
    await learner.say('pause')
    await expect(label).toContainText('Paused')
    await learner.say('continue')
    await expect(label).not.toContainText('Paused')
    await expect(label).toContainText('is next')
    await learner.say('pause')
  })

  await test.step('a question that the lessons answer, and one that they do not', async () => {
    await learner.say('what is evaporation')
    expect((await learner.spoken()).at(-1)).toMatch(/evaporat/i)
    await learner.say('who won the cricket match')
    expect((await learner.spoken()).at(-1)).toMatch(/lesson/i)
  })

  await test.step('a quiz answer that is changed, confirmed and marked', async () => {
    await learner.say('start quiz')
    await expect(learner.option('A')).toBeVisible()
    await learner.say('read the options')
    await learner.say('option B')
    await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
    await learner.say('no, option C')
    await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
    await learner.say('submit answer')
    await expect(message(page)).toContainText('Say yes')
    expect(learner.answerPosts).toEqual([])
    await learner.say('yes')
    await expect(page.locator('.quiz-feedback-card')).toBeVisible()
    expect(learner.answerPosts).toHaveLength(1)
    await learner.say('next question')
    await expect(page.locator('.quiz-feedback-card')).toHaveCount(0)
    await expect(learner.option('A')).toBeVisible()
  })

  await test.step('a page that does not load, and its recovery', async () => {
    let failures = 0
    const progress = new RegExp(`/api/progress/${learner.learnerId}$`)
    await page.route(progress, route => (failures++, route.fulfill({ status: 500, json: { detail: 'Synthetic failure' } })))
    await learner.say('show my progress')
    await expect(page).toHaveURL(/\/progress$/)
    const retry = page.getByRole('button', { name: 'Try again' })
    await expect(retry).toBeVisible()
    expect(failures).toBeGreaterThan(0)
    await page.unroute(progress)
    await learner.say('try again')
    await expect(retry).toHaveCount(0)
    await expect(page.locator('#main-content')).toContainText(/progress/i)
  })

  await test.step('back to the lesson, and out', async () => {
    await learner.say('continue my lesson')
    await expect(page).toHaveURL(/\/concept\/sci-ch02/)
    await learner.say('log out')
    await expect(message(page)).toContainText('Do you want to sign out')
    expect(await touches()).toEqual([])
    await learner.say('yes')
    await expect(page.getByLabel('Student Nickname')).toHaveValue('')
  })

  expect(await touches()).toEqual([])
  expect(await learner.liveMicrophones()).toBe(0)
  expect(await learner.attempts()).toBe(1)
  expect(outside).toEqual([])
  expect(await (await page.request.get(`${API}/api/test/outside`)).json()).toEqual([])
})

test('the microphone is not used while the PIN is typed, or after a wrong PIN', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.fillSignIn('9999')
  await expect(page.locator('#auth-voice-help')).toContainText('This computer turns your voice into words')
  expect(await learner.microphoneRequests()).toBe(0)
  await voiceButton(page).click()
  await expect(alert(page)).toContainText('Incorrect nickname or PIN')
  expect(await learner.microphoneRequests()).toBe(0)

  // The wrong PIN does not leave a request behind for the next, ordinary sign-in.
  await page.getByLabel('4-Digit Secret PIN').fill('1234')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/dashboard$/)
  await expect(learner.status()).toHaveText('Voice control is off')
  expect(await learner.microphoneRequests()).toBe(0)
})

test('signing in without voice never asks for the microphone', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.fillSignIn()
  await page.locator('#btn-auth-submit').click()
  await expect(page).toHaveURL(/\/dashboard$/)
  await page.goto('/quiz')
  await expect(learner.option('A')).toBeVisible()
  await expect(learner.status()).toHaveText('Voice control is off')
  expect(await learner.microphoneRequests()).toBe(0)
})

test('voice does not come back by itself after a reload or after "stop listening"', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.signInWithVoice()
  await learner.say('stop listening')
  await expect(learner.status()).toHaveText('Voice control is off')
  await page.getByRole('link', { name: /progress/i }).first().click()
  await expect(page).toHaveURL(/\/progress$/)
  expect(await learner.liveMicrophones()).toBe(0)
  await expect(learner.status()).toHaveText('Voice control is off')

  // The session is still open, as it would be on a shared computer.
  await page.reload()
  await expect(page.locator('#main-content')).toContainText(/progress/i)
  await expect(learner.status()).toHaveText('Voice control is off')
  expect(await learner.microphoneRequests()).toBe(0)
})

test('a refused microphone is explained, and the learner stays signed in', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.fillSignIn()
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException('Denied', 'NotAllowedError')
    }
  })
  await voiceButton(page).click()
  await expect(page).toHaveURL(/\/dashboard$/)
  await expect(message(page)).toContainText('Microphone permission was denied')
  expect((await learner.spoken()).join(' ')).toContain('Microphone permission was denied')
  await expect(learner.status()).toHaveText('Voice control is off')
  expect((await learner.spoken()).join(' ')).not.toContain('Voice is on')
})

for (const [what, reply, said] of [
  ['is not installed', { status: 503, json: { detail: 'Speech recognition is not set up on this computer.' } }, 'not set up'],
  ['does not answer', null, 'cannot reach the speech service'],
] as const) {
  test(`a speech service that ${what} is explained before the microphone opens`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.fillSignIn()
    await page.route('**/api/voice/prepare', route => (reply ? route.fulfill(reply) : route.abort()))
    await voiceButton(page).click()
    await expect(page).toHaveURL(/\/dashboard$/)
    await expect(message(page)).toContainText(said)
    await expect(learner.status()).toHaveText('Voice control is off')
    expect(await learner.microphoneRequests()).toBe(0)
  })
}

test('the sign-in page says when voice is not ready, and notices when it is', async ({ page }) => {
  let speech: object | null = null
  await page.route('**/api/health', route => (speech ? route.fulfill({ json: { speech } }) : route.abort()))
  await page.goto('/')
  await page.getByLabel('Student Nickname').fill('synthetic')
  await page.getByLabel('4-Digit Secret PIN').fill('1234')
  await expect(page.locator('#auth-voice-help')).toContainText('I cannot reach Voice2Learn')
  await expect(voiceButton(page)).toBeDisabled()
  await expect(page.locator('#btn-auth-submit')).toBeEnabled()
  speech = { provider: 'local', state: 'available' }
  await expect(voiceButton(page)).toBeEnabled()
  speech = { provider: 'local', state: 'unavailable' }
  await page.reload()
  await expect(page.locator('#auth-voice-help')).toContainText('Voice is not set up on this computer')
  await expect(voiceButton(page)).toBeDisabled()
})

test('sending voice to a company is said before the learner agrees', async ({ page }) => {
  await page.route('**/api/health', route => route.fulfill({ json: { speech: { provider: 'groq', state: 'unknown' } } }))
  await page.goto('/')
  await expect(page.locator('#auth-voice-help')).toContainText('sent over the internet to groq')
  await expect(page.locator('#auth-voice-help')).not.toContainText('This computer turns')
})

test('an ended session closes the microphone, and signing in with voice goes back to the same page', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.signInWithVoice()
  await learner.say('open science')
  await expect(page).toHaveURL(/\/concept\/sci-/)
  const lesson = page.url()
  await page.evaluate(() => localStorage.setItem('voice2learn_auth_token', 'ended'))
  await learner.ready()
  await learner.tone()
  await expect(page.locator('#auth-session-note')).toBeVisible()
  expect(await learner.liveMicrophones()).toBe(0)

  await page.getByLabel('4-Digit Secret PIN').fill('1234')
  await voiceButton(page).click()
  await expect(page).toHaveURL(lesson)
  await learner.say('go home')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('signing out in one tab leaves no open microphone and no action in the other', async ({ page, context }) => {
  const learner = new VoiceLearner(page)
  await learner.signInWithVoice()
  await learner.ready()
  const other = await context.newPage()
  await other.goto('/dashboard')
  await other.getByRole('button', { name: /sign out|log out/i }).first().click()
  await expect(other.getByLabel('Student Nickname')).toBeVisible()
  await page.bringToFront()
  await expect(page.getByLabel('Student Nickname')).toBeVisible()
  expect(await learner.liveMicrophones()).toBe(0)
})

test('the app does not answer its own voice, and listens again by itself', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.ready()
  await learner.setSpeechDuration(3000)
  await learner.say('help')
  await expect(learner.status()).toHaveText(/speaking/i)
  const heard = learner.interpretCalls.length
  // The loudspeaker reaches the microphone while the help is read out.
  await learner.tone(1500)
  expect(await learner.liveMicrophones()).toBe(0)
  await learner.ready()
  await page.waitForTimeout(1500)
  expect(learner.interpretCalls).toHaveLength(heard)
  await learner.setSpeechDuration(100)
  await learner.say('show my progress')
  await expect(page).toHaveURL(/\/progress$/)
})
