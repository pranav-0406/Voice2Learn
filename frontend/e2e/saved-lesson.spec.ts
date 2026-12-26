import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/**
 * The saved place decides which lesson "open science" opens. Not knowing it is different from
 * having none: opening lesson one instead would save lesson one over the learner's place.
 */

const PLACE = /\/api\/progress\/[^/]+\/position/
const LESSON = /\/api\/curriculum\/concepts\/[^/]+\/lesson/

/** A learner whose saved science lesson is chapter 4, now on the home page. */
async function learnerInChapterFour(page: Page) {
  const learner = new VoiceLearner(page)
  await learner.start()
  await learner.say('science chapter 4')
  await expect(page).toHaveURL(/sci-ch04-c01$/)
  await expect(page.locator('.concept-viewer__topbar-meta')).toContainText('Chapter 4')
  await learner.say('home')
  await expect(page).toHaveURL(/\/dashboard$/)
  return learner
}

test('a failed lookup opens nothing, and asking again finds the saved lesson', async ({ page }) => {
  const learner = await learnerInChapterFour(page)
  const saved: string[] = []
  page.on('request', request => {
    if (request.url().endsWith('/progress/position')) saved.push(request.postDataJSON().concept_id)
  })
  for (const reply of [{ status: 500, json: {} }, { status: 200, json: {} }, { status: 404, body: '<!doctype html>' }]) {
    await page.route(PLACE, route => (route.request().method() === 'GET' ? route.fulfill(reply) : route.continue()))
    await learner.say('open science')
    await expect(page).toHaveURL(/\/dashboard$/)
    await page.unroute(PLACE)
  }
  expect(saved).toEqual([])
  await learner.say('open science')
  await expect(page).toHaveURL(/sci-ch04-c01$/)
})

test('"try again" after a lost connection does not replace the saved lesson', async ({ page }) => {
  const learner = await learnerInChapterFour(page)
  await page.route(PLACE, route => route.abort())
  await page.route(LESSON, route => route.abort())
  await learner.say('open science')
  await page.unroute(PLACE)
  await page.unroute(LESSON)
  await learner.say('try again')
  await learner.say('home')
  await learner.say('open science')
  await expect(page).toHaveURL(/sci-ch04-c01$/)
})

test('the home page never offers lesson one because the lookup failed', async ({ page }) => {
  const learner = await learnerInChapterFour(page)
  await page.route(PLACE, route => route.abort())
  await learner.say('show my progress')
  await learner.say('home')
  await expect(page.getByRole('button', { name: /try again/i })).toBeVisible()
  await expect(page.locator('#continue-learning-title')).toHaveCount(0)
  await page.unroute(PLACE)
  await learner.say('try again')
  await expect(page.locator('#continue-learning-title')).toContainText('Unit 4')
})
