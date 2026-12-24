import { expect, test, type Page } from '@playwright/test'

const API = process.env.V2L_E2E_API

async function createLearner(page: Page) {
  const nickname = `synthetic-${Math.random().toString(36).slice(2, 10)}`
  const response = await page.request.post(`${API}/api/auth/register`, { data: { nickname, pin: '4321' } })
  expect(response.ok()).toBeTruthy()
  return nickname
}

const nickname = (page: Page) => page.getByLabel('Student Nickname')
const pin = (page: Page) => page.getByLabel('4-Digit Secret PIN')

test('a learner signs in with the keyboard only', async ({ page }) => {
  const name = await createLearner(page)
  await page.goto('/')
  await expect(nickname(page)).toBeFocused()
  await page.keyboard.type(name)
  await page.keyboard.press('Tab')
  await expect(pin(page)).toBeFocused()
  await page.keyboard.type('4321')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('a learner signs in with the on-screen keypad', async ({ page }) => {
  const name = await createLearner(page)
  await page.goto('/')
  await nickname(page).fill(name)
  for (const digit of '4321') await page.locator(`#keypad-${digit}`).click()
  await page.getByRole('button', { name: 'Submit PIN' }).click()
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('a password manager can fill the form, and the PIN can be shown', async ({ page }) => {
  await page.goto('/')
  await expect(nickname(page)).toHaveAttribute('autocomplete', 'username')
  await expect(pin(page)).toHaveAttribute('autocomplete', 'current-password')
  await pin(page).fill('4321')
  await expect(pin(page)).toHaveAttribute('type', 'password')
  await page.getByRole('button', { name: 'Show PIN' }).click()
  await expect(pin(page)).toHaveAttribute('type', 'text')
  await expect(pin(page)).toHaveValue('4321')
})

test('a wrong PIN is explained and does not look like an ended session', async ({ page }) => {
  const name = await createLearner(page)
  await page.goto('/')
  await nickname(page).fill(name)
  await pin(page).fill('0000')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('alert')).toContainText('Incorrect nickname or PIN')
  await expect(page.locator('#auth-session-note')).toHaveCount(0)
})

test('an ended session asks for the PIN and returns to the same page', async ({ page }) => {
  const name = await createLearner(page)
  await page.goto('/')
  await nickname(page).fill(name)
  await pin(page).fill('4321')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/dashboard$/)

  await page.evaluate(() => localStorage.setItem('voice2learn_auth_token', 'ended'))
  await page.goto('/progress')
  await expect(page.locator('#auth-session-note')).toContainText('Your progress is saved')
  await expect(nickname(page)).toHaveValue(name)
  await expect(pin(page)).toBeFocused()

  await page.keyboard.type('4321')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/progress$/)
  await expect(page.locator('#auth-pin')).toHaveCount(0)
})

test('signing out leaves no name or session behind', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const name = await createLearner(page)
  await page.goto('/')
  await nickname(page).fill(name)
  await pin(page).fill('4321')
  await page.keyboard.press('Enter')
  await page.locator('#mobile-sign-out').click()
  await expect(nickname(page)).toHaveValue('')
  expect(await page.evaluate(() => Object.keys(localStorage).filter(key => /token|learner/.test(key)))).toEqual([])
})
