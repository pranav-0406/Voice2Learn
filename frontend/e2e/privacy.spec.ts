import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

const API = process.env.V2L_E2E_API
const PIN = '4826'

/** Settings of this device, not of a learner. They may outlive a session. */
const DEVICE_KEYS = ['v2l-mic-threshold', 'v2l-high-contrast', 'v2l-speech-rate']

async function createLearner(page: Page, prefix: string) {
  const nickname = `${prefix}-${Math.random().toString(36).slice(2, 10)}`
  const response = await page.request.post(`${API}/api/auth/register`, { data: { nickname, pin: PIN } })
  const { student } = await response.json()
  return { nickname, id: student.id as string }
}

async function signIn(page: Page, nickname: string) {
  await page.getByLabel('Student Nickname').fill(nickname)
  await page.getByLabel('4-Digit Secret PIN').fill(PIN)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/dashboard$/)
}

const signOut = (page: Page) =>
  page.getByRole('button', { name: /sign out|log ?out/i }).first().click()

const storage = (page: Page) =>
  page.evaluate(() => ({ ...Object.fromEntries(Object.entries(localStorage)), ...Object.fromEntries(Object.entries(sessionStorage)) }))

const setPace = (page: Page, id: string) =>
  page.evaluate(
    learner => localStorage.setItem(`v2l-pace-${learner}`, JSON.stringify({ longestPauses: [2000, 2000], extraTime: true })),
    id
  )

test('the browser console never shows what a learner said, answered or is called', async ({ page }) => {
  const lines: string[] = []
  page.on('console', message => lines.push(message.text()))
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  await learner.say('submit answer')
  await learner.say('yes')
  await expect.poll(() => learner.attempts()).toBe(1)
  await learner.say('please take me to the zebra place')
  await expect.poll(() => learner.agentCalls.length).toBe(1)
  await page.waitForTimeout(500)

  const { nickname } = JSON.parse((await storage(page))['v2l-learner'])
  const all = lines.join('\n')
  for (const secret of ['option B', 'submit answer', 'zebra', 'SELECT_OPTION', learner.answerPosts[0], nickname, learner.token, learner.learnerId]) {
    expect(all.toLowerCase()).not.toContain(secret.toLowerCase())
  }
  // Timings are still there for a developer.
  expect(all).toContain('[voice] recording-start')
})

test('signing out leaves nothing about the learner except pause lengths under a random id', async ({ page }) => {
  const first = await createLearner(page, 'first')
  await page.goto('/')
  await signIn(page, first.nickname)
  await setPace(page, first.id)
  await page.goto('/quiz')
  await page.goto('/progress')
  await signOut(page)
  await expect(page.locator('#auth-pin')).toBeVisible()
  await expect(page.getByLabel('Student Nickname')).toHaveValue('')

  const left = await storage(page)
  const unexpected = Object.keys(left).filter(key => !DEVICE_KEYS.includes(key) && key !== `v2l-pace-${first.id}`)
  expect(unexpected).toEqual([])
  expect(JSON.stringify(left)).not.toContain(first.nickname)
  expect(JSON.stringify(left)).not.toContain(PIN)
})

test("a second learner on the same device does not get the first one's session, pace or page", async ({ page }) => {
  const first = await createLearner(page, 'first')
  const second = await createLearner(page, 'second')
  await page.goto('/')
  await signIn(page, first.nickname)
  await setPace(page, first.id)
  await page.goto('/progress')
  await signOut(page)
  await signIn(page, second.nickname)

  const now = await storage(page)
  expect(JSON.parse(now['v2l-learner']).id).toBe(second.id)
  expect(JSON.stringify(now)).not.toContain(first.nickname)
  await expect(page.locator('body')).not.toContainText(first.nickname)
  await page.getByRole('button', { name: /microphone sensitivity|mic sensitivity|sensitivity/i }).first().click()
  await expect(page.locator('#extra-time')).not.toBeChecked()
  await expect(page.locator('#btn-forget-pauses')).toHaveCount(0)
})

test('an expired session removes the token, and another learner can still sign in cleanly', async ({ page }) => {
  const first = await createLearner(page, 'first')
  const second = await createLearner(page, 'second')
  await page.goto('/')
  await signIn(page, first.nickname)
  await page.evaluate(() => localStorage.setItem('voice2learn_auth_token', 'expired'))
  await page.goto('/progress')
  await expect(page.locator('#auth-session-note')).toBeVisible()
  const expired = await storage(page)
  expect(expired['voice2learn_auth_token']).toBeUndefined()
  expect(expired['v2l-learner']).toBeUndefined()
  await signIn(page, second.nickname)
  expect(JSON.parse((await storage(page))['v2l-learner']).id).toBe(second.id)
  await expect(page.locator('body')).not.toContainText(first.nickname)
})

test('learned pauses can be forgotten without losing the extra-time choice', async ({ page }) => {
  const learner = await createLearner(page, 'pace')
  await page.goto('/')
  await signIn(page, learner.nickname)
  await setPace(page, learner.id)
  await page.getByRole('button', { name: /microphone sensitivity|mic sensitivity|sensitivity/i }).first().click()
  await page.locator('#btn-forget-pauses').click()
  await expect(page.locator('#btn-forget-pauses')).toHaveCount(0)
  await expect(page.locator('#extra-time')).toBeChecked()
  expect(JSON.parse((await storage(page))[`v2l-pace-${learner.id}`])).toEqual({ longestPauses: [], extraTime: true })
  // Reset Default is about the microphone, so it keeps the choice too.
  await page.getByRole('button', { name: 'Reset Default' }).click()
  await expect(page.locator('#extra-time')).toBeChecked()
})
