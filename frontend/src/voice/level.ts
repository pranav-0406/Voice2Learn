/**
 * Decides whether a moment of sound is loud enough to be the learner.
 *
 * A fixed limit fails in two ways. Beside a fan it never hears silence, and a quiet voice never
 * reaches it. So the limit follows the room: speech has short gaps, and the quietest moments of
 * the last three seconds show how loud the room is without the learner.
 *
 * Speech must rise clearly above the room to begin, and fall further to end. Without that second,
 * lower limit the soft last sound of a word would already count as silence.
 *
 * It measures loudness only. Another person's voice is as good as the learner's.
 */

/** The length of sound that each level describes. */
export const FRAME_MS = 20

const BLOCK_FRAMES = 15
const BLOCKS = 10
/** Until the room has been heard for this long, a learner who starts at once could pass for the room. */
const SETTLED_BLOCKS = 5
const LOUDEST_UNSETTLED_ROOM = 0.012

const BEGIN_ABOVE_ROOM = 1.8
const END_ABOVE_ROOM = 1.4
/** The softest speech that still continues a word, as a part of the learner's own setting. */
const END_BELOW_SETTING = 0.6

export class SpeechLevel {
  /** The quietest level in each of the last blocks. The last one is still filling. */
  private quietest: number[] = []
  private frames = 0
  private smooth: number | null = null
  private speaking = false

  /** `least` is the learner's microphone setting: anything softer never begins a request. */
  constructor(public least: number) {}

  /** How loud the room is without the learner. */
  get room(): number {
    if (!this.quietest.length) return 0
    // The second quietest block. One dropout of the microphone must not make the room look silent.
    const sorted = [...this.quietest].sort((a, b) => a - b)
    const level = sorted[Math.min(1, sorted.length - 1)]
    return this.quietest.length > SETTLED_BLOCKS ? level : Math.min(level, LOUDEST_UNSETTLED_ROOM)
  }

  /** Takes the level of the next frame. True while the learner seems to be speaking. */
  next(level: number): boolean {
    this.smooth = this.smooth === null ? level : this.smooth + 0.3 * (level - this.smooth)
    if (this.frames % BLOCK_FRAMES === 0) {
      this.quietest.push(this.smooth)
      if (this.quietest.length > BLOCKS) this.quietest.shift()
    } else {
      const last = this.quietest.length - 1
      this.quietest[last] = Math.min(this.quietest[last], this.smooth)
    }
    this.frames += 1
    const limit = this.speaking
      ? Math.max(this.least * END_BELOW_SETTING, this.room * END_ABOVE_ROOM)
      : Math.max(this.least, this.room * BEGIN_ABOVE_ROOM)
    this.speaking = level >= limit
    return this.speaking
  }
}
