import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * Synthetic speech -> real capture code -> local Whisper -> real app.
 * Opt-in because it needs the cached Whisper model and generated audio:
 *   node e2e/make-speech.mjs <folder>
 *   V2L_SPEECH_DIR=<folder> npx playwright test real-speech --workers 1
 */
const speechDir = process.env.V2L_SPEECH_DIR
const wav = (voice: string, name: string) =>
  readFileSync(path.join(speechDir ?? '', `${voice}-${name}.wav`)).toString('base64')

test.skip(!speechDir, 'Set V2L_SPEECH_DIR to run with real local speech recognition')
test.setTimeout(120_000)

for (const voice of ['David', 'Zira']) {
  test(`${voice}: opens a quiz, answers and moves on without touching the page`, async ({ page }) => {
    const learner = new VoiceLearner(page, 'real')
    await learner.start()
    await learner.sayWav(wav(voice, 'open-quiz'))
    await expect(page).toHaveURL(/\/quiz$/)
    await learner.sayWav(wav(voice, 'option-b'))
    await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
    await learner.sayWav(wav(voice, 'dont-submit'))
    expect(await learner.attempts()).toBe(0)
    await learner.sayWav(wav(voice, 'submit'))
    await expect(page.locator('#btn-quiz-change-answer')).toBeVisible()
    expect(await learner.attempts()).toBe(0)
    await learner.sayWav(wav(voice, 'yes'))
    await expect.poll(() => learner.attempts()).toBe(1)
    await learner.sayWav(wav(voice, 'next'))
    await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'false')
    expect(learner.answerPosts).toHaveLength(1)
  })

  test(`${voice}: a correction and a repetition keep their meaning`, async ({ page }) => {
    const learner = new VoiceLearner(page, 'real')
    await learner.start('/quiz')
    await learner.sayWav(wav(voice, 'correction'))
    await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
    await learner.sayWav(wav(voice, 'repetition'))
    await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
    expect(await learner.attempts()).toBe(0)
  })
}
