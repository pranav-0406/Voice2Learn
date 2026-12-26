import { expect, test, type BrowserContext } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/** Everything outside this computer is refused, and every attempt is written down. */
async function blockInternet(context: BrowserContext) {
  const attempts: string[] = []
  await context.route(
    url => !['127.0.0.1', 'localhost'].includes(url.hostname) && /^(http|ws)/.test(url.protocol),
    route => {
      attempts.push(route.request().url())
      return route.abort('internetdisconnected')
    }
  )
  return attempts
}

test('a whole session works, and asks for nothing outside this computer', async ({ page, context }) => {
  const attempts = await blockInternet(context)
  const learner = new VoiceLearner(page)
  const failures: string[] = []
  page.on('pageerror', error => failures.push(error.message))

  await learner.start('/dashboard')
  await expect(page.locator('#main-content')).not.toBeEmpty()
  await page.goto('/concept/math-ch01-c01')
  await expect(page.locator('h1').first()).toBeVisible()
  await page.goto('/quiz')
  await page.getByRole('button', { name: 'Start voice control' }).click()
  await learner.say('option B')
  await learner.say('submit answer')
  await expect(page.locator('#btn-quiz-change-answer')).toBeVisible()
  await learner.say('yes')
  await expect(page.locator('.quiz-feedback-card')).toBeVisible()
  await learner.say('please take me somewhere nice')
  await page.goto('/progress')
  await expect(page.locator('#main-content')).toContainText(/progress/i)
  await page.reload()
  await expect(page.locator('#main-content')).toContainText(/progress/i)
  expect(await learner.attempts()).toBe(1)

  expect(attempts).toEqual([])
  expect(failures).toEqual([])
})

test('the sign-in page works without internet', async ({ page, context }) => {
  const attempts = await blockInternet(context)
  const nickname = `synthetic-${Math.random().toString(36).slice(2, 10)}`
  await page.request.post(`${process.env.V2L_E2E_API}/api/auth/register`, { data: { nickname, pin: '4321' } })
  await page.goto('/')
  await page.getByLabel('Student Nickname').fill(nickname)
  await page.getByLabel('4-Digit Secret PIN').fill('4321')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/dashboard$/)
  expect(attempts).toEqual([])
})

const LOCAL = { name: 'Microsoft Zira', lang: 'en-US', localService: true }
const CLOUD = { name: 'Google UK English Female', lang: 'en-GB', localService: false }
const CLOUD_NATURAL = { name: 'Microsoft Neerja Online (Natural)', lang: 'en-IN', localService: false }

for (const [title, voices, expected] of [
  ['a voice on this computer is used even when cloud voices rank higher', [CLOUD, CLOUD_NATURAL, LOCAL], LOCAL.name],
  ['a cloud voice is never used, even when there is no other', [CLOUD, CLOUD_NATURAL], undefined],
] as const) {
  test(title, async ({ page }) => {
    await page.addInitScript(list => {
      const used: Array<string | undefined> = ((window as unknown as { __voices: unknown }).__voices = [])
      class Utterance {
        voice?: { name: string }
        constructor(readonly text: string) {}
      }
      Object.defineProperty(window, 'SpeechSynthesisUtterance', { value: Utterance })
      Object.defineProperty(window, 'speechSynthesis', {
        value: {
          getVoices: () => list,
          addEventListener: () => undefined,
          cancel: () => undefined,
          speak: (utterance: Utterance) => used.push(utterance.voice?.name),
        },
      })
    }, voices)
    await page.goto('/')
    const used = await page.evaluate(async () => {
      const { speakText } = await import(/* @vite-ignore */ `${location.origin}/src/speech.ts`)
      const spoken = speakText('I heard: option B.')
      return { spoken, voices: (window as unknown as { __voices: string[] }).__voices }
    })
    expect(used).toEqual({ spoken: Boolean(expected), voices: expected ? [expected] : [] })
  })
}
