import { appendFileSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { test, type Page } from '@playwright/test'
import { VoiceLearner } from '../voiceHarness'

/**
 * Sprint 2.5 benchmark. Each session is one learner who gives several commands, so what the
 * app learned from the first ones can help or harm the later ones. Synthetic speech goes
 * through the real capture code and local Whisper. A wrong result is recorded, not failed.
 * Run it with playwright.bench.config.ts. Cases: docs/benchmarks/sprint-2-5/manifest.json
 */
interface Step {
  clip: string
  /** The option that should be selected afterwards. 'same' means nothing may change. */
  expect: string | null
  phase: 'calibration' | 'evaluation'
  submitted?: number
  before?: 'reload'
  ready?: boolean
  fail?: boolean
  settleMs?: number
  then?: { afterMs: number; clip: string }
  event?: { afterMs: number; do: 'narrate' | 'new-question' }
}
const manifest: { version: string; voices: string[]; sessions: Array<{ id: string; steps: Step[] }> } = JSON.parse(
  readFileSync(path.resolve(import.meta.dirname, '../../../docs/benchmarks/sprint-2-5/manifest.json'), 'utf8')
)
const speechDir = process.env.V2L_SPEECH_DIR ?? ''
const arms: Array<{ name: string; url: string; api: string }> = JSON.parse(process.env.V2L_BENCH_URLS ?? '[]')
const LONGEST_STEP_MS = 14_000

function load(voice: string, clip: string) {
  const bytes = readFileSync(path.join(speechDir, `${voice}-bench-${clip}.wav`))
  // Silence at the end of the file must not count as response time.
  const data = bytes.subarray(44)
  let last = data.length / 2 - 1
  while (last > 0 && Math.abs(data.readInt16LE(last * 2)) < 300) last--
  return { base64: bytes.toString('base64'), trailingMs: (data.length / 2 - 1 - last) / 16 }
}

const selected = (page: Page) =>
  page.evaluate(() => document.querySelector('[id^=quiz-option-][aria-pressed=true]')?.id.slice(-1) ?? null)

/** What is saved about pauses, and the silence it leads to before a finished command is accepted. */
const pace = (page: Page, learnerId: string) =>
  page.evaluate(id => {
    const saved = JSON.parse(localStorage.getItem(`v2l-pace-${id}`) ?? '{}')
    const values: number[] = saved.longestPauses ?? saved.pauses ?? []
    const sorted = [...values].sort((a, b) => a - b)
    // The rule of each version: Sprint 2.5 uses the second longest, Sprint 2 the 90th percentile of five or more.
    const usual = saved.longestPauses
      ? sorted.at(-2) ?? 0
      : sorted.length < 5 ? 0 : sorted[Math.ceil(sorted.length * 0.9) - 1]
    return { saved: values.map(Math.round), waitMs: Math.max(950, Math.min(3000, Math.round(usual * 1.25))) }
  }, learnerId)

// The first request loads the model. Do that before anything is measured.
for (const arm of arms) {
  test(`${arm.name} warm-up (not recorded)`, async ({ page }) => {
    const learner = new VoiceLearner(page, 'real', arm.api)
    await learner.start(`${arm.url}/quiz`)
    await learner.sayWav(load('David', 'b').base64)
  })
}

for (const session of manifest.sessions) {
  for (const voice of manifest.voices) {
    for (const arm of arms) {
      test(`${arm.name} ${session.id} ${voice}`, async ({ page }) => {
        test.setTimeout(240_000)
        const learner = new VoiceLearner(page, 'real', arm.api)
        let failNext = false
        let requests = 0
        let failures = 0
        await page.route('**/api/voice/transcribe', route => {
          requests++
          if (!failNext) return route.continue()
          failNext = false
          return route.fulfill({ status: 503, json: { detail: 'Speech recognition is unavailable' } })
        })
        page.on('response', response => {
          if (response.url().endsWith('/voice/transcribe') && !response.ok()) failures++
        })
        await learner.start(`${arm.url}/quiz`)
        await learner.option('A').waitFor()

        for (const [index, step] of session.steps.entries()) {
          if (step.before === 'reload') {
            await page.reload()
            await learner.option('A').waitFor()
            await page.getByRole('button', { name: 'Start voice control' }).click()
          }
          if (step.ready !== false) await learner.ready()
          const before = await selected(page)
          const target = step.expect === 'same' ? before : step.expect
          const start = {
            requests, failures, heard: learner.heard.length, posts: learner.answerPosts.length,
            interpreted: learner.interpretCalls.length, pace: await pace(page, learner.learnerId),
          }
          failNext = step.fail === true

          const clip = load(voice, step.clip)
          await learner.play(clip.base64)
          const speechEnd = Date.now() - clip.trailingMs
          const waitUntil = (ms: number) => page.waitForTimeout(Math.max(0, speechEnd + ms - Date.now()))
          if (step.event) {
            await waitUntil(step.event.afterMs)
            if (step.event.do === 'new-question') await page.locator('#tab-quiz-mathematics').click()
            else
              await page.evaluate(() => {
                const say = (speaking: boolean) =>
                  window.dispatchEvent(new CustomEvent('tts-speaking-change', { detail: { speaking } }))
                say(true)
                window.setTimeout(() => say(false), 1500)
              })
          }
          if (step.then) {
            await waitUntil(step.then.afterMs)
            const other = manifest.voices.find(name => name !== voice)!
            await learner.play(load(other, step.then.clip).base64)
          }

          let reachedMs: number | null = null
          let settledAt: number | null = null
          const settle = step.settleMs ?? 1200
          const changes = step.expect !== 'same' && step.expect !== null
          const seen: Array<string | null> = [before]
          while (Date.now() - speechEnd < LONGEST_STEP_MS) {
            const now = await selected(page)
            if (now !== seen.at(-1)) seen.push(now)
            const posted = learner.answerPosts.length - start.posts
            const done = changes ? now === target : step.submitted ? posted >= step.submitted : false
            if (done && reachedMs === null) reachedMs = Math.round(Date.now() - speechEnd)
            const handled = done || learner.interpretCalls.length > start.interpreted || failures > start.failures
            if (handled && settledAt === null) settledAt = Date.now()
            if (settledAt !== null && Date.now() - settledAt >= settle) break
            await page.waitForTimeout(40)
          }

          const final = await selected(page)
          const submitted = learner.answerPosts.length - start.posts
          const wantSubmitted = step.submitted ?? 0
          // Any selection or submission nobody asked for, even if it was replaced later.
          const wrong = seen.slice(1).some(choice => choice !== null && choice !== target) || submitted > wantSubmitted
          const correct = final === target && submitted === wantSubmitted
          const heard = learner.heard.slice(start.heard)
          appendFileSync(
            process.env.V2L_BENCH_OUT ?? 'bench.jsonl',
            JSON.stringify({
              arm: arm.name, session: session.id, step: index + 1, phase: step.phase, clip: step.clip, voice,
              expected: { selected: target, submitted: wantSubmitted },
              actual: { selected: final, submitted, answer: learner.answerPosts.at(-1) ?? null },
              correct, incorrectAction: wrong, falseRejection: !correct && !wrong,
              heard, recognition: failures > start.failures ? 'failed' : heard.length ? 'ok' : 'none',
              reachedMs, transcriptions: requests - start.requests,
              paceBefore: start.pace, paceAfter: await pace(page, learner.learnerId),
            }) + '\n'
          )
          // "Yes" ends the question, so there is nothing more to choose.
          if (wantSubmitted) break
        }
      })
    }
  }
}
