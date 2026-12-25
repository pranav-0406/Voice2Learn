/**
 * Reads a lesson aloud, one sentence at a time, and remembers the place.
 *
 *   idle ──start──▶ preparing ──sound begins──▶ speaking ──last sentence──▶ finished
 *                      ▲                          │
 *                      │      end of a paragraph  ▼
 *                      └────── proceed ─────── listening   (only while voice control is on)
 *
 *   preparing, speaking, listening ──pause, or anything else that speaks──▶ paused ──resume──▶ preparing
 *   preparing, speaking ──the browser cannot speak──▶ failed ──resume──▶ preparing
 *   any state ──stop, or the page closes──▶ idle
 *
 * The browser's own pause is not used: some voices never resume from it. Pausing cancels the
 * sentence, and resuming reads that sentence again from its start.
 *
 * Every sentence belongs to a numbered run. A late callback from an earlier run is ignored, so
 * rapid commands cannot start two readings.
 */

export type NarrationStatus = 'idle' | 'preparing' | 'speaking' | 'listening' | 'paused' | 'failed' | 'finished'
export type SpeechOutcome = 'ended' | 'failed' | 'interrupted'

export interface SpeechEngine {
  /** Says one text. `onEnd` is called once. False when speech is not available. */
  speak(
    text: string,
    options: { slower: boolean; onStart: () => void; onEnd: (outcome: SpeechOutcome) => void }
  ): boolean
  stop(): void
}

export interface NarrationDocument {
  title: string
  paragraphs: string[]
}

export interface NarrationState {
  status: NarrationStatus
  title: string
  /** The paragraph being read, or the next one while listening or paused. */
  paragraph: number
  sentence: number
  total: number
}

interface Place {
  paragraph: number
  sentence: number
}

const NOTHING: NarrationState = { status: 'idle', title: '', paragraph: 0, sentence: 0, total: 0 }

const segmenter = new Intl.Segmenter('en', { granularity: 'sentence' })

export function sentencesOf(text: string): string[] {
  return [...segmenter.segment(text)].map(({ segment }) => segment.trim()).filter(Boolean)
}

export function createNarrator(engine: SpeechEngine) {
  let state = NOTHING
  let sentences: string[][] = []
  /** The sentence started last. "Repeat" means this one, also in the gap after a paragraph. */
  let heard: Place = { paragraph: 0, sentence: 0 }
  /** Reads one paragraph and then stops, for "repeat this point". */
  let single = false
  let slower = false
  let run = 0
  let pausesToListen = false
  const listeners = new Set<() => void>()

  const set = (change: Partial<NarrationState>) => {
    state = { ...state, ...change }
    listeners.forEach(listener => listener())
  }

  /** A reading that will go on, at once or when the learner says so. */
  const isUnderWay = () => isActive() || state.status === 'paused' || state.status === 'failed'

  const isActive = () => ['preparing', 'speaking', 'listening'].includes(state.status)

  function play(place: Place) {
    const mine = ++run
    heard = place
    set({ ...place, status: 'preparing' })
    const started = engine.speak(sentences[place.paragraph][place.sentence], {
      slower,
      onStart: () => {
        if (mine === run) set({ status: 'speaking' })
      },
      onEnd: outcome => {
        if (mine !== run) return
        if (outcome === 'ended') advance(place)
        else set({ status: outcome === 'failed' ? 'failed' : 'paused' })
      },
    })
    if (!started && mine === run) set({ status: 'failed' })
  }

  function advance({ paragraph, sentence }: Place) {
    // "Explain this again" slows down one paragraph only.
    if (sentence + 1 >= sentences[paragraph].length) slower = false
    if (sentence + 1 < sentences[paragraph].length) {
      play({ paragraph, sentence: sentence + 1 })
    } else if (single || paragraph + 1 >= sentences.length) {
      set({ status: 'finished' })
    } else if (pausesToListen) {
      set({ status: 'listening', paragraph: paragraph + 1, sentence: 0 })
    } else {
      play({ paragraph: paragraph + 1, sentence: 0 })
    }
  }

  function begin(paragraph: number, options: { single?: boolean; slower?: boolean } = {}) {
    if (paragraph < 0 || paragraph >= sentences.length) return false
    single = options.single ?? false
    slower = options.slower ?? false
    play({ paragraph, sentence: 0 })
    return true
  }

  function stop() {
    if (state.status === 'idle') return
    const wasSounding = state.status === 'preparing' || state.status === 'speaking'
    run += 1
    heard = { paragraph: 0, sentence: 0 }
    set({ status: 'idle', paragraph: 0, sentence: 0 })
    if (wasSounding) engine.stop()
  }

  return {
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => void listeners.delete(listener)
    },
    state: () => state,
    isActive,

    /** Makes a page's text available for reading. Returns the way to take it away again. */
    open(document: NarrationDocument) {
      stop()
      sentences = document.paragraphs.map(sentencesOf).filter(paragraph => paragraph.length > 0)
      const mine = sentences
      heard = { paragraph: 0, sentence: 0 }
      set({ ...NOTHING, title: document.title, total: sentences.length })
      return () => {
        // The next page may already have opened its own text.
        if (sentences !== mine) return
        stop()
        sentences = []
        set(NOTHING)
      }
    },

    start: () => begin(0),

    pause() {
      if (!isActive()) return false
      const wasSounding = state.status !== 'listening'
      run += 1
      set({ status: 'paused' })
      if (wasSounding) engine.stop()
      return true
    },

    resume() {
      if (state.status !== 'paused' && state.status !== 'failed') return false
      play(state)
      return true
    },

    /** Ends the gap for listening after a paragraph. */
    proceed() {
      if (state.status === 'listening') play(state)
    },

    stop,

    /** During the gap the next paragraph has not been read, so "next" means that one. */
    nextParagraph: () => begin(state.status === 'listening' ? state.paragraph : heard.paragraph + 1),
    previousParagraph: () => begin(heard.paragraph - 1),

    /** Reads on afterwards if a reading was going on. */
    repeatParagraph() {
      // Before any reading, "this point" is the first one after the summary.
      const paragraph = state.status === 'idle' ? Math.min(1, sentences.length - 1) : heard.paragraph
      return begin(paragraph, { single: !isUnderWay() })
    },

    repeatSentence() {
      if (state.status === 'idle' || !sentences.length) return false
      if (state.status === 'finished') single = true
      play(heard)
      return true
    },

    /** Reads the current part once more, slowly, and then reads on. Only the lesson's own words are used. */
    explainAgain: () => begin(heard.paragraph, { single: !isUnderWay(), slower: true }),

    /** The sentence that was started last. */
    lastSentence: () => sentences[heard.paragraph]?.[heard.sentence] ?? '',

    /** A new speed is heard at once. */
    speedChanged() {
      if (state.status === 'preparing' || state.status === 'speaking') play(state)
    },

    /** While voice control is on, reading stops after each paragraph so that the learner can speak. */
    setPausesToListen(on: boolean) {
      pausesToListen = on
      if (!on && state.status === 'listening') play(state)
    },
  }
}

const words = (text: string) => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []

/**
 * True when a transcript is a piece of what the app itself has just said. The microphone is
 * closed while the app speaks, but a loud room can hold the end of a sentence. Short pieces are
 * never treated as an echo, because "option B" and "stop" are also what learners say.
 */
export function isOwnSpeech(transcript: string, said: string): boolean {
  const heardWords = words(transcript)
  return heardWords.length >= 4 && ` ${words(said).join(' ')} `.includes(` ${heardWords.join(' ')} `)
}
