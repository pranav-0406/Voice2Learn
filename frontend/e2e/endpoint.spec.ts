import { expect, test } from '@playwright/test'
import {
  completeness,
  Endpointer,
  learnPace,
  paceOf,
  timingFor,
  type Completeness,
  type EndpointAction,
} from '../src/voice/endpoint'

const STATES = ['Solid', 'Liquid', 'Gas', 'Solid and liquid']

const words: Array<[string, Completeness]> = [
  ['option B', 'complete'],
  ['Liquid.', 'complete'],
  ['submit answer', 'complete'],
  ['Yes.', 'complete'],
  ['option', 'incomplete'],
  ['Option...', 'incomplete'],
  ['OO', 'incomplete'],
  ['the answer is', 'incomplete'],
  ['option B, sorry', 'incomplete'],
  ['submit my', 'incomplete'],
  ['option B, um', 'incomplete'],
  ['solid and', 'incomplete'],
  // May be the start of "Solid and liquid"
  ['solid', 'unknown'],
  ['anything except liquid', 'unknown'],
  ['purple elephants', 'unknown'],
]
for (const [spoken, expected] of words) {
  test(`"${spoken}" is ${expected}`, () => {
    expect(completeness(spoken, STATES)).toBe(expected)
  })
}

/** Plays alternating sound and silence, starting with sound, at 60 frames a second. */
function run(
  lengths: number[],
  verdicts: Completeness[],
  { previewTakes = 2800, pace = 0 }: { previewTakes?: number; pace?: number } = {}
) {
  const endpointer = new Endpointer(0, timingFor(pace))
  const log: Array<[NonNullable<EndpointAction> | 'commit', number]> = []
  let readyAt: number | null = null
  let edge = 0
  const edges = lengths.map(ms => (edge += ms))
  for (let now = 0; now < 60_000; now += 1000 / 60) {
    if (readyAt !== null && now >= readyAt) {
      readyAt = null
      if (endpointer.finishPreview(verdicts.shift() ?? 'unknown')) {
        log.push(['commit', Math.round(now)])
        break
      }
    }
    const part = edges.findIndex(end => now < end)
    const action = endpointer.step(now, part !== -1 && part % 2 === 0)
    if (action) log.push([action, Math.round(now)])
    if (action === 'preview') readyAt = now + previewTakes
    if (action === 'resume') readyAt = null
    if (action === 'commit' || action === 'restart') break
  }
  return { log, actions: log.map(([action]) => action), end: log[log.length - 1]?.[1], endpointer }
}

test('a finished command is accepted as soon as its transcript is ready', () => {
  const { actions, end } = run([800], ['complete'])
  expect(actions).toEqual(['preview', 'commit'])
  expect(end).toBeGreaterThanOrEqual(800 + 950 + 2800)
  expect(end).toBeLessThan(800 + 950 + 2800 + 60)
})

test('a fast recogniser still leaves the minimum silence', () => {
  expect(run([800], ['complete'], { previewTakes: 50 }).end).toBeLessThan(800 + 950 + 120)
  expect(run([800], ['unknown'], { previewTakes: 50 }).end).toBeGreaterThanOrEqual(800 + 1600)
})

for (const pause of [1000, 1500, 2000, 3000, 3600]) {
  test(`a ${pause} ms pause inside a command keeps one utterance`, () => {
    const { actions, endpointer } = run([600, pause, 400], ['incomplete', 'complete'].slice(pause < 3750 ? 1 : 0) as Completeness[])
    expect(actions).toEqual(['preview', 'resume', 'preview', 'commit'])
    expect(endpointer.pauses).toHaveLength(1)
    expect(Math.abs(endpointer.pauses[0] - pause)).toBeLessThan(60)
  })
}

test('an unfinished command waits longer, then ends so the app can ask', () => {
  const { actions, end } = run([600], ['incomplete'], { previewTakes: 500 })
  expect(actions).toEqual(['preview', 'commit'])
  expect(end).toBeGreaterThanOrEqual(600 + 4000)
  expect(end).toBeLessThan(600 + 4000 + 60)
})

test('a click during the wait does not count as speech', () => {
  expect(run([800, 1200, 60], ['complete']).actions).toEqual(['preview', 'commit'])
})

/** Speech until 400 ms, a second sound, and one preview that finishes at a chosen moment. */
function resumeAt(soundStart: number, soundMs: number, previewDone: number) {
  const endpointer = new Endpointer(0, timingFor())
  const log: Array<[EndpointAction, number]> = []
  for (let now = 0; now <= 6000; now += 20) {
    if (now === previewDone && !log.some(([action]) => action === 'resume')) endpointer.finishPreview('complete')
    const action = endpointer.step(now, now < 400 || (now >= soundStart && now < soundStart + soundMs))
    if (action) log.push([action, now])
    if (action === 'commit') break
  }
  return log
}

test("Codex's case: a preview that finishes just after speech resumes is not accepted", () => {
  expect(resumeAt(1600, 400, 1620).map(([action]) => action).slice(0, 2)).toEqual(['preview', 'resume'])
})

test('an early transcript is never accepted once speech has resumed, at any timing', () => {
  let checked = 0
  for (let previewDone = 1380; previewDone <= 2600; previewDone += 20) {
    for (let soundStart = 1380; soundStart <= previewDone; soundStart += 20) {
      const [, second] = resumeAt(soundStart, 200, previewDone)
      expect(second[0], `sound at ${soundStart}, preview done at ${previewDone}`).toBe('resume')
      checked++
    }
  }
  expect(checked).toBeGreaterThan(1000)
})

test('a click delays the decision by at most its own length twice over', () => {
  const quiet = resumeAt(9000, 0, 1620)[1][1]
  for (const click of [20, 40, 60, 80]) {
    const [, second] = resumeAt(1600, click, 1620)
    expect(second[0]).toBe('commit')
    expect(second[1] - quiet).toBeLessThanOrEqual(2 * click + 20)
  }
})

test('steady noise cannot hold the microphone open', () => {
  const understood = run([60_000], ['complete'])
  expect(understood.actions).toEqual(['preview', 'commit'])
  const notUnderstood = run([60_000], [])
  expect(notUnderstood.actions.at(-1)).toBe('commit')
  expect(notUnderstood.end).toBeLessThan(15_000 + 2 * 2800 + 100)
})

test('a segment without speech restarts', () => {
  expect(run([100], []).actions).toEqual(['restart'])
})

test('learned pauses only ever add time, within limits', () => {
  const pace = (longestPauses: number[], extraTime = false) => paceOf({ longestPauses, extraTime })
  expect(pace([])).toBe(0)
  // One slow sentence is not a habit.
  expect(pace([0, 0, 2000, 0])).toBe(0)
  expect(pace([0, 1600, 0, 2000])).toBe(2000)
  expect(pace(Array(20).fill(50_000))).toBe(3000)
  expect(pace([], true)).toBe(2500)
  const usual = timingFor()
  for (const ms of [0, 500, 2000, 3000]) {
    const timing = timingFor(ms)
    for (const key of ['preview', 'complete', 'unknown', 'incomplete'] as const) {
      expect(timing[key]).toBeGreaterThanOrEqual(usual[key])
    }
    expect(timing.incomplete).toBeLessThanOrEqual(8000)
  }
})

test('a learner with long pauses gets longer to continue', () => {
  const lengths = [600, 5000, 400]
  expect(run(lengths, ['incomplete', 'complete'], { previewTakes: 500 }).actions).toEqual(['preview', 'commit'])
  expect(run(lengths, ['incomplete', 'complete'], { previewTakes: 500, pace: 3000 }).actions).toEqual([
    'preview', 'resume', 'preview', 'commit',
  ])
})

const NEW = { longestPauses: [] as number[], extraTime: false }
const said = (...pauses: number[]) => ({ verdict: 'complete' as const, endedInSilence: true, pauses })

test('failures, time limits and unfinished commands teach nothing', () => {
  let profile = NEW
  for (let i = 0; i < 20; i++) {
    profile = learnPace(profile, { verdict: 'incomplete', endedInSilence: true, pauses: [] })
    profile = learnPace(profile, { verdict: 'incomplete', endedInSilence: true, pauses: [3000] })
    profile = learnPace(profile, { verdict: 'unknown', endedInSilence: true, pauses: [2500] })
    profile = learnPace(profile, { verdict: null, endedInSilence: true, pauses: [2500] })
    profile = learnPace(profile, { verdict: 'complete', endedInSilence: false, pauses: [2500] })
  }
  expect(profile).toEqual(NEW)
  expect(timingFor(paceOf(profile)).complete).toBe(950)
})

test('the wait grows for observed pauses and shrinks again for fluent speech', () => {
  let profile = learnPace(learnPace(NEW, said(1600)), said(400, 1500))
  expect(timingFor(paceOf(profile)).complete).toBe(1875)
  let sentences = 0
  while (paceOf(profile) > 0) {
    profile = learnPace({ ...profile, longestPauses: profile.longestPauses.slice(-9) }, said())
    sentences++
  }
  // Ten sentences are kept, so the older pause leaves after nine fluent ones.
  expect(sentences).toBeLessThanOrEqual(9)
  expect(timingFor(paceOf(profile)).complete).toBe(950)
})

test("learning never changes the learner's own choice of extra time", () => {
  let profile = { ...NEW, extraTime: true }
  for (let i = 0; i < 12; i++) profile = learnPace(profile, said())
  expect(profile.extraTime).toBe(true)
  expect(timingFor(paceOf(profile)).complete).toBe(2500)
})
