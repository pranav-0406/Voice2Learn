import { matchQuizChoice, normalise, yesOrNo } from './quizAnswer'

/**
 * Decides when a learner has finished speaking.
 *
 * A fixed silence limit has to choose between cutting off "option ... B" and making
 * everyone wait. This looks at the words instead. After a short silence the audio so
 * far is transcribed while the microphone stays open (a "preview"):
 *  - the words make sense on their own: accept them
 *  - the words stop part-way, like "option" or "the answer is": wait longer
 *  - the learner speaks again: drop the preview and keep recording
 * Transcribing takes seconds on a laptop CPU, so most of this waiting is time the
 * learner was already spending.
 */
export type Completeness = 'complete' | 'unknown' | 'incomplete'

const COMPLETE_COMMANDS = new Set([
  'submit', 'submit answer', 'submit my answer', 'next', 'next question', 'hint', 'give me a hint',
  'repeat', 'repeat that', 'read question', 'read the question', 'read lesson', 'help', 'cancel', 'stop',
  'stop speaking', 'stop listening', 'go back', 'open quiz', 'open dashboard', 'open lesson',
  'show progress', 'show my progress', 'open progress', 'next section', 'next concept', 'previous concept',
])

// Nobody ends a command or an answer with one of these words.
const UNFINISHED_WORDS = new Set([
  'option', 'letter', 'the', 'an', 'second', 'first', 'third', 'fourth', 'last', 'would', 'will', "i'm", 'but', 'is', "it's", 'its', "that's", 'my', 'and', 'or', 'to', 'of', 'in', 'for',
  'with', 'not', 'open', 'select', 'choose', 'pick', 'show', 'read', 'go', 'change', 'answer is', 'think',
  'sorry', 'mean', 'actually', 'wait', 'um', 'uh', 'er', 'erm', 'hmm', 'please', "i'd", "i'll",
])

/** True when the words stop part-way through, such as "option" or "the answer is". */
export function isUnfinished(spoken: string): boolean {
  const text = normalise(spoken)
  if (!text || /^o+p?$/.test(text)) return true
  if (/(?:\.{2,}|…|[-–—,])\s*$/.test(spoken)) return true
  return UNFINISHED_WORDS.has(text.split(' ').pop() ?? '')
}

export function completeness(spoken: string, choices: string[] = []): Completeness {
  const text = normalise(spoken)
  // "option B, um": something is still coming.
  if (/(?:^| )(?:um+|uh+|er+|erm|hmm+)$/.test(text)) return 'incomplete'
  if (COMPLETE_COMMANDS.has(text) || yesOrNo(spoken) !== null) return 'complete'
  const options = choices.map(normalise)
  const index = matchQuizChoice(spoken, choices)
  if (index !== null) {
    // "Solid" may be the start of "Solid and liquid".
    return options.some(option => option.startsWith(`${options[index]} `)) ? 'unknown' : 'complete'
  }
  if (isUnfinished(spoken) || options.some(option => option.startsWith(`${text} `))) return 'incomplete'
  return 'unknown'
}

/** Silence, in milliseconds, before each decision. */
export interface Timing {
  preview: number
  complete: number
  unknown: number
  incomplete: number
}

const PREVIEW_MS = 950
const LONGEST_PACE_MS = 3000
const EXTRA_TIME_PACE_MS = 2500

export function timingFor(paceMs = 0): Timing {
  return {
    preview: PREVIEW_MS,
    complete: Math.max(PREVIEW_MS, paceMs),
    unknown: Math.max(1600, paceMs + 400),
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

const SPEECH_CONFIRMATION_MS = 180
const RESUME_MS = 100
const PAUSE_WORTH_LEARNING_MS = 300
const MIN_UTTERANCE_MS = 700
/** Without a silence, for example next to a fan, preview at this interval anyway. */
const CONTINUOUS_SPEECH_MS = 6500
const NO_SPEECH_MS = 6500
const LONGEST_UTTERANCE_MS = 15_000

export type EndpointAction = 'preview' | 'resume' | 'commit' | 'restart' | null

/** The timing rules, without a microphone or a clock, so they can be tested exactly. */
export class Endpointer {
  /** Pauses the learner made inside this utterance. */
  readonly pauses: number[] = []
  /** False when a time limit or steady sound ended the utterance. */
  endedInSilence = false
  private readonly startedAt: number
  private lastStepAt: number
  private heardSpeech = false
  private loudSince: number | null = null
  private loudMs = 0
  private speakingSince = 0
  private silentSince: number | null = null
  private preview: 'none' | 'running' | 'continuous' = 'none'
  private verdict: Completeness | null = null

  constructor(now: number, public timing: Timing) {
    this.startedAt = now
    this.lastStepAt = now
  }

  /** True once sound has lasted long enough to be speech. */
  get hasSpeech() {
    return this.heardSpeech
  }

  step(now: number, loud: boolean): EndpointAction {
    const passed = Math.min(100, now - this.lastStepAt)
    this.lastStepAt = now
    // Rises with sound and falls with silence, so one click does not count as speech.
    this.loudMs = Math.min(150, Math.max(0, this.loudMs + (loud ? passed : -passed)))
    const elapsed = now - this.startedAt

    if (!this.heardSpeech) {
      this.loudSince = loud ? this.loudSince ?? now : null
      if (this.loudSince !== null && now - this.loudSince >= SPEECH_CONFIRMATION_MS) {
        this.heardSpeech = true
        this.speakingSince = this.loudSince
      }
      return !this.heardSpeech && elapsed >= NO_SPEECH_MS ? 'restart' : null
    }

    if (!loud) {
      this.silentSince ??= now
    } else if (this.silentSince !== null && this.loudMs >= RESUME_MS) {
      const pause = now - this.silentSince - this.loudMs
      if (pause >= PAUSE_WORTH_LEARNING_MS) this.pauses.push(Math.round(pause))
      this.silentSince = null
      this.speakingSince = now
      if (this.preview === 'running' || this.verdict) {
        this.preview = 'none'
        this.verdict = null
        return 'resume'
      }
    }

    const silence = this.silentSince === null ? 0 : now - this.silentSince
    const outOfTime = elapsed >= LONGEST_UTTERANCE_MS
    // A sound has just begun. It becomes "resume" after RESUME_MS, or fades if it was
    // a click. Deciding now could act on a transcript that misses the new words.
    const soundJustBegan = this.silentSince !== null && this.loudMs > 0
    if (this.verdict) {
      if (outOfTime) return 'commit'
      if (soundJustBegan || silence < this.timing[this.verdict]) return null
      this.endedInSilence = true
      return 'commit'
    }
    if (this.preview !== 'none') return null
    if (outOfTime || (!soundJustBegan && silence >= this.timing.preview && elapsed >= MIN_UTTERANCE_MS)) {
      this.preview = 'running'
      return 'preview'
    }
    if (this.silentSince === null && now - this.speakingSince >= CONTINUOUS_SPEECH_MS) {
      this.preview = 'continuous'
      return 'preview'
    }
    return null
  }

  /** Reports what a preview said. Returns true when the utterance should end now. */
  finishPreview(verdict: Completeness): boolean {
    const wasContinuous = this.preview === 'continuous'
    this.preview = 'none'
    if (!wasContinuous) {
      this.verdict = verdict
      return false
    }
    // Sound never stopped, so this transcript may be missing the latest words.
    this.speakingSince = this.lastStepAt
    return verdict === 'complete' && this.silentSince === null
  }
}
