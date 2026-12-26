import { expect, test } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/** Hands-free navigation. Transcripts are scripted, and everything after them is real. */

const API = process.env.V2L_E2E_API
const last = async (learner: VoiceLearner) => (await learner.spoken()).at(-1) ?? ''

test('a learner goes from subjects to a chapter, on to the next one, and home', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  await learner.say('show subjects')
  await expect(page).toHaveURL(/\/dashboard$/)
  expect(await last(learner)).toContain('Social Science')

  await learner.say('show maths chapters')
  await expect(page).toHaveURL(/\/dashboard\?subject=mathematics$/)
  await expect(page.locator('#tab-subject-mathematics')).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('#curriculum-explorer-section')).toBeInViewport()

  await learner.say('chapter 2')
  await expect(page).toHaveURL(/\/concept\/math-ch02-c01$/)
  await learner.say('next chapter')
  await expect(page).toHaveURL(/\/concept\/math-ch03-c01$/)
  // The later chapters have only a full lesson on a new database.
  for (const lesson of ['maths-geometry', 'maths-statistics', 'maths-information-processing']) {
    await learner.say('next chapter')
    await expect(page).toHaveURL(new RegExp(`/lesson/${lesson}$`))
  }
  await learner.say('next chapter')
  await expect.poll(() => last(learner)).toContain('no next chapter with a lesson in Mathematics')
  await learner.say('home')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('"next idea" adds one page, so one "go back" returns', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/concept/math-ch01-c01')
  await expect(page.locator('#btn-narration-play')).toBeVisible()
  await learner.say('next idea')
  await expect(page).toHaveURL(/math-ch01-c02$/)
  await expect(page.locator('#btn-narration-play')).toBeVisible()
  await learner.say('go back')
  await expect(page).toHaveURL(/math-ch01-c01$/)
})

test('"go back" on the first page opens the dashboard and stays in the app', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  await learner.say('back')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('"open social science lesson" opens Social Science, and is announced', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('open social science lesson')
  await expect(page).toHaveURL(/\/concept\/soc-ch01-c01$/)
  await expect.poll(() => last(learner)).toContain('Social Science')
})

test('"repeat" says the last message again, and "repeat point" reads a point', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('repeat')
  expect(await last(learner)).toContain('nothing to repeat')
  await learner.say('chapter 2')
  const question = await last(learner)
  expect(question).toContain('Which subject')
  await learner.say('repeat that')
  expect((await learner.spoken()).filter(text => text === question)).toHaveLength(2)

  await learner.say('science chapter 2')
  await expect(page.locator('#btn-narration-play')).toBeVisible()
  const lesson = await (await page.request.get(`${API}/api/curriculum/concepts/sci-ch02-c01/lesson`)).json()
  const before = (await learner.spoken()).length
  await learner.say('repeat point')
  // The point is read one sentence at a time.
  await expect.poll(async () => (await learner.spoken()).slice(before).join(' ')).toBe(lesson.key_points[0])
})

test('a command that this page cannot do says so', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('next chapter')
  expect(await last(learner)).toContain('does not work on this screen')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('two places in one request are asked about, and nothing opens', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('open maths or english')
  await expect.poll(() => last(learner)).toContain('both Mathematics and English')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('signing out by voice needs a clear yes', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('log out')
  expect(await last(learner)).toContain('Do you want to sign out')
  await expect(learner.status()).toContainText('Sign out?')
  await learner.say('no')
  expect(await last(learner)).toContain('still signed in')

  // Something else in between puts the question aside.
  await learner.say('log out')
  await learner.say('show my progress')
  await expect(page).toHaveURL(/\/progress$/)
  await learner.say('yes')
  await expect(page.locator('#progress-view')).toBeVisible()

  await learner.say('sign out')
  await learner.say('yes')
  await expect(page.locator('#auth-nickname')).toBeVisible()
  expect(await page.evaluate(() => localStorage.getItem('voice2learn_auth_token'))).toBeNull()
  await expect.poll(() => learner.liveMicrophones()).toBe(0)
})

test('"yes" to signing out never submits the quiz answer that was waiting', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('submit answer')
  await learner.say('log out')
  await learner.say('yes')
  await expect(page.locator('#auth-nickname')).toBeVisible()
  expect(learner.answerPosts).toEqual([])
  expect(await learner.attempts()).toBe(0)
})

test('"go back" after "say yes to submit" keeps the question and submits nothing', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('submit answer')
  await learner.say('go back')
  await expect(page).toHaveURL(/\/quiz$/)
  expect(await last(learner)).toContain('Not submitted')
  await learner.say('yes')
  expect(learner.answerPosts).toEqual([])
})

test('leaving the quiz for a chapter by voice records no answer', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz?subject=mathematics')
  await learner.say('option A')
  await learner.say('next question')
  expect(await last(learner)).toContain('Answer this question first')
  await learner.say('chapter 2')
  await expect(page).toHaveURL(/\/concept\/math-ch02-c01$/)
  expect(await learner.attempts()).toBe(0)
})

test('a slow lesson does not replace or overwrite the one opened after it', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  const saved: string[] = []
  page.on('request', request => {
    if (request.url().endsWith('/progress/position')) saved.push(request.postDataJSON().concept_id)
  })
  let release = () => {}
  const held = new Promise<void>(resolve => (release = resolve))
  await page.route('**/concepts/sci-ch01-c01/lesson', async route => {
    await held
    await route.continue().catch(() => undefined)
  })
  await page.locator('#subject-item-science').click()
  await expect(page).toHaveURL(/sci-ch01-c01$/)
  const slow = page.waitForResponse('**/concepts/sci-ch01-c01/lesson')
  await learner.say('maths chapter 2')
  await expect(page).toHaveURL(/math-ch02-c01$/)
  release()
  await slow
  await page.waitForTimeout(400)
  await expect(page.locator('.concept-viewer__topbar-meta')).toContainText('Mathematics')
  expect(saved).toEqual(['math-ch02-c01'])
})

test('a session that ends during "open lesson" keeps the page to return to', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  await page.route('**/position**', route => route.fulfill({ status: 401, json: { detail: 'ended' } }))
  await learner.say('open lesson')
  await expect(page.locator('#auth-session-note')).toBeVisible()
  await expect(page).toHaveURL(/\/progress$/)
})

test('a late reply to an old session does not end the new one', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  let release = () => {}
  const held = new Promise<void>(resolve => { release = resolve })
  await page.route('**/api/progress/*', async route => {
    await held
    await route.fulfill({ status: 401, json: { detail: 'ended' } }).catch(() => undefined)
  })
  const late = page.waitForResponse(response => response.status() === 401)
  await page.locator('#nav-progress').click()
  await page.evaluate(() => localStorage.setItem('voice2learn_auth_token', 'newer-session'))
  release()
  await late
  await page.waitForTimeout(300)
  expect(await page.evaluate(() => localStorage.getItem('voice2learn_auth_token'))).toBe('newer-session')
  await expect(page.locator('#auth-session-note')).toHaveCount(0)
})

test('typed commands run without a microphone', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/voice')
  await page.getByRole('button', { name: 'Stop voice control' }).click()
  await page.locator('#question-input').fill('science chapter 2')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/concept\/sci-ch02-c01$/)
})

test('a bare "next" on a lesson opens the next idea', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/concept/math-ch01-c01')
  await expect(page.locator('#btn-narration-play')).toBeVisible()
  await learner.say('Next.')
  await expect(page).toHaveURL(/math-ch01-c02$/)
})

test('"next question" recovers after a question fails to load', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await page.route('**/api/quiz/next**', route => route.fulfill({ status: 500, json: { detail: 'down' } }))
  await learner.start('/quiz')
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
  await page.unroute('**/api/quiz/next**')
  await learner.say('next question')
  await expect(learner.option('A')).toBeVisible()
})
