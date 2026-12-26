import { expect, test } from '@playwright/test'
import { timingFor, type Completeness } from '../src/voice/endpoint'
import { FRAME_MS, SpeechLevel } from '../src/voice/level'
import {
  KEPT_BEFORE_SPEECH_MS,
  Listener,
  RECOGNITION_LIMIT_MS,
  RecognitionTooSlow,
  type FinishedTurn,
  type ListenerState,
} from '../src/voice/listener'
import { loudness, RecentSound, wavFile } from '../src/voice/microphone'

/**
 * Plays sound levels into the real listener. All times are sound times, so a run gives the same
 * result on a slow computer. Recognition answers when the test says so.
 */
const VOICE = 0.05
const ROOM = 0.001

interface Check {
  from: number
  at: number
  aborted: () => boolean
  answer: (text: string, turn?: Completeness) => Promise<void>
  fail: (cause: unknown) => Promise<void>
}

function setUp({ settle = 0, choices = [] as string[], pace = 0, knownRoom = 0 } = {}) {
  let now = 0
  // The app measures the room once for a whole session, and not again for every request.
  const level = new SpeechLevel(0.008)
  for (let heard = 0; knownRoom && heard < 3000; heard += FRAME_MS) level.next(knownRoom)
  let screen = 'first screen'
  const checks: Check[] = []
  const finished: Array<FinishedTurn & { at: number }> = []
  const shown: ListenerState[] = []
  let begun = 0
  // Lets the listener take in a reply before the next sound arrives.
  const settled = () => new Promise<void>(resolve => setImmediate(resolve))
  const listener = new Listener(
    level,
    {
      transcribe: (from, signal) =>
        new Promise((resolve, reject) => {
          checks.push({
            from,
            at: now,
            aborted: () => signal.aborted,
            answer: (text, turn = 'unknown') => (resolve({ text, turn }), settled()),
            fail: cause => (reject(cause), settled()),
          })
        }),
      timing: () => timingFor(pace),
      choices: () => choices,
      scope: () => screen,
      changed: state => shown.push(state),
      began: () => (begun += 1),
      finished: turn => finished.push({ ...turn, at: now }),
    },
    settle
  )
  const play = (ms: number, level: number) => {
    for (const end = now + ms; now < end; ) {
      now += FRAME_MS
      listener.frame(level)
    }
  }
  return {
    listener,
    checks,
    finished,
    shown,
    say: (ms: number, level = VOICE) => play(ms, level),
    /** Speech has a dip between syllables. A sound without any is a fan. */
    talk: (ms: number) => {
      for (const end = now + ms; now < end; ) {
        play(160, VOICE)
        play(40, 0.004)
      }
    },
    wait: (ms: number, level = ROOM) => play(ms, level),
    now: () => now,
    begun: () => begun,
    show: (next: string) => (screen = next),
  }
}

test('a short "yes" is checked with the sound before it, and finishes once', async () => {
  const learner = setUp()
  learner.wait(2000)
  learner.say(200)
  learner.wait(1000)
  expect(learner.checks).toHaveLength(1)
  // The first sound of a word is often too soft to notice.
  expect(learner.checks[0].from).toBeLessThanOrEqual(2020 - KEPT_BEFORE_SPEECH_MS + FRAME_MS)
  await learner.checks[0].answer('yes')
  learner.wait(10_000)
  expect(learner.finished.map(({ text, verdict }) => [text, verdict])).toEqual([['yes', 'complete']])
  expect(learner.checks).toHaveLength(1)
})

test('words said during a check replace it, and its late answer is ignored', async () => {
  const learner = setUp({ choices: ['Red', 'Blue', 'Green'] })
  learner.say(600)
  learner.wait(1000)
  learner.say(600)
  expect(learner.checks[0].aborted()).toBe(true)
  learner.wait(1000)
  // The new check covers the whole turn. The answers arrive in the wrong order.
  expect(learner.checks).toHaveLength(2)
  expect(learner.checks[1].from).toBe(learner.checks[0].from)
  await learner.checks[1].answer('option B, sorry, C')
  await learner.checks[0].answer('option B', 'complete')
  learner.wait(6000)
  expect(learner.finished.map(turn => turn.text)).toEqual(['option B, sorry, C'])
})

test('an answer that arrives after the turn has ended changes nothing', async () => {
  const learner = setUp()
  learner.say(600)
  learner.wait(1000)
  learner.wait(RECOGNITION_LIMIT_MS)
  expect(learner.checks[0].aborted()).toBe(true)
  learner.wait(3000)
  expect(learner.finished).toHaveLength(1)
  expect(learner.finished[0].text).toBeNull()
  expect(learner.finished[0].failure).toBeInstanceOf(RecognitionTooSlow)
  await learner.checks[0].answer('submit answer', 'complete')
  learner.wait(5000)
  expect(learner.finished).toHaveLength(1)
})

test('a failed check is reported once, and speaking on tries the whole turn again', async () => {
  const learner = setUp()
  learner.say(600)
  learner.wait(1000)
  await learner.checks[0].fail(new TypeError('Failed to fetch'))
  learner.say(400)
  learner.wait(1000)
  expect(learner.finished).toHaveLength(0)
  expect(learner.checks[1].from).toBe(learner.checks[0].from)
  await learner.checks[1].fail(new TypeError('Failed to fetch'))
  learner.wait(5000)
  expect(learner.finished).toHaveLength(1)
  expect(learner.finished[0].failure).toBeInstanceOf(TypeError)
})

test('the next request can start while the first one is still being ended', async () => {
  const learner = setUp()
  learner.say(600)
  learner.wait(1000)
  await learner.checks[0].answer('next', 'complete')
  learner.wait(100)
  expect(learner.finished).toHaveLength(1)
  learner.say(600)
  learner.wait(1000)
  await learner.checks[1].answer('read the question', 'complete')
  learner.wait(500)
  expect(learner.finished.map(turn => turn.text)).toEqual(['next', 'read the question'])
  expect(learner.finished.map(turn => turn.id)).toEqual([0, 1])
  // None of the first request is heard again with the second.
  expect(learner.checks[1].from).toBeGreaterThanOrEqual(learner.checks[0].at)
})

test('a turn belongs to the screen that was open when it began', async () => {
  const learner = setUp()
  learner.say(600)
  learner.show('second screen')
  learner.wait(1000)
  await learner.checks[0].answer('option B', 'complete')
  learner.wait(500)
  expect(learner.finished[0].scope).toBe('first screen')
})

test('stopping ends the check, and nothing can finish after it', async () => {
  const learner = setUp()
  learner.say(600)
  learner.wait(1000)
  learner.listener.close()
  expect(learner.checks[0].aborted()).toBe(true)
  await learner.checks[0].answer('log out', 'complete')
  learner.wait(5000)
  expect(learner.finished).toHaveLength(0)
})

test('the last echo of the app is not part of what the learner says', async () => {
  const learner = setUp({ settle: 240 })
  learner.say(240)
  learner.wait(400)
  learner.say(400)
  learner.wait(1000)
  expect(learner.checks).toHaveLength(1)
  expect(learner.checks[0].from).toBeGreaterThanOrEqual(240)
})

test('a knock, a quiet room and a steady fan are not sent anywhere', () => {
  for (const room of [ROOM, 0.004, 0.02]) {
    const learner = setUp()
    learner.wait(5000, room)
    learner.say(80, room + 0.1)
    learner.wait(10_000, room)
    expect(learner.checks, `room ${room}`).toHaveLength(0)
  }
})

for (const [voice, room] of [
  [0.5, ROOM],
  [VOICE, ROOM],
  [0.02, ROOM],
  [0.05, 0.01],
  [0.12, 0.03],
]) {
  test(`the same words end at the same time with a voice of ${voice} in a room of ${room}`, async () => {
    const learner = setUp({ knownRoom: room })
    learner.wait(1000, room)
    learner.say(700, voice)
    const spokenUntil = learner.now()
    learner.wait(1200, room)
    expect(learner.checks).toHaveLength(1)
    expect(learner.checks[0].at - spokenUntil).toBeGreaterThanOrEqual(900)
    expect(learner.checks[0].at - spokenUntil).toBeLessThanOrEqual(1200)
    await learner.checks[0].answer('help', 'complete')
    learner.wait(100, room)
    expect(learner.finished).toHaveLength(1)
  })
}

test('switching voice on beside a loud fan costs one empty check at most', async () => {
  const learner = setUp()
  learner.wait(4000, 0.03)
  expect(learner.checks).toHaveLength(1)
  await learner.checks[0].fail(new Error('No speech'))
  learner.wait(20_000, 0.03)
  expect(learner.checks).toHaveLength(1)
  expect(learner.finished).toHaveLength(1)
  learner.say(700, 0.12)
  learner.wait(1200, 0.03)
  await learner.checks[1].answer('help', 'complete')
  learner.wait(100, 0.03)
  expect(learner.finished.map(turn => turn.text)).toEqual([null, 'help'])
})

test('"open" and a long breath become one request', async () => {
  const learner = setUp()
  learner.say(400)
  learner.wait(1000)
  await learner.checks[0].answer('open', 'incomplete')
  learner.wait(2000)
  expect(learner.shown.at(-1)).toMatchObject({ phase: 'pausing', unfinished: 'open' })
  learner.say(700)
  expect(learner.shown.at(-1)?.unfinished).toBe('')
  learner.wait(1000)
  await learner.checks[1].answer('open science', 'unknown')
  learner.wait(3000)
  expect(learner.finished.map(turn => turn.text)).toEqual(['open science'])
})

test('only pauses inside a turn count, and a slow recogniser is not a pause', async () => {
  const learner = setUp()
  learner.say(500)
  learner.wait(700)
  learner.say(500)
  learner.wait(9000)
  await learner.checks[0].answer('go home', 'complete')
  learner.wait(200)
  const [turn] = learner.finished
  expect(turn.pauses).toHaveLength(1)
  expect(turn.pauses[0]).toBeGreaterThan(550)
  expect(turn.pauses[0]).toBeLessThan(800)
})

test('a pause is learned when words follow it, and not when a knock does', async () => {
  for (const [after, learned] of [['go home', 0], ['go home please', 1]] as const) {
    const learner = setUp()
    learner.say(500)
    learner.wait(1200)
    await learner.checks[0].answer('go home')
    learner.say(400)
    learner.wait(1200)
    await learner.checks[1].answer(after, 'complete')
    learner.wait(5000)
    expect(learner.finished).toHaveLength(1)
    expect(learner.finished[0].pauses).toHaveLength(learned)
    expect(learner.begun()).toBe(1)
  }
})

test('sound that never stops ends at the time limit and is marked as cut short', async () => {
  const learner = setUp()
  learner.talk(21_000)
  // Nothing is worked out before the end, so half a sentence can never act.
  expect(learner.checks).toHaveLength(1)
  learner.talk(1000)
  await learner.checks[0].answer('submit answer', 'complete')
  expect(learner.finished).toHaveLength(1)
  expect(learner.finished[0].cutShort).toBe(true)
  // The next request is heard as usual.
  learner.wait(1000)
  learner.talk(600)
  learner.wait(1000)
  await learner.checks.at(-1)!.answer('next', 'complete')
  learner.wait(200)
  expect(learner.finished.at(-1)).toMatchObject({ text: 'next', cutShort: false })
})

test('kept sound is bounded and gives back exactly what was recorded', () => {
  const sound = new RecentSound(1000, 300)
  const sample = (n: number) => n / 4096
  let n = 0
  for (let frame = 0; frame < 40; frame += 1) sound.add(Float32Array.from({ length: 20 }, () => sample(n++)))
  const exact = (from: number, to: number) => Float32Array.from({ length: to - from }, (_, i) => sample(from + i))
  expect(sound.since(650)).toEqual(exact(650, 800))
  // Older sound is gone, so the oldest kept part is returned.
  expect(sound.since(0)).toEqual(exact(500, 800))
  expect(sound.since(900)).toHaveLength(0)
})

test('the file for the speech service is a valid WAV file', async () => {
  const file = wavFile(Float32Array.from([0, 1, -1, 2]), 16_000)
  const view = new DataView(await file.arrayBuffer())
  const text = (at: number) => String.fromCharCode(...[0, 1, 2, 3].map(i => view.getUint8(at + i)))
  expect([text(0), text(8), text(12), text(36)]).toEqual(['RIFF', 'WAVE', 'fmt ', 'data'])
  expect([view.getUint32(24, true), view.getUint16(34, true), view.getUint32(40, true)]).toEqual([16_000, 16, 8])
  // Too loud is held at the loudest value. It must not wrap round to the opposite sign.
  expect([0, 1, 2, 3].map(i => view.getInt16(44 + i * 2, true))).toEqual([0, 32_767, -32_767, 32_767])
  expect(loudness(Float32Array.from([0.5, -0.5]))).toBeCloseTo(0.5)
})
