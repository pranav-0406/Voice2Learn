import path from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/** What a learner can read and reach at each screen size. Speech is mocked, layout is real. */

const SIZES = [
  { name: '320', width: 320, height: 640 },
  { name: '390', width: 390, height: 844 },
  { name: '768', width: 768, height: 1024 },
  { name: 'desktop', width: 1366, height: 768 },
  { name: 'wide', width: 1920, height: 1080 },
  // A page zoomed to 200% on a 1366 px laptop, and to 400% on a 1280 px one.
  { name: 'zoom-200', width: 683, height: 384 },
  { name: 'zoom-400', width: 320, height: 256 },
]
const LONG = 'This is a long reply that a learner must be able to read to the end. '.repeat(12)

const message = (page: Page) => page.locator('.voice-message')

/** Screenshots are written only when V2L_SHOTS names a folder. */
const shot = async (page: Page, name: string) => {
  if (!process.env.V2L_SHOTS) return
  // Pages fade in.
  await page.waitForTimeout(600)
  await page.screenshot({ path: path.join(process.env.V2L_SHOTS, `${name}.png`) })
}

/** Moves keyboard focus to every control and lists those that something else covers. */
const covered = (page: Page) =>
  page.evaluate(async () => {
    const problems: string[] = []
    const controls = document.querySelectorAll<HTMLElement>(
      'button:not(:disabled), a[href], input, select, textarea'
    )
    for (const control of controls) {
      if (!control.checkVisibility()) continue
      control.focus()
      await new Promise(requestAnimationFrame)
      const box = control.getBoundingClientRect()
      const name = control.id || control.getAttribute('aria-label') || control.textContent
      // Two points: a control may be hidden only at its lower edge.
      for (const share of [0.15, 0.85]) {
        const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height * share)
        if (!top || (top !== control && !control.contains(top) && !top.contains(control))) {
          problems.push(`${name} at ${share}: ${top ? top.className || top.tagName : 'off screen'}`)
        }
      }
    }
    return problems
  })

const sideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)

for (const { name, width, height } of SIZES) {
  test.describe(name, () => {
    test.use({ viewport: { width, height } })

    test('the quiz question, options and confirmation stay readable and reachable', async ({ page }) => {
      const learner = new VoiceLearner(page)
      await learner.start('/quiz')
      await learner.say('option B')
      await learner.say('submit answer')
      await learner.ready()
      await expect(message(page)).toContainText('Say yes to submit it')
      await expect(message(page)).toBeInViewport({ ratio: 1 })
      await shot(page, `quiz-confirm-${name}`)
      expect(await covered(page)).toEqual([])
      expect(await sideways(page)).toBeLessThanOrEqual(0)
      await learner.option('C').click()
      await expect(message(page)).toHaveText('')
      expect(learner.answerPosts).toEqual([])
    })

    test('the sign-out question can be read, and a long message can be read to its end', async ({ page }) => {
      const learner = new VoiceLearner(page)
      await learner.start('/progress')
      await learner.say('log out')
      await learner.ready()
      await expect(message(page)).toContainText('Say yes to sign out, or no to stay.')
      await expect(message(page)).toBeInViewport({ ratio: 1 })
      await shot(page, `sign-out-${name}`)

      await page.evaluate(
        text => window.dispatchEvent(new CustomEvent('voice-note', { detail: { text, speakIfListening: false } })),
        LONG
      )
      await expect(message(page)).toBeInViewport({ ratio: 1 })
      await shot(page, `long-message-${name}`)
      // The keyboard can scroll it, and the buttons beside it still work.
      await message(page).focus()
      await page.keyboard.press('End')
      await expect
        .poll(() => message(page).evaluate(e => e.scrollHeight - e.clientHeight - e.scrollTop))
        .toBeLessThan(2)
      expect(await covered(page)).toEqual([])
      expect(await sideways(page)).toBeLessThanOrEqual(0)
      await page.getByRole('button', { name: 'Stop voice control' }).click()
      await expect(learner.status()).toHaveText('Voice control is off')
    })

    test('nothing covers the controls of the lesson, dashboard and failed pages', async ({ page }) => {
      const learner = new VoiceLearner(page)
      await learner.start('/concept/math-ch01-c01')
      await expect(page.locator('#btn-narration-play')).toBeVisible()
      await shot(page, `lesson-${name}`)
      expect(await covered(page)).toEqual([])
      expect(await sideways(page)).toBeLessThanOrEqual(0)
      await learner.setSpeechDuration(60_000)
      await page.locator('#btn-narration-play').click()
      await expect(page.locator('#btn-narration-play')).toHaveText('Pause')
      await shot(page, `lesson-reading-${name}`)
      // The words stay words. Squeezed between buttons, they once became one letter on each line.
      expect((await learner.status().boundingBox())?.width).toBeGreaterThan(80)
      expect(await covered(page)).toEqual([])
      expect(await sideways(page)).toBeLessThanOrEqual(0)

      await page.goto('/dashboard')
      await expect(page.locator('.chapter-card').first()).toBeVisible()
      await shot(page, `dashboard-${name}`)
      expect(await covered(page)).toEqual([])
      expect(await sideways(page)).toBeLessThanOrEqual(0)

      await page.route('**/api/quiz/next**', route => route.fulfill({ status: 500, json: { detail: 'down' } }))
      await page.goto('/quiz')
      await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
      await expect(message(page)).toContainText('Say “try again”')
      await shot(page, `failed-${name}`)
      expect(await covered(page)).toEqual([])
      expect(await sideways(page)).toBeLessThanOrEqual(0)
    })
  })
}

test('on a desktop with text at twice the size, the voice bar keeps its words and leaves the page free', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  const learner = new VoiceLearner(page)
  await page.addInitScript(() => {
    document.addEventListener('DOMContentLoaded', () => { document.documentElement.style.fontSize = '32px' })
  })
  await learner.start('/concept/sci-ch03-c01')
  await learner.setSpeechDuration(60_000)
  await page.locator('#btn-narration-play').click()
  await expect(learner.status()).toHaveText(/^Speaking/)
  await shot(page, 'lesson-reading-desktop-large-text')
  expect((await learner.status().boundingBox())?.width).toBeGreaterThan(80)
  expect((await page.locator('.global-voice').boundingBox())?.height).toBeLessThan(768 / 3)
})

test.describe('320 with text at twice the size, and speech that fails', () => {
  test.use({ viewport: { width: 320, height: 640 } })

  test('submitting and signing out stay two separate, readable questions', async ({ page }) => {
    const learner = new VoiceLearner(page)
    await page.addInitScript(() => {
      window.speechSynthesis.speak = () => { throw new Error('no speech') }
      // What a browser's "very large" text setting does.
      document.addEventListener('DOMContentLoaded', () => { document.documentElement.style.fontSize = '32px' })
    })
    await learner.start('/quiz')
    await learner.say('option B')
    await learner.say('submit answer')
    await learner.ready()
    await expect(message(page)).toContainText('Say yes to submit it')
    await expect(message(page)).toBeInViewport({ ratio: 1 })
    await shot(page, 'quiz-confirm-large-text')
    expect(await covered(page)).toEqual([])
    expect(await sideways(page)).toBeLessThanOrEqual(0)

    // "No" to signing out leaves the learner in, and leaves the answer unsent.
    await learner.say('log out')
    await learner.ready()
    await expect(message(page)).toContainText('Do you want to sign out')
    await expect(message(page)).not.toContainText('submit')
    await shot(page, 'sign-out-large-text')
    await learner.say('no')
    await expect(message(page)).toContainText('still signed in')
    // This "yes" has no question to answer.
    await learner.say('yes')
    expect(learner.answerPosts).toEqual([])
    await expect(learner.option('B')).toHaveAttribute('aria-pressed', 'true')

    await learner.say('submit answer')
    await learner.say('log out')
    await learner.say('yes')
    await expect(page.locator('#auth-nickname')).toBeVisible()
    expect(learner.answerPosts).toEqual([])
    expect(await learner.attempts()).toBe(0)
  })
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('messages are shown when speech throws, and the microphone keeps working', async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await page.evaluate(() => {
      window.speechSynthesis.speak = () => { throw new Error('no speech') }
    })
    await learner.say('option B')
    await expect(message(page)).toContainText('Option B selected')
    await learner.say('submit answer')
    await expect(message(page)).toContainText('Say yes to submit it')
    await learner.say('log out')
    await expect(message(page)).toContainText('Do you want to sign out')
    await learner.say('no')
    await expect(message(page)).toContainText('still signed in')
    expect(learner.answerPosts).toEqual([])
  })

  test('speech that never starts does not leave the microphone closed', async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/progress')
    await page.evaluate(() => { window.speechSynthesis.speak = () => undefined })
    await learner.say('help')
    await expect(message(page)).toContainText('To move around, say')
    await learner.say('go home')
    await expect(page).toHaveURL(/\/dashboard$/)
  })

  test('a speech service error stays readable after listening starts again', async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/progress')
    await learner.transcripts([{ status: 503 }])
    await learner.ready()
    await learner.tone()
    await expect(message(page)).not.toHaveText('')
    await learner.ready()
    await expect(message(page)).not.toHaveText('')
  })

  test('a refused microphone says so, shows as off, and is asked for again only by a press', async ({ page }) => {
    await page.addInitScript(() => {
      const count = window as unknown as { asked: number }
      count.asked = 0
      window.addEventListener('DOMContentLoaded', () => {
        navigator.mediaDevices.getUserMedia = async () => {
          count.asked += 1
          throw new DOMException('no', 'NotAllowedError')
        }
      })
    })
    const learner = new VoiceLearner(page)
    await learner.start('/progress')
    await expect(message(page)).toContainText('Microphone permission was denied')
    await expect(learner.status()).toHaveText('Voice control is off')
    await page.waitForTimeout(1000)
    expect(await page.evaluate(() => (window as unknown as { asked: number }).asked)).toBe(1)
    await page.getByRole('button', { name: 'Start voice control' }).click()
    await expect.poll(() => page.evaluate(() => (window as unknown as { asked: number }).asked)).toBe(2)
  })

  test('only the message is a live region, and each message is announced once', async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await expect(learner.status()).not.toHaveAttribute('aria-live')
    await message(page).evaluate(element => {
      const seen: string[] = ((window as unknown as { __said: string[] }).__said = [])
      new MutationObserver(() => element.textContent && seen.push(element.textContent)).observe(element, {
        childList: true, characterData: true, subtree: true,
      })
    })
    await learner.say('option B')
    await learner.say('submit answer')
    const said = await page.evaluate(() => (window as unknown as { __said: string[] }).__said)
    expect(said).toHaveLength(2)
    // The quiz card repeats the words for the eye, but is not announced as well.
    await expect(page.locator('.quiz-card__voice-note')).toContainText('Say yes to submit it')
    await expect(page.locator('.quiz-card__voice-note')).not.toHaveAttribute('role')
  })

  test('a question left on one page is not shown on the next', async ({ page }) => {
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    await learner.say('option B')
    await learner.say('submit answer')
    await page.locator('#mobile-nav-progress').click()
    await expect(page.locator('#progress-view')).toBeVisible()
    await expect(message(page)).toHaveText('')
  })

  test('something that may be a PIN is neither shown, spoken nor logged', async ({ page }) => {
    const lines: string[] = []
    page.on('console', line => lines.push(line.text()))
    const learner = new VoiceLearner(page)
    await learner.start('/quiz')
    for (const secret of ['my pin is 7391', 'seven three nine one', '7 3 9 1']) {
      await learner.say(secret)
      await expect(message(page)).toContainText('something that may be private')
      const everywhere = [await page.locator('body').innerText(), ...(await learner.spoken()), ...lines].join('\n')
      expect(everywhere).not.toContain(secret)
    }
  })
})
