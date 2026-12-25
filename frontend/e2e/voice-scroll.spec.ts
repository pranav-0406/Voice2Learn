import { expect, test, type Page } from '@playwright/test'
import { VoiceLearner } from './voiceHarness'

const LESSON = '/concept/sci-ch02-c01'
const place = (page: Page) => page.evaluate(() => Math.round(window.scrollY))
const stillness = (page: Page) =>
  page.evaluate(
    () =>
      new Promise<void>(resolve => {
        let last = -1
        const look = () => {
          if (window.scrollY === last) resolve()
          else {
            last = window.scrollY
            setTimeout(look, 120)
          }
        }
        look()
      })
  )
const lastSaid = async (learner: VoiceLearner) => (await learner.spoken()).at(-1) ?? ''

/** True when nothing, such as the voice bar or the menu, covers any part of the element. */
const isClear = (page: Page, selector: string) =>
  page.locator(selector).evaluate(element => {
    const box = element.getBoundingClientRect()
    return [box.top + 3, (box.top + box.bottom) / 2, box.bottom - 3].every(y => {
      const top = document.elementFromPoint((box.left + box.right) / 2, y)
      return top !== null && (element.contains(top) || top.contains(element))
    })
  })

for (const size of [
  { width: 390, height: 740 },
  { width: 1366, height: 640 },
]) {
  test.describe(`${size.width} px wide`, () => {
    test.use({ viewport: size })

    test('a lesson scrolls by voice, says where it ends and keeps focus', async ({ page }) => {
      const learner = new VoiceLearner(page)
      await learner.start(LESSON)
      await expect(page.locator('#btn-narration-play')).toBeVisible()
      await page.locator('#btn-narration-play').focus()
      await page.evaluate(() => window.scrollTo(0, 0))
      const address = page.url()

      await learner.say('scroll up')
      expect(await lastSaid(learner)).toMatch(/top/i)
      expect(await place(page)).toBe(0)

      const said = (await learner.spoken()).length
      await learner.say('go a little down')
      await stillness(page)
      const little = await place(page)
      expect(little).toBeGreaterThan(20)

      await learner.say('scroll down')
      await stillness(page)
      const down = await place(page)
      expect(down - little).toBeGreaterThan(little)
      expect(down - little).toBeLessThan(size.height)

      await learner.say('scroll to the top')
      await stillness(page)
      expect(await place(page)).toBe(0)
      await learner.say('go to the bottom')
      await stillness(page)
      const end = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)
      expect(Math.abs((await place(page)) - end)).toBeLessThanOrEqual(2)
      // A move that can be seen is not read out.
      expect((await learner.spoken()).length).toBe(said)

      await learner.say('scroll further')
      expect(await lastSaid(learner)).toMatch(/bottom|end/i)
      await expect(page.locator('#btn-narration-play')).toBeFocused()
      expect(page.url()).toBe(address)
      expect(learner.agentCalls).toHaveLength(0)
    })

    test('the parts of a question are shown, and nothing is pressed', async ({ page }) => {
      const learner = new VoiceLearner(page)
      await learner.start('/quiz')
      await expect(learner.option('A')).toBeVisible()

      await learner.say('show my answer')
      expect(await lastSaid(learner)).toContain('not chosen')
      await learner.say('go to the explanation')
      expect(await lastSaid(learner)).toContain('after you answer')

      await learner.say('show the remaining options')
      await stillness(page)
      expect(await isClear(page, '[data-voice-target="options"] > :last-child')).toBe(true)
      await expect(page.locator('[id^="quiz-option-"][aria-pressed="true"]')).toHaveCount(0)

      await learner.say('option B')
      await learner.say('show the submit button')
      await stillness(page)
      expect(await isClear(page, '#btn-quiz-submit-choice')).toBe(true)
      expect(learner.answerPosts).toHaveLength(0)

      await page.evaluate(() => window.scrollTo(0, 0))
      await learner.say('show my answer')
      expect(await lastSaid(learner)).toContain('You chose option B')
      await learner.say('take me to the question')
      await stillness(page)
      expect(await isClear(page, '[data-voice-target="question"]')).toBe(true)

      await learner.say('submit answer')
      await learner.say('yes')
      await expect.poll(() => learner.answerPosts.length).toBe(1)
      await learner.say('go to the explanation')
      await stillness(page)
      expect(await isClear(page, '[data-voice-target="explanation"] p')).toBe(true)
      expect(learner.agentCalls).toHaveLength(0)
    })
  })
}

test('paragraphs and sections are shown one after another', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 640 })
  const learner = new VoiceLearner(page)
  await learner.start(LESSON)
  await expect(page.locator('#btn-narration-play')).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  await learner.say('show the next paragraph')
  await stillness(page)
  const first = await place(page)
  expect(first).toBeGreaterThan(0)
  await learner.say('show the next paragraph')
  await stillness(page)
  const second = await place(page)
  expect(second).toBeGreaterThan(first)
  await learner.say('go to the bottom')
  await stillness(page)
  const bottom = await place(page)
  await learner.say('go back to the previous section')
  await stillness(page)
  expect(await place(page)).toBeLessThan(bottom)
})

test('"read what is visible" reads the screen and leaves the bars out', async ({ page }) => {
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  const question = await page.locator('[data-voice-target="question"]').innerText()
  await learner.say('read what is visible')
  const said = await lastSaid(learner)
  expect(said).toContain(question.slice(0, 25))
  expect(said).toMatch(/Option A/)
  expect(said).not.toMatch(/Voice control|Stop Speech/i)
})

test('reduced motion moves at once', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const learner = new VoiceLearner(page)
  await learner.start(LESSON)
  await expect(page.locator('#btn-narration-play')).toBeVisible()
  const after = await page.evaluate(async () => {
    const { moveScreen } = await import(/* @vite-ignore */ `${location.origin}/src/voice/scroll.ts`)
    moveScreen('SCROLL_DOWN')
    return window.scrollY
  })
  expect(after).toBeGreaterThan(0)
})

test('boxes inside the page, dialogs and loading parts', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const learner = new VoiceLearner(page)
  await learner.start('/progress')
  const seen = await page.evaluate(async () => {
    const { moveScreen, visibleText } = await import(/* @vite-ignore */ `${location.origin}/src/voice/scroll.ts`)
    const main = document.querySelector('main') ?? document.body
    const tall = (label: string) => `<div style="height:900px">${label}</div>`
    const result: Record<string, unknown> = {}

    main.innerHTML = `<div id="list" style="height:200px;overflow-y:auto"><button id="in">x</button>${tall('list')}</div>${tall('page')}`
    const list = document.getElementById('list') as HTMLElement
    moveScreen('SCROLL_DOWN')
    result.pageFirst = [list.scrollTop > 0, window.scrollY > 0]
    window.scrollTo(0, 0)
    document.getElementById('in')?.focus()
    moveScreen('SCROLL_DOWN')
    result.focusedListFirst = [list.scrollTop > 0, window.scrollY > 0]
    list.scrollTop = list.scrollHeight
    moveScreen('SCROLL_DOWN')
    result.thenThePage = window.scrollY > 0

    window.scrollTo(0, 0)
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    dialog.setAttribute('aria-modal', 'true')
    dialog.style.cssText = 'position:fixed;inset:40px;overflow-y:auto;background:#fff'
    dialog.innerHTML = `<p>Words in the dialog</p>${tall('')}`
    document.body.append(dialog)
    moveScreen('SCROLL_DOWN')
    result.dialogOnly = [dialog.scrollTop > 0, window.scrollY > 0]
    dialog.scrollTop = dialog.scrollHeight
    result.dialogEnd = moveScreen('SCROLL_DOWN')?.spoken
    result.pageStill = window.scrollY
    dialog.scrollTop = 0
    result.dialogText = visibleText()
    dialog.remove()

    main.innerHTML = '<div aria-busy="true">Loading</div>'
    result.loading = moveScreen('SHOW_OPTIONS')?.text
    main.innerHTML = ''
    result.missing = moveScreen('SHOW_OPTIONS')?.text
    result.unknown = moveScreen('LOG_OUT')
    return result
  })
  expect(seen).toMatchObject({
    pageFirst: [false, true],
    focusedListFirst: [true, false],
    thenThePage: true,
    dialogOnly: [true, false],
    dialogEnd: true,
    pageStill: 0,
    dialogText: 'Words in the dialog.',
    unknown: null,
  })
  expect(seen.loading).toContain('still loading')
  expect(seen.missing).toContain('no options')
})

test('with very little room, asking for the options again shows every one of them', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 360 })
  const learner = new VoiceLearner(page)
  await page.addInitScript(() => {
    document.addEventListener('DOMContentLoaded', () => (document.documentElement.style.fontSize = '32px'))
  })
  await learner.start('/quiz')
  await expect(learner.option('A')).toBeVisible()
  const seen = await page.evaluate(async () => {
    const { moveScreen } = await import(/* @vite-ignore */ `${location.origin}/src/voice/scroll.ts`)
    const options = [...document.querySelectorAll('[data-voice-label]')]
    const shown = new Set<string>()
    for (let asked = 0; asked < options.length + 1; asked++) {
      moveScreen('SHOW_OPTIONS')
      await new Promise(resolve => setTimeout(resolve, 900))
      for (const option of options) {
        const { top, bottom } = option.getBoundingClientRect()
        if (top >= -1 && top < window.innerHeight / 2 && bottom > 0) shown.add(option.getAttribute('data-voice-label') ?? '')
      }
    }
    return { shown: shown.size, all: options.length }
  })
  expect(seen.shown).toBe(seen.all)
})

test('what a request shows is marked, also with reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const learner = new VoiceLearner(page)
  await learner.start('/quiz')
  await expect(learner.option('A')).toBeVisible()
  const width = await page.evaluate(async () => {
    const { moveScreen } = await import(/* @vite-ignore */ `${location.origin}/src/voice/scroll.ts`)
    moveScreen('SHOW_QUESTION')
    await new Promise(resolve => setTimeout(resolve, 400))
    const shown = document.querySelector('[data-voice-shown]')
    return shown && getComputedStyle(shown).outlineColor
  })
  expect(width).toBe('rgb(109, 40, 217)')
  await expect(page.locator('[data-voice-shown]')).toHaveCount(0)
})

test('the reading bar never hides what was asked for', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const learner = new VoiceLearner(page)
  await learner.start(LESSON)
  // The keyboard, because Playwright's own click may scroll the page when it tries a second time.
  await page.locator('#btn-narration-play').focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('.narration-bar__label')).toBeInViewport({ ratio: 1 })
  expect(await page.locator('.narration-bar__label').evaluate(e => e.clientWidth > 0 && e.scrollWidth <= e.clientWidth)).toBe(true)
  await page.keyboard.press('Enter')
  const clear = await page.evaluate(async () => {
    const { moveScreen } = await import(/* @vite-ignore */ `${location.origin}/src/voice/scroll.ts`)
    const result: string[] = []
    for (let asked = 0; asked < 4; asked++) {
      const reply = moveScreen('SHOW_NEXT_PARAGRAPH')
      if (reply?.spoken) {
        result.push(reply.text)
        break
      }
      await new Promise(resolve => setTimeout(resolve, 900))
      const shown = document.querySelector('[data-voice-shown]')
      const box = shown?.getBoundingClientRect()
      const top = box && document.elementFromPoint(box.left + 5, box.top + 8)
      result.push(shown && top && (shown.contains(top) || top.contains(shown)) ? 'in view' : `covered by ${top?.className}`)
    }
    return result
  })
  expect(clear.slice(0, 2)).toEqual(['in view', 'in view'])
  expect(clear.filter(place => place.startsWith('covered'))).toEqual([])
})

test('a control that gets the focus is not behind the reading bar', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.addInitScript(() => document.addEventListener('DOMContentLoaded', () => (document.documentElement.style.fontSize = '150%')))
  await new VoiceLearner(page).start(LESSON)
  await expect(page.locator('.narration-bar')).toBeVisible()
  const behind = await page.evaluate(() => {
    const bar = document.querySelector('.narration-bar')!
    const top = (element: Element) => element.getBoundingClientRect().top
    const isBehind = (control: HTMLElement) => control.getBoundingClientRect().bottom > top(bar) + 1
    let covered = 0
    const stayedThere = [...document.querySelectorAll<HTMLElement>('#main-content :is(a[href], button:not(:disabled))')]
      .filter(control => !bar.contains(control) && control.offsetParent)
      .filter(control => {
        // Puts the control under the bar, where it is on the screen but cannot be seen.
        window.scrollBy({ top: top(control) - top(bar) - 2, behavior: 'instant' })
        if (!isBehind(control)) return false
        covered += 1
        control.focus()
        return isBehind(control)
      })
    return { covered, stayedThere: stayedThere.map(control => control.textContent) }
  })
  expect(behind.covered).toBeGreaterThan(0)
  expect(behind.stayedThere).toEqual([])
})

for (const [width, height] of [[390, 844], [768, 1024], [1366, 768]]) {
  test(`focus on the controls of the bars does not move the page (${width} px)`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    const learner = new VoiceLearner(page)
    await learner.start(LESSON)
    await expect(page.locator('#btn-narration-play')).toBeVisible()
    const moved = await page.evaluate(async () => {
      const places: number[] = []
      for (const control of document.querySelectorAll<HTMLElement>('.narration-bar button, .global-voice button')) {
        window.scrollTo(0, 0)
        control.focus()
        await new Promise(resolve => setTimeout(resolve, 120))
        places.push(Math.round(document.documentElement.scrollTop))
      }
      return places
    })
    expect(moved.length).toBeGreaterThan(5)
    expect(moved.every(place => place === 0), JSON.stringify(moved)).toBe(true)
  })
}

test('a long word card scrolls on a small screen', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 256 })
  const learner = new VoiceLearner(page)
  await learner.start(LESSON)
  await page.locator('.vocab-term').first().click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await learner.say('go to the bottom')
  await stillness(page)
  await expect(page.locator('.vocab-modal__listen')).toBeInViewport({ ratio: 0.9 })
})
