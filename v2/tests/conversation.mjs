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

// [what the learner says, what must be true afterwards, true to wait until the tutor has finished speaking]. {500} is a pause of 500 ms.
const held = letter => s => s.mode === 'quiz' && s.question.pending === 'ABC'.indexOf(letter) && !s.question.confirming
const readBack = s => s.question?.confirming && /^submit [abc],/i.test(s.all)
const scenes = {
  lesson: [
    ['hello', s => s.mode === 'who'],
    ['My name is David', s => /did you say david/i.test(s.all)],
    ['yes', s => s.learner === 'David' && s.mode === 'hello', true],
    ['yes, {700} let us start', s => s.mode === 'lesson' && s.part === 0],
    ['um, {900} my table', s => s.part === 1],
    ['I do not understand', s => s.part === 1 && /clearer/i.test(s.all)],
    ['why do the particles shake?', s => s.mode === 'lesson' && s.part === 1],
    ['can you ask me some questions', s => s.mode === 'quiz' && s.number === 1],
    ['the solid one', held('B')],
    ['I do not know', s => s.number === 1 && s.question.pending === 1],
    ['submit answer', readBack],
    ['yes', s => s.number === 2, true],
    ['how do solids and liquids differ?', s => s.number === 2],
  ],
  // The path that was asked for: hello, open quiz, a subject, option B, a correction, submit answer, then a separate yes.
  quiz: [
    ['hello', s => s.mode === 'who'],
    ['open quiz', s => s.mode === 'subject'],
    ['science', s => s.mode === 'quiz' && s.number === 1],
    ['option B', held('B')],
    ['no, I meant A', held('A')],
    ['submit answer', readBack],
    ['yes', s => s.number === 1 && s.tried.includes(0), true],
    ['option A, {400} no, {300} option B', held('B')],
    ['submit answer', readBack],
    ['yes', s => s.number === 2, true],
    ['no, I meant C', s => s.number === 2 && s.question.pending === null],
    ['option C', held('C')],
    ['yes', readBack, true], // not submitted yet, so this can only bring the read-back
  ],
  // Words from the first test with a real voice, 28 December 2026.
  retry: [
    ['open quiz', s => s.mode === 'subject'],
    ['what is the date today?', s => s.all.includes(String(new Date().getFullYear()))],
    ['science', s => s.mode === 'quiz' && s.number === 1],
    ['stop', s => s.stopped && !s.all && s.mode === 'quiz'],
    ['go on', s => /\?/.test(s.all) && s.mode === 'quiz'],
    ['option A', held('A')],
    ['summit', readBack],
    ['yes, {300} submitted', s => (s.tried.includes(0) || s.number === 2) && s.question.pending === null, true],
    ['no, stop. {300} Go to dashboard', s => s.mode === 'choosing'],
  ],
}
const scene = process.argv[3] ?? 'lesson', turns = scenes[scene]

const jobs = turns.map(([text], i) => ({ file: path.join(out, `${scene}-${i}.wav`), ssml: `<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US"><voice name="Microsoft ${i % 2 ? 'Zira' : 'David'} Desktop">${text.replace(/\{(\d+)\}/g, '<break time="$1ms"/>')}</voice></speak>` }))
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
    send(data) { if (data === '{"type":"quiet"}') log.push({ at: performance.now(), type: 'silent' }); super.send(data) }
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
const shots = scene === 'quiz' ? { 1: 'subject', 4: 'chosen', 5: 'read-back' } : { 3: 'lesson', 4: 'solid', 7: 'quiz' }
for (const [i, [text, check, wait]] of turns.entries()) {
  // Interrupt the tutor, without waiting for it to finish. A learner may. A yes waits for the read-back.
  if (wait) { await page.waitForFunction(() => log.findLastIndex(m => m.type === 'silent') > log.findLastIndex(m => m.type === 'end' || m.type === 'line'), null, { timeout: 30000 }).catch(() => console.log('(the tutor did not fall silent)')); await page.waitForTimeout(500) }
  const from = await page.evaluate(() => log.length)
  await page.evaluate(data => speak(data), readFileSync(jobs[i].file).toString('base64'))
  let state = { all: '(no reply)', tried: [] }
  try {
    await page.waitForFunction(start => { const h = log.findIndex((m, n) => n >= start && m.type === 'heard'); return h >= 0 && log.slice(h).some(m => m.type === 'end' || m.type === 'stopped') }, from, { timeout: 15000 })
    state = await page.evaluate(start => {
      const mine = log.slice(start), heard = mine.findLast(m => m.type === 'heard'), after = mine.slice(mine.indexOf(heard)), lines = after.filter(m => m.type === 'line'), view = mine.findLast(m => m.type === 'view')
      const quiet = mine.find(m => m.type === 'stop' && m.at > spokeAt)
      return { stopped: after.some(m => m.type === 'stopped'), quietAfter: quiet && (quiet.at - spokeAt) / 1000, heard: heard.text, all: lines.map(l => l.text).join(' '), wait: (lines[0]?.at - spokeAt) / 1000, ...view, number: view.question?.number, tried: view.question?.tried ?? [] }
    }, from)
  } catch { state.heard = await page.evaluate(start => JSON.stringify(log.slice(start).map(m => m.type)), from) }
  const good = Boolean(check(state)); done++; failed += !good; inARow = good ? 0 : inARow + 1
  if (state.wait) waits.push(state.wait)
  console.log(`${good ? 'ok  ' : 'FAIL'} "${text}" heard "${state.heard}" [${state.mode}] ${state.wait?.toFixed(1)}s: ${state.stopped ? `silent ${state.quietAfter?.toFixed(1)} s after the word` : state.all.slice(0, 130)}`)
  if (inARow === 3) { console.log('Stopping after three misses in a row.'); break }
  if (shots[i]) { await page.waitForTimeout(2200); await page.screenshot({ path: path.join(out, `${shots[i]}.png`) }) }
}
await browser.close()
waits.sort((a, b) => a - b)
console.log(`${done - failed} of ${turns.length} turns as expected. Reply starts ${waits[waits.length >> 1]?.toFixed(1)} s after the learner stops (middle value), slowest ${waits.at(-1)?.toFixed(1)} s. Page errors: ${errors.length ? errors.join(' | ') : 'none'}`)
process.exit(failed || errors.length ? 1 : 0)
