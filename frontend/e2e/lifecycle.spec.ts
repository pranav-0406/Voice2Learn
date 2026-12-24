import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * Interruptions at awkward moments. Each test delays a reply from the server and
 * changes something meanwhile. A late reply must not act on the new situation.
 * Transcripts are scripted and sounds are tones.
 */

async function startQuiz(page: Page) {
  const learner = new VoiceLearner(page)
  const problems: string[] = []
  page.on('pageerror', error => problems.push(error.message))
  await learner.start('/quiz')
  await expect(learner.option('A')).toBeVisible()
  return { learner, problems }
}

const narration = (page: Page, speaking: boolean) =>
  page.evaluate(
    value => window.dispatchEvent(new CustomEvent('tts-speaking-change', { detail: { speaking: value } })),
    speaking
  )

const checking = (learner: VoiceLearner) => expect(learner.status()).toContainText('Checking')

/** The microphone is listening again, exactly once. */
async function recovered(learner: VoiceLearner) {
  await expect(learner.status()).toHaveText(/^Listening/, { timeout: 15_000 })
  await expect.poll(() => learner.liveMicrophones()).toBe(1)
}

test('narration that starts during a transcription drops it', async ({ page }) => {
  const { learner, problems } = await startQuiz(page)
  await learner.transcripts([{ text: 'Option B.', delay: 1500 }])
  await learner.ready()
  await learner.tone()
  await checking(learner)
  await narration(page, true)
  await expect.poll(() => learner.liveMicrophones()).toBe(0)
  await page.waitForTimeout(1800)
  expect(learner.interpretCalls).toHaveLength(0)
  await narration(page, false)
  await recovered(learner)
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'false')
  expect(problems).toEqual([])
})

test('a tap made while speech is being checked is not overwritten', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await learner.transcripts([{ text: 'Option B.', delay: 1500 }])
  await learner.ready()
  await learner.tone()
  await checking(learner)
  await learner.option('C').click()
  await expect.poll(async () => (await learner.spoken()).join(' ')).toContain('The screen changed while you were speaking')
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  expect(learner.interpretCalls).toHaveLength(0)
  await recovered(learner)
})

for (const [stage, transcribeMs, interpretMs] of [
  ['transcribed', 1800, 0],
  ['interpreted', 0, 1800],
] as const) {
  test(`an answer is not applied to a new question that arrives while it is ${stage}`, async ({ page }) => {
    const { learner } = await startQuiz(page)
    await learner.transcripts([{ text: 'Option B.', delay: transcribeMs }])
    await page.route('**/api/voice/interpret', async route => {
      await new Promise(resolve => setTimeout(resolve, interpretMs))
      await route.continue().catch(() => undefined)
    })
    await learner.ready()
    const asked = interpretMs ? page.waitForRequest('**/api/voice/interpret') : null
    await learner.tone()
    await (asked ?? checking(learner))
    await page.locator('#tab-quiz-mathematics').click()
    await expect.poll(async () => (await learner.spoken()).join(' ')).toContain('The screen changed while you were speaking')
    for (const letter of ['A', 'B', 'C'] as const) {
      await expect(learner.option(letter)).toHaveAttribute('aria-pressed', 'false')
    }
    await recovered(learner)
  })
}

test('speech for the new question works straight away', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await learner.ready()
  await page.locator('#tab-quiz-mathematics').click()
  await expect(page.locator('#tab-quiz-mathematics')).toHaveAttribute('aria-selected', 'true')
  await expect(learner.option('B')).toBeVisible()
  await learner.say('option B')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
})

test('leaving the page during a check does nothing on the next page', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await learner.transcripts([{ text: 'Go back.', delay: 1500 }])
  await learner.ready()
  await learner.tone()
  await checking(learner)
  await page.locator('a[href="/progress"]').first().click()
  await expect(page).toHaveURL(/\/progress$/)
  await page.waitForTimeout(2200)
  await expect(page).toHaveURL(/\/progress$/)
  expect(learner.interpretCalls).toHaveLength(0)
  await recovered(learner)
})

test('signing out during a check closes the microphone and sends nothing more', async ({ page }) => {
  const { learner, problems } = await startQuiz(page)
  await learner.transcripts([{ text: 'Option B.', delay: 1500 }])
  await learner.ready()
  await learner.tone()
  await checking(learner)
  await page.getByRole('button', { name: /sign out|log ?out/i }).first().click()
  await expect(page.locator('#auth-pin')).toBeVisible()
  await page.waitForTimeout(2000)
  expect(learner.interpretCalls).toHaveLength(0)
  expect(learner.agentCalls).toHaveLength(0)
  expect(await learner.liveMicrophones()).toBe(0)
  expect(problems).toEqual([])
})

test('a slow assistant reply does not move a learner who has already changed page', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await page.route('**/api/agent/run', async route => {
    await new Promise(resolve => setTimeout(resolve, 1500))
    await route.fulfill({
      json: { status: 'completed', target_url: '/dashboard', final_message: 'Opening the dashboard.', steps: [] },
    }).catch(() => undefined)
  })
  await page.locator('a[href="/progress"]').first().click()
  await expect(page).toHaveURL(/\/progress$/)
  await learner.say('please take me somewhere nice')
  await expect.poll(() => learner.agentCalls.length).toBe(1)
  await page.locator('a[href="/quiz"]').first().click()
  await page.waitForTimeout(2000)
  await expect(page).toHaveURL(/\/quiz$/)
})

test('Stop and Start in quick succession leave one working microphone', async ({ page }) => {
  const { learner, problems } = await startQuiz(page)
  await learner.ready()
  const button = page.getByRole('button', { name: /(start|stop) voice control/i })
  for (let i = 0; i < 6; i++) await button.click()
  await recovered(learner)
  // Two clicks before the page has redrawn.
  await button.click()
  await expect.poll(() => learner.liveMicrophones()).toBe(0)
  await button.evaluate((element: HTMLElement) => {
    element.click()
    element.click()
  })
  await page.waitForTimeout(500)
  await recovered(learner)
  await learner.say('option B')
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  expect(problems).toEqual([])
})

test('a reply from before Stop does not disturb the new session', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await learner.transcripts([{ text: 'Option B.' }, { text: 'Option C.' }])
  let calls = 0
  await page.route('**/api/voice/interpret', async route => {
    if (calls++ === 0) await new Promise(resolve => setTimeout(resolve, 2500))
    await route.continue().catch(() => undefined)
  })
  await learner.ready()
  const asked = page.waitForRequest('**/api/voice/interpret')
  await learner.tone()
  await asked
  const button = page.getByRole('button', { name: /(start|stop) voice control/i })
  await button.click()
  await button.click()
  await learner.ready()
  await learner.tone()
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  await page.waitForTimeout(1500)
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  await recovered(learner)
})

test('several interruptions in a row still make one command', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await learner.transcripts([
    { text: 'Option.', delay: 700 }, { text: 'Option, option.', delay: 700 },
    { text: 'Option, option A.', delay: 700 }, { text: 'Option A, sorry, option C.' },
  ])
  await learner.ready()
  for (let i = 0; i < 3; i++) {
    await learner.tone()
    await checking(learner)
  }
  await learner.tone()
  await expect(learner.option('C')).toHaveAttribute('aria-pressed', 'true')
  expect(learner.interpretCalls.map(call => call.text)).toEqual(['Option A, sorry, option C.'])
})

test('a click while speech is checked does not restart the check', async ({ page }) => {
  const { learner } = await startQuiz(page)
  const calls = await learner.transcripts([{ text: 'Option B.', delay: 1200 }])
  await learner.ready()
  await learner.tone()
  await checking(learner)
  await learner.tone(40)
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  expect(calls()).toBe(1)
})

test('listening recovers after the speech service fails', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await learner.transcripts([{ status: 503 }, { text: 'Option B.' }])
  await learner.ready()
  // The message shows for about 200 ms, too short to poll for, so record every change.
  await learner.status().evaluate(element => {
    const seen: string[] = ((window as unknown as { __statuses: string[] }).__statuses = [])
    new MutationObserver(() => seen.push(element.textContent ?? '')).observe(element, {
      childList: true, characterData: true, subtree: true,
    })
  })
  await learner.tone()
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { __statuses: string[] }).__statuses.join('|')))
    .toContain('Retrying')
  await learner.ready()
  await learner.tone()
  await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')
  await recovered(learner)
})

test('two taps and a spoken yes record one attempt', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await page.route('**/api/quiz/answer', async route => {
    await new Promise(resolve => setTimeout(resolve, 800))
    await route.continue()
  })
  await learner.say('option B')
  await learner.say('submit answer')
  await expect(page.locator('#btn-quiz-change-answer')).toBeVisible()
  await page.locator('#btn-quiz-submit-choice').evaluate((button: HTMLElement) => {
    button.click()
    button.click()
    window.dispatchEvent(new CustomEvent('voice-command', { detail: { action: 'CONFIRM' } }))
  })
  await expect.poll(() => learner.attempts()).toBe(1)
  await page.waitForTimeout(1200)
  expect(learner.answerPosts).toHaveLength(1)
  expect(await learner.attempts()).toBe(1)
})

test('a slow result for the last question does not cover the new one', async ({ page }) => {
  const { learner } = await startQuiz(page)
  await page.route('**/api/quiz/answer', async route => {
    await new Promise(resolve => setTimeout(resolve, 1200))
    await route.continue().catch(() => undefined)
  })
  await learner.option('A').click()
  await page.locator('#btn-quiz-submit-choice').click()
  await page.locator('#tab-quiz-mathematics').click()
  await page.waitForTimeout(2000)
  await expect(learner.option('B')).toBeVisible()
  await expect(learner.option('B')).toBeEnabled()
})
