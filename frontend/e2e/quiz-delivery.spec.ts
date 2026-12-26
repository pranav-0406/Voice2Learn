import { expect, test, type Page, type Route } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * An answer can be saved although its reply never arrives, and two tabs can answer one question.
 * Real server and temporary database. New learners always see the balloon question first:
 * option A is right and option B is wrong.
 */
const RIGHT = 'Its particles spread out'
const WRONG = 'It has a fixed shape'
const ANSWER = '**/api/quiz/answer'
const SAVED = '**/api/quiz/attempts/**'

const headline = (page: Page) => page.locator('.quiz-feedback-card__headline')
const stats = (page: Page) => page.getByLabel('Current Quiz Session Progress')
const message = (page: Page) => page.locator('.voice-message')

/** The server saves the answer, and the reply is lost on the way back. */
const loseReply = async (route: Route) => {
  await route.fetch()
  await route.abort()
}

async function answerByVoice(learner: VoiceLearner, letter: 'A' | 'B') {
  await learner.say(`option ${letter}`)
  await learner.say('submit answer')
  await learner.say('yes')
}

for (const { letter, title, points } of [
  { letter: 'A', title: 'You got it right!', points: 15 },
  { letter: 'B', title: 'Good try — here is the concept:', points: 0 },
] as const) {
  test(`option ${letter}: the result is shown although the reply was lost`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await page.route(ANSWER, loseReply)
    await answerByVoice(learner, letter)
    await expect(headline(page)).toHaveText(title)
    await expect(stats(page)).toContainText(`${points} pts`)
    await expect(stats(page)).toContainText('1 answered')
    await expect.poll(async () => (await learner.spoken()).join('|')).toContain(points ? 'You earned 15 points' : 'Not quite.')
    expect(learner.answerPosts).toHaveLength(1)
    expect(await learner.attempts()).toBe(1)
    expect((await learner.progress()).points).toBe(points)
  })
}

test('"try again" looks up a saved answer that could not be checked, and never sends it again', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await page.route(ANSWER, loseReply)
  await page.route(SAVED, route => route.abort())
  await answerByVoice(learner, 'A')
  const failed = page.getByRole('heading', { name: /whether your answer was saved/ })
  await expect(failed).toBeVisible()
  await expect(headline(page)).toHaveCount(0)
  await learner.say('try again')
  await expect(failed).toBeVisible()

  await page.unroute(SAVED)
  await learner.say('try again')
  await expect(headline(page)).toHaveText('You got it right!')
  await expect(stats(page)).toContainText('15 pts')
  expect(learner.answerPosts).toHaveLength(1)
  expect((await learner.progress()).points).toBe(15)
})

test('an answer that never arrived is kept on screen, and is sent only when the learner says so', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await page.route(ANSWER, route => route.abort())
  await answerByVoice(learner, 'B')
  await expect(message(page)).toContainText('I cannot find your answer yet')
  await expect.poll(async () => (await learner.spoken()).join('|')).toContain('It may still arrive')
  expect((await learner.spoken()).join('|')).not.toContain('was not saved')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  await expect(headline(page)).toHaveCount(0)
  expect(await learner.attempts()).toBe(0)
  expect(learner.answerPosts).toHaveLength(1)

  // Nothing was recorded, so the learner may still change the answer.
  await page.unroute(ANSWER)
  await answerByVoice(learner, 'A')
  await expect(headline(page)).toHaveText('You got it right!')
  await expect(stats(page)).toContainText('15 pts')
  expect((await learner.spoken()).join('|')).toContain('The answer you sent before may still be the one that counts')
  expect(learner.answerPosts).toEqual([WRONG, RIGHT])
  expect(await learner.attempts()).toBe(1)
})

test('an answer that arrives late is counted once when the learner sends it again', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  let body = {}
  await page.route(ANSWER, async route => {
    body = route.request().postDataJSON()
    await route.abort()
  })
  await answerByVoice(learner, 'A')
  await expect(message(page)).toContainText('I cannot find your answer yet')
  await page.unroute(ANSWER)
  // The first request reaches the server only now.
  const late = await page.request.post(`${process.env.V2L_E2E_API}/api/quiz/answer`, {
    data: body,
    headers: { Authorization: `Bearer ${learner.token}` },
  })
  expect(late.ok()).toBeTruthy()
  await learner.say('submit answer')
  await learner.say('yes')
  await expect(headline(page)).toHaveText('You got it right!')
  await expect(stats(page)).toContainText('15 pts')
  await expect(stats(page)).toContainText('1 answered')
  expect(await learner.attempts()).toBe(1)
  expect((await learner.progress()).points).toBe(15)
})

for (const { first, second, wasRight, points } of [
  { first: 'A', second: 'B', wasRight: 'was right', points: 15 },
  { first: 'B', second: 'A', wasRight: 'was not right', points: 0 },
] as const) {
  test(`two tabs: ${first} then ${second} on one question reports the first answer as the first answer`, async ({ page, context }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await expect(learner.option('A')).toBeVisible()
    const otherTab = await context.newPage()
    await otherTab.goto('/quiz')
    await otherTab.locator(`#quiz-option-${first}`).click()
    await otherTab.getByRole('button', { name: 'Submit Answer' }).click()
    await expect(headline(otherTab)).toHaveText(first === 'A' ? 'You got it right!' : /Good try/)
    await page.bringToFront()

    await answerByVoice(learner, second)
    await expect(headline(page)).toHaveText('You already answered this question')
    const card = page.locator('.quiz-feedback-card')
    await expect(card).toContainText(`Your first answer, “${first === 'A' ? RIGHT : WRONG}”, ${wasRight}`)
    await expect(card).toContainText('was not counted')
    await expect(card).not.toContainText('You got it right!')
    await expect(card).not.toContainText('Good try')
    const spoken = (await learner.spoken()).join('|')
    expect(spoken).toContain('You already answered this question')
    expect(spoken).not.toContain('Correct! You earned')
    await expect(stats(page)).toContainText('0 pts')
    await expect(stats(page)).toContainText('0 answered')
    expect(await learner.attempts()).toBe(1)
    expect((await learner.progress()).points).toBe(points)

    // The next question is answered and counted as usual.
    await learner.say('next question')
    await expect(learner.option('A')).toBeVisible()
    await answerByVoice(learner, 'B')
    await expect(headline(page)).toHaveText(/You got it right!|Good try/)
    await expect(stats(page)).toContainText('1 answered')
    expect(await learner.attempts()).toBe(2)
  })
}

for (const leave of ['another page', 'sign-out'] as const) {
  test(`a late check does nothing after ${leave}`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await page.route(ANSWER, loseReply)
    let release = () => undefined as void
    const held = new Promise<void>(resolve => { release = resolve })
    await page.route(SAVED, async route => {
      const reply = await route.fetch()
      await held
      await route.fulfill({ response: reply }).catch(() => undefined)
    })
    const checking = page.waitForRequest(SAVED)
    await answerByVoice(learner, 'A')
    await checking
    await page.locator(leave === 'sign-out' ? '.logout-button' : '#nav-progress').click()
    const arrived = page.locator(leave === 'sign-out' ? '#auth-nickname' : '#progress-view')
    await expect(arrived).toBeVisible()
    const before = (await learner.spoken()).length
    release()
    await page.waitForTimeout(500)
    await expect(arrived).toBeVisible()
    await expect(headline(page)).toHaveCount(0)
    const after = (await learner.spoken()).slice(before).join('|')
    expect(after).not.toMatch(/Correct!|Not quite|saved/)
    expect(learner.answerPosts).toHaveLength(1)
    expect(await learner.attempts()).toBe(1)
  })
}

test('a reply that never comes is given up after 10 seconds and then looked up', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await page.route(ANSWER, async route => { await route.fetch() })
  await answerByVoice(learner, 'B')
  await expect(headline(page)).toHaveText(/Good try/, { timeout: 15_000 })
  expect(learner.answerPosts).toHaveLength(1)
  expect(await learner.attempts()).toBe(1)
})

test('with the keyboard only, focus stays on the page and both outcomes can be read at 320', async ({ page, context }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await page.route(ANSWER, route => route.abort())
  await learner.option('B').focus()
  await page.keyboard.press('Enter')
  await page.locator('#btn-quiz-submit-choice').focus()
  await page.keyboard.press('Enter')
  await expect(message(page)).toContainText('I cannot find your answer yet')
  await expect(message(page)).toBeInViewport({ ratio: 1 })
  await expect(page.locator('#main-content')).toBeFocused()
  if (process.env.V2L_SHOTS) {
    await page.waitForTimeout(600)
    await page.screenshot({ path: `${process.env.V2L_SHOTS}/not-saved-320.png` })
  }

  await page.unroute(ANSWER)
  const otherTab = await context.newPage()
  await otherTab.goto('/quiz')
  await otherTab.locator('#quiz-option-A').click()
  await otherTab.getByRole('button', { name: 'Submit Answer' }).click()
  await expect(headline(otherTab)).toHaveText('You got it right!')
  await page.bringToFront()
  await page.locator('#btn-quiz-submit-choice').focus()
  await page.keyboard.press('Enter')
  await expect(headline(page)).toHaveText('You already answered this question')
  await expect(page.locator('#btn-quiz-next-question')).toBeFocused()
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
  if (process.env.V2L_SHOTS) {
    await page.waitForTimeout(600)
    await headline(page).scrollIntoViewIfNeeded()
    await page.screenshot({ path: `${process.env.V2L_SHOTS}/already-answered-320.png` })
    await page.setViewportSize({ width: 1366, height: 768 })
    await page.screenshot({ path: `${process.env.V2L_SHOTS}/already-answered-desktop.png` })
  }
})

test('a slow save says that it is still sending, and cannot be cancelled', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  let release = () => undefined as void
  const held = new Promise<void>(resolve => { release = resolve })
  await page.route(ANSWER, async route => {
    const reply = await route.fetch()
    await held
    await route.fulfill({ response: reply }).catch(() => undefined)
  })
  await answerByVoice(learner, 'A')
  await expect.poll(async () => (await learner.spoken()).join('|')).toContain('I am still sending your answer')
  await learner.say('cancel')
  await expect.poll(async () => (await learner.spoken()).at(-1)).toContain('already been sent, so I cannot cancel it')
  expect((await learner.spoken()).join('|')).not.toContain('Cancelled')
  release()
  await expect(headline(page)).toHaveText('You got it right!')
  expect(learner.answerPosts).toHaveLength(1)
})

test('"try again" finds an answer that arrived after the first look', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  let body = {}
  await page.route(ANSWER, async route => {
    body = route.request().postDataJSON()
    await route.abort()
  })
  await answerByVoice(learner, 'A')
  await expect(message(page)).toContainText('I cannot find your answer yet')
  await learner.say('cancel')
  await expect.poll(async () => (await learner.spoken()).at(-1)).toContain('may already be saved')
  await page.request.post(`${process.env.V2L_E2E_API}/api/quiz/answer`, {
    data: body,
    headers: { Authorization: `Bearer ${learner.token}` },
  })
  await learner.say('try again')
  await expect(headline(page)).toHaveText('You got it right!')
  expect(learner.answerPosts).toHaveLength(1)
  expect(await learner.attempts()).toBe(1)
})

test('an answer that the server refused is reported as not saved', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await page.route(ANSWER, route => route.fulfill({ status: 500, json: { detail: 'broken' } }))
  await answerByVoice(learner, 'A')
  await expect(message(page)).toContainText('Your answer was not saved')
})

test('leaving while an answer is on its way still says that it was saved', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await page.route(ANSWER, async route => {
    const reply = await route.fetch()
    await new Promise(resolve => setTimeout(resolve, 1500))
    await route.fulfill({ response: reply }).catch(() => undefined)
  })
  await answerByVoice(learner, 'A')
  await page.locator('#nav-progress').click()
  await expect(page.locator('#progress-view')).toBeVisible()
  await expect(message(page)).toContainText('Your last answer was saved')
  await expect(headline(page)).toHaveCount(0)
})

test('"repeat that" after an answer repeats the result, not the question', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await answerByVoice(learner, 'A')
  await expect(headline(page)).toHaveText('You got it right!')
  const before = (await learner.spoken()).length
  await learner.say('repeat that')
  expect((await learner.spoken()).slice(before)).toEqual(['Correct! You earned 15 points.'])
})
