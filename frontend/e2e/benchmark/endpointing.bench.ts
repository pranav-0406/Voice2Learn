import { appendFileSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { test } from '@playwright/test'
import { VoiceLearner } from '../voiceHarness'

/**
 * Measures the whole path: synthetic speech -> capture code -> local Whisper -> selected option.
 * It records results and never fails on a wrong one. See playwright.bench.config.ts for usage.
 */
interface Case {
  id: string
  group: string
  expect: string | null
  then?: { afterMs: number }
}
const manifest: { voices: string[]; cases: Case[] } = JSON.parse(
  readFileSync(path.join(import.meta.dirname, 'manifest.json'), 'utf8')
)
const speechDir = process.env.V2L_SPEECH_DIR ?? ''
const arms: Array<{ name: string; url: string; api: string }> = JSON.parse(process.env.V2L_BENCH_URLS ?? '[]')
const SETTLE_MS = 11_000

function load(name: string) {
  const bytes = readFileSync(path.join(speechDir, `${name}.wav`))
  // Trailing silence in the file must not count as response time.
  const data = bytes.subarray(44)
  let last = data.length / 2 - 1
  while (last > 0 && Math.abs(data.readInt16LE(last * 2)) < 300) last--
  return { base64: bytes.toString('base64'), trailingMs: (data.length / 2 - 1 - last) / 16 }
}

// The first request loads the model. Do that before anything is measured.
for (const arm of arms) {
  test(`${arm.name} warm-up (not recorded)`, async ({ page }) => {
    const learner = new VoiceLearner(page, 'real', arm.api)
    await learner.start(`${arm.url}/quiz`)
    await learner.sayWav(load('David-option-b').base64)
  })
}

for (const item of manifest.cases) {
  for (const voice of manifest.voices) {
    for (const arm of arms) {
      test(`${arm.name} ${item.id} ${voice}`, async ({ page }) => {
        const learner = new VoiceLearner(page, 'real', arm.api)
        await learner.start(`${arm.url}/quiz`)
        await learner.option('A').waitFor()
        await learner.ready()

        const selected = () =>
          page.evaluate(
            () => document.querySelector('[id^=quiz-option-][aria-pressed=true]')?.id.slice(-1) ?? null
          )
        const clip = load(`${voice}-bench-${item.id}`)
        await learner.play(clip.base64)
        const speechEnd = Date.now() - clip.trailingMs
        if (item.then) {
          const other = manifest.voices.find(name => name !== voice)
          await page.waitForTimeout(Math.max(0, speechEnd + item.then.afterMs - Date.now()))
          await learner.play(load(`${other}-bench-${item.id}-other`).base64)
        }

        let reachedMs: number | null = null
        const seen: string[] = []
        while (Date.now() - speechEnd < SETTLE_MS) {
          const now = await selected()
          if (now && seen[seen.length - 1] !== now) {
            seen.push(now)
            if (now === item.expect) reachedMs = Math.round(Date.now() - speechEnd)
          }
          await page.waitForTimeout(40)
        }
        const final = await selected()
        appendFileSync(
          process.env.V2L_BENCH_OUT ?? 'bench.jsonl',
          JSON.stringify({
            arm: arm.name, id: item.id, group: item.group, voice, expect: item.expect, final,
            correct: final === item.expect, wrong: final !== null && final !== item.expect,
            seen, reachedMs, heard: learner.heard, submitted: learner.answerPosts.length,
          }) + '\n'
        )
      })
    }
  }
}
