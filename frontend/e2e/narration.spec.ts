import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

const LESSON = '/concept/sci-ch02-c01'
const label = (page: Page) => page.locator('.narration-bar__label')
const main = (page: Page) => page.locator('#btn-narration-play')

async function open(page: Page, speechMs = 60) {
  const learner = new VoiceLearner(page)
  await learner.start(LESSON)
  await expect(main(page)).toBeVisible()
  await learner.setSpeechDuration(speechMs)
  return learner
}

test('a lesson is read by voice, with a gap for the learner after each part', async ({ page }) => {
  const learner = await open(page)
  await learner.say('read lesson')
  await expect(label(page)).toHaveText(/^Part 2 of \d+ is next\. Listening to you$/)

  await learner.say('pause')
  await expect(label(page)).toHaveText(/^Paused\. Part 2/)
  await expect(main(page)).toHaveText('Continue')
  const held = (await learner.spoken()).length
  await page.waitForTimeout(3500)
  expect((await learner.spoken()).length).toBe(held)

  await learner.say('continue reading')
  await expect(label(page)).toHaveText(/^Part 3 of \d+ is next/, { timeout: 10_000 })
  await learner.say('stop reading')
  await expect(main(page)).toHaveText('Listen')
  await page.waitForTimeout(3500)
  await expect(main(page)).toHaveText('Listen')
})

test('without a word from the learner, the reading goes on by itself to the end', async ({ page }) => {
  test.setTimeout(90_000)
  const learner = await open(page)
  const started = Date.now()
  await learner.say('read lesson')
  await expect(label(page)).toHaveText(/ of \d+/)
  const parts = Number((await label(page).textContent())?.match(/of (\d+)/)?.[1])
  await expect(main(page)).toHaveText('Listen again', { timeout: 60_000 })
  // About three seconds for each part. The limit for noisy rooms is much longer.
  expect(Date.now() - started).toBeLessThan(parts * 6000)
  const said = await learner.spoken()
  expect(new Set(said).size).toBe(said.length)
})

test('sentences and paragraphs can be read again, left out or gone back to', async ({ page }) => {
  const learner = await open(page)
  await learner.say('read lesson')
  await learner.ready()
  const summary = await learner.spoken()

  await learner.say('repeat the last sentence')
  await learner.ready()
  expect((await learner.spoken()).slice(summary.length)).toEqual([summary.at(-1)])

  await learner.say('skip this paragraph')
  await expect(label(page)).toHaveText(/^Part 3 of \d+ is next/)
  await learner.say('previous paragraph')
  await expect(label(page)).toHaveText(/^Part 2 of \d+ is next/)
  await learner.say('previous paragraph')
  expect((await learner.spoken()).at(-1)).toBe('This is the first paragraph.')
})

test('another request pauses the reading, and scrolling does not', async ({ page }) => {
  const learner = await open(page)
  await learner.say('read lesson')
  await learner.say('scroll down')
  await expect(label(page)).not.toHaveText(/^Paused/)
  await learner.say('what is a magnet made of?')
  await expect(label(page)).toHaveText(/^Paused/)
})

test("the app's own words, heard back, do nothing", async ({ page }) => {
  const learner = await open(page)
  await learner.say('read lesson')
  await learner.ready()
  const echo = (await learner.spoken()).at(-1) ?? ''
  await learner.say(echo)
  expect(learner.agentCalls).toHaveLength(0)
  await expect(label(page)).not.toHaveText(/^Paused/)
})

test('speed changes are heard, kept, and have limits', async ({ page }) => {
  const learner = await open(page)
  await learner.say('speak slower')
  await learner.say('speak slower')
  await learner.say('speak slower')
  expect((await learner.spoken()).at(-1)).toContain('slowest')
  expect(await page.evaluate(() => localStorage.getItem('v2l-speech-rate'))).toBe('0.65')
  await learner.say('normal speed')
  expect(await page.evaluate(() => localStorage.getItem('v2l-speech-rate'))).toBe('0.95')
})

test('the buttons control the same reading, and focus stays on them', async ({ page }) => {
  await open(page, 1500)
  await main(page).focus()
  await page.keyboard.press('Enter')
  await expect(main(page)).toHaveText('Pause')
  await page.keyboard.press('Enter')
  await expect(main(page)).toHaveText('Continue')
  await expect(main(page)).toBeFocused()
  await page.getByRole('button', { name: 'Read the next part' }).click()
  await expect(label(page)).toHaveText(/^Part 2 of/)
  await page.locator('#btn-narration-stop').focus()
  await page.keyboard.press('Enter')
  await expect(main(page)).toHaveText('Listen')
  await expect(main(page)).toBeFocused()
})

test('leaving the lesson, or hiding the tab, ends the sound', async ({ page }) => {
  const learner = await open(page, 1200)
  await main(page).click()
  await expect(main(page)).toHaveText('Pause')
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { value: true, configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await expect(label(page)).toHaveText(/^Paused/)
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { value: false, configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await main(page).click()
  await expect(main(page)).toHaveText('Pause')
  await page.getByRole('link', { name: /progress/i }).first().click()
  await expect(main(page)).toHaveCount(0)
  const after = (await learner.spoken()).length
  await page.waitForTimeout(2000)
  expect((await learner.spoken()).length - after).toBeLessThanOrEqual(1)
})

test('a browser that cannot speak is reported, and the reading can be tried again', async ({ page }) => {
  await open(page)
  await page.evaluate(() => {
    window.speechSynthesis.speak = utterance => {
      setTimeout(() => utterance.onerror?.({ error: 'synthesis-failed' } as SpeechSynthesisErrorEvent), 10)
    }
  })
  await main(page).click()
  await expect(label(page)).toHaveText('Could not read aloud')
  await expect(main(page)).toHaveText('Try again')
  await expect(page.locator('.voice-status-text')).toHaveText(/^Listening/)
})

test('"wait" is not a yes to sending an answer', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  await learner.say('submit answer')
  await learner.say('wait wait')
  expect(learner.answerPosts).toHaveLength(0)
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
})

test('"repeat that" after an answer repeats the answer, and "explain this again" reads on', async ({ page }) => {
  const learner = await open(page)
  await learner.say('read lesson')
  await learner.say('explain this again')
  await expect(label(page)).toHaveText(/^Part 2 of \d+ is next/)
  await learner.say('what does submit mean?')
  const answer = (await learner.spoken()).at(-1)
  await learner.say('repeat that')
  expect((await learner.spoken()).at(-1)).toBe(answer)
  await learner.say('continue')
  await expect(label(page)).not.toHaveText(/^Paused/)
})

test('a voice that starts and never ends gives the microphone back', async ({ page }) => {
  await page.clock.install()
  const learner = new VoiceLearner(page)
  await learner.start(LESSON)
  await expect(main(page)).toBeVisible()
  await page.evaluate(() => {
    window.speechSynthesis.speak = utterance => {
      setTimeout(() => utterance.onstart?.(new Event('start') as SpeechSynthesisEvent), 0)
    }
  })
  const started = page.evaluate(
    () =>
      new Promise<void>(resolve =>
        window.addEventListener('tts-speaking-change', () => resolve(), { once: true })
      )
  )
  await main(page).click()
  // Without this the clock can jump before the voice starts, which is another failure.
  await started
  await page.clock.fastForward(120_000)
  await expect(label(page)).toHaveText('Could not read aloud')
  await expect(page.locator('.voice-status-text')).toHaveText(/^Listening/)
})

for (const refusal of ["no, don't submit it", "please don't submit it", "wait, don't submit"]) {
  test(`after "${refusal}", a later yes does not submit`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await learner.say('option B')
    await learner.say('submit answer')
    await learner.say(refusal)
    await learner.say('yes')
    expect(learner.answerPosts).toHaveLength(0)
  })
}

test('nothing false is said while an answer is on its way', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.say('option B')
  let release = () => undefined as void
  const held = new Promise<void>(resolve => (release = resolve))
  await page.route('**/api/quiz/answer', async route => {
    await held
    await route.continue()
  })
  await page.locator('#btn-quiz-submit-choice').click()
  await learner.say('option C')
  expect((await learner.spoken()).at(-1)).toContain('being sent')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  release()
  await expect(page.locator('[data-voice-target="explanation"]')).toBeVisible()
})
