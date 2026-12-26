import { completeness, Endpointer, type Completeness, type Timing, type TurnPhase } from './endpoint'
import { FRAME_MS, type SpeechLevel } from './level'
import { normalise } from './quizAnswer'

/** The first sound of a word is often too soft to notice, so the recording starts before it. */
export const KEPT_BEFORE_SPEECH_MS = 500
/** A transcription that takes longer than this is given up. */
export const RECOGNITION_LIMIT_MS = 20_000
/** The longest turn, the wait after it, and the sound before it, all fit in this. */
export const KEPT_SOUND_MS = 45_000

/** One turn, once it has ended. It is reported exactly once and never changes again. */
export interface FinishedTurn {
  id: number
  text: string | null
  /** Why there are no words. */
  failure: unknown
  verdict: Completeness | null
  /** What the learner was looking at when they began to speak. */
  scope: string
  /** The time limit ended this turn while the learner was speaking. */
  cutShort: boolean
  endedInSilence: boolean
  pauses: readonly number[]
}

export interface ListenerState {
  phase: TurnPhase
  /** Words are being recognised while the microphone stays open. */
  checking: boolean
  /** Words that stop part-way, such as "option". */
  unfinished: string
}

export interface ListenerNeeds {
  /** Turns the sound since a moment into words. */
  transcribe(fromMs: number, signal: AbortSignal): Promise<{ text: string; turn?: Completeness }>
  timing(): Timing
  /** The options on screen, when there is a quiz question. */
  choices(): string[]
  scope(): string
  changed(state: ListenerState): void
  /** The learner has begun to say something. */
  began(): void
  finished(turn: FinishedTurn): void
}

export class RecognitionTooSlow extends Error {
  constructor() {
    super('That took too long to recognise. Please say it again.')
  }
}

const WAITING: ListenerState = { phase: 'waiting', checking: false, unfinished: '' }

/**
 * Turns a stream of sound levels into finished turns.
 *
 *   waiting > starting > speaking > pausing > finished > (the next turn) waiting
 *                            ^---------'  the learner went on
 *
 * The next turn begins the moment one ends, so nothing is lost between two requests. Everything
 * here is driven by sound time. It needs no clock, microphone or browser, so tests can replay
 * any order of events exactly.
 */
export class Listener {
  private now = 0
  private turnId = 0
  private turn: Endpointer
  /** Sound before this belongs to an earlier turn, or to the app's own voice. */
  private notBefore: number
  private scope: string | null = null
  private request: { control: AbortController; since: number; heardUpTo: number } | null = null
  private heardUpTo = 0
  private text: string | null = null
  private failure: unknown = null
  private verdict: Completeness | null = null
  /** The words before the last interruption, and how many pauses came before it. */
  private before: { text: string; pauses: number } | null = null
  private shown = WAITING
  private closed = false

  /** `settleMs` of sound is ignored at first: the last echo of the app's own voice. */
  constructor(private readonly level: SpeechLevel, private readonly needs: ListenerNeeds, settleMs = 0) {
    this.notBefore = settleMs
    this.turn = new Endpointer(settleMs, needs.timing())
  }

  /** Takes the loudness of the next 20 ms. */
  frame(level: number) {
    if (this.closed) return
    this.now += FRAME_MS
    const loud = this.level.next(level)
    if (this.now <= this.notBefore && this.turnId === 0) return

    const action = this.turn.step(this.now, loud)
    if (this.scope === null && this.turn.hasSpeech) {
      this.scope = this.needs.scope()
      this.needs.began()
    }
    if (action === 'preview') void this.check()
    if (action === 'resume') {
      // Without words from before, nobody can tell whether the sound added any.
      this.before = this.text === null ? null : { text: this.text, pauses: this.before?.text === this.text ? this.before.pauses : this.turn.pauses.length - 1 }
      this.forget()
    }
    if (action === 'commit') this.finish()
    else if (this.request && this.now - this.request.since >= RECOGNITION_LIMIT_MS) this.gotWords(null, new RecognitionTooSlow())
    this.show()
  }

  /** Stops at once. Nothing that is still running can finish a turn after this. */
  close() {
    this.closed = true
    this.forget()
  }

  private forget() {
    this.request?.control.abort()
    this.request = null
    this.text = null
    this.failure = null
    this.verdict = null
  }

  private async check() {
    this.forget()
    // The learner may have asked for more time since this turn began.
    this.turn.timing = this.needs.timing()
    const request = { control: new AbortController(), since: this.now, heardUpTo: this.now }
    this.request = request
    const from = Math.max(this.notBefore, (this.turn.startedAt ?? this.now) - KEPT_BEFORE_SPEECH_MS)
    try {
      const { text, turn } = await this.needs.transcribe(from, request.control.signal)
      // A reply about words that the learner has since added to, or to a turn that is over.
      if (this.request !== request) return
      this.gotWords(text, null, turn)
    } catch (cause) {
      if (this.request === request) this.gotWords(null, cause ?? new Error('Could not recognise that.'))
    }
    this.show()
  }

  private gotWords(text: string | null, failure: unknown, state: Completeness = 'unknown') {
    if (failure) this.request?.control.abort()
    this.heardUpTo = this.request?.heardUpTo ?? this.now
    this.request = null
    this.text = text
    if (this.before && text !== null && normalise(text) === normalise(this.before.text)) this.turn.forgetPauses(this.before.pauses)
    this.failure = failure
    this.verdict = text === null ? null : completeness(text, state, this.needs.choices())
    // After a failure the learner may still go on, and then the whole turn is tried again.
    if (this.turn.finishPreview(this.verdict ?? 'unknown')) this.finish()
  }

  private finish() {
    const { cutShort, endedInSilence, pauses } = this.turn
    const finished: FinishedTurn = {
      id: this.turnId,
      text: this.text,
      failure: this.failure,
      verdict: this.verdict,
      scope: this.scope ?? this.needs.scope(),
      cutShort,
      endedInSilence,
      pauses,
    }
    this.notBefore = this.heardUpTo
    this.turnId += 1
    this.scope = null
    this.before = null
    this.forget()
    this.turn = new Endpointer(this.now, this.needs.timing())
    this.needs.finished(finished)
  }

  private show() {
    if (this.closed) return
    const next: ListenerState = {
      phase: this.turn.phase,
      checking: this.request !== null,
      unfinished: this.verdict === 'incomplete' ? this.text ?? '' : '',
    }
    const { phase, checking, unfinished } = this.shown
    if (phase === next.phase && checking === next.checking && unfinished === next.unfinished) return
    this.shown = next
    this.needs.changed(next)
  }
}
