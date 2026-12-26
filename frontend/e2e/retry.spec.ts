import { expect, test, type Page, type Route } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/** "Try again" by voice, typing and button. Failures are made by the test, on temporary data. */

const button = (page: Page) => page.getByRole('button', { name: 'Try again' })
const message = (page: Page) => page.locator('.voice-message')

/** Fails every matching GET while `down` is true, and counts all of them. */
async function breakLoad(page: Page, url: string | RegExp) {
  const load = { down: true, count: 0 }
  await page.route(url, async route => {
    if (route.request().method() !== 'GET') return route.fallback()
    load.count += 1
    if (load.down) return route.fulfill({ status: 500, json: { detail: 'down' } })
    return route.continue()
  })
  return load
}

const PAGES = [
  { path: '/quiz', url: '**/api/quiz/next**', ready: '#quiz-option-A' },
  { path: '/concept/math-ch01-c01', url: '**/concepts/math-ch01-c01/lesson', ready: '#btn-narration-play' },
  { path: '/dashboard', url: '**/api/subjects', ready: '#curriculum-explorer-section' },
]
for (const { path, url, ready } of PAGES) {
  test(`"try again" loads ${path} after two failures, with the microphone still on`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/progress')
    const load = await breakLoad(page, url)
    // Moves inside the app, so the microphone stays on.
    await page.evaluate(to => {
      window.history.pushState({ idx: 1 }, '', to)
      window.dispatchEvent(new PopStateEvent('popstate', { state: { idx: 1 } }))
    }, path)
    await expect(button(page)).toBeVisible()
    await learner.say('try again')
    await expect(button(page)).toBeVisible()
    await expect(message(page)).toContainText('Say “try again”')
    load.down = false
    await learner.say('Retry, please.')
    await expect(page.locator(ready)).toBeVisible()
    await expect(message(page)).toContainText(/loaded now|question is ready/)
    expect(await learner.liveMicrophones()).toBeLessThanOrEqual(1)
    await learner.ready()
  })
}

test('the progress page and the older lesson page retry in place', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  let down = true
  await page.route(/\/api\/(progress\/[^/]+|lessons\/.*)$/, route =>
    down ? route.fulfill({ status: 500, json: { detail: 'down' } }) : route.continue()
  )
  await learner.say('show my progress')
  await expect(button(page)).toBeVisible()
  down = false
  await learner.say('reload the page')
  await expect(page.locator('#progress-view')).toBeVisible()
})

test('a failed chapter list retries by voice, and never shows another subject\'s chapters', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/dashboard')
  await expect(page.locator('.chapter-card').first()).toBeVisible()
  const load = await breakLoad(page, '**/subjects/mathematics/terms/1')
  await page.locator('#tab-subject-mathematics').click()
  await expect(button(page)).toBeVisible()
  await expect(page.locator('.chapter-card')).toHaveCount(0)
  load.down = false
  await learner.say('try again')
  await expect(page.locator('.chapter-card').first()).toContainText('Numbers')
  await expect(button(page)).toHaveCount(0)
})

test('typing "try again" works, and a refusal or other words do nothing', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  const load = await breakLoad(page, '**/api/quiz/next**')
  await learner.say('start quiz')
  await expect(button(page)).toBeVisible()
  const before = load.count
  const input = page.getByLabel(/Or type/)
  for (const words of ["don't try again", 'do not retry', 'hello']) {
    await input.fill(words)
    await input.press('Enter')
    await expect(page.getByText('Nothing was loaded again.')).toBeVisible()
  }
  expect(load.count).toBe(before)
  load.down = false
  await input.fill('Try again.')
  await input.press('Enter')
  await expect(learner.option('A')).toBeVisible()
  expect(load.count).toBe(before + 1)
  // Focus is not lost with the button.
  await expect(page.locator('#main-content')).toBeFocused()
})

test('a spoken refusal does not retry', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  const load = await breakLoad(page, '**/api/quiz/next**')
  await learner.say('start quiz')
  await expect(button(page)).toBeVisible()
  const before = load.count
  await learner.say("don't try again")
  await learner.say('no, do not retry')
  await page.waitForTimeout(500)
  expect(load.count).toBe(before)
  await expect(button(page)).toBeVisible()
})

test('two presses and a spoken request together load once', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  const load = await breakLoad(page, '**/api/quiz/next**')
  await learner.say('start quiz')
  await expect(button(page)).toBeVisible()
  const before = load.count
  load.down = false
  await button(page).evaluate((element: HTMLElement) => {
    element.click()
    element.click()
    window.dispatchEvent(new CustomEvent('voice-command', { cancelable: true, detail: { action: 'TRY_AGAIN' } }))
  })
  await expect(learner.option('A')).toBeVisible()
  expect(load.count).toBe(before + 1)
})

test('"try again" on a working page does nothing, and leaves an answer waiting', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('submit answer')
  await learner.say('try again')
  await expect(message(page)).toContainText('I did nothing')
  await expect(page.locator('#btn-quiz-change-answer')).toBeVisible()
  expect(learner.answerPosts).toEqual([])
  // Something else was said since the choice was read, so the first "yes" reads it again.
  await learner.say('yes')
  await expect.poll(async () => (await learner.spoken()).at(-1)).toContain('You chose option B')
  await learner.ready()
  expect(learner.answerPosts).toEqual([])
  await learner.say('yes')
  await expect.poll(() => learner.attempts()).toBe(1)
})

test('a failed answer is never sent again by "try again"', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  // The server is down for the answer and for the check that follows it.
  const down = (route: Route) => route.fulfill({ status: 503, json: { detail: 'down' } })
  await page.route('**/api/quiz/answer', down)
  await page.route('**/api/quiz/attempts/**', down)
  await learner.say('option B')
  await learner.say('submit answer')
  await learner.say('yes')
  await expect(page.getByRole('heading', { name: /whether your answer was saved/ })).toBeVisible()
  await page.unroute('**/api/quiz/answer')
  await page.unroute('**/api/quiz/attempts/**')
  await learner.say('try again')
  await expect(message(page)).toContainText('Your answer was not saved')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  // The question is no longer being asked, so "yes" sends nothing.
  await learner.say('yes')
  await expect(message(page)).toContainText('nothing was changed or submitted')
  expect(learner.answerPosts).toHaveLength(1)
  expect(await learner.attempts()).toBe(0)
})

test('a late result after leaving the page changes nothing', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  let slow = false
  await page.route('**/api/quiz/next**', async route => {
    if (slow) await new Promise(resolve => setTimeout(resolve, 1500))
    await route.fulfill({ status: 500, json: { detail: 'down' } }).catch(() => undefined)
  })
  await learner.say('start quiz')
  await expect(button(page)).toBeVisible()
  slow = true
  const late = page.waitForResponse('**/api/quiz/next**')
  await learner.say('try again')
  await page.locator('#nav-progress').click()
  await late
  await page.waitForTimeout(300)
  await expect(page.locator('#progress-view')).toBeVisible()
  await expect(button(page)).toHaveCount(0)
  await expect(message(page)).not.toContainText('try again')
})

test('words that began on a failed page do not retry the page opened after it', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  await breakLoad(page, '**/api/quiz/next**')
  const subjects = await breakLoad(page, '**/api/subjects')
  await learner.say('start quiz')
  await expect(button(page)).toBeVisible()
  await learner.transcripts([{ text: 'try again', delay: 1200 }])
  await learner.ready()
  await learner.tone()
  await expect(learner.status()).toContainText('Checking')
  await page.locator('#nav-home').click()
  await expect(button(page)).toBeVisible()
  const before = subjects.count
  await page.waitForTimeout(800)
  expect(subjects.count).toBe(before)
})

test('signing out, or a session that ends during a retry, does not come back', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  let status = 500
  await page.route('**/api/quiz/next**', route => route.fulfill({ status, json: { detail: 'x' } }))
  await learner.say('start quiz')
  await learner.say('log out')
  await learner.say('try again')
  // Something else was said, so a later "yes" does not sign out.
  await learner.say('yes')
  await expect(button(page)).toBeVisible()
  status = 401
  await learner.say('try again')
  await expect(page.locator('#auth-session-note')).toBeVisible()
  await expect(page.locator('.global-voice')).toHaveCount(0)
  await expect.poll(() => learner.liveMicrophones()).toBe(0)
})

test('a retry does nothing after another tab has signed in as someone else', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  const load = await breakLoad(page, '**/concepts/sci-ch01-c01/lesson')
  await learner.say('science chapter 1')
  await expect(button(page)).toBeVisible()
  load.down = false
  const before = load.count
  await page.evaluate(() => {
    const learner = JSON.parse(localStorage.getItem('v2l-learner') ?? '{}')
    localStorage.setItem('v2l-learner', JSON.stringify({ ...learner, id: 'someone-else' }))
  })
  await learner.say('try again')
  await button(page).click()
  await expect(message(page)).toContainText('Someone else has signed in')
  expect(load.count).toBe(before)
})
