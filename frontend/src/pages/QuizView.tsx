/**
 * QuizView — M05 Adaptive Quiz & Assessment Engine
 *
 * Full adaptive quiz experience across Class 6 subjects:
 *  - Subject selector tabs (Science, Mathematics, English, Social Science)
 *  - Elo-driven question difficulty adaptation
 *  - QuestionCard with high-contrast choice cards and hint drawer
 *  - QuizFeedback with celebratory feedback and pedagogical explanations
 *  - Complete voice command integration
 */

import { useCallback, useEffect, useState, useRef } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Award,
  BookOpen,
  CheckCircle,
  RotateCcw,
  Sparkles,
  Trophy,
} from 'lucide-react'
import { Page, PageError } from '../components/ui'
import { showable } from '../voice/privacy'
import { useLoadRetry } from '../voice/retry'
import { QuestionCard } from '../components/quiz/QuestionCard'
import { QuizFeedback } from '../components/quiz/QuizFeedback'
import { currentLearnerId } from '../useVoice'
import { findSavedAnswer, getAuthToken, getNextQuestion, newAttemptId, RequestError, submitAnswer } from '../api'
import { announce, showNote, speakText, speechSupported, stopSpeaking } from '../speech'
import { matchQuizChoice, optionLetter, questionSpeech, resultSpeech, whyUnclear, yesOrNo, type UnclearAnswer } from '../voice/quizAnswer'
import { Readback } from '../voice/readback'
import type { AnswerResult, Learner, Question } from '../types'

interface QuizViewProps {
  learner: Learner
}

interface SubjectMeta {
  id: string
  name: string
  accent: string
}

const SUBJECTS: SubjectMeta[] = [
  { id: 'science', name: 'Science', accent: '#059669' },
  { id: 'mathematics', name: 'Mathematics', accent: '#2563EB' },
  { id: 'english', name: 'English', accent: '#7C3AED' },
  { id: 'social_science', name: 'Social Science', accent: '#D97706' },
]

/** What to say when speech did not choose an option. */
const NOT_CHOSEN: Record<UnclearAnswer, string> = {
  question: 'That sounded like a question, so I did not choose anything. Say read question to hear the options, or say an option letter to choose.',
  refusal: 'I did not choose anything. Say the option you do want.',
  several: 'I heard more than one option, so I did not choose. Say just one.',
  unknown: 'I could not match that to an option, so nothing was changed or submitted.',
}

const NOT_FOUND =
  'I cannot find your answer yet. It may still arrive. Say try again to look for it, or submit answer to send it again.'
/** A learner who hears nothing for this long may think that the answer was lost. */
const STILL_SENDING_MS = 4000

export function QuizView({ learner }: QuizViewProps) {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()

  const activeSubjectId = searchParams.get('subject') || 'science'
  const conceptIdParam = searchParams.get('concept_id') || undefined
  const chapterIdParam = searchParams.get('chapter_id') || undefined

  const [question, setQuestion] = useState<Question | null>(null)
  const [phase, setPhase] = useState<
    'loading' | 'question' | 'checking' | 'feedback' | 'finished' | 'error'
  >('loading')
  const [selectedChoice, setSelectedChoice] = useState<string | null>(null)
  const [hintOpen, setHintOpen] = useState(false)
  const [feedback, setFeedback] = useState<AnswerResult | null>(null)
  const [error, setError] = useState('')
  const [sessionAnswered, setSessionAnswered] = useState(0)
  const [sessionPoints, setSessionPoints] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [voiceNote, setVoiceNote] = useState('')
  const [errorTitle, setErrorTitle] = useState<string>()
  // A spoken submit waits here for "yes". There is no time limit, so nobody has to hurry.
  const [confirming, setConfirming] = useState(false)
  // Raised for every new question. A reply for an earlier one is then ignored.
  const round = useRef(0)
  // Changes at once, unlike state, so a tap and a spoken "yes" cannot both submit.
  const submittingNow = useRef(false)
  // The last answer sent. Its id stays the same if the learner sends the same choice again.
  const sent = useRef<{ questionId: string; choice: string; id: string; mayArrive: boolean } | null>(null)
  // True while nobody knows whether that answer was saved.
  const unsure = useRef(false)
  const readback = useRef(new Readback())
  /** What is known about the words that are being acted on now. */
  const heard = useRef({ mayConfirm: false, more: false })

  // Sent for everything that is heard, before it is acted on, and when listening starts or stops.
  useEffect(() => {
    const handler = (event: Event) => {
      const { more } = (event as CustomEvent<{ more: boolean }>).detail
      heard.current = { mayConfirm: readback.current.use() && !more, more }
    }
    window.addEventListener('voice-heard', handler)
    return () => window.removeEventListener('voice-heard', handler)
  }, [])

  const activeSubject =
    SUBJECTS.find((s) => s.id === activeSubjectId) || SUBJECTS[0]

  // The same words go in the card and in the voice bar, which is always on screen.
  const note = useCallback((text: string) => {
    setVoiceNote(text)
    showNote(text)
  }, [])

  /** Shown, and also said while the microphone is in use. */
  const inform = useCallback((text: string) => {
    setVoiceNote(text)
    showNote(text, true)
  }, [])

  /** The learner has been told that the questions are no longer about the lesson they came from. */
  const leftTopic = useRef(false)

  // Load next question
  const loadNext = useCallback(async () => {
    const thisRound = ++round.current
    submittingNow.current = false
    unsure.current = false
    setSubmitting(false)
    setPhase('loading')
    setSelectedChoice(null)
    setHintOpen(false)
    setFeedback(null)
    note('')
    setConfirming(false)
    setError('')
    setErrorTitle(undefined)
    try {
      const response = await getNextQuestion(
        learner.id,
        activeSubjectId,
        conceptIdParam,
        chapterIdParam
      )
      if (thisRound !== round.current) return false
      setQuestion(response.question)
      if (response.on_topic === false && !leftTopic.current) {
        leftTopic.current = true
        announce('There are no more questions on this lesson, so this one is about the whole subject.')
      } else if (response.on_topic) leftTopic.current = false
      setPhase(response.question ? 'question' : 'finished')
      return response.question !== null
    } catch (cause) {
      if (thisRound !== round.current) return false
      setError(
        cause instanceof RequestError
          ? cause.message
          : 'The question did not arrive. Check that Voice2Learn is running.'
      )
      setPhase('error')
      return false
    }
  }, [learner.id, activeSubjectId, conceptIdParam, chapterIdParam, note])

  useEffect(() => {
    void loadNext()
    return () => {
      round.current += 1
    }
  }, [loadNext])

  const showResult = useCallback((result: AnswerResult) => {
    unsure.current = false
    setFeedback(result)
    if (!result.duplicate_submission) {
      setSessionAnswered((prev) => prev + 1)
      setSessionPoints((prev) => prev + result.points_awarded)
    }
    setPhase('feedback')
  }, [])

  // The answer may have been saved although its reply was lost. This only reads.
  const checkSentAnswer = useCallback(async () => {
    const answer = sent.current
    if (!answer) return
    const thisRound = round.current
    unsure.current = true
    // The question card is about to disappear, and keyboard focus with it.
    if (document.activeElement === document.body || document.activeElement?.closest('.quiz-card')) {
      document.getElementById('main-content')?.focus({ preventScroll: true })
    }
    setPhase('checking')
    note('Checking whether your answer was saved.')
    try {
      const result = await findSavedAnswer(learner.id, answer.id)
      if (thisRound !== round.current) return
      if (result) {
        note('')
        showResult(result)
        return
      }
      unsure.current = answer.mayArrive
      setSelectedChoice(answer.choice)
      setPhase('question')
      inform(answer.mayArrive ? NOT_FOUND : 'Your answer was not saved. It is still chosen. Say submit answer to send it, or choose again.')
    } catch {
      if (thisRound !== round.current) return
      setErrorTitle('We couldn’t check whether your answer was saved.')
      setError('Try again looks for your answer. It does not send it again.')
      setPhase('error')
    }
  }, [inform, learner.id, note, showResult])

  // Submit selected choice
  const handleSubmitAnswer = useCallback(async () => {
    if (!question || !selectedChoice || submittingNow.current) return
    const thisRound = round.current
    submittingNow.current = true
    setSubmitting(true)
    setConfirming(false)
    note('')
    if (sent.current?.questionId !== question.id || sent.current.choice !== selectedChoice) {
      // Another choice for the same question does not call back one that may still be on its way.
      const mayArrive = sent.current?.questionId === question.id && sent.current.mayArrive
      sent.current = { questionId: question.id, choice: selectedChoice, id: newAttemptId(), mayArrive }
    }
    const slow = window.setTimeout(() => {
      if (thisRound === round.current) inform('I am still sending your answer. Please wait.')
    }, STILL_SENDING_MS)
    // The learner has gone on to something else, so this is only shown, and interrupts nothing.
    const reportLater = (text: string) => {
      if (getAuthToken() && currentLearnerId() === learner.id) showNote(text)
    }
    try {
      const result = await submitAnswer(learner.id, question.id, selectedChoice, sent.current.id)
      if (thisRound !== round.current) {
        reportLater('Your last answer was saved.')
        return
      }
      showResult(result)
    } catch (cause) {
      window.clearTimeout(slow)
      if (thisRound !== round.current) {
        reportLater('I could not check whether your last answer was saved.')
        return
      }
      // Without a token the session has ended, and the sign-in page is opening.
      if (!getAuthToken()) return
      if (cause instanceof RequestError && cause.status === 409) {
        // The question was changed after it was shown. The server graded and saved nothing.
        if (await loadNext()) {
          inform('This question has changed, so your answer was not counted. Please choose again.')
        }
        return
      }
      // An error from the server itself means that nothing is still on its way.
      if (!(cause instanceof RequestError)) sent.current.mayArrive = true
      await checkSentAnswer()
    } finally {
      window.clearTimeout(slow)
      if (thisRound === round.current) {
        submittingNow.current = false
        setSubmitting(false)
      }
    }
  }, [checkSentAnswer, inform, learner.id, loadNext, note, question, selectedChoice, showResult])

  const reload = useLoadRetry(
    () => void loadNext(),
    phase === 'question' || phase === 'finished',
    phase === 'error',
    phase === 'finished' ? undefined : 'The question is ready. Say read question to hear it.'
  )
  const retry = () => (unsure.current ? void checkSentAnswer() : reload())

  // Register voice context & listen for voice actions
  useEffect(() => {
    if (question) {
      window.dispatchEvent(
        new CustomEvent('voice-context', {
          detail: {
            screen: 'quiz',
            active_quiz: true,
            question_open: phase !== 'feedback',
            asked: confirming ? 'submit' : null,
            subject: activeSubject.name,
            question: question.prompt,
            choices: question.choices,
            revision: [question.id, phase, selectedChoice, confirming].join('|'),
            supported_commands: [
              'option A',
              'option B',
              'option C',
              'option D',
              'hint',
              'submit',
              'repeat',
            ],
          },
        })
      )
    } else if (phase === 'finished') {
      window.dispatchEvent(new CustomEvent('voice-context', { detail: { question_open: false } }))
    }

    // Shown and spoken together, so the learner can check what was understood.
    const tell = (text: string) => {
      note(text)
      speakText(text)
    }

    const selectByVoice = (index: number) => {
      if (!question) return
      const choice = question.choices[index]
      if (!choice) {
        const last = optionLetter(question.choices.length - 1)
        tell(`This question has options A to ${last}. Please choose one of those.`)
        return
      }
      setSelectedChoice(choice)
      setConfirming(false)
      const letter = optionLetter(index)
      const earlier = unsure.current && choice !== sent.current?.choice ? ' The answer you sent before may still be the one that counts.' : ''
      tell(`Option ${letter} selected: ${choice.replace(/[.\s]+$/, '')}.${earlier} Say submit answer, or choose again.`)
    }

    const askToConfirm = (first = '') => {
      if (!question || !selectedChoice) {
        tell('Choose an option first. Nothing was submitted.')
        return
      }
      const letter = optionLetter(question.choices.indexOf(selectedChoice))
      setConfirming(true)
      const text = `${first}You chose option ${letter}: ${selectedChoice.replace(/[.\s]+$/, '')}. Say yes to submit it, or no to change it.`
      note(text)
      const finished = readback.current.begin()
      // With no voice on this device, the words on the screen are the readback.
      if (!speakText(text, finished)) finished('ended')
    }

    const submitIfConfirmed = () => {
      if (heard.current.mayConfirm) void handleSubmitAnswer()
      else askToConfirm(heard.current.more ? 'I heard more, so I did not submit. ' : '')
    }

    const keepChoosing = () => {
      setConfirming(false)
      tell(unsure.current ? 'I did not send it again. The first one may still arrive.' : 'Not submitted. Choose an option when you are ready.')
    }

    const handler = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          action: string
          text?: string
          /** The option that the server's rules found in a longer sentence. */
          option?: string | null
          isRequest?: boolean
          isReply?: boolean
          unfinished?: boolean
        }>
      ).detail
      const action = detail?.action
      if (!action) return

      // The choice has gone to the server, so it can no longer be changed or taken back.
      const isSending = submittingNow.current || phase === 'checking'
      if (action === 'CANCEL' && (isSending || (unsure.current && !confirming))) {
        event.preventDefault()
        tell(
          isSending
            ? 'Your answer has already been sent, so I cannot cancel it. Please wait a moment.'
            : 'Your answer may already be saved, so I cannot cancel it. Say try again to look for it.'
        )
        return
      }
      if (isSending && /^(?:SELECT_OPTION_|SUBMIT|CONFIRM|NEXT_QUESTION|PAUSE_READING|TRY_AGAIN|ANSWER_TEXT)/.test(action) && !detail.isRequest) {
        event.preventDefault()
        tell('Your answer is being sent. Please wait a moment.')
        return
      }

      if (action === 'TRY_AGAIN' && phase === 'question' && unsure.current) {
        event.preventDefault()
        void checkSentAnswer()
        return
      }

      // Anything said that is not a known command
      if (action === 'ANSWER_TEXT' && phase === 'question' && question) {
        const spoken = detail.text ?? ''
        // A choice may itself be "No", so the reply is read as yes or no only while asking.
        const reply = confirming ? yesOrNo(spoken) : null
        const named = reply === null ? matchQuizChoice(spoken, question.choices) : null
        const index = named ?? (reply === null && detail.option ? detail.option.charCodeAt(0) - 65 : null)
        if (reply === null && index === null && detail.isRequest) {
          // "No, don't submit it" is answered by the voice bar. A later "yes" must not submit either,
          // so the card stops asking. After a question about something else, "yes" reads the choice back first.
          if (detail.isReply) {
            setConfirming(false)
            note('')
          }
          return
        }
        event.preventDefault()
        if (reply === true) submitIfConfirmed()
        else if (reply === false) keepChoosing()
        else if (index !== null) selectByVoice(index)
        else if (confirming) askToConfirm(`I heard: ${showable(spoken)}. Nothing was submitted. `)
        else if (detail.unfinished) tell(`I heard: ${showable(spoken)}. Which option? Say a letter, or the words of the option.`)
        else {
          const why = whyUnclear(spoken, question.choices)
          // "Not that one" does not say which one instead, so the earlier choice is named.
          const kept = why === 'refusal' && selectedChoice !== null
          tell(
            `I heard: ${showable(spoken)}. ${
              kept
                ? `Option ${optionLetter(question.choices.indexOf(selectedChoice))} is still chosen, and nothing was submitted. Say the option you do want.`
                : NOT_CHOSEN[why]
            }`
          )
        }
        return
      }

      // Option selection by letter
      const match = action.match(/^SELECT_OPTION_([A-D])$/)
      if (match && question && phase === 'question') {
        event.preventDefault()
        selectByVoice(match[1].charCodeAt(0) - 65)
      }

      // Voice Hint
      if (action === 'HINT' && phase === 'question') {
        event.preventDefault()
        setHintOpen(true)
        if (speechSupported() && question?.hint) {
          speakText(question.hint)
        }
      }

      // Voice repeat question prompt
      // While the next question loads, the last one is no longer on screen.
      const onScreen = phase === 'question' || phase === 'feedback'
      if (question && onScreen && (action === 'READ_QUESTION' || action === 'REPEAT')) {
        event.preventDefault()
        if (action === 'REPEAT' && confirming) askToConfirm()
        else if (action === 'REPEAT' && phase === 'feedback' && feedback) speakText(resultSpeech(feedback))
        else speakText(questionSpeech(question.prompt, question.choices))
      }
      if (question && onScreen && action === 'READ_PROMPT') {
        event.preventDefault()
        speakText(question.prompt)
      }
      if (question && onScreen && action === 'READ_OPTIONS') {
        event.preventDefault()
        speakText(questionSpeech('', question.choices).trim())
      }
      // Reading one option never chooses it.
      const optionToRead = action.match(/^READ_OPTION_([A-D]|LAST)$/)
      if (question && onScreen && optionToRead) {
        event.preventDefault()
        const at = optionToRead[1] === 'LAST' ? question.choices.length - 1 : optionToRead[1].charCodeAt(0) - 65
        const words = question.choices[at]
        if (words === undefined) tell(`There is no option ${optionLetter(at)} in this question.`)
        else speakText(`Option ${optionLetter(at)}. ${words}`)
      }
      if (action === 'EXPLAIN_AGAIN' && phase === 'feedback' && feedback) {
        event.preventDefault()
        tell(feedback.explanation || feedback.message)
      }

      // Voice Submit: "submit" asks, and only a clear yes sends the answer.
      if (action === 'CONFIRM' && phase === 'question' && confirming) {
        event.preventDefault()
        submitIfConfirmed()
      } else if ((action === 'SUBMIT_ANSWER' || action === 'CONFIRM') && phase === 'question') {
        event.preventDefault()
        askToConfirm()
      }

      // After "Say yes to submit", "go back" means change the answer, not leave the quiz.
      // "Wait" is not a yes.
      if ((action === 'GO_BACK' || action === 'PAUSE_READING') && confirming) {
        event.preventDefault()
        keepChoosing()
      }

      // VoiceStatusBar says "Cancelled", so nothing more is spoken here.
      if (action === 'CANCEL' && confirming) {
        setConfirming(false)
        note('Not submitted. Choose an option when you are ready.')
      }

      // Voice Next Question
      if (action === 'NEXT_QUESTION') {
        if (phase === 'question') {
          event.preventDefault()
          tell(unsure.current ? NOT_FOUND : 'Answer this question first. Nothing was submitted.')
        } else if (phase !== 'loading' && phase !== 'checking') {
          event.preventDefault()
          const wasUnsure = unsure.current
          void loadNext().then(ready => {
            if (ready && wasUnsure) inform('I could not check whether your last answer was saved. This is the next question.')
          })
        }
      }
    }

    window.addEventListener('voice-command', handler)
    return () => window.removeEventListener('voice-command', handler)
  }, [
    feedback,
    activeSubject.name,
    checkSentAnswer,
    confirming,
    inform,
    handleSubmitAnswer,
    loadNext,
    note,
    phase,
    question,
    selectedChoice,
  ])

  // Switch subject
  const handleSelectSubject = (subjectId: string) => {
    stopSpeaking()
    const newParams = new URLSearchParams()
    newParams.set('subject', subjectId)
    setSearchParams(newParams)
  }

  return (
    <Page id="quiz-view-page">
      {/* ── Quiz Top Bar: Subject Switcher & Session Stats ── */}
      <div className="quiz-view__topbar">
        <div className="quiz-view__subject-tabs" role="tablist" aria-label="Quiz Subjects">
          {SUBJECTS.map((subj) => {
            const isActive = subj.id === activeSubjectId
            return (
              <button
                key={subj.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                id={`tab-quiz-${subj.id}`}
                className={`quiz-subject-tab ${isActive ? 'active' : ''}`}
                onClick={() => handleSelectSubject(subj.id)}
                style={
                  isActive
                    ? {
                        borderColor: subj.accent,
                        boxShadow: `0 2px 10px ${subj.accent}25`,
                      }
                    : undefined
                }
              >
                <span
                  className="quiz-tab-dot"
                  style={{ backgroundColor: subj.accent }}
                  aria-hidden="true"
                />
                <span>{subj.name}</span>
              </button>
            )
          })}
        </div>

        {/* ── Live Session Stats ── */}
        <div className="quiz-view__stats" aria-label="Current Quiz Session Progress">
          <div className="quiz-stat-pill">
            <Award size={14} aria-hidden="true" />
            <span>{sessionPoints} pts</span>
          </div>
          <div className="quiz-stat-pill">
            <Trophy size={14} aria-hidden="true" />
            <span>{sessionAnswered} answered</span>
          </div>
        </div>
      </div>

      {/* ── Main Quiz States ── */}
      <div className="quiz-view__main">
        {/* Loading Skeleton */}
        {(phase === 'loading' || phase === 'checking') && (
          <div
            className="quiz-skeleton"
            aria-busy="true"
            aria-label={phase === 'checking' ? 'Checking your answer' : 'Loading question'}
          >
            <div className="skeleton quiz-skeleton__header" />
            <div className="skeleton quiz-skeleton__prompt" />
            <div className="skeleton quiz-skeleton__choice" />
            <div className="skeleton quiz-skeleton__choice" />
            <div className="skeleton quiz-skeleton__choice" />
            <div className="skeleton quiz-skeleton__choice" />
          </div>
        )}

        {/* Error State */}
        {phase === 'error' && (
          <PageError title={errorTitle} message={error} onRetry={retry} />
        )}

        {/* Question Phase */}
        {phase === 'question' && question && (
          <QuestionCard
            question={question}
            selectedChoice={selectedChoice}
            onSelectChoice={(choice) => {
              note('')
              setConfirming(false)
              setSelectedChoice(choice)
            }}
            onSubmit={handleSubmitAnswer}
            disabled={submitting}
            hintOpen={hintOpen}
            onToggleHint={() => setHintOpen((prev) => !prev)}
            voiceNote={voiceNote}
            confirming={confirming}
            onChangeAnswer={() => {
              setConfirming(false)
              note('')
            }}
          />
        )}

        {/* Feedback Phase */}
        <AnimatePresence>
          {phase === 'feedback' && feedback && (
            <QuizFeedback
              feedback={feedback}
              onNext={loadNext}
            />
          )}
        </AnimatePresence>

        {/* Finished / Empty Pool Phase */}
        {phase === 'finished' && (
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            className="quiz-finished-card"
            role="status"
          >
            <div className="quiz-finished__icon" aria-hidden="true">
              <CheckCircle size={44} color="#059669" />
            </div>
            <p className="eyebrow">ROUND COMPLETE</p>
            <h1>Terrific work, {learner.nickname}!</h1>
            <p className="quiz-finished__summary">
              You answered <strong>{sessionAnswered}</strong> question
              {sessionAnswered === 1 ? '' : 's'} and earned{' '}
              <strong>{sessionPoints}</strong> points for {activeSubject.name}.
            </p>

            <div className="quiz-finished__actions">
              <button
                type="button"
                className="button primary"
                id="btn-quiz-check-more"
                onClick={loadNext}
              >
                <RotateCcw size={16} aria-hidden="true" />
                <span>Check for more questions</span>
              </button>
              <button
                type="button"
                className="button secondary"
                id="btn-quiz-explore-curriculum"
                onClick={() => navigate('/dashboard')}
              >
                <BookOpen size={16} aria-hidden="true" />
                <span>Back to Lessons</span>
              </button>
            </div>

            {/* Other subjects to practice */}
            <div className="quiz-finished__other-subjects">
              <p className="other-subjects-label">
                <Sparkles size={14} aria-hidden="true" />
                <span>Or practice another subject:</span>
              </p>
              <div className="other-subjects-list">
                {SUBJECTS.filter((s) => s.id !== activeSubjectId).map((subj) => (
                  <button
                    key={subj.id}
                    type="button"
                    className="other-subject-btn"
                    onClick={() => handleSelectSubject(subj.id)}
                  >
                    {subj.name}
                  </button>
                ))}
              </div>
            </div>
          </motion.div>
        )}
      </div>
    </Page>
  )
}
