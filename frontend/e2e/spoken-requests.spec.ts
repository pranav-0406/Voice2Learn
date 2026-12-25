import { expect, test } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

test('one option, or all of them, can be read without choosing any', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  const words = (await learner.option('C').locator('.quiz-choice-text').textContent()) ?? ''

  await learner.say('what was the third option?')
  const one = (await learner.spoken()).at(-1) ?? ''
  expect(one).toContain('Option C')
  expect(one).toContain(words)
  expect(one).not.toContain('Option A')

  await learner.say('read the options again')
  const all = (await learner.spoken()).at(-1) ?? ''
  expect(all).toMatch(/^Option A/)
  expect(all).toContain('Option B')

  await expect(page.locator('[id^="quiz-option-"][aria-pressed="true"]')).toHaveCount(0)
  expect(await learner.attempts()).toBe(0)
})

test('asking what submit means sends nothing and keeps the choice', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option A')
  await learner.say('can you tell me what submit means?')
  expect((await learner.spoken()).at(-1)).toMatch(/until then\s+nothing is sent/i)
  await expect(learner.option('A')).toHaveAttribute('aria-pressed', 'true')
  expect(learner.answerPosts).toHaveLength(0)
  expect(learner.agentCalls).toHaveLength(0)
})

test('a corrected subject opens only the last one', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('go to science, no, maths')
  await expect(page).toHaveURL(/\/concept\/math/)
})

test('a request that is not built yet says so and changes nothing', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  const address = page.url()
  await learner.say('scroll down')
  expect((await learner.spoken()).at(-1)).toContain('cannot do it yet')
  expect(page.url()).toBe(address)
  expect(learner.agentCalls).toHaveLength(0)
})
