import { expect, test, type Page } from '@playwright/test'
import { blockInternet, countTouches } from './journey'
import { VoiceLearner } from './voiceHarness'

/**
 * Full lessons by voice. The recogniser's words are scripted and the sound is synthetic, so this
 * says nothing about real speech. The server, its rules and the database are the real ones.
 */
const API = process.env.V2L_E2E_API
const message = (page: Page) => page.locator('.voice-message')
const heading = (page: Page) => page.getByRole('heading', { level: 1 })

test('a full lesson from sign-in to signing out, by voice alone', async ({ page, context }) => {
  test.setTimeout(150_000)
  const outside = await blockInternet(context)
  const learner = new VoiceLearner(page)
  await learner.signInWithVoice()
  await expect(page).toHaveURL(/\/dashboard$/)
  const touches = await countTouches(page)
  await learner.ready()

  await test.step('a topic opens the summary and offers the full lesson', async () => {
    await learner.say('open the plants chapter')
    await expect(page).toHaveURL(/\/concept\/sci-ch04-c01$/)
    await expect(message(page)).toContainText('Say full lesson')
    await learner.say('full lesson')
    await expect(page).toHaveURL(/\/lesson\/science-world-of-plants$/)
    await expect(heading(page)).toHaveText('The World of Plants')
  })

  await test.step('reading, a question in between, and going on', async () => {
    const label = page.locator('.narration-bar__label')
    await learner.say('read lesson')
    await expect(label).toContainText('is next')
    await learner.say('pause')
    await expect(label).toContainText('Paused')
    await learner.say('continue')
    await expect(label).not.toContainText('Paused')
    await expect(label).toContainText('is next')
    await learner.say('pause')
    await expect(label).toContainText('Paused')
  })

  await test.step('another page, and back to the same lesson', async () => {
    await learner.say('show my progress')
    await expect(page).toHaveURL(/\/progress$/)
    await learner.say('continue my lesson')
    await expect(page).toHaveURL(/\/lesson\/science-world-of-plants$/)
    await expect(heading(page)).toHaveText('The World of Plants')
    expect(await learner.attempts(), 'opening a lesson is not progress').toBe(0)
  })

  await test.step('the quiz of this lesson', async () => {
    const question = page.waitForResponse('**/api/quiz/next?*')
    await learner.say('start quiz')
    const { question: asked, on_topic } = await (await question).json()
    expect([asked.lesson_id, on_topic]).toEqual(['science-world-of-plants', true])
    await learner.say('option B')
    await learner.say('submit answer')
    await expect(message(page)).toContainText('Say yes')
    expect(learner.answerPosts).toEqual([])
    await learner.say('yes')
    await expect(page.locator('.quiz-feedback-card')).toBeVisible()
    expect(learner.answerPosts).toHaveLength(1)
  })

  await test.step('signing out', async () => {
    await learner.say('log out')
    await expect(message(page)).toContainText('Do you want to sign out')
    expect(await touches()).toEqual([])
    await learner.say('yes')
    await expect(page.getByLabel('Student Nickname')).toHaveValue('')
  })

  expect(await touches()).toEqual([])
  expect(await learner.liveMicrophones()).toBe(0)
  expect(outside).toEqual([])
  expect(await (await page.request.get(`${API}/api/test/outside`)).json()).toEqual([])
})

test('when several lessons fit, the learner can repeat, correct, choose and cancel', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('full lesson on the world of')
  await expect(message(page)).toContainText('Which full lesson? The World of Plants, The World of Animals')
  await learner.say('repeat that')
  expect((await learner.spoken()).at(-1)).toContain('Which full lesson?')
  await expect(page).toHaveURL(/\/dashboard$/)
  await learner.say('the second one')
  await expect(page).toHaveURL(/\/lesson\/science-world-of-animals$/)

  await learner.say('full lesson on the world of')
  await learner.say('no, I meant force and motion')
  await expect(page).toHaveURL(/\/lesson\/science-force-motion$/)

  // After "cancel", a bare name opens the summary again, as it always does.
  await learner.say('full lesson on the world of')
  await learner.say('cancel')
  await expect(message(page)).toContainText('Cancelled')
  await learner.say('open plants')
  await expect(page).toHaveURL(/\/concept\/sci-ch04-c01$/)
})

test('three answers that fit nothing end the question', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('full lesson on plants and animals')
  await expect(message(page)).toContainText('Which full lesson?')
  await learner.say('bananas and cricket')
  await expect(message(page)).toContainText('I did not catch which lesson')
  await learner.say('bananas and cricket')
  await learner.say('bananas and cricket')
  await expect(message(page)).toContainText('Let us leave that for now')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('an address that is not a page of the app is never opened', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  const targets = ['https://example.com/lesson/x', '//example.com/lesson/x', '/lesson/../api/health', '/lesson/a/b', 'javascript:alert(1)', '/admin']
  for (const target_url of targets) {
    await page.route('**/api/agent/run', route =>
      route.fulfill({ json: { run_id: 'x', status: 'completed', steps: [], final_message: `Refused ${target_url}`, target_url, total_steps: 1 } })
    )
    await learner.say('full lesson on plants')
    await expect(message(page)).toContainText('Refused')
    await expect(page).toHaveURL(/\/dashboard$/)
    await page.unroute('**/api/agent/run')
  }
})

test('a late reply does not move a learner who has gone somewhere else', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  let release = () => {}
  const held = new Promise<void>(resolve => (release = resolve))
  await page.route('**/api/agent/run', async route => {
    await held
    await route.continue().catch(() => undefined)
  })
  await learner.say('full lesson on plants')
  await learner.say('show my progress')
  await expect(page).toHaveURL(/\/progress$/)
  const late = page.waitForResponse('**/api/agent/run')
  release()
  await late
  await page.waitForTimeout(500)
  await expect(page).toHaveURL(/\/progress$/)
})

test('a full lesson that does not load can be opened again by voice', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start()
  await page.route('**/api/lessons/*', route => route.fulfill({ status: 500, json: { detail: 'Synthetic failure' } }))
  await learner.say('full lesson on plants')
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
  await page.unroute('**/api/lessons/*')
  await learner.say('try again')
  await expect(heading(page)).toHaveText('The World of Plants')
  await learner.say('next chapter')
  await expect(page).toHaveURL(/\/lesson\/science-world-of-animals$/)
  await learner.say('previous chapter')
  await expect(page).toHaveURL(/\/concept\/sci-ch04-c01$/)
})

test('old links still lead to the right lesson', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/lesson/science-plant-world')
  await expect(page).toHaveURL(/\/lesson\/science-world-of-plants$/)
  await expect(heading(page)).toHaveText('The World of Plants')
})
