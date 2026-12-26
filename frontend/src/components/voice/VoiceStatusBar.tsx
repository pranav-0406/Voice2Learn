import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { BookOpen, Mic, MicOff, SlidersHorizontal, VolumeX } from 'lucide-react'
import { currentLearnerId, useVoice } from '../../useVoice'
import { isSpeaking, lastSpokenText, normalizeEducationalText, repeatableText, speakText, stopSpeaking } from '../../speech'
import { isOwnSpeech } from '../../voice/narration'
import { controlReading, KEEPS_READING, narrator, useNarration } from '../../voice/reading'
import { somethingFailed } from '../../voice/retry'
import { moveScreen, visibleText, type ScreenReply } from '../../voice/scroll'
import { voiceDiagnostic } from '../../voiceDiagnostics'
import { getActivePosition, runAgent } from '../../api'
import { FIRST_LESSON, goBack, isAppRoute, subjectIn } from '../../voice/navigation'
import { showable } from '../../voice/privacy'
import { isNavigationRequest, yesOrNo } from '../../voice/quizAnswer'
import { MicSensitivityModal } from './MicSensitivityModal'
import type { Interpretation, VoiceContext } from '../../types'

/**
 * Help is said in short parts. The microphone is closed while the app speaks, so one long list
 * would keep a learner who already knows what to say waiting for most of a minute.
 */
const HELP = [
  'To move around, say: go home, show subjects, open science, science chapter 2, next chapter, show my progress, or go back.',
  'To learn, say: read lesson, or ask a question about your lessons. To practise, say: start quiz.',
  'To look around a page, say: scroll down, scroll up, go to the top, or read what is visible. If a page does not load, say: try again.',
  'To change how I speak, say: speak slower, speak faster, or repeat that. To finish, say: stop listening, or log out.',
]
/** What is going on at the moment that the learner's words are interpreted. */
const situation = () => {
  const { status } = narrator.state()
  return {
    reading: status === 'speaking' || status === 'listening' || status === 'paused' ? status : ('idle' as const),
    failed: somethingFailed(),
  }
}

/** What helps most on this screen comes first. */
const helpFor = (path: string) =>
  path === '/quiz'
    ? ['In a quiz, say: read the question, read the options, option B, show my answer, hint, submit answer, or next question.', ...HELP]
    : /^\/(?:concept|lesson)\//.test(path)
      ? [
          'In a lesson, say: read lesson, pause, continue, repeat the last sentence, skip this paragraph, explain this again, next idea, full lesson, or show chapters. I stop after each paragraph to listen.',
          ...HELP,
        ]
      : HELP

/** How long the app waits for the learner after each paragraph, once the microphone is open. */
const LISTEN_MS = 2500
/**
 * In a noisy room there is no quiet moment, so the wait also ends here. A learner who is still
 * speaking gets this time twice. That is longer than the longest recording, so nobody is cut off.
 */
const LISTEN_LIMIT_MS = 15_000

const READING_FAILED = 'I could not read that aloud. The words are on the screen. Say continue to try again.'

const WELCOME =
  'Voice is on. You can say: continue my lesson, show subjects, start quiz, or show my progress. Say help to hear more.'
const SUBJECT_GUIDANCE =
  'Your subjects are Science, Mathematics, English and Social Science. Say open, and then a subject.'
const SIGN_OUT_QUESTION =
  'Do you want to sign out? You will need your PIN to come back. Say yes to sign out, or no to stay.'

interface HeardRequest {
  text: string
  interpretation: Interpretation
  /** The words stop part-way, such as "the answer is". */
  unfinished?: boolean
  startedAt?: number
  /** True once the learner has begun to say something else. */
  heardMore?: () => boolean
}

interface VoiceStatusBarProps {
  onSignOut: () => void
  /** The learner has just chosen "Sign in and start voice". */
  startNow?: boolean
}

export function VoiceStatusBar({ onSignOut, startNow = false }: VoiceStatusBarProps) {
  const navigate = useNavigate()
  const location = useLocation()
  // What a page reports about itself holds for that page only.
  const [contextDetails, setContextDetails] = useState<{ path: string; details: VoiceContext }>({
    path: '',
    details: {},
  })
  const [message, setMessage] = useState('')
  const [calibrationOpen, setCalibrationOpen] = useState(false)
  const [speechActive, setSpeechActive] = useState(isSpeaking)
  const speechRequestId = useRef(0)
  const handledResult = useRef<unknown>(null)
  // What "repeat" says on a page that has nothing of its own to repeat.
  const lastSaid = useRef('')
  /** How many parts of the help have been said since the last other request. */
  const helpSaid = useRef(0)
  // Set by any note, so "Command completed" does not replace what a page has just said.
  const noted = useRef(false)
  const bar = useRef<HTMLDivElement>(null)
  const signOutAsked = useRef(false)
  const [askingSignOut, setAskingSignOut] = useState(false)
  const announceOnArrival = useRef<string | null>(null)
  /** The lessons named in "Which full lesson?", until the learner chooses or does something else. */
  const choosing = useRef<{ ids: string[]; misses: number } | null>(null)
  /** "Open science" when the saved lesson could not be looked up, for "try again". */
  const notOpened = useRef<HeardRequest | null>(null)
  const mounted = useRef(false)

  const context = useMemo<VoiceContext>(
    () => ({
      ...(contextDetails.path === location.pathname ? contextDetails.details : {}),
      screen: location.pathname,
      active_quiz: location.pathname === '/quiz',
      ...(askingSignOut && { asked: 'sign_out' as const }),
    }),
    [contextDetails, location.pathname, askingSignOut]
  )

  const voice = useVoice(context, situation)
  const { start: startVoice, stop: stopVoice } = voice

  /** Offers a command to the page. True when the page has dealt with it. */
  const dispatch = (action: string) =>
    !window.dispatchEvent(new CustomEvent('voice-command', { cancelable: true, detail: { action } }))

  const tell = (note: string) => {
    noted.current = true
    lastSaid.current = note
    setMessage(note)
    speakText(note)
  }

  const askSignOut = (asking: boolean) => {
    signOutAsked.current = asking
    setAskingSignOut(asking)
  }

  /** A reply that repeats what the screen already shows is only written, so it interrupts nothing. */
  const answer = ({ text, spoken }: ScreenReply) => {
    noted.current = true
    setMessage(text)
    if (spoken) speakText(text, undefined, { aside: true })
  }

  const stopSpeech = useCallback(() => {
    speechRequestId.current += 1
    narrator.stop()
    stopSpeaking()
    setSpeechActive(false)
    setMessage('Speech stopped.')
  }, [])

  useEffect(() => {
    const handleSpeechChange = (event: Event) => {
      setSpeechActive(Boolean((event as CustomEvent<{ speaking: boolean }>).detail.speaking))
    }
    window.addEventListener('tts-speaking-change', handleSpeechChange)
    return () => window.removeEventListener('tts-speaking-change', handleSpeechChange)
  }, [])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    if (!voice.outdated) return
    const notice = 'The screen changed while you were speaking, so I did nothing. Please say it again.'
    lastSaid.current = notice
    setMessage(notice)
    speakText(notice)
  }, [voice.outdated])

  useEffect(() => {
    voiceDiagnostic('screen-transition')
    stopSpeaking()
    if (announceOnArrival.current) {
      lastSaid.current = announceOnArrival.current
      setMessage(announceOnArrival.current)
      speakText(announceOnArrival.current)
      announceOnArrival.current = null
    } else {
      // A question or answer from the page before must not stay on screen.
      setMessage((shown) => (shown.startsWith('Command completed') ? shown : ''))
    }
    helpSaid.current = 0
    notOpened.current = null
    return () => stopSpeaking()
  }, [location.pathname])

  // The microphone is closed while the app speaks. So a reading stops after each paragraph, and
  // goes on when the learner has said nothing for a moment.
  const reading = useNarration()
  const isWaiting = reading.status === 'listening'
  const isQuiet =
    voice.state === 'recording' && !voice.isEchoGated && !voice.hearing && !voice.checking && !voice.unfinished
  const learnerIsBusy = useRef(false)
  learnerIsBusy.current =
    voice.hearing || voice.checking || Boolean(voice.unfinished) || voice.state === 'processing'
  useEffect(() => narrator.setPausesToListen(voice.enabled), [voice.enabled])
  useEffect(() => () => narrator.setPausesToListen(false), [])
  useEffect(() => {
    if (!isWaiting || !isQuiet) return
    const timer = window.setTimeout(narrator.proceed, LISTEN_MS)
    return () => window.clearTimeout(timer)
  }, [isWaiting, isQuiet, reading.paragraph])
  useEffect(() => {
    if (!isWaiting) return
    let waits = 0
    const timer = window.setInterval(() => {
      waits += 1
      if (waits >= 2 || (!learnerIsBusy.current && !isSpeaking())) narrator.proceed()
    }, LISTEN_LIMIT_MS)
    return () => window.clearInterval(timer)
  }, [isWaiting, reading.paragraph])

  // Nobody can follow a reading in a tab that is not shown.
  useEffect(() => {
    const handler = () => {
      if (document.hidden) narrator.pause()
    }
    document.addEventListener('visibilitychange', handler)
    return () => document.removeEventListener('visibilitychange', handler)
  }, [])

  useEffect(() => {
    if (reading.status === 'failed') setMessage(READING_FAILED)
    else if (reading.status === 'speaking') setMessage(shown => (shown === READING_FAILED ? '' : shown))
  }, [reading.status])

  // A later "yes" must not answer a question asked on another page or before a break.
  useEffect(() => {
    choosing.current = null
    if (signOutAsked.current) setMessage('')
    signOutAsked.current = false
    setAskingSignOut(false)
    window.dispatchEvent(new CustomEvent('voice-heard', { detail: { more: false } }))
  }, [location.pathname, voice.enabled])

  useEffect(() => {
    const handler = (event: Event) =>
      setContextDetails({
        path: window.location.pathname,
        details: (event as CustomEvent<VoiceContext>).detail,
      })
    window.addEventListener('voice-context', handler)
    return () => window.removeEventListener('voice-context', handler)
  }, [])

  // The sign-in button was the learner's decision, so no second button is needed here.
  const welcome = useRef(startNow)
  useEffect(() => {
    if (startNow) void startVoice()
  }, [startNow, startVoice])
  useEffect(() => {
    if (!welcome.current || voice.state !== 'recording') return
    welcome.current = false
    lastSaid.current = WELCOME
    setMessage(WELCOME)
    speakText(WELCOME)
  }, [voice.state])

  // Notes from the pages. They stay readable when speech is off or fails.
  const listening = useRef(voice.enabled)
  listening.current = voice.enabled
  useEffect(() => {
    const handler = (event: Event) => {
      const { text, speakIfListening } = (
        event as CustomEvent<{ text: string; speakIfListening: boolean }>
      ).detail
      setMessage(text)
      if (!text) return
      noted.current = true
      lastSaid.current = text
      if (speakIfListening && listening.current) speakText(text)
    }
    window.addEventListener('voice-note', handler)
    return () => window.removeEventListener('voice-note', handler)
  }, [])

  // Listening goes on after most errors, so the reason is kept as a message. It is also spoken
  // each time, for a learner who is not looking at the bar. Silence would seem like listening.
  useEffect(() => {
    if (!voice.error) return
    setMessage(voice.error)
    speakText(voice.error, undefined, { aside: true })
  }, [voice.error, voice.failures])

  // Tells the page how much of the bottom edge is covered, so nothing is hidden behind it.
  useLayoutEffect(() => {
    const element = bar.current
    if (!element) return
    const root = document.documentElement
    const nav = document.querySelector<HTMLElement>('.mobile-nav')
    const measure = () => {
      // On a short screen, or with large text, only this bar stays in view. The menu then
      // moves to the end of the page. Its height is the same either way, so this cannot flicker.
      const crowded = element.offsetHeight + (nav?.offsetHeight ?? 0) > window.innerHeight / 2
      root.toggleAttribute('data-crowded', crowded)
      const navHeight = nav && getComputedStyle(nav).position === 'sticky' ? nav.offsetHeight : 0
      root.style.setProperty('--nav-height', `${navHeight}px`)
      root.style.setProperty('--dock-height', `${navHeight + element.offsetHeight}px`)
    }
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    if (nav) observer.observe(nav)
    window.addEventListener('resize', measure)
    measure()
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', measure)
      root.removeAttribute('data-crowded')
      root.style.removeProperty('--nav-height')
      root.style.removeProperty('--dock-height')
    }
  }, [])

  /** Carries out one spoken or typed request. */
  const act = (result: HeardRequest) => {
    handledResult.current = result
    noted.current = false
    const heardMore = result.heardMore?.() ?? false
    // A "yes" to the quiz counts only when nothing else was heard since the choice was read back.
    window.dispatchEvent(new CustomEvent('voice-heard', { detail: { more: heardMore } }))
    const { text: transcript, startedAt } = result
    const { command, response, clarification, intent, category } = result.interpretation
    if (command !== 'HELP') helpSaid.current = 0
    if (command !== 'TRY_AGAIN') notOpened.current = null
    // "Repeat" and "speak slower" are about the question. Any other command leaves it.
    if (command && !/^(?:REPEAT|HELP|SPEAK_|SCROLL_)/.test(command)) choosing.current = null
    // "Go to science, no, maths" is a request for maths only.
    const requested = result.interpretation.request ?? transcript
    const requestId = speechRequestId.current
    const learnerId = currentLearnerId()
    const pageAddress = window.location.pathname + window.location.search
    // A slow reply must not move a learner who has spoken again, changed page or signed out.
    const isOutdated = () =>
      !mounted.current ||
      handledResult.current !== result ||
      currentLearnerId() !== learnerId ||
      window.location.pathname + window.location.search !== pageAddress

    /** Changing page stops speech, so a note for another page waits until it opens. */
    const goTo = (target: string, note?: string) => {
      if (note && target.split('?')[0] === location.pathname) tell(note)
      else if (note) {
        noted.current = true
        setMessage(note)
        announceOnArrival.current = note
      }
      navigate(target, { replace: target === pageAddress })
    }

    const { status: readingStatus } = narrator.state()
    // The voice says "10 centimetres" where the lesson has "10 cm", so both are compared.
    if (
      readingStatus !== 'idle' &&
      [lastSpokenText(), normalizeEducationalText(lastSpokenText())].some(said => isOwnSpeech(transcript, said))
    ) {
      setMessage('I heard my own voice, so I did nothing.')
      return
    }
    if (readingStatus === 'listening') {
      // A question or a request about something else needs the learner's attention first.
      if (!(command && KEEPS_READING.test(command))) narrator.pause()
    }
    if (signOutAsked.current) {
      // Answered here first, so this "yes" can never submit a quiz answer.
      const reply =
        command === 'CONFIRM' ? true
        : command === 'CANCEL' || command === 'GO_BACK' || command === 'PAUSE_READING' ? false
        : yesOrNo(transcript)
      askSignOut(false)
      if (reply === true && heardMore) {
        // Perhaps "no, wait".
        askSignOut(true)
        tell(`I heard more, so you are still signed in. ${SIGN_OUT_QUESTION}`)
        return
      }
      if (reply === true) {
        onSignOut()
        return
      }
      if (reply === false) {
        tell('You are still signed in.')
        return
      }
    }

    if (!command) {
      if (!transcript) return
      const isLessonQuestion = intent === 'question' && Boolean(response)
      // The rules understood enough to answer, for example "I did nothing" after "don't submit".
      const isReply = category === 'clarification' && Boolean(response)
      // A longer sentence, for example "science chapter 4" from "we had plants today, so open that".
      const asksForPlace = intent === 'unknown' && Boolean(result.interpretation.request)

      // 1. In a quiz, unrecognised speech is an answer first. The quiz cancels the
      // event once it has dealt with it. A choice can look like a lesson question,
      // for example "Who discovered their ruins".
      if (location.pathname === '/quiz') {
        const unhandled = window.dispatchEvent(
          new CustomEvent('voice-command', {
            cancelable: true,
            detail: {
              action: 'ANSWER_TEXT',
              text: transcript,
              option: result.interpretation.option,
              isRequest: isLessonQuestion || isReply || asksForPlace || isNavigationRequest(transcript),
              isReply,
              unfinished: result.unfinished,
            },
          })
        )
        if (!unhandled) return
      }

      // 2. A lesson answer or a reply about the request itself is spoken, and nothing else happens.
      if ((isLessonQuestion || isReply) && response) {
        tell(response)
        return
      }

      // 3. Delegate natural-language requests to the AI Browser Agent
      void (async () => {
        const say = (note: string) => {
          // "Stop speech" pressed while waiting also silences the reply.
          if (requestId === speechRequestId.current) tell(note)
          else setMessage(note)
        }
        try {
          setMessage('Working on it…')
          const offered = choosing.current
          // The server reads "the second one" itself, because it knows what it has named.
          const agentResp = await runAgent(offered ? transcript : requested, {
            ...(offered && { choosing: offered.ids }),
            learner_id: learnerId,
            // The subject in the address tells the server what "chapter 2" means.
            current_url: pageAddress,
            page_title: document.title,
          })
          if (isOutdated()) return

          let agentMessage = agentResp.final_message || 'Task processed.'
          const choices = agentResp.choices ?? []
          const again = offered && choices.join() === offered.ids.join()
          choosing.current = choices.length ? { ids: choices, misses: again ? offered.misses + 1 : 0 } : null
          if (choosing.current && choosing.current.misses >= 3) {
            choosing.current = null
            agentMessage = 'Let us leave that for now. Say show chapters to hear what there is.'
          }

          const target = agentResp.target_url?.trim()
          if (target && isAppRoute(target) && agentResp.status === 'completed') {
            goTo(target, requestId === speechRequestId.current ? agentMessage : undefined)
          } else if (agentResp.status === 'needs_clarification' || !target) {
            say(agentMessage)
          } else {
            say(
              response ||
                clarification ||
                agentMessage ||
                "I'm not sure what you want to do. Could you say that another way?"
            )
          }
        } catch (agentErr) {
          if (isOutdated()) return
          voiceDiagnostic(`agent-failed:${agentErr instanceof Error ? agentErr.name : 'unknown'}`)
          say(
            response ||
              clarification ||
              "I'm not sure what you want to do. Could you say that another way?"
          )
        }
      })()
      return
    }

    const openLesson = async () => {
      const subject = subjectIn(requested)
      noted.current = true
      setMessage('Finding your lesson…')
      let position
      try {
        position = await getActivePosition(learnerId, subject?.id)
      } catch {
        if (isOutdated()) return
        // Opening the first lesson instead would save it over the learner's place.
        notOpened.current = result
        tell('I could not find out where you stopped, so I opened nothing. Say try again.')
        return
      }
      if (isOutdated()) return
      if (position?.lesson_id || position?.concept_id) {
        const title = position.lesson_title ?? position.concept_title ?? position.chapter_title
        goTo(
          position.lesson_id ? `/lesson/${position.lesson_id}` : `/concept/${position.concept_id}`,
          [position.subject_name, title].filter(Boolean).join('. ') || undefined
        )
      } else {
        const { firstConcept, name } = subject ?? FIRST_LESSON
        goTo(`/concept/${firstConcept}`, `Opening your first ${name} lesson.`)
      }
    }

    const openQuiz = () => {
      const subject = subjectIn(requested)
      // A full lesson has questions of its own.
      if (!subject && dispatch('OPEN_QUIZ')) return
      goTo(subject ? `/quiz?subject=${subject.id}` : '/quiz')
    }

    // An action returns false when nothing was done, so it is not reported as completed.
    const repeat = () => {
      if (dispatch('REPEAT')) return
      // The last words may be an answer, or a part of the lesson.
      const wasNote = lastSaid.current !== '' && repeatableText() === lastSaid.current
      if (!wasNote && narrator.repeatParagraph()) return
      tell(lastSaid.current || 'There is nothing to repeat yet.')
      return false
    }

    const actions: Record<string, () => boolean | void> = {
      OPEN_DASHBOARD: () => goTo('/dashboard'),
      OPEN_LESSON: () => void openLesson(),
      START_LESSON: () => void openLesson(),
      SELECT_SUBJECT: () => {
        if (subjectIn(requested)) void openLesson()
        else goTo('/dashboard', SUBJECT_GUIDANCE)
      },
      OPEN_QUIZ: openQuiz,
      SHOW_PROGRESS: () => goTo('/progress'),
      OPEN_VOICE_ASSISTANT: () => goTo('/voice'),
      GO_BACK: () => {
        if (!dispatch('GO_BACK')) goBack(navigate)
      },
      LOG_OUT: () => {
        // Any answer waiting for "yes" is put aside first.
        dispatch('CANCEL')
        askSignOut(true)
        tell(SIGN_OUT_QUESTION)
        return false
      },
      STOP_SPEAKING: stopSpeech,
      STOP: stopSpeech,
      STOP_LISTENING: stopVoice,
      CANCEL: () => {
        stopSpeech()
        // An answer that is on its way cannot be cancelled, and the quiz says so.
        if (!dispatch('CANCEL')) tell('Cancelled. I am still listening.')
      },
      HELP: () => {
        const parts = helpFor(location.pathname)
        const part = helpSaid.current % parts.length
        helpSaid.current = part + 1
        tell(`${parts[part]} ${part + 1 < parts.length ? 'Say help again to hear more.' : 'That is all the help I have.'}`)
        return false
      },
      REPEAT: repeat,
      // Only checked lesson text is read again. Nothing new is written.
      EXPLAIN_AGAIN: () => (dispatch('EXPLAIN_AGAIN') || narrator.explainAgain() ? undefined : repeat()),
      READ_LESSON: () => narrator.start(),
      READ_FROM_START: () => narrator.start(),
      REPEAT_POINT: () => narrator.repeatParagraph(),
      PAUSE_READING: () => {
        if (narrator.pause()) answer({ text: 'Paused. Say continue to carry on.', spoken: true })
        else if (narrator.state().status === 'paused') answer({ text: 'It is paused. Say continue to carry on.', spoken: true })
        else if (!dispatch('PAUSE_READING')) tell('Take your time. I am still listening.')
      },
      READ_VISIBLE: () => {
        const text = visibleText()
        if (!text) {
          tell('There is nothing to read on the screen yet.')
          return
        }
        answer({ text: 'Reading what is on the screen.', spoken: false })
        speakText(text)
      },
      NEXT_SECTION: () => {
        const reply = moveScreen('NEXT_SECTION')
        // After the last section, a lesson goes on to the next idea.
        if (reply && (!reply.spoken || !dispatch('NEXT_SECTION'))) answer(reply)
      },
      SHOW_NEXT_PARAGRAPH: () => {
        // During a reading, a bare "next paragraph" is about the voice and not about the page.
        const aboutReading = narrator.isActive() || narrator.state().status === 'paused'
        const aboutScreen = /\b(?:show|see|scroll|go|move|take|jump|bring)\b/i.test(requested)
        const reply = aboutReading && !aboutScreen ? controlReading('SKIP_PARAGRAPH') : moveScreen('SHOW_NEXT_PARAGRAPH')
        if (reply) answer(reply)
      },
      TRY_AGAIN: () => {
        if (dispatch('TRY_AGAIN')) return false
        if (notOpened.current) act({ ...notOpened.current, startedAt })
        else {
          tell('Nothing on this page needs to be loaded again, so I did nothing.')
        }
        return false
      },
      GIVE_HINT: () => dispatch('HINT'),
      NEXT_QUESTION: () =>
        dispatch('NEXT_QUESTION') ||
        // On a lesson, a bare "next" means the next idea.
        (/^\W*(?:next(?: one)?|move on)\W*$/i.test(requested) && dispatch('NEXT_CONCEPT')),
    }

    const run = Object.hasOwn(actions, command) ? actions[command] : undefined
    const reply = run ? null : (controlReading(command) ?? moveScreen(command))
    if (reply) {
      answer(reply)
      voiceDiagnostic('command-dispatched', startedAt)
      return
    }
    const done = run ? run() !== false : dispatch(command)
    voiceDiagnostic('command-dispatched', startedAt)
    if (done && !noted.current) {
      setMessage(`Command completed: ${command.replace(/_/g, ' ').toLowerCase()}.`)
    } else if (!done && (!run || ['NEXT_QUESTION', 'GIVE_HINT', 'READ_LESSON', 'READ_FROM_START', 'REPEAT_POINT'].includes(command))) {
      tell('That does not work on this screen. Say help to hear what you can say.')
    }
  }
  const actRef = useRef(act)
  actRef.current = act

  useEffect(() => {
    if (voice.state !== 'done' || !voice.result) return
    // One utterance acts once.
    if (handledResult.current === voice.result) return
    actRef.current(voice.result)
  }, [voice.result, voice.state])

  useEffect(() => {
    const handler = (event: Event) => actRef.current((event as CustomEvent<HeardRequest>).detail)
    window.addEventListener('typed-command', handler)
    return () => window.removeEventListener('typed-command', handler)
  }, [])

  const statusText = voice.isEchoGated
    ? 'Speaking… I will listen next'
    : voice.state === 'recording' && voice.unfinished
    ? `I heard “${showable(voice.unfinished)}”. Take your time.`
    : voice.state === 'recording' && voice.checking
    ? 'Checking… you can keep talking'
    : voice.state === 'recording' && askingSignOut
    ? 'Listening… Sign out? Say yes or no'
    : voice.state === 'recording'
    ? 'Listening… speak clearly'
    : voice.state === 'processing'
    ? 'Processing speech…'
    : voice.state === 'preparing'
    ? 'Getting voice ready…'
    : voice.enabled && voice.state === 'error'
    ? 'Retrying…'
    : voice.enabled
    ? 'Voice control active'
    : 'Voice control is off'

  return (
    <>
      <div
        ref={bar}
        className={`global-voice ${voice.enabled ? 'active' : ''} ${
          voice.isEchoGated ? 'echo-gated' : ''
        }`}
        role="region"
        aria-label="Voice Control Bar"
      >
        <span className="voice-indicator" aria-hidden="true" />
        {/* Only the message is announced. The status changes several times in each sentence. */}
        <div className="voice-text">
          <span className="voice-status-text">{statusText}</span>
          <p className="voice-message" role="status" tabIndex={message ? 0 : undefined}>
            {message}
          </p>
        </div>
        {voice.result?.interpretation.source && (
          <span
            className="curriculum-source-badge"
            title={`Source: Class 6 ${voice.result.interpretation.source.subject_name} — ${voice.result.interpretation.source.chapter_title}`}
          >
            <BookOpen size={13} aria-hidden="true" />
            <span>{voice.result.interpretation.source.chapter_title}</span>
          </span>
        )}
        <div className="voice-actions-group">
          <button
            type="button"
            id="btn-voice-calibrate"
            aria-label="Calibrate microphone sensitivity"
            title="Calibrate microphone and noise floor"
            onClick={() => setCalibrationOpen(true)}
            className="voice-settings-btn"
          >
            <SlidersHorizontal size={16} aria-hidden="true" />
          </button>
          <button
            type="button"
            id="toggle-voice-btn"
            aria-label={voice.enabled ? 'Stop voice control' : 'Start voice control'}
            aria-pressed={voice.enabled}
            onClick={voice.enabled ? voice.stop : voice.start}
            className={`voice-toggle-btn ${voice.enabled ? 'recording' : ''}`}
          >
            {voice.enabled ? <MicOff size={18} /> : <Mic size={18} />}
            <span>{voice.enabled ? 'Stop Voice' : 'Voice Control'}</span>
          </button>
          <button
            type="button"
            id="stop-speech-btn"
            aria-label="Stop speech"
            title="Interrupt browser speech without stopping voice control"
            onClick={stopSpeech}
            disabled={!speechActive}
            className="voice-stop-speech-btn"
          >
            <VolumeX size={18} aria-hidden="true" />
            <span>Stop Speech</span>
          </button>
        </div>
      </div>

      <MicSensitivityModal
        isOpen={calibrationOpen}
        onClose={() => setCalibrationOpen(false)}
      />
    </>
  )
}
