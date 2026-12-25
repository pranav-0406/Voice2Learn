/**
 * ConceptViewer — M04 Learning Delivery page
 *
 * The full-screen learning experience for a single curriculum concept.
 * Route: /concept/:conceptId
 *
 * Layout:
 *  ┌──────────────────────────────────────────────────────┐
 *  │  Navbar                                              │
 *  ├──────────────────────────────────────────────────────┤
 *  │  ConceptCard (main)  │  ChapterContents (sidebar)   │
 *  ├──────────────────────────────────────────────────────┤
 *  │  AudioNarrationBar (sticky bottom)                   │
 *  └──────────────────────────────────────────────────────┘
 *
 * Voice commands handled here and delegated via window events:
 *   "read lesson"    → READ_LESSON
 *   "next idea"      → NEXT_CONCEPT
 *   "previous idea"  → PREV_CONCEPT
 *   "next chapter"   → NEXT_CHAPTER
 *   "previous chapter" → PREV_CHAPTER
 *   "repeat point"   → REPEAT_POINT
 *   "stop"           → STOP_SPEAKING
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AnimatePresence } from 'framer-motion'
import { ArrowLeft, BookOpen, Trophy } from 'lucide-react'
import { Page, PageError } from '../components/ui'
import { ConceptCard } from '../components/learning/ConceptCard'
import { ChapterContents } from '../components/learning/ChapterContents'
import { AudioNarrationBar } from '../components/learning/AudioNarrationBar'
import { fetchChapterDetail, fetchConceptLesson, fetchTermChapters, saveActivePosition } from '../api'
import { announce } from '../speech'
import { goBack } from '../voice/navigation'
import { narrator, useNarration } from '../voice/reading'
import { useLoadRetry } from '../voice/retry'
import type { ConceptLesson } from '../types'

// ── Loading skeleton ──────────────────────────────────────────────────────────
function ConceptSkeleton() {
  return (
    <div className="concept-viewer__skeleton" aria-busy="true" aria-label="Loading concept">
      <div className="skeleton concept-viewer__skeleton-header" />
      <div className="skeleton concept-viewer__skeleton-block" />
      <div className="skeleton concept-viewer__skeleton-block" style={{ width: '80%' }} />
      <div className="skeleton concept-viewer__skeleton-block" style={{ width: '65%' }} />
    </div>
  )
}

// ── ConceptViewer ─────────────────────────────────────────────────────────────

export function ConceptViewer() {
  const { conceptId } = useParams<{ conceptId: string }>()
  const navigate = useNavigate()

  const [concept, setConcept] = useState<ConceptLesson | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const reading = useNarration()
  const [completedIds, setCompletedIds] = useState<Set<string>>(new Set())

  // Raised for every lesson that opens. A reply for an earlier one is then ignored.
  const visit = useRef(0)

  // Load concept from API
  const loadConcept = useCallback((id: string) => {
    const thisVisit = ++visit.current
    setLoading(true)
    setError('')
    fetchConceptLesson(id)
      .then(data => {
        if (thisVisit !== visit.current) return
        setConcept(data)
        setLoading(false)
        // Persist active learning position to SQLite
        const learnerRaw = localStorage.getItem('v2l-learner')
        if (learnerRaw) {
          try {
            const l = JSON.parse(learnerRaw)
            if (l?.id) {
              // The lesson stays usable if this fails. An ended session shows the sign-in page.
              saveActivePosition(l.id, data.subject_id, data.chapter_id, data.id).catch(() =>
                console.warn('Unable to save the learner position.')
              )
            }
          } catch (error) {
            console.warn('Unable to restore the learner position.', error)
          }
        }
      })
      .catch(err => {
        if (thisVisit !== visit.current) return
        setError(err instanceof Error ? err.message : 'Concept not found.')
        setLoading(false)
      })
  }, [])

  useEffect(() => {
    if (conceptId) loadConcept(conceptId)
    return () => {
      visit.current += 1
    }
  }, [conceptId, loadConcept])

  useEffect(() => {
    if (!concept || loading || error) return
    return narrator.open({ title: concept.title, paragraphs: [concept.summary, ...concept.key_points] })
  }, [concept, loading, error])

  // Navigate to another concept by ID (update URL)
  const navigateToConcept = useCallback((id: string) => {
    narrator.stop()
    // Mark the lesson being left as completed. The new address loads the next one.
    if (conceptId && id !== conceptId) setCompletedIds(prev => new Set(prev).add(conceptId))
    navigate(`/concept/${encodeURIComponent(id)}`)
  }, [conceptId, navigate])

  // The nearest chapter that has a lesson. Some chapters have none yet.
  const openChapter = useCallback(async (from: ConceptLesson, step: 1 | -1) => {
    const thisVisit = visit.current
    const direction = step === 1 ? 'next' : 'previous'
    let reply = `There is no ${direction} chapter with a lesson in ${from.subject_name}.`
    try {
      const chapters = await fetchTermChapters(from.subject_id, from.term)
      const [nearest] = chapters
        .filter(chapter => chapter.concept_count > 0 && (chapter.chapter_number - from.chapter_number) * step > 0)
        .sort((a, b) => (a.chapter_number - b.chapter_number) * step)
      const first = nearest && (await fetchChapterDetail(nearest.id)).concepts[0]
      if (thisVisit !== visit.current) return
      if (first) {
        navigateToConcept(first.id)
        return
      }
    } catch {
      if (thisVisit !== visit.current) return
      reply = `I could not open the ${direction} chapter. Say ${direction} chapter to ask again.`
    }
    announce(reply)
  }, [navigateToConcept])

  // Voice command router for this screen
  useEffect(() => {
    // After a failed load, `concept` is still the lesson before it.
    if (!concept || error) return
    const handler = (e: Event) => {
      const action = (e as CustomEvent<{ action: string }>).detail?.action
      const step = /^NEXT_(?:CONCEPT|SECTION|CHAPTER)$/.test(action) ? 1 : /^PREV_(?:CONCEPT|CHAPTER)$/.test(action) ? -1 : null
      if (step === null) return
      e.preventDefault()
      // While a lesson loads, "next" would still be counted from the one before it.
      if (loading) {
        announce('The lesson is still opening. Please say that again in a moment.')
        return
      }
      if (action.endsWith('CHAPTER')) {
        void openChapter(concept, step)
        return
      }
      const target = step === 1 ? concept.next_concept : concept.prev_concept
      if (target) navigateToConcept(target.id)
      else announce(`This is the ${step === 1 ? 'last' : 'first'} idea in this chapter. Say ${step === 1 ? 'next' : 'previous'} chapter to go on.`)
    }
    window.addEventListener('voice-command', handler)
    return () => window.removeEventListener('voice-command', handler)
  }, [concept, error, loading, navigateToConcept, openChapter])

  // Register voice intents supported on this screen
  useEffect(() => {
    window.dispatchEvent(
      new CustomEvent('voice-context', {
        detail: {
          screen: 'concept-viewer',
          lesson_topic: concept?.title ?? 'concept',
          supported_commands: ['read lesson', 'next idea', 'previous idea', 'repeat point', 'pause', 'continue', 'speak slower', 'stop'],
        },
      })
    )
  }, [concept?.id, concept?.title])

  const retry = useLoadRetry(
    () => {
      if (conceptId) loadConcept(conceptId)
    },
    Boolean(concept) && !loading && !error,
    Boolean(error)
  )

  if (error) return <PageError message={error} onRetry={retry} />

  return (
    <Page id="concept-viewer-page">
      {/* ── Top bar ──────────────────────────────────────────────────────── */}
      <div className="concept-viewer__topbar">
        <button
          type="button"
          className="concept-viewer__back"
          onClick={() => goBack(navigate)}
          id="btn-concept-back"
          aria-label="Back to chapter"
        >
          <ArrowLeft size={18} aria-hidden="true" />
          <span>Back</span>
        </button>

        {concept && (
          <div className="concept-viewer__topbar-meta">
            <BookOpen size={15} aria-hidden="true" />
            <span>{concept.subject_name} · Term {concept.term}, Chapter {concept.chapter_number}</span>
          </div>
        )}

        {concept && completedIds.size > 0 && (
          <div className="concept-viewer__progress-badge" aria-label={`${completedIds.size} concepts completed`}>
            <Trophy size={14} aria-hidden="true" />
            <span>{completedIds.size} done</span>
          </div>
        )}
      </div>

      {/* ── Main layout ──────────────────────────────────────────────────── */}
      <div className="concept-viewer__layout">
        {/* Card area */}
        <div className="concept-viewer__main">
          <AnimatePresence mode="wait">
            {loading ? (
              <ConceptSkeleton key="skeleton" />
            ) : concept ? (
              <ConceptCard
                key={concept.id}
                concept={concept}
                readingPart={reading.status === 'idle' || reading.status === 'finished' ? null : reading.paragraph}
                onNavigate={navigateToConcept}
              />
            ) : null}
          </AnimatePresence>
        </div>

        {/* Sidebar TOC */}
        {concept && (
          <aside className="concept-viewer__sidebar" aria-label="Chapter table of contents">
            <ChapterContents
              chapterTitle={concept.chapter_title}
              concepts={concept.all_concepts}
              activeConceptId={concept.id}
              onSelect={navigateToConcept}
              completedIds={completedIds}
            />

            {/* Voice hint card */}
            <div className="concept-viewer__voice-hints" data-voice-skip>
              <p className="concept-viewer__voice-hints-title">🎙️ Voice Commands</p>
              <ul>
                <li><kbd>read lesson</kbd> — narrate this concept</li>
                <li><kbd>next idea</kbd> — go to next concept</li>
                <li><kbd>previous idea</kbd> — go back</li>
                <li><kbd>next chapter</kbd> — open the next chapter</li>
                <li><kbd>repeat point</kbd> — replay current key point</li>
                <li><kbd>pause</kbd> or <kbd>continue</kbd> — hold the reading, or carry on</li>
                <li><kbd>speak slower</kbd> — change the reading speed</li>
                <li><kbd>stop</kbd> — end the reading</li>
              </ul>
            </div>
          </aside>
        )}
      </div>

      {/* ── Audio narration bar ──────────────────────────────────────────── */}
      {concept && !loading && (
        <AudioNarrationBar accentColor={concept.subject_accent} />
      )}
    </Page>
  )
}
