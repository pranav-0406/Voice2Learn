import type { BrowserContext, Page } from '@playwright/test'

/** Refuses every address outside this computer, and lists what was tried. */
export async function blockInternet(context: BrowserContext) {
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

/** Counts every key, click and touch from now on. */
export async function countTouches(page: Page) {
  await page.evaluate(() => {
    const seen: string[] = ((window as unknown as { __touches: string[] }).__touches = [])
    for (const type of ['pointerdown', 'mousedown', 'touchstart', 'click', 'keydown', 'wheel']) {
      window.addEventListener(type, event => event.isTrusted && seen.push(type), true)
    }
  })
  // The page is never loaded again on the way, or this list would be gone.
  return () => page.evaluate(() => (window as unknown as { __touches: string[] }).__touches)
}
