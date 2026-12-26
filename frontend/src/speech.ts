import { voiceDiagnostic } from './voiceDiagnostics'
import type { SpeechOutcome } from './voice/narration'

let cachedVoice: SpeechSynthesisVoice | null | undefined = undefined // undefined = not yet resolved

const hasSpeech = () =>
  typeof window !== 'undefined' &&
  'speechSynthesis' in window &&
  'SpeechSynthesisUtterance' in window

/**
 * True when every voice of this browser belongs to an internet service. Such a voice sends each
 * spoken sentence away, including "I heard..." with the learner's words, so none is ever used.
 */
export const hasOnlyOnlineVoices = () => {
  if (!hasSpeech()) return false
  const voices = window.speechSynthesis.getVoices()
  return voices.length > 0 && selectBestVoice() === null
}

/** False when nothing can be read aloud on this device. The words are then only shown. */
export const speechSupported = () => hasSpeech() && !hasOnlyOnlineVoices()

// ─── Speech rate ──────────────────────────────────────────────────────────────

const SPEECH_RATE_KEY = 'v2l-speech-rate'
const SPEECH_RATE_DEFAULT = 0.95
/** "Speak slower" and "speak faster" move one step along this list. */
const SPEECH_RATES = [0.65, 0.8, SPEECH_RATE_DEFAULT, 1.1, 1.25]
const SPEECH_RATE_MIN = SPEECH_RATES[0]
const SPEECH_RATE_MAX = SPEECH_RATES[SPEECH_RATES.length - 1]

export function getStoredSpeechRate(): number {
  if (typeof window === 'undefined') return SPEECH_RATE_DEFAULT
  const val = parseFloat(localStorage.getItem(SPEECH_RATE_KEY) || '')
  if (isNaN(val)) return SPEECH_RATE_DEFAULT
  return Math.min(SPEECH_RATE_MAX, Math.max(SPEECH_RATE_MIN, val))
}

export function setStoredSpeechRate(rate: number) {
  const clamped = Math.min(SPEECH_RATE_MAX, Math.max(SPEECH_RATE_MIN, rate))
  if (typeof window !== 'undefined') {
    localStorage.setItem(SPEECH_RATE_KEY, clamped.toFixed(2))
  }
  return clamped
}

function nextRate(rate: number, change: 'slower' | 'faster' | 'normal'): number {
  if (change === 'normal') return SPEECH_RATE_DEFAULT
  const others = SPEECH_RATES.filter(step => (change === 'slower' ? step < rate : step > rate))
  return (change === 'slower' ? others.at(-1) : others[0]) ?? rate
}

/** Changes the speed for this and later visits. False when it was already as asked. */
export function changeSpeechRate(change: 'slower' | 'faster' | 'normal'): boolean {
  const before = getStoredSpeechRate()
  return setStoredSpeechRate(nextRate(before, change)) !== before
}

// ─── English voice selection ──────────────────────────────────────────────────

/** Preferred locale tags in priority order (Indian English first). */
const PREFERRED_LOCALES = ['en-IN', 'en-GB', 'en-US', 'en-AU', 'en']

function scoreVoice(voice: SpeechSynthesisVoice): number {
  const lang = voice.lang.toLowerCase()
  const name = voice.name.toLowerCase()
  const idx = PREFERRED_LOCALES.findIndex((loc) => lang.startsWith(loc.toLowerCase()))
  if (idx === -1) return -1 // non-English voice — skip
  if (voice.localService === false) return -1
  let score = (PREFERRED_LOCALES.length - idx) * 10
  if (name.includes('natural') || name.includes('enhanced')) score += 3
  return score
}

function selectBestVoice(): SpeechSynthesisVoice | null {
  if (!hasSpeech()) return null
  const voices = window.speechSynthesis.getVoices()
  if (!voices.length) return null
  let best: SpeechSynthesisVoice | null = null
  let bestScore = -Infinity
  for (const v of voices) {
    const s = scoreVoice(v)
    if (s > bestScore) {
      bestScore = s
      best = v
    }
  }
  return bestScore >= 0 ? best : null
}

/** Returns a resolved voice, triggering async load if voices are not yet available. */
function getVoice(): SpeechSynthesisVoice | null {
  if (cachedVoice !== undefined) return cachedVoice
  const selected = selectBestVoice()
  if (selected !== null || window.speechSynthesis.getVoices().length > 0) {
    cachedVoice = selected
    return cachedVoice
  }
  // Voices not loaded yet — hook into voiceschanged and return null for now
  cachedVoice = null
  window.speechSynthesis.addEventListener(
    'voiceschanged',
    () => {
      cachedVoice = selectBestVoice()
    },
    { once: true }
  )
  return null
}

// ─── Educational text normalisation ──────────────────────────────────────────

// Fraction word map for simple fractions
const FRACTION_WORDS: Record<string, string> = {
  '1/2': 'one half',
  '1/3': 'one third',
  '2/3': 'two thirds',
  '1/4': 'one quarter',
  '3/4': 'three quarters',
  '1/5': 'one fifth',
  '2/5': 'two fifths',
  '3/5': 'three fifths',
  '4/5': 'four fifths',
  '1/8': 'one eighth',
  '3/8': 'three eighths',
  '5/8': 'five eighths',
  '7/8': 'seven eighths',
}

// Common unit abbreviations
const UNIT_MAP: Array<[RegExp, string]> = [
  [/\b(\d+)\s*km\/h\b/gi, '$1 kilometers per hour'],
  [/\b(\d+)\s*m\/s\b/gi, '$1 meters per second'],
  [/\b(\d+)\s*cm\b/gi, '$1 centimeters'],
  [/\b(\d+)\s*km\b/gi, '$1 kilometers'],
  [/\b(\d+)\s*mm\b/gi, '$1 millimeters'],
  [/\b(\d+)\s*kg\b/gi, '$1 kilograms'],
  [/\b(\d+)\s*g\b(?![\w])/gi, '$1 grams'],
  [/\b(\d+)\s*mg\b/gi, '$1 milligrams'],
  [/\b(\d+)\s*l\b/gi, '$1 liters'],
  [/\b(\d+)\s*ml\b/gi, '$1 milliliters'],
  [/\b(\d+)\s*°C\b/gi, '$1 degrees Celsius'],
  [/\b(\d+)\s*°F\b/gi, '$1 degrees Fahrenheit'],
  [/\b(\d+)\s*m\b(?![\w])/gi, '$1 meters'],
  [/\b(\d+)%\b/gi, '$1 percent'],
]

// Common chemical/scientific symbols → spoken form
const CHEMICAL_MAP: Array<[RegExp, string]> = [
  [/\bH2O\b/gi, 'H 2 O'],
  [/\bCO2\b/gi, 'C O 2'],
  [/\bO2\b/gi, 'O 2'],
  [/\bN2\b/gi, 'N 2'],
  [/\bCO\b(?=[\s,.])/g, 'C O'],
  [/\bNaCl\b/gi, 'sodium chloride'],
  [/\bHCl\b/gi, 'H C l'],
  [/\bH2SO4\b/gi, 'H 2 S O 4'],
  [/\bNaOH\b/gi, 'N A O H'],
]

/**
 * Normalises educational text for clear English pronunciation:
 *  - Simple fractions (1/2 → "one half")
 *  - Measurement units (10 cm → "10 centimeters")
 *  - Chemical formulas (H2O → "H 2 O")
 * Complex fraction expressions (e.g. "3/7") are left intact and spoken digit-by-digit.
 */
export function normalizeEducationalText(text: string): string {
  let out = text

  // Simple named fractions
  for (const [frac, word] of Object.entries(FRACTION_WORDS)) {
    out = out.split(frac).join(word)
  }

  // Unit abbreviations
  for (const [pattern, replacement] of UNIT_MAP) {
    out = out.replace(pattern, replacement)
  }

  // Chemical symbols
  for (const [pattern, replacement] of CHEMICAL_MAP) {
    out = out.replace(pattern, replacement)
  }

  return out
}

// ─── Visible notes ───────────────────────────────────────────────────────────

/**
 * Shows a note in the voice bar, so it can be read when speech is off or fails.
 * An empty note clears the bar. `speakIfListening` also says it while the microphone is in use.
 */
export function showNote(text: string, speakIfListening = false) {
  window.dispatchEvent(new CustomEvent('voice-note', { detail: { text, speakIfListening } }))
}

/** Shows and says the same words. */
export function announce(text: string) {
  showNote(text)
  speakText(text)
}

// ─── Core TTS API ─────────────────────────────────────────────────────────────

let activeUtterance: SpeechSynthesisUtterance | null = null
let interruptActive: (() => void) | null = null
/** What the echo gate was last told. The microphone stays closed while this is true. */
let gateClosed = false
let lastSpoken = ''
let repeatable = ''
/** A browser can accept speech and never start it. The microphone would then wait for ever. */
const START_LIMIT_MS = 5000
/** About three times as long as slow speech needs, for a voice that starts and never reports its end. */
const endLimitFor = (text: string, rate: number) => 5000 + (text.length * 200) / rate

function setGate(closed: boolean) {
  if (gateClosed === closed) return
  gateClosed = closed
  window.dispatchEvent(new CustomEvent('tts-speaking-change', { detail: { speaking: closed } }))
}

/** Ends the current utterance, and tells whoever started it that something else took over. */
function interruptSpeech() {
  const interrupt = interruptActive
  interruptActive = null
  activeUtterance = null
  interrupt?.()
  try {
    window.speechSynthesis.cancel()
  } catch (err) {
    console.warn('[speech] speechSynthesis.cancel error:', err)
  }
}

/** Stops any speech. Does nothing when it is already quiet. */
export function stopSpeaking() {
  if (!hasSpeech()) return
  interruptSpeech()
  setGate(false)
}

/**
 * Speaks `text` with a voice on this computer. Other speech is cut off.
 * `onEnd` is called once: when the words are finished, when the browser cannot say them, or
 * when something else speaks or stops the speech. If `onEnd` speaks again, the microphone
 * stays closed in between, so it cannot hear the start of the next sentence.
 *
 * `aside` marks words about the app itself, such as "Paused". "Repeat that" does not mean those.
 *
 * @returns false when speech is not available. `onEnd` is then not called.
 */
export function speakText(
  text: string,
  onEnd?: (outcome: SpeechOutcome) => void,
  { onStart, slower = false, aside = false }: { onStart?: () => void; slower?: boolean; aside?: boolean } = {}
): boolean {
  if (!speechSupported() || !text.trim()) return false
  interruptSpeech()

  const utterance = new SpeechSynthesisUtterance(normalizeEducationalText(text))
  const startedAt = voiceDiagnostic('tts-start')
  const voice = getVoice()
  if (voice) utterance.voice = voice
  utterance.rate = slower ? nextRate(getStoredSpeechRate(), 'slower') : getStoredSpeechRate()
  utterance.pitch = 1.0

  let finished = false
  const finish = (outcome: SpeechOutcome, takenOver = false) => {
    if (finished) return
    finished = true
    window.clearTimeout(limit)
    if (activeUtterance === utterance) {
      activeUtterance = null
      interruptActive = null
    }
    voiceDiagnostic('tts-end', startedAt)
    onEnd?.(outcome)
    // Whoever took over decides about the microphone.
    if (!takenOver && !activeUtterance) setGate(false)
  }
  const giveUp = () => {
    if (finished) return
    finish('failed')
    if (!activeUtterance) window.speechSynthesis.cancel()
  }
  let limit = window.setTimeout(giveUp, START_LIMIT_MS)

  utterance.onstart = () => {
    window.clearTimeout(limit)
    if (finished) return
    limit = window.setTimeout(giveUp, endLimitFor(utterance.text, utterance.rate))
    setGate(true)
    onStart?.()
  }
  utterance.onend = () => finish('ended')
  utterance.onerror = event => finish(/^(?:interrupted|canceled)$/.test(event.error) ? 'interrupted' : 'failed')

  activeUtterance = utterance
  interruptActive = () => finish('interrupted', true)
  lastSpoken = text
  if (!aside) repeatable = text
  try {
    window.speechSynthesis.speak(utterance)
    return true
  } catch (err) {
    console.error('[speech] speechSynthesis.speak error:', err)
    finish('failed')
    return true
  }
}

/** The words of the last utterance, as they were written. */
export const lastSpokenText = () => lastSpoken

/** What "repeat that" means: the last words that were not about the app itself. */
export const repeatableText = () => repeatable

/** True while the app is speaking or about to. The browser's own flag can stay on by mistake. */
export function isSpeaking(): boolean {
  return gateClosed || activeUtterance !== null
}
