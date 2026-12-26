import { matchQuizChoice, normalise, yesOrNo } from './quizAnswer'

/**
 * Decides when a learner has finished speaking.
 *
 * A fixed silence limit has to choose between cutting off "option ... B" and making
 * everyone wait. This looks at the words instead. After a short silence the audio so
 * far is transcribed while the microphone stays open (a "preview"):
 *  - the words make sense on their own: accept them
 *  - the words stop part-way, like "option" or "the answer is": wait longer
 *  - the learner speaks again: drop the preview and keep listening
 * Transcribing takes seconds on a laptop CPU, so most of this waiting is time the
 * learner was already spending.
 *
 * Silence is evidence and not proof. A learner who pauses for longer than these limits is
 * still cut off, and what they say next becomes a new request.
 */
export type Completeness = 'complete' | 'unknown' | 'incomplete'

/**
 * Whether the words heard so far are finished.
 *
 * `state` comes from the server with the transcript. It is made from the same phrases that run
 * the commands, so it knows every one of them. The browser adds only what the server is not
 * told: the options on screen.
 */
export function completeness(spoken: string, state: Completeness, choices: string[] = []): Completeness {
  // "Option B, um" and "option B, sorry" have a choice in them, and more to come.
  if (state === 'incomplete' && /[,…–—-]\s*$|\.{2,}\s*$|\b(?:u+m+|u+h+|e+r+m*|h+m+|sorry|wait|actually|mean|meant)\W*$/i.test(spoken)) {
    return 'incomplete'
  }
  const text = normalise(spoken)
  // "Go back" is a "no" while the quiz asks, and also the start of "go back to my dashboard".
  if (yesOrNo(spoken) !== null && text !== 'go back') return 'complete'
  const options = choices.map(normalise)
  const index = matchQuizChoice(spoken, choices)
  if (index !== null) {
    // "Solid" may be the start of "Solid and liquid".
    return options.some(option => option.startsWith(`${options[index]} `)) ? 'unknown' : 'complete'
  }
  if (text && options.some(option => option.startsWith(`${text} `))) return 'incomplete'
  return state
}

/** Silence, in milliseconds, before each decision. */
export interface Timing {
  preview: number
  complete: number
  unknown: number
  incomplete: number
}

const PREVIEW_MS = 950
/**
 * Words that may or may not be finished, such as "open science", which can go on with "chapter
 * two". With local Whisper this wait costs nothing, because the transcript arrives later than this.
 * The measurements behind it are in docs/SPRINT_3E.md.
 */
const UNKNOWN_MS = 2400
const LONGEST_PACE_MS = 3000
const EXTRA_TIME_PACE_MS = 2500

export function timingFor(paceMs = 0): Timing {
  return {
    preview: PREVIEW_MS,
    complete: Math.max(PREVIEW_MS, paceMs),
    unknown: Math.max(UNKNOWN_MS, paceMs + 400),
    incomplete: Math.min(8000, Math.max(4000, paceMs * 2)),
  }
}

/**
 * What the app remembers about how a learner speaks. It stays in this browser. No
 * audio, words or voice characteristics are kept.
 *
 * `longestPauses` has one number for each of the last few sentences the app
 * understood: the longest pause heard inside it, or 0 when there was none. The zeros
 * matter. They push old pauses out, so the wait gets shorter again for a learner who
 * starts speaking without pauses.
 *
 * `extraTime` is the learner's own choice. Learning never changes it.
 */
export interface PaceProfile {
  longestPauses: number[]
  extraTime: boolean
}

const SENTENCES_KEPT = 10

/** The pause length to allow for. It can only add time to the defaults. */
export function paceOf(profile: PaceProfile): number {
  const least = profile.extraTime ? EXTRA_TIME_PACE_MS : 0
  // The second longest, so one unusual sentence changes nothing.
  const [, usualLongPause = 0] = [...profile.longestPauses].sort((a, b) => b - a)
  return Math.min(LONGEST_PACE_MS, Math.max(least, Math.round(usualLongPause * 1.25)))
}

const paceKey = (learnerId: string) => `v2l-pace-${learnerId}`

export function loadPace(learnerId: string): PaceProfile {
  try {
    const saved = JSON.parse(localStorage.getItem(paceKey(learnerId)) ?? '{}')
    return {
      // Older versions saved `pauses`, which mixed in time limits. It is not read.
      longestPauses: Array.isArray(saved.longestPauses)
        ? saved.longestPauses.filter((ms: unknown) => typeof ms === 'number' && ms >= 0 && ms < 60_000)
        : [],
      extraTime: saved.extraTime === true,
    }
  } catch {
    return { longestPauses: [], extraTime: false }
  }
}

export function savePace(learnerId: string, profile: PaceProfile) {
  try {
    localStorage.setItem(
      paceKey(learnerId),
      JSON.stringify({ ...profile, longestPauses: profile.longestPauses.slice(-SENTENCES_KEPT) })
    )
  } catch {
    // Storage can be full or blocked. The defaults still work.
  }
}

/**
 * Learns from one finished sentence. Only sentences that were understood and that
 * ended in silence count. Unfinished commands, failed recognition, time limits and
 * background sound say nothing about how long this learner pauses.
 */
export function learnPace(
  profile: PaceProfile,
  sentence: { verdict: Completeness | null; endedInSilence: boolean; pauses: readonly number[] }
): PaceProfile {
  if (sentence.verdict !== 'complete' || !sentence.endedInSilence) return profile
  return { ...profile, longestPauses: [...profile.longestPauses, Math.max(0, ...sentence.pauses)] }
}

/** Sound for this long is speech, or at least worth checking. A knock on the table is shorter. */
const ONSET_MS = 140
const RESUME_MS = 100
const PAUSE_WORTH_LEARNING_MS = 300
/** Next to other voices there may never be a silence. The turn then ends here, and nothing is done. */
export const LONGEST_TURN_MS = 20_000

/**
 * Where a turn is. A turn moves from left to right, and may go back from "pausing" to
 * "speaking" any number of times. "Finished" is final: the next words belong to a new turn.
 */
export type TurnPhase = 'waiting' | 'starting' | 'speaking' | 'pausing' | 'finished'

export type EndpointAction = 'preview' | 'resume' | 'commit' | null

/**
 * The timing rules, without a microphone or a clock, so they can be tested exactly.
 *
 * `now` is the time in the sound itself. A slow transcription is never mistaken for a pause.
 */
export class Endpointer {
  /** Pauses the learner made inside this turn. */
  readonly pauses: number[] = []
  /** False when the time limit ended the turn. */
  endedInSilence = false
  /** True when the learner was still speaking at the time limit. The words stop part-way. */
  cutShort = false
  /** When the first sound of this turn began. */
  startedAt: number | null = null
  private lastStepAt: number
  private heardSpeech = false
  private loudMs = 0
  private silentSince: number | null = null
  private preview: 'none' | 'running' | 'last' = 'none'
  private verdict: Completeness | null = null
  private finished = false

  constructor(now: number, public timing: Timing) {
    this.lastStepAt = now
  }

  /** True once sound has lasted long enough to be speech. */
  get hasSpeech() {
    return this.heardSpeech
  }

  get phase(): TurnPhase {
    if (this.finished) return 'finished'
    if (!this.heardSpeech) return this.loudMs > 0 ? 'starting' : 'waiting'
    return this.silentSince === null ? 'speaking' : 'pausing'
  }

  step(now: number, loud: boolean): EndpointAction {
    if (this.finished) return null
    const passed = Math.min(100, now - this.lastStepAt)
    this.lastStepAt = now
    // Rises with sound and falls with silence, so one click does not count as speech.
    this.loudMs = Math.min(150, Math.max(0, this.loudMs + (loud ? passed : -passed)))

    if (!this.heardSpeech) {
      if (this.loudMs === 0) this.startedAt = null
      else this.startedAt ??= now
      if (this.loudMs >= ONSET_MS) this.heardSpeech = true
      return null
    }

    // The last check is running. Nothing said after it can be added to this turn.
    if (this.preview === 'last') return null

    if (!loud) {
      this.silentSince ??= now
    } else if (this.silentSince !== null && this.loudMs >= RESUME_MS) {
      const pause = now - this.silentSince - this.loudMs
      if (pause >= PAUSE_WORTH_LEARNING_MS) this.pauses.push(Math.round(pause))
      this.silentSince = null
      if (this.preview === 'running' || this.verdict) {
        this.preview = 'none'
        this.verdict = null
        return 'resume'
      }
    }

    const silence = this.silentSince === null ? 0 : now - this.silentSince
    // A sound has just begun. It becomes "resume" after RESUME_MS, or fades if it was
    // a click. Deciding now could act on a transcript that misses the new words.
    const soundJustBegan = this.silentSince !== null && this.loudMs > 0
    if (this.verdict) {
      if (soundJustBegan || silence < this.timing[this.verdict]) return null
      this.endedInSilence = true
      return this.finish()
    }
    if (this.silentSince === null && now - (this.startedAt ?? now) >= LONGEST_TURN_MS) {
      this.preview = 'last'
      this.cutShort = true
      return 'preview'
    }
    if (this.preview !== 'none' || soundJustBegan || silence < this.timing.preview) return null
    this.preview = 'running'
    return 'preview'
  }

  /** Takes back the pauses after the first `count`: what ended them was a knock, and not a word. */
  forgetPauses(count: number) {
    this.pauses.length = Math.min(this.pauses.length, count)
  }

  /** Reports what a preview said. Returns true when the turn should end now. */
  finishPreview(verdict: Completeness): boolean {
    if (this.preview === 'last') {
      this.finish()
      return true
    }
    if (this.preview === 'running') this.verdict = verdict
    this.preview = 'none'
    return false
  }

  private finish(): 'commit' {
    this.finished = true
    return 'commit'
  }
}
