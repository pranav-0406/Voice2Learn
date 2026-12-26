import { useCallback, useEffect, useRef, useState } from 'react'
import { interpretVoice, prepareVoice, RequestError, transcribeAudio, type Interpretation, type VoiceContext } from './api'
import { isSpeaking } from './speech'
import { learnPace, loadPace, paceOf, savePace, timingFor } from './voice/endpoint'
import { SpeechLevel } from './voice/level'
import { KEPT_SOUND_MS, Listener, type FinishedTurn, type ListenerState } from './voice/listener'
import { canRecord, openMicrophone, type Microphone } from './voice/microphone'
import { voiceDiagnostic } from './voiceDiagnostics'

export type VoiceState = 'idle' | 'preparing' | 'recording' | 'processing' | 'done' | 'error'
export interface VoiceResult {
  /** One finished turn. A turn is acted on once. */
  turn: number
  text: string
  /** The words stop part-way, such as "the answer is". */
  unfinished: boolean
  interpretation: Interpretation
  startedAt: number
  /** True once the learner has begun to say something else, perhaps "no, wait". */
  heardMore: () => boolean
}

export const DEFAULT_SPEECH_RMS_THRESHOLD = 0.008
/** The room still carries the app's voice for a moment after it stops. */
export const ECHO_COOLDOWN_MS = 250
/** How long "Retrying" or a result stays in the status before it says "Listening" again. */
const STATUS_MS = 200
const INTERPRETATION_LIMIT_MS = 15_000
/** A microphone can take a while to come back, for example after a headset is plugged in again. */
const REOPEN_MS = [1000, 2000, 4000, 8000]

export function getStoredMicThreshold(): number {
  if (typeof window === 'undefined') return DEFAULT_SPEECH_RMS_THRESHOLD
  const val = parseFloat(localStorage.getItem('v2l-mic-threshold') || '')
  return isNaN(val) || val <= 0 ? DEFAULT_SPEECH_RMS_THRESHOLD : val
}

export function setStoredMicThreshold(value: number) {
  if (typeof window !== 'undefined') {
    localStorage.setItem('v2l-mic-threshold', value.toFixed(4))
    window.dispatchEvent(
      new CustomEvent('mic-threshold-change', { detail: { threshold: value } })
    )
  }
}

export function currentLearnerId(): string {
  try {
    return JSON.parse(localStorage.getItem('v2l-learner') ?? '{}').id ?? 'guest'
  } catch {
    return 'guest'
  }
}

/**
 * What the learner was looking at. An utterance belongs to the question, selection and
 * learner that were current when it began, and must not act on any other.
 */
const scopeOf = (context: VoiceContext) =>
  JSON.stringify([currentLearnerId(), context.screen, context.question, context.revision])

const QUIET: ListenerState = { phase: 'waiting', checking: false, unfinished: '' }

/** One intentional period of listening, from Start to Stop. Nothing outlives it. */
interface Session {
  /** Aborted by Stop, sign-out, a hidden tab or a closed page. */
  ended: AbortController
  level: SpeechLevel
  /** Turns are acted on one after another. */
  acting: Promise<void>
  /** How many turns the learner has begun. */
  begun: number
  /** How often in a row the microphone could not be opened. */
  failedOpens: number
}

/** The open microphone. It closes while the app speaks, and then a new one opens. */
interface Ear {
  microphone: Microphone | null
  listener: Listener | null
}

/** `situation` adds what is only known at the moment the words are interpreted. */
export function useVoice(context: VoiceContext = {}, situation: () => VoiceContext = () => ({})) {
  const session = useRef<Session | null>(null)
  const ear = useRef<Ear | null>(null)
  const reopening = useRef<number | null>(null)
  const statusTimer = useRef<number | null>(null)
  // Read when an utterance is interpreted, so it describes the current screen.
  const contextRef = useRef(context)
  contextRef.current = context
  const situationRef = useRef(situation)
  situationRef.current = situation
  const recentTurns = useRef<string[]>([])

  const [enabled, setEnabled] = useState(false)
  const [state, setState] = useState<VoiceState>('idle')
  const [isEchoGated, setIsEchoGated] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Counts problems, so that the same one is reported each time it happens.
  const [failures, setFailures] = useState(0)
  const [result, setResult] = useState<VoiceResult | null>(null)
  const [listening, setListening] = useState(QUIET)
  // Counts utterances dropped because the screen changed while the learner was speaking.
  const [outdated, setOutdated] = useState(0)
  const supported = canRecord()

  const fail = useCallback((message: string) => {
    setError(message)
    setFailures(count => count + 1)
  }, [])

  /** Shows a state for a moment. Listening goes on underneath. */
  const showBriefly = useCallback((next: VoiceState) => {
    setState(next)
    if (statusTimer.current !== null) window.clearTimeout(statusTimer.current)
    statusTimer.current = window.setTimeout(() => {
      statusTimer.current = null
      if (session.current) setState('recording')
    }, STATUS_MS)
  }, [])

  const closeEar = useCallback(() => {
    if (reopening.current !== null) window.clearTimeout(reopening.current)
    reopening.current = null
    ear.current?.listener?.close()
    ear.current?.microphone?.close()
    ear.current = null
    setListening(QUIET)
  }, [])

  const stop = useCallback(() => {
    session.current?.ended.abort()
    session.current = null
    closeEar()
    if (statusTimer.current !== null) window.clearTimeout(statusTimer.current)
    statusTimer.current = null
    setEnabled(false)
    setIsEchoGated(false)
    setState('idle')
  }, [closeEar])

  const actOn = useCallback(async (mine: Session, turn: FinishedTurn, number: number) => {
    const isOver = () => mine.ended.signal.aborted
    const isOutdated = () => turn.scope !== scopeOf(contextRef.current)
    if (isOver()) return

    const learnerId = currentLearnerId()
    savePace(learnerId, learnPace(loadPace(learnerId), turn))
    if (turn.failure || turn.text === null) {
      // Nothing was said, so there is nothing to explain.
      if (turn.failure instanceof RequestError && turn.failure.status === 422) return
      fail(
        turn.failure instanceof TypeError
          ? 'I cannot reach the speech service. Please say it again.'
          : turn.failure instanceof Error ? turn.failure.message : 'I could not recognise that. Please say it again.'
      )
      showBriefly('error')
      return
    }
    if (turn.cutShort) {
      // The end is missing, and it may have been "no, don't".
      fail('That was too long for me, so I did nothing. Please say one short request.')
      showBriefly('error')
      return
    }
    if (isOutdated()) {
      setOutdated(count => count + 1)
      return
    }

    const startedAt = voiceDiagnostic('turn-finished')
    const text = turn.text
    const request = new AbortController()
    const giveUp = () => request.abort()
    const limit = window.setTimeout(giveUp, INTERPRETATION_LIMIT_MS)
    mine.ended.signal.addEventListener('abort', giveUp)
    setState('processing')
    try {
      const seen = { ...contextRef.current, ...situationRef.current(), revision: undefined }
      const interpretation = await interpretVoice(
        text, seen.active_quiz, { ...seen, recent_turns: recentTurns.current.slice(-4) }, request.signal
      )
      if (isOver()) return
      if (isOutdated()) {
        setOutdated(count => count + 1)
        setState('recording')
        return
      }
      setError(null)
      setResult({ turn: turn.id, text, unfinished: turn.verdict === 'incomplete', interpretation, startedAt, heardMore: () => mine.begun > number })
      recentTurns.current = [
        ...recentTurns.current,
        `learner: ${text}`,
        ...(interpretation.response ? [`assistant: ${interpretation.response}`] : []),
      ].slice(-4)
      showBriefly('done')
    } catch (cause) {
      if (isOver()) return
      fail(
        cause instanceof RequestError ? cause.message : 'I heard you, but could not work out what to do. Please say it again.'
      )
      showBriefly('error')
    } finally {
      window.clearTimeout(limit)
      mine.ended.signal.removeEventListener('abort', giveUp)
    }
  }, [fail, showBriefly])

  /** Opens the microphone, unless the app is speaking. The end of that speech asks again. */
  const listen = useCallback(async (mine: Session, settleMs = 0) => {
    if (session.current !== mine || ear.current) return
    if (isSpeaking()) {
      // The end of the speech asks again. This is for speech that the browser never starts.
      if (reopening.current !== null) window.clearTimeout(reopening.current)
      reopening.current = window.setTimeout(() => void listen(mine, ECHO_COOLDOWN_MS), ECHO_COOLDOWN_MS)
      return
    }
    const own: Ear = { microphone: null, listener: null }
    ear.current = own
    const isMine = () => ear.current === own && session.current === mine
    const again = (delayMs: number) => {
      closeEar()
      reopening.current = window.setTimeout(() => {
        reopening.current = null
        void listen(mine)
      }, delayMs)
    }
    const listener = new Listener(
      mine.level,
      {
        transcribe: async (from, signal) => transcribeAudio(await own.microphone!.clip(from), signal),
        timing: () => timingFor(paceOf(loadPace(currentLearnerId()))),
        choices: () => (contextRef.current.active_quiz ? contextRef.current.choices ?? [] : []),
        scope: () => scopeOf(contextRef.current),
        changed: next => isMine() && setListening(next),
        began: () => {
          mine.begun += 1
        },
        finished: turn => {
          const number = mine.begun
          mine.acting = mine.acting.then(() => actOn(mine, turn, number))
        },
      },
      settleMs
    )
    own.listener = listener
    try {
      const microphone = await openMicrophone(
        KEPT_SOUND_MS,
        (now, level) => {
          if (!isMine()) return
          if (now >= settleMs) setIsEchoGated(false)
          listener.frame(level)
        },
        () => {
          if (!isMine()) return
          fail('The microphone stopped. I am trying to open it again.')
          again(REOPEN_MS[0])
        }
      )
      // Stop, or the app's own voice, came first.
      if (!isMine()) {
        microphone.close()
        return
      }
      own.microphone = microphone
      mine.failedOpens = 0
      setState('recording')
    } catch (cause) {
      if (!isMine()) return
      const denied = cause instanceof DOMException && cause.name === 'NotAllowedError'
      if (!denied && mine.failedOpens < REOPEN_MS.length) {
        again(REOPEN_MS[mine.failedOpens])
        mine.failedOpens += 1
        // The second time it is no longer a brief hiccup, so the learner is told once.
        if (mine.failedOpens === 2) fail('The microphone is not opening. I am still trying.')
        return
      }
      // Nothing opens the microphone by itself after this, so it is shown as off.
      stop()
      fail(
        denied
          ? 'Microphone permission was denied. Allow it in your browser settings, then press the microphone button.'
          : 'Microphone could not be started. Check that it is connected, then press the microphone button.'
      )
      setState('error')
    }
  }, [actOn, closeEar, fail, stop])

  // The microphone is closed while the app speaks, so the app never obeys its own voice.
  useEffect(() => {
    const handler = (event: Event) => {
      const mine = session.current
      if (!mine) return
      if ((event as CustomEvent<{ speaking: boolean }>).detail?.speaking) {
        closeEar()
        setIsEchoGated(true)
      } else {
        closeEar()
        void listen(mine, ECHO_COOLDOWN_MS)
      }
    }
    window.addEventListener('tts-speaking-change', handler)
    return () => window.removeEventListener('tts-speaking-change', handler)
  }, [closeEar, listen])

  useEffect(() => {
    const handler = (event: Event) => {
      const value = (event as CustomEvent<{ threshold: number }>).detail?.threshold
      if (value && session.current) session.current.level.least = value
    }
    window.addEventListener('mic-threshold-change', handler)
    return () => window.removeEventListener('mic-threshold-change', handler)
  }, [])

  const start = useCallback(async () => {
    if (!supported) {
      fail('Voice recording is unavailable in this browser. You can type your question below.')
      setState('error')
      return
    }
    // The ref changes at once. A quick second click still sees the old `enabled`.
    if (session.current) return
    const mine: Session = {
      ended: new AbortController(),
      level: new SpeechLevel(getStoredMicThreshold()),
      acting: Promise.resolve(),
      begun: 0,
      failedOpens: 0,
    }
    session.current = mine
    recentTurns.current = []
    setEnabled(true)
    setError(null)
    setState('preparing')
    try {
      // The microphone stays closed until there is something that can understand it.
      await prepareVoice()
    } catch (cause) {
      if (session.current !== mine) return
      stop()
      fail(
        cause instanceof RequestError
          ? cause.message
          : 'I cannot reach the speech service. Check that Voice2Learn is running, then press the microphone button.'
      )
      setState('error')
      return
    }
    if (session.current !== mine) return
    setIsEchoGated(isSpeaking())
    await listen(mine)
  }, [fail, listen, stop, supported])

  useEffect(() => stop, [stop])

  useEffect(() => {
    window.addEventListener('voice-stop', stop)
    return () => window.removeEventListener('voice-stop', stop)
  }, [stop])

  useEffect(() => {
    const handler = () => {
      if (document.hidden && session.current) stop()
    }
    document.addEventListener('visibilitychange', handler)
    return () => document.removeEventListener('visibilitychange', handler)
  }, [stop])

  return {
    enabled,
    state,
    isEchoGated,
    checking: listening.checking,
    unfinished: listening.unfinished,
    // The learner is making a sound now, so a reading must not go on over it.
    hearing: listening.phase === 'speaking' || listening.phase === 'pausing',
    outdated,
    error,
    failures,
    result,
    supported,
    start,
    stop,
  }
}
