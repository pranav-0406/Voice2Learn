import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * The order of options comes from the real server here, so it differs from learner to learner.
 * What is shown, what is heard, what is chosen and what is graded must be the same option.
 */
const RIGHT = 'Its particles spread out'
const QUIZ = '/quiz?subject=science'

const shownOptions = (page: Page) => page.locator('.quiz-choice-text').allTextContents()
const message = (page: Page) => page.locator('.voice-message')
const rightAt = (index: number) => ({
  options: 'served' as const,
  accept: (shown: string[]) => shown[index] === RIGHT,
})

for (const [index, letter, place] of [
  [0, 'A', 'first'],
  [1, 'B', 'second'],
  [2, 'C', 'third'],
] as const) {
  test(`the right answer at ${letter} is read, chosen, graded and saved as that option`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start(QUIZ, rightAt(index))
    const shown = await shownOptions(page)
    expect(shown[index]).toBe(RIGHT)

    await learner.say('read question')
    const reading = (await learner.spoken()).join(' ')
    shown.forEach((option, at) => expect(reading).toContain(`Option ${'ABC'[at]}: ${option}.`))

    const wrong = (index + 1) % 3
    await learner.say(`option ${'ABC'[wrong]}`)
    await expect(message(page)).toContainText(`Option ${'ABC'[wrong]} selected: ${shown[wrong]}`)
    await learner.say(`the ${place} one`)
    await expect(message(page)).toContainText(`Option ${letter} selected: ${RIGHT}`)
    await expect(page.locator(`#quiz-option-${letter}`)).toHaveAttribute('aria-pressed', 'true')

    await learner.say('submit answer')
    await expect(message(page)).toContainText(`You chose option ${letter}: ${RIGHT}`)
    await learner.say('yes')
    await expect(page.locator('.quiz-feedback-card__headline')).toHaveText('You got it right!')
    expect(learner.answerPosts).toEqual([RIGHT])
    expect((await learner.progress()).points).toBe(15)
  })
}

test('the order is the same after a reload and in a second tab', async ({ page, context }) => {
  const learner = new VoiceLearner(page)
  await learner.start(QUIZ, rightAt(1))
  const shown = await shownOptions(page)

  await page.reload()
  await expect(page.locator('.quiz-choice-text')).toHaveText(shown)
  const second = await context.newPage()
  await second.goto(QUIZ)
  await expect(second.locator('.quiz-choice-text')).toHaveText(shown)

  await second.locator('#quiz-option-B').click()
  await second.locator('#btn-quiz-submit-choice').click()
  await expect(second.locator('.quiz-feedback-card__headline')).toHaveText('You got it right!')
  // The first tab is now out of date. Its answer is not graded against anything else.
  await page.locator('#quiz-option-A').click()
  await page.locator('#btn-quiz-submit-choice').click()
  await expect(page.locator('.quiz-feedback-card__headline')).toHaveText('You already answered this question')
  await expect(page.locator('.quiz-feedback-card')).toContainText(RIGHT)
  expect(await learner.attempts()).toBe(1)
})

test('an answer whose reply is lost keeps its meaning after a reload', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start(QUIZ, rightAt(2))
  await page.route('**/api/quiz/answer', async route => {
    await route.fetch()
    await route.abort()
  })
  await learner.say('option C')
  await learner.say('submit answer')
  await learner.say('yes')
  await expect(page.locator('.quiz-feedback-card__headline')).toHaveText('You got it right!')
  await page.reload()
  await expect(page.locator('.quiz-card__prompt')).not.toHaveText('Why can a gas fill a balloon?')
  expect(await learner.attempts()).toBe(1)
})

test('an option that is no longer on the question is refused, and the question is shown again', async ({ page }) => {
  const learner = new VoiceLearner(page)
  let changed = false
  await page.route('**/api/quiz/next**', async route => {
    const response = await route.fetch()
    const body = await response.json()
    if (!changed) body.question.choices[1] = 'Its particles are painted blue'
    changed = true
    await route.fulfill({ response, json: body })
  })
  await learner.start(QUIZ, { options: 'served' })
  // React runs effects twice in development, so the second load may already be on screen.
  if (!(await shownOptions(page)).includes('Its particles are painted blue')) {
    changed = false
    await page.reload()
  }
  await page.getByText('Its particles are painted blue').click()
  await page.locator('#btn-quiz-submit-choice').click()
  await expect(message(page)).toContainText('This question has changed, so your answer was not counted.')
  await expect(page.locator('.quiz-choice-text')).toHaveCount(3)
  await expect(page.getByText('Its particles are painted blue')).toHaveCount(0)
  expect(await learner.attempts()).toBe(0)
})

test('"not that one" keeps the earlier choice and says so', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start(QUIZ, { options: 'served' })
  await learner.say('option B')
  await learner.say('wait, not that one')
  await expect(message(page)).toContainText('Option B is still chosen, and nothing was submitted.')
  await learner.say('anything except option C')
  await expect(page.locator('#quiz-option-B')).toHaveAttribute('aria-pressed', 'true')
  expect(learner.answerPosts).toHaveLength(0)
})
