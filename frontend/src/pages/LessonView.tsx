import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ChevronRight,
  Mic,
  Sparkles,
  Star,
  Volume2,
} from 'lucide-react'
import {
  Button,
  Card,
  Page,
  PageError,
} from '../components/ui'
import { getLesson, saveLessonPosition } from '../api'
import { AudioNarrationBar } from '../components/learning/AudioNarrationBar'
import { announce, speechSupported } from '../speech'
import { currentLearnerId } from '../useVoice'
import { chapterBeside } from '../voice/navigation'
import { narrator } from '../voice/reading'
import type { Lesson } from '../types'
import { useLoadRetry } from '../voice/retry'

/** Everything on the page, in the order in which it is shown. */
const paragraphsOf = ({ summary, key_points, try_it, vocabulary, quiz_ready_facts }: Lesson['content']) => [
  ...(summary ? [summary] : []),
  ...(key_points ?? []),
  ...(try_it ? [`Try it. ${try_it}`] : []),
  ...Object.entries(vocabulary ?? {}).map(([term, meaning]) => `${term}: ${meaning}`),
  ...(quiz_ready_facts?.length ? [`Remember this. ${quiz_ready_facts.join(' ')}`] : []),
]

export function LessonView() {
  const { id = 'science-measurements' } = useParams<{ id: string }>()
  const [lesson, setLesson] = useState<Lesson | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const navigate = useNavigate()

  useEffect(() => {
    if (id && (id.startsWith('sci-') || id.startsWith('eng-') || id.startsWith('math-') || id.startsWith('soc-'))) {
      navigate(`/concept/${encodeURIComponent(id)}`, { replace: true })
    }
  }, [id, navigate])

  useEffect(() => {
    let alive = true
    setLesson(null)
    setError('')
    getLesson(id)
      .then(item => {
        if (!alive) return
        setLesson(item)
        // An old link may use an earlier name of this lesson.
        if (item.id !== id) navigate(`/lesson/${encodeURIComponent(item.id)}`, { replace: true })
        // Only the place is kept. Opening a lesson does not count as learning it.
        saveLessonPosition(currentLearnerId(), item.id).catch(() => console.warn('Unable to save the learner position.'))
      })
      .catch(cause => {
        if (alive) setError(cause instanceof Error ? cause.message : 'Lesson not found.')
      })
    return () => {
      alive = false
    }
  }, [attempt, id, navigate])

  const retry = useLoadRetry(
    () => setAttempt(count => count + 1),
    Boolean(lesson),
    Boolean(error)
  )

  useEffect(() => {
    if (!lesson) return
    window.dispatchEvent(
      new CustomEvent('voice-context', {
        detail: { lesson_topic: lesson.topic },
      })
    )

    return narrator.open({
      title: lesson.title,
      paragraphs: paragraphsOf(lesson.content),
    })
  }, [lesson])

  const quizAddress = lesson?.subject_id
    ? `/quiz?subject=${encodeURIComponent(lesson.subject_id)}&concept_id=${encodeURIComponent(lesson.id)}`
    : '/quiz'

  useEffect(() => {
    if (!lesson) return
    let here = true
    const handler = (event: Event) => {
      const { action } = (event as CustomEvent<{ action: string }>).detail
      if (action === 'OPEN_QUIZ') {
        event.preventDefault()
        navigate(quizAddress)
      } else if (/^(?:NEXT|PREV)_CONCEPT$/.test(action)) {
        event.preventDefault()
        announce('A full lesson is one page. Say next chapter to go on, or short lesson for the summary.')
      } else if (/^(?:NEXT|PREV)_CHAPTER$/.test(action)) {
        event.preventDefault()
        const { subject_id, chapter_number, term, subject: subject_name } = lesson
        if (!subject_id || !chapter_number || !term) {
          announce('I do not know which chapter this lesson belongs to. Say show chapters.')
          return
        }
        void chapterBeside({ subject_id, subject_name, chapter_number, term }, action.startsWith('NEXT') ? 1 : -1).then(found => {
          if (!here) return
          if ('reply' in found) announce(found.reply)
          else navigate(found.path)
        })
      }
    }
    window.addEventListener('voice-command', handler)
    return () => {
      here = false
      window.removeEventListener('voice-command', handler)
    }
  }, [lesson, navigate, quizAddress])

  if (error) return <PageError message={error} onRetry={retry} />
  if (!lesson) {
    return (
      <Page id="lesson-loading">
        <div className="skeleton-stack" aria-busy="true">
          <div className="skeleton title" />
          <div className="skeleton block" />
          <div className="skeleton block" />
        </div>
      </Page>
    )
  }

  const { content } = lesson

  return (
    <Page id="lesson-view">
      <header className="lesson-header">
        <p className="eyebrow">
          {lesson.subject} · {lesson.topic}
        </p>
        <h1>{lesson.title}</h1>
        <p>Read, listen, and learn each concept at your own pace in English.</p>
        <div className="action-row">
          <Button
            onClick={narrator.start}
            disabled={!speechSupported()}
            id="btn-listen-lesson"
          >
            <Volume2 size={18} aria-hidden="true" />
            Listen to lesson
          </Button>
          <Button
            variant="secondary"
            onClick={() => navigate(quizAddress)}
            id="btn-try-quiz"
          >
            Try the quiz <ChevronRight size={18} aria-hidden="true" />
          </Button>
        </div>
      </header>

      {content.summary && (
        <Card className="lesson-summary" id="lesson-summary-box">
          <Sparkles size={22} aria-hidden="true" />
          <p>{content.summary}</p>
        </Card>
      )}

      <div className="lesson-grid">
        <article>
          {content.key_points && content.key_points.length > 0 && (
            <section className="learning-section" aria-label="Key Ideas">
              <p className="eyebrow">KEY IDEAS</p>
              <h2>Understand the basics</h2>
              {content.key_points.map((point, index) => (
                <div className="key-point" key={point}>
                  <span aria-hidden="true">{index + 1}</span>
                  <p>{point}</p>
                </div>
              ))}
            </section>
          )}

          {content.try_it && (
            <Card className="try-it" id="lesson-try-it">
              <p className="eyebrow">TRY IT</p>
              <h2>Explore it yourself</h2>
              <p>{content.try_it}</p>
            </Card>
          )}
        </article>

        <aside>
          {content.vocabulary && Object.keys(content.vocabulary).length > 0 && (
            <Card id="lesson-vocab">
              <p className="eyebrow">VOCABULARY</p>
              {Object.entries(content.vocabulary).map(([term, definition]) => (
                <dl className="vocab" key={term}>
                  <dt>{term}</dt>
                  <dd>{definition}</dd>
                </dl>
              ))}
            </Card>
          )}

          {content.quiz_ready_facts && content.quiz_ready_facts.length > 0 && (
            <Card className="remember" id="lesson-remember">
              <p className="eyebrow">REMEMBER THIS</p>
              {content.quiz_ready_facts.map(fact => (
                <p key={fact}>
                  <Star size={15} aria-hidden="true" />
                  {fact}
                </p>
              ))}
            </Card>
          )}
        </aside>
      </div>

      <Card className="voice-cta" id="lesson-voice-cta">
        <div>
          <Mic aria-hidden="true" />
          <div>
            <b>Have questions about this lesson?</b>
            <p>Use your microphone or type your question in English at any time.</p>
          </div>
        </div>
        <Button
          variant="secondary"
          onClick={() => navigate('/voice')}
          id="btn-ask-voice-cta"
        >
          Ask with voice
        </Button>
      </Card>

      <AudioNarrationBar />
    </Page>
  )
}
