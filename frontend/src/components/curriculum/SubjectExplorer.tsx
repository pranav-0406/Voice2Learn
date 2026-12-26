import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'
import {
  BookOpen,
  Calculator,
  ChevronRight,
  CircleHelp,
  Compass,
  FileText,
  Globe,
  GraduationCap,
  Sparkles,
  PlayCircle,
} from 'lucide-react'
import { fetchCurriculumSubjects, fetchTermChapters, fetchChapterDetail } from '../../api'
import type { CurriculumChapter, CurriculumSubject } from '../../types'
import { showNote } from '../../speech'
import { useLoadRetry } from '../../voice/retry'
import { RetryActions } from '../ui'

interface SubjectExplorerProps {
  onSelectLesson?: (lessonId: string) => void
}

const ICON_MAP: Record<string, LucideIcon> = {
  BookOpen,
  Calculator,
  Compass,
  Globe,
  Atom: Compass,
}

export function SubjectExplorer({ onSelectLesson }: SubjectExplorerProps) {
  const [subjects, setSubjects] = useState<CurriculumSubject[]>([])
  const [chapters, setChapters] = useState<CurriculumChapter[]>([])
  const [loadingChapters, setLoadingChapters] = useState(false)
  const [subjectError, setSubjectError] = useState('')
  const [chapterError, setChapterError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const error = subjectError || chapterError

  const navigate = useNavigate()
  // The address holds the subject, so "chapter 2" means the list that is on screen.
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get('subject')
  const known = subjects.length === 0 || subjects.some((s) => s.id === requested)
  const selectedSubjectId = (known && requested) || 'science'
  const section = useRef<HTMLElement>(null)
  const tapped = useRef(false)

  // Asked for by voice, the list may be below the visible part of the page.
  useEffect(() => {
    if (requested && !tapped.current) section.current?.scrollIntoView({ block: 'start' })
    tapped.current = false
  }, [requested])

  const selectSubject = (id: string) => {
    tapped.current = id !== requested
    setSearchParams({ subject: id }, { replace: true })
  }

  useEffect(() => {
    let alive = true
    setSubjectError('')
    fetchCurriculumSubjects()
      .then((subs) => {
        if (!alive) return
        setSubjects(subs)
      })
      .catch((err) => {
        if (alive) setSubjectError(err instanceof Error ? err.message : 'Could not load subjects')
      })

    return () => {
      alive = false
    }
  }, [attempt])

  useEffect(() => {
    if (!selectedSubjectId) return
    let alive = true
    setChapterError('')
    setLoadingChapters(true)
    fetchTermChapters(selectedSubjectId, 1)
      .then((chaps) => {
        if (alive) {
          setChapters(chaps)
        }
      })
      .catch((err) => {
        if (alive) setChapterError(err instanceof Error ? err.message : 'Could not load chapters')
      })
      .finally(() => {
        if (alive) setLoadingChapters(false)
      })

    return () => {
      alive = false
    }
  }, [attempt, selectedSubjectId])

  const retry = useLoadRetry(
    () => setAttempt((count) => count + 1),
    subjects.length > 0 && !loadingChapters && !error,
    Boolean(error),
    'The chapters have loaded now.'
  )

  const currentSubject = subjects.find((s) => s.id === selectedSubjectId)

  return (
    <section ref={section} className="card curriculum-explorer" aria-labelledby="curriculum-title" id="curriculum-explorer-section">
      <div className="curriculum-header">
        <div>
          <p className="eyebrow">CLASS 6 · TERM 1 CURRICULUM</p>
          <h2 id="curriculum-title">Curriculum & Chapter Explorer</h2>
          <p className="muted">
            Explore authentic Tamil Nadu State Board textbooks in English across all 4 subjects.
          </p>
        </div>
        <div className="term-badge" aria-label="Academic Term">
          <GraduationCap size={16} aria-hidden="true" />
          <span>Term 1</span>
        </div>
      </div>

      {error && !loadingChapters && (
        <div className="notice error">
          <p>{error}</p>
          <RetryActions problem="The chapter list did not load." onRetry={retry} />
        </div>
      )}

      {/* Subject Tabs */}
      <div className="subject-pill-tabs" role="tablist" aria-label="Class 6 Subjects">
        {subjects.map((subj) => {
          const Icon = ICON_MAP[subj.icon] || BookOpen
          const isSelected = subj.id === selectedSubjectId
          return (
            <button
              key={subj.id}
              role="tab"
              aria-selected={isSelected}
              id={`tab-subject-${subj.id}`}
              className={`subject-pill-tab ${isSelected ? 'active' : ''}`}
              onClick={() => selectSubject(subj.id)}
              // The browser leaves a tab half outside the row when some of it already shows.
              onFocus={event => event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' })}
              style={
                isSelected
                  ? {
                      borderColor: subj.accent_color,
                      boxShadow: `0 4px 14px ${subj.accent_color}25`,
                    }
                  : {}
              }
            >
              <span
                className="subject-tab-icon"
                style={{
                  backgroundColor: isSelected ? `${subj.accent_color}20` : '#f0eef8',
                  color: subj.accent_color,
                }}
                aria-hidden="true"
              >
                <Icon size={16} />
              </span>
              <span className="subject-tab-title">{subj.name}</span>
              <span className="subject-tab-count">{subj.chapter_count}</span>
            </button>
          )
        })}
      </div>

      {/* Chapters Listing */}
      <div className="curriculum-body">
        {loadingChapters ? (
          <div className="curriculum-loading" aria-busy="true">
            <span className="spinner" />
            <p>Loading chapters for {currentSubject?.name || 'subject'}...</p>
          </div>
        ) : chapterError ? null : chapters.length === 0 ? (
          <div className="empty compact">
            <p>No chapters available for this term yet.</p>
          </div>
        ) : (
          <div className="chapters-grid" role="list">
            {chapters.map((chap) => (
              <article
                key={chap.id}
                className="chapter-card"
                id={`chapter-card-${chap.id}`}
                role="listitem"
              >
                  <div className="chapter-header-row">
                    <div className="chapter-meta">
                      <span className="chapter-num" style={{ color: currentSubject?.accent_color }}>
                        #{chap.chapter_number}
                      </span>
                      {chap.textbook_pages && (
                        <span className="page-citation" title="Textbook Page Reference">
                          <FileText size={12} aria-hidden="true" />
                          {chap.textbook_pages}
                        </span>
                      )}
                      {chap.concept_count > 0 && (
                        <span className="concept-count-badge">
                          <Sparkles size={12} aria-hidden="true" />
                          {chap.concept_count} {chap.concept_count === 1 ? 'Concept' : 'Concepts'}
                        </span>
                      )}
                    </div>
                  </div>

                  <h3 className="chapter-title">{chap.title}</h3>
                  {chap.description && <p className="chapter-description">{chap.description}</p>}

                  <div className="chapter-actions">
                    {chap.concept_count > 0 ? (
                      <button
                        type="button"
                        className="button primary small"
                        id={`btn-open-concepts-${chap.id}`}
                        onClick={async () => {
                          // Fetch chapter detail to get first concept id
                          try {
                            const detail = await fetchChapterDetail(chap.id)
                            if (detail.concepts.length > 0) {
                              navigate(`/concept/${encodeURIComponent(detail.concepts[0].id)}`)
                            } else if (chap.lesson_id) {
                              navigate(`/lesson/${chap.lesson_id}`)
                            }
                          } catch {
                            if (chap.lesson_id) navigate(`/lesson/${chap.lesson_id}`)
                            else showNote('That chapter did not open. Press Start concepts to ask again.', true)
                          }
                        }}
                      >
                        <PlayCircle size={14} aria-hidden="true" />
                        Start concepts <ChevronRight size={14} aria-hidden="true" />
                      </button>
                    ) : chap.lesson_id ? (
                      <button
                        type="button"
                        className="button primary small"
                        id={`btn-open-lesson-${chap.id}`}
                        onClick={() => {
                          if (onSelectLesson) onSelectLesson(chap.lesson_id!)
                          else navigate(`/lesson/${chap.lesson_id}`)
                        }}
                      >
                        Start lesson <ChevronRight size={14} aria-hidden="true" />
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="button secondary small"
                        id={`btn-quiz-practice-${chap.id}`}
                        onClick={() => navigate(`/quiz?subject=${selectedSubjectId}`)}
                      >
                        Practice quiz <CircleHelp size={14} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </article>
              ))
            }
          </div>
        )}
      </div>
    </section>
  )
}
