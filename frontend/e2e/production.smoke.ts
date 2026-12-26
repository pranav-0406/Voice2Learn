import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

/** Checks that only exist for the built app: one address, strict headers, reloads and caching. */
const HOSTED = process.env.V2L_HOSTED_URL ?? ''

/** Everything the browser refused, and every address outside the app that the page asked for. */
async function watch(page: Page) {
  const problems: string[] = []
  page.on('console', message => {
    if (/content security policy|refused to/i.test(message.text())) problems.push(message.text())
  })
  page.on('pageerror', error => problems.push(error.message))
  page.on('request', request => {
    const url = new URL(request.url())
    if (/^(http|ws)/.test(url.protocol) && !['127.0.0.1', new URL(HOSTED).hostname].includes(url.hostname)) {
      problems.push(request.url())
    }
  })
  return problems
}

test('a session by voice works in the built app, under its own security rules', async ({ page, request }) => {
  const problems = await watch(page)
  const learner = new VoiceLearner(page)
  await learner.signInWithVoice()
  await expect(page).toHaveURL(/\/dashboard$/)
  await learner.ready()
  await learner.say('open science')
  await expect(page).toHaveURL(/\/concept\/sci-/)
  await learner.say('start the quiz')
  await expect(page).toHaveURL(/\/quiz/)
  await learner.say('show my progress')
  await expect(page).toHaveURL(/\/progress$/)
  await learner.say('log out')
  await learner.say('yes')
  await expect(page).toHaveURL(/\/$/)
  expect(await page.evaluate(() => localStorage.getItem('v2l-learner'))).toBeNull()
  expect(problems).toEqual([])
  expect(await (await request.get('/api/test/outside')).json()).toEqual([])
})

test('a page can be reloaded and shared, and a wrong address is not a page', async ({ page, request }) => {
  await page.goto('/quiz')
  await expect(page.locator('#root')).not.toBeEmpty()
  expect((await request.get('/assets/missing.js')).status()).toBe(404)
  const missing = await request.get('/api/missing')
  expect(missing.status()).toBe(404)
  expect(missing.headers()['content-type']).toContain('application/json')
  for (const path of ['/..%2f..%2fbackend%2f.env.example', '/%2e%2e/%2e%2e/backend/.env.example', '/..%5c..%5cbackend%5c.env.example']) {
    expect(await (await request.get(path)).text(), path).not.toContain('VOICE2LEARN')
  }
})

test('files with a changing name are kept, and nothing about a learner is', async ({ request }) => {
  const home = await request.get('/')
  expect(home.headers()['content-security-policy']).toContain("default-src 'self'")
  expect(home.headers()['permissions-policy']).toContain('microphone=(self)')
  expect(home.headers()['cache-control']).toBe('no-cache')
  const script = /src="(\/assets\/[^"]+\.js)"/.exec(await home.text())?.[1] ?? ''
  expect((await request.get(script)).headers()['cache-control']).toContain('immutable')
  expect((await request.get('/api/health')).headers()['cache-control']).toBe('no-store')
  expect((await request.get('/api/learners/anyone/progress')).headers()['cache-control']).toBe('no-store')
})

test('the built app names no other server', async ({ request }) => {
  const script = /src="(\/assets\/[^"]+\.js)"/.exec(await (await request.get('/')).text())?.[1] ?? ''
  const code = await (await request.get(script)).text()
  expect(code).not.toMatch(/localhost:8000|127\.0\.0\.1:8000/)
})

test('without HTTPS on a hosted address, voice is refused and the rest works', async ({ page }) => {
  const problems = await watch(page)
  const learner = new VoiceLearner(page)
  await learner.fillSignIn('1234', HOSTED)
  await expect(page.locator('#auth-voice-help')).toContainText('address that starts with https')
  await expect(page.locator('#btn-auth-voice')).toBeDisabled()
  await page.locator('#btn-auth-submit').click()
  await expect(page).toHaveURL(/\/dashboard$/)
  expect(problems).toEqual([])
})
