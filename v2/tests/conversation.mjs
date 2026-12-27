// Holds a whole spoken lesson and quiz in a real browser. Windows' built-in voices play the
// learner, so this proves the parts work together. It says nothing about real learners' speech.
// Start the app with a temporary database first (docs/TESTING.md), then:
//   node tests/conversation.mjs <folder for screenshots and speech>
import { createRequire } from 'node:module'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const out = path.resolve(process.argv[2] ?? 'test-output')
mkdirSync(out, { recursive: true })

// [what the learner says, what must be true afterwards]. {500} is a pause of 500 ms.
const turns = [
  ['hello', s => s.mode === 'who'],
  ['My name is David', s => /did you say david/i.test(s.all)],
  ['yes', s => s.learner === 'David' && s.mode === 'hello'],
  ['yes, {700} let us start', s => s.mode === 'lesson' && s.part === 0],
  ['um, {900} my table', s => s.part === 1],
  ['I do not understand', s => s.part === 1 && /clearer/i.test(s.all)],
  ['why do the particles shake?', s => s.mode === 'lesson' && s.part === 1],
  ['can you ask me some questions', s => s.mode === 'quiz' && s.number === 1],
  ['hello', s => s.mode === 'quiz' && s.number === 1 && !s.tried.length],
  ['liquid', s => s.mode === 'quiz' && s.tried.length === 1],
  ['the solid one', s => s.number === 2],
  ['container', s => s.number === 3],
  ['I do not know', s => s.number === 3],
  ['because the particles spread out', s => s.number === 4],
  ['when you make it hot', s => s.number === 5],
  ['they stay close together and only vibrate', s => s.mode === 'done'],
  ['how am I doing', s => /answers|strong|practise|weak/i.test(s.all)],
]
const jobs = turns.map(([text], i) => ({ file: path.join(out, `say-${i}.wav`), ssml: `<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US"><voice name="Microsoft ${i % 2 ? 'Zira' : 'David'} Desktop">${text.replace(/\{(\d+)\}/g, '<break time="$1ms"/>')}</voice></speak>` }))
execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', `$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; $f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,'Sixteen','Mono'); foreach($j in ($env:JOBS|ConvertFrom-Json)){ $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile($j.file,$f); $s.SpeakSsml($j.ssml); $s.Dispose() }`], { env: { ...process.env, JOBS: JSON.stringify(jobs) }, stdio: 'inherit' })

const browser = await chromium.launch({ channel: process.env.V2L_BROWSER ?? 'msedge', args: ['--autoplay-policy=no-user-gesture-required'] })
const page = await browser.newPage({ viewport: { width: 1440, height: 860 } })
const errors = []
page.on('pageerror', error => errors.push(error.message))
page.on('console', message => message.type() === 'error' && errors.push(message.text()))
await page.addInitScript(() => {
  // The "microphone" is a track that the test plays speech into.
  const context = new AudioContext(), line = context.createMediaStreamDestination()
  navigator.mediaDevices.getUserMedia = async () => { await context.resume(); return line.stream.clone() }
  window.speak = async base64 => {
    const buffer = await context.decodeAudioData(Uint8Array.from(atob(base64), c => c.charCodeAt(0)).buffer)
    const source = context.createBufferSource()
    source.buffer = buffer; source.connect(line); source.start()
    await new Promise(done => { source.onended = done })
    window.spokeAt = performance.now()
  }
  window.log = []
  const Real = WebSocket
  window.WebSocket = class extends Real {
    constructor(...args) {
      super(...args)
      this.addEventListener('message', ({ data }) => { if (typeof data === 'string') log.push({ at: performance.now(), ...JSON.parse(data) }) })
    }
  }
})
await page.goto(process.env.V2L_URL ?? 'http://localhost:8420')
await page.getByRole('button', { name: 'Start talking' }).waitFor({ timeout: 90000 })
await page.waitForTimeout(1500)
await page.screenshot({ path: path.join(out, 'opening.png') })
await page.getByRole('button', { name: 'Start talking' }).click()
await page.waitForFunction(() => log.some(m => m.type === 'end'), null, { timeout: 20000 })

let failed = 0, inARow = 0, done = 0
const waits = []
const shots = { 3: 'lesson', 4: 'solid', 7: 'quiz', 9: 'quiz-hint', 15: 'done' }
for (const [i, [text, check]] of turns.entries()) {
  // Interrupt the tutor on every turn, without waiting for it to finish. A learner may.
  const from = await page.evaluate(() => log.length)
  await page.evaluate(data => speak(data), readFileSync(jobs[i].file).toString('base64'))
  let state = { all: '(no reply)', tried: [] }
  try {
    await page.waitForFunction(start => { const h = log.findIndex((m, n) => n >= start && m.type === 'heard'); return h >= 0 && log.slice(h).some(m => m.type === 'end') }, from, { timeout: 15000 })
    state = await page.evaluate(start => {
      const mine = log.slice(start), heard = mine.findLast(m => m.type === 'heard'), after = mine.slice(mine.indexOf(heard)), lines = after.filter(m => m.type === 'line'), view = after.findLast(m => m.type === 'view')
      return { heard: heard.text, all: lines.map(l => l.text).join(' '), wait: (lines[0]?.at - spokeAt) / 1000, ...view, number: view.question?.number, tried: view.question?.tried ?? [] }
    }, from)
  } catch { state.heard = await page.evaluate(start => JSON.stringify(log.slice(start).map(m => m.type)), from) }
  const good = Boolean(check(state)); done++; failed += !good; inARow = good ? 0 : inARow + 1
  if (state.wait) waits.push(state.wait)
  console.log(`${good ? 'ok  ' : 'FAIL'} "${text}" heard "${state.heard}" [${state.mode}] ${state.wait?.toFixed(1)}s: ${state.all.slice(0, 130)}`)
  if (inARow === 3) { console.log('Stopping after three misses in a row.'); break }
  if (shots[i]) { await page.waitForTimeout(2200); await page.screenshot({ path: path.join(out, `${shots[i]}.png`) }) }
}
await page.goto(new URL('/progress', page.url()).href)
await page.getByRole('heading', { name: /how david is doing/i }).waitFor()
await page.screenshot({ path: path.join(out, 'progress.png'), fullPage: true })
await browser.close()
waits.sort((a, b) => a - b)
console.log(`${done - failed} of ${turns.length} turns as expected. Reply starts ${waits[waits.length >> 1]?.toFixed(1)} s after the learner stops (middle value), slowest ${waits.at(-1)?.toFixed(1)} s. Page errors: ${errors.length ? errors.join(' | ') : 'none'}`)
process.exit(failed || errors.length ? 1 : 0)
