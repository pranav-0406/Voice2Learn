import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

const note = (page: Page) => page.locator('.quiz-card__voice-note')

async function chooseAndSubmit(page: Page) {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('submit answer')
  await expect(note(page)).toContainText('Say yes to submit it, or no to change it')
  expect(learner.answerPosts).toHaveLength(0)
  return learner
}

test('the question before submitting names the chosen answer', async ({ page }) => {
  const learner = await chooseAndSubmit(page)
  const choice = ((await learner.option('B').locator('.quiz-choice-text').textContent()) ?? '').replace(/[.\s]+$/, '')
  const asked = (await learner.spoken()).at(-1)
  expect(asked).toContain(`option B: ${choice}`)
  await learner.say('yes')
  await expect(page.locator('.quiz-feedback-card')).toBeVisible()
  expect(await learner.attempts()).toBe(1)
})

for (const reply of ['submit answer', 'okay', 'what time is the bus', 'yes but wait', 'submit']) {
  test(`"${reply}" does not count as yes`, async ({ page }) => {
    const learner = await chooseAndSubmit(page)
    await learner.say(reply)
    await page.waitForTimeout(300)
    expect(learner.answerPosts).toHaveLength(0)
    await expect(page.locator('#btn-quiz-change-answer')).toBeVisible()
  })
}

for (const reply of ['no', 'cancel', "don't submit my answer"]) {
  test(`"${reply}" does not submit, and a later "yes" does nothing`, async ({ page }) => {
    const learner = await chooseAndSubmit(page)
    await learner.say(reply)
    await expect(page.locator('#btn-quiz-change-answer')).toHaveCount(0)
    await expect(note(page)).not.toContainText('Say yes')
    await learner.say('yes')
    await page.waitForTimeout(300)
    expect(learner.answerPosts).toHaveLength(0)
    await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  })
}

test('a question about something else leaves the confirmation waiting', async ({ page }) => {
  const learner = await chooseAndSubmit(page)
  await learner.say('what is evaporation?')
  await expect.poll(async () => (await learner.spoken()).at(-1)).not.toContain('Say yes to submit')
  expect(learner.answerPosts).toHaveLength(0)
  await expect(note(page)).toContainText('Say yes to submit it')
  await learner.say('yes')
  await expect.poll(() => learner.attempts()).toBe(1)
})

test('choosing another option starts the confirmation again', async ({ page }) => {
  const learner = await chooseAndSubmit(page)
  await learner.say('option C')
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  await learner.say('yes')
  expect(learner.answerPosts).toHaveLength(0)
  await learner.say('submit answer')
  await learner.say('confirm')
  await expect(page.locator('.quiz-feedback-card')).toBeVisible()
  expect(learner.answerPosts).toHaveLength(1)
})

test('"yes" without a question submits nothing', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('yes')
  expect(learner.answerPosts).toHaveLength(0)
})

test('the confirmation also works by keyboard', async ({ page }) => {
  const learner = await chooseAndSubmit(page)
  await page.locator('#btn-quiz-change-answer').focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('#btn-quiz-change-answer')).toHaveCount(0)
  await page.getByRole('button', { name: 'Submit Answer' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('.quiz-feedback-card')).toBeVisible()
  expect(learner.answerPosts).toHaveLength(1)
})

for (const refusal of ['anything except option B', 'no option B', 'not option B']) {
  test(`"${refusal}" selects nothing through the whole app`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await learner.say(refusal)
    await expect(note(page)).toContainText('I did not choose anything')
    await expect(page.locator('[id^=quiz-option-][aria-pressed=true]')).toHaveCount(0)
    expect(learner.agentCalls).toHaveLength(0)
  })
}

test('"No, option C" corrects the answer through the whole app', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('No, option C.')
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
})

test('an unfinished answer is met with a question', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option')
  await expect(note(page)).toContainText('Which option?')
})
