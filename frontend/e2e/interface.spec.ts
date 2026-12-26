import { expect, test } from '@playwright/test'

test('sign in, home and lesson fit desktop, phone and zoom widths', async ({page}) => {
  const nickname = 'Reader' + Math.random().toString(36).slice(2,7)
  const response = await page.request.post(process.env.V2L_E2E_API + '/api/auth/register',
    {data:{nickname,pin:'4321'}})
  expect(response.ok()).toBeTruthy()
  await page.goto('/')
  async function inspect(screen:string) {
    for (const width of [1366, 390, 320, 820]) {
      await page.setViewportSize({width,height:768})
      await page.evaluate(()=>document.fonts.ready)
      if (process.env.V2L_PREVIEW && width !== 820)
        await page.screenshot({path:process.env.V2L_PREVIEW + screen + width + '.png'})
      expect(await page.evaluate(()=>document.documentElement.scrollWidth), screen + width).toBeLessThanOrEqual(width)
    }
  }
  await page.getByLabel('Student Nickname').waitFor()
  await inspect('signin')
  await page.getByLabel('Student Nickname').fill(nickname)
  await page.getByLabel('4-Digit Secret PIN').fill('4321')
  await page.keyboard.press('Enter')
  await page.locator('#btn-continue-lesson').waitFor()
  await inspect('home')
  await page.locator('#btn-continue-lesson').click()
  await page.locator('.concept-card').waitFor()
  await inspect('lesson')
})
