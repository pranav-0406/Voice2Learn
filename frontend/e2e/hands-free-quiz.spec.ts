import { expect, test } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

test('a spoken command runs once, even when it changes the page', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('show my progress')
  await expect(page).toHaveURL(/\/progress$/)
  await learner.say('open quiz')
  await expect(page).toHaveURL(/\/quiz$/)
  await learner.say('go back')
  await page.waitForTimeout(600)
  await expect(page).toHaveURL(/\/progress$/)
})

test('a request handled by the agent is sent once', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.setSpeechDuration(1500)
  await learner.say('take me to science chapter two')
  await expect(page).toHaveURL(/\/concept\/sci-ch02/)
  await page.waitForTimeout(800)
  expect(learner.agentCalls).toHaveLength(1)
})

test('the interpreter is told which screen the learner is on now', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('open quiz')
  await expect(learner.option('A')).toBeVisible()
  await learner.say('option A')
  expect(learner.interpretCalls.at(-1)?.context).toMatchObject({
    active_quiz: true,
    screen: '/quiz',
  })
})

test('reading a question also reads its lettered options', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  const option = (await learner.option('B').locator('.quiz-choice-text').textContent()) ?? ''
  await learner.say('read question')
  const speech = (await learner.spoken()).join(' ')
  expect(speech).toMatch(/Option A\b/)
  expect(speech).toContain('Option B')
  expect(speech.toLowerCase()).toContain(option.toLowerCase().slice(0, 12))
})

test('speaking the text of an option selects it and keeps the learner in the quiz', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('open quiz')
  const answer = (await learner.option('B').locator('.quiz-choice-text').textContent()) ?? ''
  await learner.say(answer)
  await expect(page).toHaveURL(/\/quiz/)
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  expect(await learner.attempts()).toBe(0)
})

test('"don\'t submit my answer" does not submit', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option A')
  await expect(learner.option('A')).toHaveAttribute('aria-pressed', 'true')
  await learner.say("don't submit my answer")
  await page.waitForTimeout(500)
  expect(learner.answerPosts).toHaveLength(0)
  expect(await learner.attempts()).toBe(0)
})

test('"cancel" keeps the microphone on', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('cancel')
  await page.waitForTimeout(500)
  await expect(page.getByRole('button', { name: 'Stop voice control' })).toBeVisible()
})

test('a learner completes a question by voice and it is recorded once', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('open quiz')
  await learner.say('read question')
  await learner.say('option A')
  await expect(learner.option('A')).toHaveAttribute('aria-pressed', 'true')
  await learner.say('option C')
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  await learner.say('submit answer')
  expect(learner.answerPosts).toHaveLength(0)
  await learner.say('yes')
  await expect(page.locator('.quiz-feedback-card')).toBeVisible()
  await learner.say('submit answer')
  expect(learner.answerPosts).toHaveLength(1)
  expect(await learner.attempts()).toBe(1)
  await learner.say('next question')
  await expect(learner.option('A')).toBeVisible()
  await learner.say('show my progress')
  await expect(page).toHaveURL(/\/progress$/)
  expect(await learner.attempts()).toBe(1)
})

test('spoken replies never open a second microphone or upload speech twice', async ({ page }) => {
  let uploads = 0
  page.on('request', request => {
    if (request.url().endsWith('/voice/transcribe')) uploads += 1
  })
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  for (let turn = 1; turn <= 4; turn += 1) {
    await learner.say('read question')
    await page.waitForTimeout(900)
    expect(uploads, `uploads after utterance ${turn}`).toBe(turn)
    expect(await learner.liveMicrophones(), `microphones after utterance ${turn}`).toBeLessThanOrEqual(1)
  }
})

test('speech that matches no option is explained, not submitted or sent to the agent', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('purple elephants')
  await expect(page.locator('.quiz-card__voice-note')).toContainText('I heard: purple elephants')
  expect(learner.agentCalls).toHaveLength(0)
  expect(learner.answerPosts).toHaveLength(0)
  await learner.say('submit answer')
  await expect(page.locator('.quiz-card__voice-note')).toContainText('Choose an option first')
  expect(await learner.attempts()).toBe(0)
})

test('a learner can still leave the quiz by naming a subject', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('open mathematics')
  await expect(page).toHaveURL(/\/concept\/math-/)
  expect((await learner.spoken()).at(-1)).toContain('Mathematics')
})

test('the learner can stop the microphone and start it again', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option A')
  await page.getByRole('button', { name: 'Stop voice control' }).click()
  await expect.poll(() => learner.liveMicrophones()).toBe(0)
  await page.getByRole('button', { name: 'Start voice control' }).click()
  await learner.say('option B')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
})
