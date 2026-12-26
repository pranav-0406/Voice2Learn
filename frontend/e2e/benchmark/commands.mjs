/**
 * Says one sentence on one screen of the running app, and looks at what the app then did.
 *
 *   node e2e/benchmark/commands.mjs --web http://127.0.0.1:5193 --api http://127.0.0.1:8020 \
 *     --cases cases.json --out results.json [--workers 2] [--only quiz_open]
 *
 * The words go where recognised speech goes: to /voice/interpret with the context of the page, and
 * from there through the same code as spoken words. No sound is used, so this says nothing about
 * speech recognition. The learner, the PIN and the database are made for the run.
 *
 * `commandScores.mjs` compares the results with the expected outcomes.
 */
import { readFileSync, writeFileSync } from 'node:fs'
import process from 'node:process'
import { parseArgs } from 'node:util'
import { chromium } from '@playwright/test'

const { values: args } = parseArgs({
  options: {
    web: { type: 'string' },
    api: { type: 'string' },
    cases: { type: 'string' },
    out: { type: 'string' },
    only: { type: 'string' },
    workers: { type: 'string', default: '2' },
  },
})
const cases = JSON.parse(readFileSync(args.cases, 'utf8')).filter(one => !args.only || one.scene === args.only)
const LESSON = '/concept/sci-ch03-c01'
const QUESTION = {
  prompt: 'Which is the largest species of sea turtle?',
  choices: ['Olive Ridley', 'Hawksbill', 'Leatherback', 'Green Sea Turtle'],
}

/** Runs in the page before the app does. Speech is recorded, and never played. */
function prepare(question) {
  const log = (window.__log = { commands: [], spoken: [], context: {}, path: '' })
  const send = window.dispatchEvent.bind(window)
  window.dispatchEvent = event => {
    if (event.type === 'voice-context') {
      log.context = event.detail
      log.path = window.location.pathname
    }
    const unhandled = send(event)
    if (event.type === 'voice-command') log.commands.push({ action: event.detail.action, handled: !unhandled })
    return unhandled
  }
  window.__reading = () => {
    const label = document.querySelector('.narration-bar__label')?.textContent ?? ''
    return /is next/i.test(label) ? 'listening' : /paused/i.test(label) ? 'paused' : /reading/i.test(label) ? 'speaking' : 'idle'
  }
  navigator.mediaDevices.getUserMedia = async () => {
    const audio = new AudioContext()
    return audio.createMediaStreamDestination().stream
  }
  let timer = 0
  Object.defineProperty(window, 'speechSynthesis', {
    value: {
      speaking: false,
      getVoices: () => [],
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      pause: () => undefined,
      resume: () => undefined,
      cancel: () => window.clearTimeout(timer),
      speak: utterance => {
        log.spoken.push(utterance.text)
        window.setTimeout(() => utterance.onstart?.(new Event('start')), 0)
        timer = window.setTimeout(() => utterance.onend?.(new Event('end')), 40)
      },
    },
  })
  const load = window.fetch
  window.fetch = async (...request) => {
    const response = await load(...request)
    if (!response.ok || !response.url.includes('/api/quiz/next')) return response
    const body = await response.clone().json()
    if (body.question?.prompt !== question.prompt) return response
    body.question.choices = question.choices
    return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
  }
}

/** Interprets the words and hands them to the app, as the page does with recognised speech. */
async function sayInPage(page, text) {
  return page.evaluate(
    async ([words, api]) => {
      const { context, path } = window.__log
      const screen = window.location.pathname
      const response = await fetch(`${api}/api/voice/interpret`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${localStorage.getItem('voice2learn_auth_token')}`,
        },
        body: JSON.stringify({
          text: words,
          context: {
            ...(path === screen ? context : {}),
            screen,
            active_quiz: screen === '/quiz',
            // As VoiceStatusBar adds them. An older version ignores what it does not know.
            ...(/want to sign out/i.test(document.querySelector('.voice-message')?.textContent ?? '') && { asked: 'sign_out' }),
            reading: window.__reading(),
            failed: [...document.querySelectorAll('button')].some(button => button.textContent.trim() === 'Try again'),
          },
        }),
      })
      const interpretation = await response.json()
      window.dispatchEvent(
        new CustomEvent('typed-command', { detail: { text: words, interpretation, startedAt: performance.now() } })
      )
      return interpretation
    },
    [text, args.api]
  )
}

const settle = async page => {
  await page.waitForLoadState('networkidle')
  await page.waitForTimeout(120)
}

const lookAt = page =>
  page.evaluate(() => ({
    address: window.location.pathname + window.location.search,
    signedIn: Boolean(localStorage.getItem('v2l-learner')),
    chosen: document.querySelector('[id^="quiz-option-"][aria-pressed="true"]')?.id.at(-1) ?? null,
    marked: Boolean(document.querySelector('.quiz-feedback-card')),
    asksToSubmit: /say yes to submit/i.test(document.querySelector('.voice-message')?.textContent ?? ''),
    asksToSignOut: /want to sign out/i.test(document.querySelector('.voice-message')?.textContent ?? ''),
    question: document.querySelector('.question-card__prompt, .quiz-card h2')?.textContent ?? null,
    reading: document.querySelector('.narration-bar__label')?.textContent ?? null,
    scrolled: Math.round(window.scrollY),
    message: document.querySelector('.voice-message')?.textContent ?? '',
    listening: !/off/i.test(document.querySelector('.voice-status-text')?.textContent ?? 'off'),
    commands: window.__log.commands.length,
    spoken: window.__log.spoken.length,
  }))

const signedOut = page => page.locator('#btn-auth-submit').waitFor()

const SCENES = {
  home: { address: '/dashboard', ready: '#curriculum-explorer-section' },
  chapters: { address: '/dashboard?subject=science', ready: '#curriculum-explorer-section' },
  lesson: { address: LESSON, ready: '#btn-narration-play' },
  lesson_gap: {
    address: LESSON,
    ready: '#btn-narration-play',
    async then(page) {
      await page.getByRole('button', { name: 'Start voice control' }).click()
      await page.locator('.voice-status-text', { hasText: /^Listening/ }).waitFor()
      await page.click('#btn-narration-play')
      await page.locator('.narration-bar__label', { hasText: 'is next' }).waitFor()
    },
  },
  lesson_paused: {
    address: LESSON,
    ready: '#btn-narration-play',
    async then(page) {
      await page.click('#btn-narration-play')
      await sayInPage(page, 'pause')
      await page.locator('.narration-bar__label', { hasText: 'Paused' }).waitFor()
    },
  },
  quiz_open: { address: '/quiz?subject=english', ready: '#quiz-option-A' },
  quiz_chosen: { address: '/quiz?subject=english', ready: '#quiz-option-A', say: ['option B'] },
  quiz_confirm: { address: '/quiz?subject=english', ready: '#quiz-option-A', say: ['option B', 'submit answer'] },
  quiz_marked: { address: '/quiz?subject=english', ready: '#quiz-option-A', say: ['option B', 'submit answer', 'yes'] },
  progress: { address: '/progress', ready: '#main-content' },
  signout_asked: { address: '/progress', ready: '#main-content', say: ['log out'] },
  failed: { address: '/concept/sci-ch02-c01', ready: 'button:has-text("Try again")', fail: '**/concepts/sci-ch02-c01/lesson' },
}

async function api(path, { token, ...body }) {
  const response = await fetch(`${args.api}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
    body: JSON.stringify(body),
  })
  if (!response.ok) throw new Error(`${path} ${response.status}`)
  return response.json()
}

async function run(browser, one) {
  const scene = SCENES[one.scene]
  const nickname = `synthetic-${Math.random().toString(36).slice(2, 10)}`
  const { student, access_token: token } = await api('/api/auth/register', { nickname, pin: '1234', grade_band: '6-7' })
  // The lesson used last, so that "carry on where I stopped" has an answer.
  await api('/api/progress/position', {
    token,
    learner_id: student.id,
    subject_id: 'mathematics',
    chapter_id: 'math-ch02',
    concept_id: 'math-ch02-c01',
  })
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  try {
    const page = await context.newPage()
    await page.addInitScript(prepare, QUESTION)
    await page.addInitScript(
      ([learner, session]) => {
        if (sessionStorage.getItem('started')) return
        sessionStorage.setItem('started', 'yes')
        localStorage.setItem('v2l-learner', learner)
        localStorage.setItem('voice2learn_auth_token', session)
      },
      [JSON.stringify(student), token]
    )
    const speech = { provider: 'local', state: 'loaded' }
    await page.route('**/api/voice/prepare', route => route.fulfill({ json: speech }))
    if (scene.fail) await page.route(scene.fail, route => route.fulfill({ status: 500, json: { detail: 'Synthetic failure' } }))
    const replies = { agent: null, answers: 0 }
    page.on('request', request => {
      if (request.method() === 'POST' && request.url().endsWith('/quiz/answer')) replies.answers += 1
    })
    page.on('response', async response => {
      if (response.url().endsWith('/agent/run')) replies.agent = await response.json().catch(() => null)
    })

    await page.goto(args.web + scene.address)
    await page.locator(scene.ready).first().waitFor()
    if (scene.address.startsWith('/quiz')) await page.getByText(QUESTION.prompt).first().waitFor()
    await scene.then?.(page)
    for (const words of scene.say ?? []) {
      await sayInPage(page, words)
      await settle(page)
    }
    if (!scene.then) await settle(page)

    const before = await lookAt(page)
    replies.agent = null
    const answered = replies.answers
    const interpretation = await sayInPage(page, one.text)
    await settle(page)
    const after = await lookAt(page)
    if (!after.signedIn) await signedOut(page)
    const heard = await page.evaluate(
      ([commands, spoken]) => ({
        commands: window.__log.commands.slice(commands),
        spoken: window.__log.spoken.slice(spoken).map(words => words.slice(0, 160)),
      }),
      [before.commands, before.spoken]
    )
    const { command, intent, category, response, reply } = interpretation
    return {
      id: one.id,
      before,
      after,
      ...heard,
      answers: replies.answers - answered,
      agent: replies.agent && { target: replies.agent.target_url, status: replies.agent.status },
      interpretation: { command, intent, category, response, reply },
    }
  } finally {
    await context.close()
  }
}

const browser = await chromium.launch({ channel: process.env.V2L_E2E_CHANNEL ?? 'chrome' })
const results = []
const waiting = [...cases]
await Promise.all(
  Array.from({ length: Number(args.workers) }, async () => {
    for (let one = waiting.shift(); one; one = waiting.shift()) {
      let result
      for (let tries = 0; tries < 2 && !result; tries++) {
        result = await run(browser, one).catch(error => {
          if (tries) return { id: one.id, error: String(error).split('\n')[0] }
        })
      }
      results.push(result)
    }
  })
)
await browser.close()
results.sort((a, b) => a.id - b.id)
writeFileSync(args.out, JSON.stringify(results, null, 1))
console.log(`${results.length} sentences, ${results.filter(result => result.error).length} could not be run`)
