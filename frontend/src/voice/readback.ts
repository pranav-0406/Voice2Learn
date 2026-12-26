import type { SpeechOutcome } from './narration'

/**
 * Whether a spoken "yes" may send the answer.
 *
 * It may only be the first thing heard after "You chose option B" was read to its end. A question,
 * a hint, a scroll, a stopped microphone or a reading that was cut off all use the readback up.
 * The answer is then read back again before "yes" counts. A sent answer cannot be taken back, so
 * one extra question is the smaller cost.
 */
export class Readback {
  private ready = false
  private failures = 0
  private latest = 0

  /** Call when the choice is about to be read. Give the returned function the outcome. */
  begin(): (outcome: SpeechOutcome) => void {
    const mine = ++this.latest
    this.ready = false
    return outcome => {
      if (mine !== this.latest) return
      this.failures = outcome === 'failed' ? this.failures + 1 : 0
      // Speech that fails twice in a row does not work here. The same words are on the screen, and
      // asking for ever would leave a learner who cannot press the button with no way to submit.
      this.ready = outcome === 'ended' || this.failures >= 2
    }
  }

  /** Something was heard, or listening stopped. True when a "yes" said now may count. */
  use(): boolean {
    const was = this.ready
    this.ready = false
    this.latest += 1
    return was
  }
}
