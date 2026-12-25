import { useCallback, useEffect, useRef, useState } from 'react'
import { interpretVoice, transcribeAudio, type Interpretation, type VoiceContext } from './api'
import { isSpeaking } from './speech'
import { completeness, Endpointer, learnPace, loadPace, paceOf, savePace, timingFor } from './voice/endpoint'
import { voiceDiagnostic } from './voiceDiagnostics'

export type VoiceState = 'idle' | 'recording' | 'processing' | 'done' | 'error'
type VoiceResult = { text: string; interpretation: Interpretation; startedAt: number }

const RETRY_DELAY_MS = 200
const SAFETY_STOP_MS = 60_000
export const DEFAULT_SPEECH_RMS_THRESHOLD = 0.008
export const ECHO_COOLDOWN_MS = 250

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

function browserSupportsRecording() {
  return (
    typeof window !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia &&
    !!window.MediaRecorder
  )
}

export function useVoice(context: VoiceContext = {}) {
  const recorder = useRef<MediaRecorder | null>(null)
  const stream = useRef<MediaStream | null>(null)
  const loopId = useRef(0)
  const enabledRef = useRef(false)
  const timer = useRef<number | null>(null)
  const echoTimer = useRef<number | null>(null)
  const echoWatchdogTimer = useRef<number | null>(null)
  const recordSegmentRef = useRef<((id: number) => Promise<void>) | null>(null)
  const isEchoMuted = useRef(false)
  const micThreshold = useRef<number>(getStoredMicThreshold())
  const processing = useRef(false)
  // The segment that owns the microphone. At most one may exist at a time.
  const activeSegment = useRef<symbol | null>(null)
  // Read when an utterance is interpreted, so it describes the current screen.
  const contextRef = useRef(context)
  contextRef.current = context
  const recentTurns = useRef<string[]>([])
  const audioContext = useRef<AudioContext | null>(null)
  const vadFrame = useRef<number | null>(null)
  const previewRequest = useRef<AbortController | null>(null)
  const interpretRequest = useRef<AbortController | null>(null)

  const [enabled, setEnabled] = useState(false)
  const [state, setState] = useState<VoiceState>('idle')
  const [isEchoGated, setIsEchoGated] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<VoiceResult | null>(null)
  // Shown while the microphone is still open: words being checked, or a sentence that stopped part-way.
  const [checking, setChecking] = useState(false)
  const [unfinished, setUnfinished] = useState('')
  // The learner is making a sound now, so a reading must not go on over it.
  const [hearing, setHearing] = useState(false)
  // Counts utterances dropped because the screen changed while the learner was speaking.
  const [outdated, setOutdated] = useState(0)
  const supported = browserSupportsRecording()

  const release = useCallback(() => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current)
      timer.current = null
    }
    if (vadFrame.current !== null) {
      window.cancelAnimationFrame(vadFrame.current)
      vadFrame.current = null
    }
    previewRequest.current?.abort()
    previewRequest.current = null
    setChecking(false)
    setUnfinished('')
    setHearing(false)
    void audioContext.current?.close()
    audioContext.current = null
    stream.current?.getTracks().forEach((track) => track.stop())
    stream.current = null
    recorder.current = null
    activeSegment.current = null
  }, [])

  // Every restart goes through here. The retry timer and the end of speech can
  // both ask for a new segment, and only one of them may start it.
  const scheduleSegment = useCallback((id: number, delayMs: number) => {
    if (activeSegment.current || processing.current) return
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      timer.current = null
      void recordSegmentRef.current?.(id)
    }, delayMs)
  }, [])

  const stop = useCallback(() => {
    loopId.current += 1
    enabledRef.current = false
    setEnabled(false)
    processing.current = false
    interpretRequest.current?.abort()
    const activeRecorder = recorder.current
    if (activeRecorder?.state === 'recording') activeRecorder.stop()
    release()
    setState('idle')
    if (!isSpeaking()) {
      isEchoMuted.current = false
      setIsEchoGated(false)
    }
  }, [release])

  const recordSegment = useCallback(
    async (id: number) => {
      if (!enabledRef.current || id !== loopId.current || processing.current) return
      if (activeSegment.current) return

      // Acoustic Echo Gate check: Do not start recording while TTS is active
      const currentlySpeaking = typeof window !== 'undefined' && isSpeaking()

      // Self-healing check: if echo was marked muted but no speech is active
      // and no decay cooldown timer is ticking, reset the gate immediately
      if (!currentlySpeaking && isEchoMuted.current && echoTimer.current === null) {
        isEchoMuted.current = false
        setIsEchoGated(false)
      }

      if (currentlySpeaking || isEchoMuted.current) {
        setIsEchoGated(true)
        scheduleSegment(id, 250)
        return
      }

      setIsEchoGated(false)
      setError(null)
      setState('recording')
      const recordingStartedAt = voiceDiagnostic('recording-start')
      const segment = Symbol('segment')
      activeSegment.current = segment

      try {
        const media = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        })

        const superseded = activeSegment.current !== segment
        if (superseded || !enabledRef.current || id !== loopId.current || isEchoMuted.current) {
          media.getTracks().forEach((track) => track.stop())
          if (!superseded) activeSegment.current = null
          return
        }

        stream.current = media
        // Belongs to this segment alone. A stopped recorder can still deliver its last data.
        const chunks: Blob[] = []

        const preferredMime = [
          'audio/webm;codecs=opus',
          'audio/webm',
          'audio/wav',
        ].find((type) => MediaRecorder.isTypeSupported(type))

        const next = new MediaRecorder(
          media,
          preferredMime ? { mimeType: preferredMime } : undefined
        )
        recorder.current = next

        let transcript: string | null = null
        let failure: unknown = null
        let scope: string | null = null
        let gotData: (() => void) | null = null
        next.ondataavailable = (event) => {
          if (event.data.size) chunks.push(event.data)
          gotData?.()
        }
        const audioSoFar = () =>
          new Blob(chunks, { type: next.mimeType || preferredMime || 'audio/webm' })

        next.onstop = () => {
          voiceDiagnostic('recording-stop', recordingStartedAt)
          // After an early release, a newer segment may already own the microphone.
          if (activeSegment.current !== segment) return
          release()

          // The app has started speaking, so this recording is dropped.
          if (isEchoMuted.current) return
          if (id !== loopId.current || !enabledRef.current) return

          // Nothing was said, or it was too short to transcribe.
          if (transcript === null && failure === null) {
            scheduleSegment(id, 250)
            return
          }

          processing.current = true
          setState('processing')

          const request = new AbortController()
          interpretRequest.current = request
          const isOutdated = () => scope !== null && scope !== scopeOf(contextRef.current)

          const understand = async () => {
            if (transcript === null) throw failure
            if (isOutdated()) return null
            // The choices are only needed in the browser.
            const context = { ...contextRef.current, choices: undefined, revision: undefined }
            const interpretation = await interpretVoice(transcript, context.active_quiz, {
              ...context,
              recent_turns: recentTurns.current.slice(-4),
            }, request.signal)
            return { text: transcript, interpretation }
          }
          void understand()
            .then((transcription) => {
              if (id !== loopId.current || !enabledRef.current) return
              if (!transcription || isOutdated()) {
                setOutdated((count) => count + 1)
                setState('idle')
                return
              }
              setResult({ ...transcription, startedAt: recordingStartedAt })
              const response = transcription.interpretation.response
              recentTurns.current = [
                ...recentTurns.current,
                `learner: ${transcription.text}`,
                ...(response ? [`assistant: ${response}`] : []),
              ].slice(-4)
              setState('done')
            })
            .catch((cause) => {
              if (id !== loopId.current || !enabledRef.current) return
              const message = cause instanceof Error ? cause.message : ''
              // If no speech was detected or an audio snippet was unprocessable between commands,
              // don't enter an error state or display jarring error banners.
              // Seamlessly stay in idle/listening mode so continuous speech continues smoothly.
              if (
                message.includes('No speech was detected') ||
                message.includes('could not be transcribed') ||
                message.includes('422') ||
                message.includes('Unprocessable')
              ) {
                setState('idle')
                return
              }
              setError(
                cause instanceof Error
                  ? cause.message
                  : 'Could not transcribe that segment.'
              )
              setState('error')
            })
            .finally(() => {
              // After Stop and Start, a newer session owns this flag.
              if (id !== loopId.current) return
              processing.current = false
              if (enabledRef.current && !isEchoMuted.current) {
                scheduleSegment(id, RETRY_DELAY_MS)
              }
            })
        }

        next.start()

        // Web Audio API VAD with dynamic ambient noise floor adaptation
        const AudioContextConstructor = window.AudioContext
        if (AudioContextConstructor) {
          const audioCtx = new AudioContextConstructor()
          const source = audioCtx.createMediaStreamSource(media)
          const analyser = audioCtx.createAnalyser()
          analyser.fftSize = 512
          source.connect(analyser)
          void audioCtx.resume()
          audioContext.current = audioCtx

          const samples = new Float32Array(analyser.fftSize)
          const learnerId = currentLearnerId()
          const currentTiming = () => timingFor(paceOf(loadPace(learnerId)))
          const endpointer = new Endpointer(performance.now(), currentTiming())
          let verdict: ReturnType<typeof completeness> | null = null

          // Transcribes what has been said so far. The recorder keeps running.
          const preview = async () => {
            const request = new AbortController()
            previewRequest.current = request
            setChecking(true)
            // The learner may have asked for more time after this segment began.
            endpointer.timing = currentTiming()
            await new Promise<void>((resolve) => {
              gotData = resolve
              if (next.state === 'recording') next.requestData()
              else resolve()
            })
            gotData = null
            const audio = audioSoFar()
            if (request.signal.aborted) return
            // Fragments under 3.5 KB hold no usable speech and cause 400 errors from Groq.
            if (audio.size < 3500) {
              next.stop()
              return
            }
            try {
              const { text } = await transcribeAudio(audio, request.signal)
              if (request.signal.aborted) return
              transcript = text
              verdict = completeness(text, contextRef.current.active_quiz ? contextRef.current.choices : [])
              setChecking(false)
              setUnfinished(verdict === 'incomplete' ? text : '')
              if (endpointer.finishPreview(verdict)) commit()
            } catch (cause) {
              if (request.signal.aborted) return
              failure = cause ?? new Error('Could not transcribe that segment.')
              next.stop()
            }
          }

          const commit = () => {
            const { pauses, endedInSilence } = endpointer
            savePace(learnerId, learnPace(loadPace(learnerId), { verdict, endedInSilence, pauses }))
            if (next.state === 'recording') next.stop()
          }

          let ambientRmsSum = 0
          let ambientSampleCount = 0
          let dynamicThreshold = micThreshold.current

          const monitorSilence = () => {
            if (
              next.state !== 'recording' ||
              id !== loopId.current ||
              !enabledRef.current ||
              isEchoMuted.current
            ) {
              return
            }

            analyser.getFloatTimeDomainData(samples)
            let sum = 0
            for (const sample of samples) sum += sample * sample
            const rms = Math.sqrt(sum / samples.length)
            const elapsed = performance.now() - recordingStartedAt

            // Sample initial 200ms ambient background to adapt threshold gently
            if (elapsed < 200) {
              ambientRmsSum += rms
              ambientSampleCount++
              if (ambientSampleCount > 4) {
                const avgAmbient = ambientRmsSum / ambientSampleCount
                // Keep threshold sensitive: never exceed 0.016 so user doesn't have to shout
                dynamicThreshold = Math.min(0.016, Math.max(micThreshold.current, avgAmbient * 1.3))
              }
            }

            const action = endpointer.step(performance.now(), rms >= dynamicThreshold)
            if (scope === null && endpointer.hasSpeech) scope = scopeOf(contextRef.current)
            if (endpointer.hasSpeech) setHearing(true)
            if (action === 'preview') void preview()
            if (action === 'resume') {
              previewRequest.current?.abort()
              transcript = null
              verdict = null
              setChecking(false)
              setUnfinished('')
            }
            if (action === 'commit') {
              commit()
              return
            }
            if (action === 'restart') {
              next.stop()
              return
            }

            vadFrame.current = window.requestAnimationFrame(monitorSilence)
          }

          vadFrame.current = window.requestAnimationFrame(monitorSilence)
        }

        // The endpointer normally ends the segment first.
        timer.current = window.setTimeout(() => {
          if (next.state === 'recording') next.stop()
        }, SAFETY_STOP_MS)
      } catch (cause) {
        if (activeSegment.current !== segment) return
        release()
        if (id !== loopId.current || !enabledRef.current) return
        // Nothing restarts the microphone by itself after this, so it is shown as off.
        enabledRef.current = false
        setEnabled(false)
        setError(
          cause instanceof DOMException && cause.name === 'NotAllowedError'
            ? 'Microphone permission was denied. Allow it in your browser settings, then press the microphone button.'
            : 'Microphone could not be started. Check that it is connected, then press the microphone button.'
        )
        setState('error')
      }
    },
    [release, scheduleSegment]
  )

  useEffect(() => {
    recordSegmentRef.current = recordSegment
  }, [recordSegment])

  // Listen for TTS speaking changes to enforce Acoustic Echo Gate
  useEffect(() => {
    const handleSpeakingChange = (e: Event) => {
      const speaking = (e as CustomEvent<{ speaking: boolean }>).detail?.speaking
      if (speaking) {
        isEchoMuted.current = true
        setIsEchoGated(true)
        if (echoTimer.current !== null) {
          window.clearTimeout(echoTimer.current)
          echoTimer.current = null
        }
        // Suspend any in-flight recording immediately to prevent echo
        if (recorder.current && recorder.current.state === 'recording') {
          recorder.current.stop()
          release()
        }

        // Defensive watchdog: in the rare event that speech engine hangs,
        // force release after 30 seconds if isSpeaking() is no longer true
        if (echoWatchdogTimer.current !== null) {
          window.clearTimeout(echoWatchdogTimer.current)
        }
        echoWatchdogTimer.current = window.setTimeout(() => {
          if (!isSpeaking() && isEchoMuted.current) {
            console.warn('[useVoice] Echo Guard watchdog: speech engine timed out, releasing gate.')
            isEchoMuted.current = false
            setIsEchoGated(false)
            if (enabledRef.current) scheduleSegment(loopId.current, 0)
          }
          echoWatchdogTimer.current = null
        }, 30000)
      } else {
        // Clear watchdog on speech end
        if (echoWatchdogTimer.current !== null) {
          window.clearTimeout(echoWatchdogTimer.current)
          echoWatchdogTimer.current = null
        }

        // Acoustic decay cooldown after TTS finishes before resuming mic
        if (echoTimer.current !== null) {
          window.clearTimeout(echoTimer.current)
        }
        echoTimer.current = window.setTimeout(() => {
          isEchoMuted.current = false
          setIsEchoGated(false)
          echoTimer.current = null
          if (enabledRef.current) scheduleSegment(loopId.current, 0)
        }, ECHO_COOLDOWN_MS)
      }
    }

    window.addEventListener('tts-speaking-change', handleSpeakingChange)
    return () => {
      window.removeEventListener('tts-speaking-change', handleSpeakingChange)
      if (echoTimer.current !== null) {
        window.clearTimeout(echoTimer.current)
        echoTimer.current = null
      }
      if (echoWatchdogTimer.current !== null) {
        window.clearTimeout(echoWatchdogTimer.current)
        echoWatchdogTimer.current = null
      }
      // If unmounting/cleaning up when speech is not active, ensure echo gate is cleared
      if (!isSpeaking()) {
        isEchoMuted.current = false
      }
    }
  }, [release, scheduleSegment])

  // Listen for user sensitivity threshold updates
  useEffect(() => {
    const handleThresholdChange = (e: Event) => {
      const val = (e as CustomEvent<{ threshold: number }>).detail?.threshold
      if (val && typeof val === 'number') {
        micThreshold.current = val
      }
    }

    window.addEventListener('mic-threshold-change', handleThresholdChange)
    return () =>
      window.removeEventListener('mic-threshold-change', handleThresholdChange)
  }, [])

  const start = useCallback(async () => {
    if (!supported) {
      setError(
        'Voice recording is unavailable in this browser. You can type your question below.'
      )
      setState('error')
      return
    }
    // The ref changes at once. A quick second click still sees the old `enabled`.
    if (enabledRef.current || processing.current) return
    loopId.current += 1
    const id = loopId.current
    enabledRef.current = true
    setEnabled(true)
    setError(null)
    await recordSegment(id)
  }, [recordSegment, supported])

  const reset = useCallback(() => {
    stop()
    setError(null)
    setResult(null)
  }, [stop])

  useEffect(
    () => () => {
      loopId.current += 1
      enabledRef.current = false
      interpretRequest.current?.abort()
      const activeRecorder = recorder.current
      if (activeRecorder?.state === 'recording') activeRecorder.stop()
      release()
    },
    [release]
  )

  useEffect(() => {
    window.addEventListener('voice-stop', stop)
    return () => window.removeEventListener('voice-stop', stop)
  }, [stop])

  useEffect(() => {
    const handleVisibilityChange = () => {
      if (document.hidden && enabledRef.current) stop()
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () =>
      document.removeEventListener('visibilitychange', handleVisibilityChange)
  }, [stop])

  return {
    enabled,
    state,
    isEchoGated,
    checking,
    unfinished,
    hearing,
    outdated,
    error,
    result,
    supported,
    start,
    stop,
    reset,
  }
}
