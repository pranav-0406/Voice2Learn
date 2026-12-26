/**
 * Measures when the app decides that a learner has finished, on an exact clock.
 *
 *   node e2e/benchmark/turns.mjs [--before <folder with the old endpoint.ts>] [--out results.jsonl]
 *
 * Every sound is a synthetic loudness curve and every transcript is made from the word times, so
 * this measures the timing rules and nothing else: no recogniser, no real voice, no real room.
 * All versions get exactly the same sounds. The seeds are fixed, so a run can be repeated.
 *
 * "After" is the app's own `Listener`, driven frame by frame. The earlier versions had no such
 * part, so `replay` repeats what their capture code did: one recording for each request, with the
 * microphone closed in between.
 */
import { timingFor, type Completeness, type Timing } from '../../src/voice/endpoint'
import { FRAME_MS, SpeechLevel } from '../../src/voice/level'
import { Listener } from '../../src/voice/listener'

export interface Word { text: string; from: number; to: number; loud: number }
export interface Scene {
  group: string
  name: string
  words: Word[]
  /** One request. Everything in it belongs together. */
  sentence: string
  noise: number
  bumps: Array<{ from: number; to: number; loud: number }>
  /** Somebody else in the room. */
  others?: boolean
  length: number
  seed: number
}

export const random = (seed: number) => () => {
  seed = (seed + 0x6d2b79f5) | 0
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}

const syllables = (word: string) => Math.max(1, word.match(/[aeiouy]+/gi)?.length ?? 1)

/** Words one after another. A number is a pause in milliseconds. */
export function speak(parts: Array<string | number>, start: number, loud: number, slow = 1): Word[] {
  const words: Word[] = []
  let at = start
  for (const part of parts) {
    if (typeof part === 'number') {
      at += part
      continue
    }
    for (const text of part.split(' ')) {
      const long = (80 + 140 * syllables(text)) * slow
      words.push({ text, from: at, to: at + long, loud })
      at += long + 40 * slow
    }
    at -= 40 * slow
  }
  return words
}

/** Loudness at one moment: each syllable swells and fades, the end of a word is soft, and the room is always there. */
const played = new Map<string, Float64Array>()
export function levels(scene: Scene, frameMs: number): Float64Array {
  // Every version hears the same sound, so it is made once.
  const id = JSON.stringify([scene, frameMs])
  const known = played.get(id)
  if (known) return known
  const next = random(scene.seed)
  const out = new Float64Array(Math.ceil(scene.length / frameMs))
  for (let i = 0; i < out.length; i++) {
    const now = i * frameMs
    let voice = 0
    for (const { text, from, to, loud } of scene.words) {
      if (now < from || now >= to) continue
      const place = ((now - from) / (to - from)) * syllables(text)
      const last = Math.floor(place) === syllables(text) - 1
      voice = Math.max(voice, loud * (0.18 + 0.82 * Math.sin(Math.PI * (place % 1)) ** 1.2) * (last && syllables(text) > 1 ? 0.55 : 1))
    }
    for (const { from, to, loud } of scene.bumps) if (now >= from && now < to) voice = Math.max(voice, loud)
    const wave = 1 + 0.12 * (next() + next() + next() - 1.5) * 2
    out[i] = Math.hypot(voice, scene.noise * wave)
  }
  played.set(id, out)
  return out
}

/** Plays a scene to one version of the app. `stt` gives the time that each transcription takes. */
export interface Version {
  name: string
  play(scene: Scene, stt: (call: number) => number): Promise<Result>
}

interface OldRules {
  name: string
  frameMs: number
  gate(least: number): { open(): void; next(level: number, sinceOpen: number): boolean }
  endpointer(now: number): {
    step(now: number, loud: boolean): string | null
    finishPreview(verdict: Completeness): boolean
    readonly hasSpeech: boolean
  }
  verdict(text: string): Completeness
}

/** Time without a microphone before each new recording: 250 ms of waiting, and opening it. */
const REOPEN_MS = 310

const LEAST = 0.008

/** The loudness rule before this work: the first 200 ms of each recording set one limit. */
const firstMomentsGate = () => {
  let sum = 0
  let count = 0
  let limit = LEAST
  return {
    open: () => { sum = 0; count = 0; limit = LEAST },
    next: (level: number, sinceOpen: number) => {
      if (sinceOpen < 200) {
        sum += level
        count += 1
        if (count > 4) limit = Math.min(0.016, Math.max(LEAST, (sum / count) * 1.3))
      }
      return level >= limit
    },
  }
}

/** The simplest rule there is: stop after a fixed silence, then transcribe with the microphone off. */
class FixedSilence {
  hasSpeech = false
  private loudSince: number | null = null
  private quietSince = 0
  private asked = false
  constructor(private startedAt: number, private limit: number) {}
  step(now: number, loud: boolean) {
    if (this.asked) return null
    if (loud) {
      this.loudSince ??= now
      if (now - this.loudSince >= 180) this.hasSpeech = true
      this.quietSince = now
    } else this.loudSince = null
    if (!this.hasSpeech) return now - this.startedAt >= 6500 ? 'restart' : null
    if (now - this.quietSince < this.limit && now - this.startedAt < 15_000) return null
    this.asked = true
    return 'preview'
  }
  finishPreview() { return true }
}

export const fixed = (limit: number): Version => replay({
  name: `fixed ${limit} ms`, frameMs: 1000 / 60, gate: firstMomentsGate,
  endpointer: now => new FixedSilence(now, limit), verdict: () => 'complete',
})

/** The three functions of the old `endpoint.ts` that its capture code used. */
export interface OldCode {
  Endpointer: new (now: number, timing: Timing) => ReturnType<OldRules['endpointer']>
  completeness(text: string, choices: string[]): Completeness
  timingFor(): Timing
}

export const before = (old: OldCode): Version => replay({
  name: 'before (eacdcfc)', frameMs: 1000 / 60, gate: firstMomentsGate,
  endpointer: now => new old.Endpointer(now, old.timingFor()),
  verdict: text => old.completeness(text, CHOICES),
})

export const CHOICES = ['Olive Ridley', 'Hawksbill', 'Leatherback', 'Green Sea Turtle']

export interface Result {
  heard: Array<{ text: string; decided: number; visible: number }>
  checks: number
}

const INTERPRET_MS = 40

/** What a recogniser would write for the sound between two moments. A word cut in half is lost. */
const wordsBetween = (scene: Scene, from: number, to: number) =>
  scene.words
    .filter(word => word.to - Math.max(word.from, from) >= 0.7 * (word.to - word.from) && word.to <= to + 0.3 * (word.to - word.from))
    .map(word => word.text).join(' ')

export const after = (states: Map<string, Completeness>, timing: Timing = timingFor(), name = 'after'): Version => ({
  name,
  async play(scene, stt) {
    const result: Result = { heard: [], checks: 0 }
    let now = 0
    let serverFree = 0
    // A request that the app has given up still keeps the recogniser busy.
    const waiting: Array<{ ready: number; answer: () => void }> = []
    const listener = new Listener(new SpeechLevel(LEAST), {
      transcribe: from => new Promise((resolve, reject) => {
        result.checks += 1
        const text = wordsBetween(scene, from, now)
        serverFree = Math.max(now, serverFree) + stt(result.checks)
        waiting.push({
          ready: serverFree,
          answer: () => (text ? resolve({ text, turn: states.get(text) }) : reject(new Error('No speech was detected'))),
        })
      }),
      timing: () => timing,
      choices: () => CHOICES,
      scope: () => '',
      changed: () => undefined,
      finished: turn => {
        if (turn.text && !turn.cutShort) result.heard.push({ text: turn.text, decided: now, visible: now + INTERPRET_MS })
      },
    })
    for (const level of levels(scene, FRAME_MS)) {
      now += FRAME_MS
      while (waiting.length && waiting[0].ready <= now) {
        waiting.shift()?.answer()
        for (let i = 0; i < 4; i++) await null
      }
      listener.frame(level)
    }
    listener.close()
    return result
  },
})

function replay(rules: OldRules): Version {
  return { name: rules.name, play: async (scene, stt) => replayScene(scene, rules, stt) }
}

function replayScene(scene: Scene, rules: OldRules, stt: (call: number) => number): Result {
  const { frameMs } = rules
  const sound = levels(scene, frameMs)
  const gate = rules.gate(LEAST)
  const result: Result = { heard: [], checks: 0 }
  let openedAt = 0
  let closedUntil = 0
  let serverFree = 0
  let turn = rules.endpointer(0)
  let pending: { ready: number; text: string } | null = null
  let transcript = ''
  let decidedAt = 0
  // The fixed rule closes the microphone first, and transcribes after that.
  const closesFirst = turn instanceof FixedSilence
  gate.open()

  const finish = (now: number) => {
    if (transcript) result.heard.push({ text: transcript, decided: decidedAt || now, visible: now + INTERPRET_MS })
    closedUntil = now + (transcript ? INTERPRET_MS : 0) + REOPEN_MS
    pending = null
    transcript = ''
    decidedAt = 0
    openedAt = closedUntil
    turn = rules.endpointer(openedAt)
    gate.open()
  }

  for (let i = 0; i < sound.length; i++) {
    const now = i * frameMs
    if (now < closedUntil) continue
    const loud = gate.next(sound[i], now - openedAt)
    if (pending && now >= pending.ready) {
      transcript = pending.text
      pending = null
      if (closesFirst || turn.finishPreview(rules.verdict(transcript))) {
        finish(now)
        continue
      }
    }
    if (closesFirst && pending) continue
    const action = turn.step(now, loud)
    if (action === 'preview') {
      result.checks += 1
      // One recogniser works on one recording at a time.
      serverFree = Math.max(now, serverFree) + stt(result.checks)
      pending = { ready: serverFree, text: wordsBetween(scene, openedAt, now) }
      if (closesFirst) decidedAt = now
    }
    if (action === 'resume') {
      pending = null
      transcript = ''
    }
    if (action === 'commit' || action === 'restart') finish(now)
  }
  return result
}

const GAINS = { soft: 0.02, usual: 0.06, loud: 0.18 }
const ROOMS = { quiet: 0.001, room: 0.004, fan: 0.012 }
export const PAUSES = [200, 500, 950, 1500, 2000, 3000]

/** Development sentences. None is from the locked command set. */
const IN_TWO_PARTS: Array<[string, string]> = [
  ['option', 'b'], ['read the', 'last option'], ['open', 'science'], ['i think it is', 'the second one'],
  ['go to the', 'next question'], ['no i meant', 'option c'], ['read the last', 'option'], ['scroll', 'down a little'],
  // The first part is a request of its own, so only waiting can tell.
  ['option b', 'sorry option c'], ['next', 'chapter'], ['open science', 'chapter two'], ['read the question', 'again please'],
]
const SHORT = ['yes', 'no', 'b', 'pause', 'submit answer', 'read the last option', 'next question', 'what is evaporation', 'leatherback']

export function scenes(): Scene[] {
  const list: Scene[] = []
  let seed = 1
  const add = (group: string, name: string, parts: Array<string | number>, { loud = GAINS.usual, noise = ROOMS.room, slow = 1, bumps = [] as Scene['bumps'], others = false, start }: { loud?: number; noise?: number; slow?: number; bumps?: Scene['bumps']; others?: boolean; start?: number } = {}) => {
    seed += 1
    // Somewhere in the first nine seconds, so that some learners begin while the old app reopens the microphone.
    const at = start ?? 1000 + random(seed * 7919)() * 8000
    const words = speak(parts, at, loud, slow)
    const end = words.at(-1)?.to ?? 20_000
    list.push({ group, name, words, sentence: words.map(word => word.text).join(' '), noise, others, seed, length: end + 32_000, bumps: bumps.map(b => ({ ...b, from: at + b.from, to: at + b.to })) })
  }
  for (const [first, second] of IN_TWO_PARTS)
    for (const pause of PAUSES)
      for (const loud of Object.values(GAINS)) add(`pause ${pause}`, `${first} | ${second}`, [first, pause, second], { loud, noise: loud === GAINS.soft ? ROOMS.quiet : ROOMS.room })
  for (const text of SHORT)
    for (const [gain, loud] of Object.entries(GAINS))
      for (const [room, noise] of Object.entries(ROOMS)) {
        if (loud / noise < 1.7) continue
        add(gain === 'soft' && room === 'fan' ? 'soft voice, fan' : `no pause, ${room}`, text, [text], { loud, noise })
      }
  for (const text of SHORT)
    for (const noise of [0.02, 0.03]) add('strong fan', text, [text], { noise })
  for (const loud of Object.values(GAINS)) {
    add('repeated sound', 'o o option b', ['o', 300, 'o', 300, 'option b'], { loud, noise: ROOMS.quiet })
    add('repeated sound', 'op op option c', ['op', 700, 'op', 700, 'option c'], { loud, noise: ROOMS.quiet })
    add('slow speaker', 'read the last option', ['read', 700, 'the', 800, 'last', 700, 'option'], { loud, slow: 1.6, noise: ROOMS.quiet })
    add('slow speaker', 'open science chapter two', ['open', 900, 'science', 900, 'chapter', 900, 'two'], { loud, slow: 1.6, noise: ROOMS.quiet })
    add('breath in the pause', 'option | b', ['option', 1700, 'b'], { loud, noise: ROOMS.quiet, bumps: [{ from: 800, to: 1300, loud: loud * 0.12 }] })
    add('door in the pause', 'open | english', ['open', 1800, 'english'], { loud, bumps: [{ from: 1200, to: 1280, loud: 0.2 }] })
  }
  for (const [room, noise] of Object.entries({ ...ROOMS, 'strong fan': 0.03 })) add('nobody speaks', room, [], { noise, start: 0 })
  for (const long of [40, 80, 160, 300]) add('nobody speaks', `door ${long} ms`, [], { bumps: [{ from: 3000, to: 3000 + long, loud: 0.2 }], start: 0 })
  for (const loud of [0.006, 0.012, 0.03])
    add('others talk', `at ${loud}`, ['so then he said', 600, 'that the match was over', 900, 'and everybody went home'], { loud, others: true })
  return list
}

/** Every run of words that some version could hear. The server judges each one before the runs start. */
export function everyText(): string[] {
  const texts = new Set<string>()
  for (const { words } of scenes())
    for (let from = 0; from < words.length; from++)
      for (let to = from + 1; to <= words.length; to++) texts.add(words.slice(from, to).map(word => word.text).join(' '))
  return [...texts].sort()
}

export interface Judged { state: Completeness; command: string | null; intent: string }

export interface Row {
  rules: string
  stt: string
  group: string
  name: string
  seed: number
  loud: number | null
  noise: number
  sentence: string
  heard: string[]
  checks: number
  /** The first request had fewer words than the learner said. */
  early: boolean
  /** The complete sentence was never heard as one request. */
  missed: boolean
  /** The last word reached the recogniser in some request. */
  lastWord: boolean
  /** A request that is a different command from the complete sentence. */
  wrong: number
  /** The same words were acted on twice. */
  twice: boolean
  decidedMs: number | null
  visibleMs: number | null
}

/** Recognition times. "Typical" is what Whisper small took on the development laptop. */
export const RECOGNISERS: Record<string, (seed: number) => (call: number) => number> = {
  instant: () => () => 60,
  typical: seed => call => 2300 + random(seed * 31 + call)() * 1300,
  slow: seed => call => 7000 + random(seed * 31 + call)() * 3000,
}

export async function judge(scene: Scene, rules: Version, stt: string, judged: Record<string, Judged>): Promise<Row> {
  const { heard, checks } = await rules.play(scene, RECOGNISERS[stt](scene.seed))
  const end = scene.words.at(-1)?.to ?? 0
  const full = heard.find(turn => turn.text === scene.sentence)
  const wanted = judged[scene.sentence]?.command ?? null
  return {
    rules: rules.name, stt, group: scene.group, name: scene.name, seed: scene.seed,
    loud: scene.words[0]?.loud ?? null, noise: scene.noise, sentence: scene.sentence,
    heard: heard.map(turn => turn.text), checks,
    early: scene.words.length > 0 && heard.length > 0 && heard[0].text !== scene.sentence,
    missed: scene.words.length > 0 && !full,
    lastWord: scene.words.length === 0 || heard.some(turn => turn.text.split(' ').at(-1) === scene.words.at(-1)?.text),
    wrong: heard.filter(turn => turn.text !== scene.sentence && judged[turn.text]?.command && judged[turn.text].command !== wanted).length,
    twice: heard.some((turn, i) => heard.findIndex(other => other.text === turn.text) !== i),
    decidedMs: full ? Math.round(full.decided - end) : null,
    visibleMs: full ? Math.round(full.visible - end) : null,
  }
}

const percentile = (values: number[], part: number) => {
  const sorted = [...values].sort((a, b) => a - b)
  return sorted.length ? sorted[Math.min(sorted.length - 1, Math.ceil(part * sorted.length) - 1)] : null
}

export async function measure(judged: Record<string, Judged>, old: OldCode | null, explore = false) {
  const states = new Map(Object.entries(judged).map(([text, { state }]) => [text, state]))
  const usual = timingFor()
  const other = (change: Partial<Timing>) =>
    after(states, { ...usual, ...change }, `after, ${Object.entries(change).map(([key, ms]) => `${key} ${ms}`).join(', ')}`)
  const versions = [
    fixed(950), fixed(2000), ...(old ? [before(old)] : []), after(states),
    ...(explore
      ? [
          other({ preview: 600 }), other({ preview: 750 }), other({ complete: 1600 }), other({ complete: 2000 }),
          other({ unknown: 1600 }), other({ unknown: 2000 }), other({ unknown: 3000 }),
        ]
      : []),
  ]
  const all = scenes()
  const rows: Row[] = []
  for (const rules of versions)
    for (const stt of Object.keys(RECOGNISERS)) for (const scene of all) rows.push(await judge(scene, rules, stt, judged))

  const lines: string[] = []
  const table = (headings: Array<[string, number]>, cells: unknown[][]) =>
    [headings.map(([text]) => text), ...cells].forEach(row =>
      lines.push(row.map((cell, i) => String(cell ?? '-').padEnd(headings[i][1])).join('').trimEnd())
    )
  const summary = (some: Row[]) => {
    const count = (test: (row: Row) => boolean) => some.filter(test).length
    const times = (key: 'decidedMs' | 'visibleMs') => {
      const values = some.map(row => row[key]).filter((ms): ms is number => ms !== null)
      return `${percentile(values, 0.5)}/${percentile(values, 0.95)}`
    }
    return [
      `${count(row => !row.missed)}/${some.length}`, count(row => row.early), count(row => !row.heard.length),
      `${count(row => row.lastWord)}/${some.length}`, count(row => row.wrong > 0), count(row => row.twice),
      times('decidedMs'), times('visibleMs'), some.reduce((sum, row) => sum + row.checks, 0),
    ]
  }
  const SUMMARY: Array<[string, number]> = [
    ['whole', 10], ['early', 7], ['nothing', 9], ['last word', 11], ['wrong', 7], ['twice', 7],
    ['decided p50/p95', 17], ['visible p50/p95', 17], ['checks', 7],
  ]
  const spoken = rows.filter(row => row.sentence && row.group !== 'others talk')
  for (const [title, test] of [
    ['Ordinary and loud voices', (row: Row) => row.loud !== GAINS.soft],
    ['Soft voice', (row: Row) => row.loud === GAINS.soft],
  ] as const) {
    lines.push('', title)
    table([['rules', 26], ['speech to text', 16], ...SUMMARY], versions.flatMap(rules =>
      Object.keys(RECOGNISERS).map(stt => [
        rules.name, stt, ...summary(spoken.filter(row => row.rules === rules.name && row.stt === stt && test(row))),
      ])
    ))
  }
  lines.push('', 'Heard as one complete request, by kind of sentence (typical speech to text)')
  const main = versions.slice(0, old ? 4 : 3)
  table([['', 24], ...main.map(({ name }): [string, number] => [name, 20])], [...new Set(all.map(scene => scene.group))].map(group => [
    group,
    ...main.map(({ name }) => {
      const some = rows.filter(row => row.rules === name && row.stt === 'typical' && row.group === group)
      const isSpeech = some.some(row => row.sentence) && group !== 'others talk'
      return isSpeech ? `${some.filter(row => !row.missed).length}/${some.length}` : `${some.filter(row => row.checks > 0).length}/${some.length} checked`
    }),
  ]))
  return { rows, table: lines.join('\n') }
}
