import { expect, test } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * Pauses through the real recorder, loudness detector and endpointer.
 * Sound is a tone and transcripts are scripted, so this shows when the app
 * stops listening, not how well speech is recognised.
 */

test('"option" ... "B" with a 2.5 s pause is one command', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.transcripts([{ text: 'Option.' }, { text: 'Option B.' }])
  await learner.ready()
  await learner.tone()
  await expect(learner.status()).toContainText('Take your time')
  await page.waitForTimeout(1200)
  await learner.tone()
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  expect(learner.interpretCalls.map(call => call.text)).toEqual(['Option B.'])
})

test('speaking again while the app is checking replaces the early transcript', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.transcripts([{ text: 'Option B.', delay: 2500 }, { text: 'Option B, sorry, option C.' }])
  await learner.ready()
  await learner.tone()
  await expect(learner.status()).toContainText('Checking')
  await page.waitForTimeout(500)
  await learner.tone()
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  await page.waitForTimeout(2000)
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  expect(learner.interpretCalls).toHaveLength(1)
})

test('Stop Voice during the check ends listening and runs nothing', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.transcripts([{ text: 'Option B.', delay: 1500 }])
  await learner.ready()
  await learner.tone()
  await expect(learner.status()).toContainText('Checking')
  await page.getByRole('button', { name: /stop voice/i }).first().click()
  await page.waitForTimeout(2000)
  expect(learner.interpretCalls).toHaveLength(0)
  expect(await learner.liveMicrophones()).toBe(0)
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'false')
})

for (const extraTime of [false, true]) {
  test(`a finished command waits ${extraTime ? 'longer when the learner asks for more time' : 'no longer than needed'}`, async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    if (extraTime) {
      await page.locator('#btn-voice-calibrate').click()
      await page.locator('#extra-time').check()
      await page.keyboard.press('Escape')
    }
    await learner.transcripts([{ text: 'Option B.' }, { text: 'Option B, no, option C.' }])
    await learner.ready()
    await learner.tone()
    // Longer than the normal wait of about 1 s and shorter than the 2.5 s setting.
    await page.waitForTimeout(1700)
    expect(learner.interpretCalls).toHaveLength(extraTime ? 0 : 1)
    if (!extraTime) return
    await learner.tone()
    await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
    expect(learner.interpretCalls).toHaveLength(1)
  })
}
