import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/** Listening has to come back without a hand on the mouse, and every failure has to be heard. */

const MICROPHONE_FAILS = (failures: number) => {
  const open = navigator.mediaDevices.getUserMedia
  let left = failures
  const counter = window as unknown as { __opens: number }
  counter.__opens = 0
  navigator.mediaDevices.getUserMedia = async (...request) => {
    counter.__opens += 1
    if (left-- > 0) throw new DOMException('Could not start audio source', 'NotReadableError')
    return open(...request)
  }
}

/** The microphone is taken away, as when a headset is unplugged. */
const unplug = (page: Page) =>
  page.evaluate(() => {
    const { streams } = (window as unknown as { __v2l: { streams: MediaStream[] } }).__v2l
    const [track] = streams.at(-1)!.getTracks()
    track.stop()
    track.dispatchEvent(new Event('ended'))
  })

const said = async (learner: VoiceLearner) => (await learner.spoken()).join('|')

test('a microphone that comes back after three failed tries is used again', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.ready()
  await page.evaluate(MICROPHONE_FAILS, 3)
  await unplug(page)
  await expect.poll(() => said(learner)).toContain('The microphone stopped')
  await expect.poll(() => said(learner)).toContain('I am still trying')
  await expect(learner.status()).toHaveText(/^Listening/, { timeout: 15_000 })
  await learner.say('option B')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
})

test('a microphone that stays away is given up, and the reason is said', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.ready()
  await page.evaluate(MICROPHONE_FAILS, 1000)
  await unplug(page)
  await expect(page.getByRole('button', { name: 'Start voice control' })).toBeVisible({ timeout: 25_000 })
  await expect(page.locator('.voice-message')).toContainText(/microphone/i)
  const opens = () => page.evaluate(() => (window as unknown as { __opens: number }).__opens)
  const tried = await opens()
  expect(tried).toBeLessThanOrEqual(5)
  await page.waitForTimeout(2500)
  expect(await opens()).toBe(tried)
})

test('the same failure twice is said twice', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await learner.transcripts([{ status: 503 }, { status: 503 }, { text: 'Option B.' }])
  await learner.ready()
  const before = (await learner.spoken()).length
  await learner.tone()
  await expect.poll(async () => (await learner.spoken()).length).toBe(before + 1)
  await learner.ready()
  await learner.tone()
  await expect.poll(async () => (await learner.spoken()).length).toBe(before + 2)
  const [first, second] = (await learner.spoken()).slice(before)
  expect(second).toBe(first)
  await learner.ready()
  await learner.tone()
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
})
