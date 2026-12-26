import type { NavigateFunction } from 'react-router-dom'
import { fetchChapterDetail, fetchTermChapters } from '../api'

interface NamedSubject {
  id: string
  name: string
  firstConcept: string
  words: RegExp
}

// Social Science comes first, because its name contains "science".
const SUBJECTS: NamedSubject[] = [
  { id: 'social_science', name: 'Social Science', firstConcept: 'soc-ch01-c01', words: /\b(?:social|history|geography|civics)\b/i },
  { id: 'mathematics', name: 'Mathematics', firstConcept: 'math-ch01-c01', words: /\bmath(?:s|ematics)?\b/i },
  { id: 'english', name: 'English', firstConcept: 'eng-ch01-c01', words: /\benglish\b/i },
  { id: 'science', name: 'Science', firstConcept: 'sci-ch01-c01', words: /\bscience\b/i },
]
export const FIRST_LESSON = SUBJECTS[3]

export const subjectIn = (text: string) => SUBJECTS.find(subject => subject.words.test(text))

/**
 * The pages that a reply from the server may open. The server has already checked that the lesson
 * exists, and the page itself shows an error if it does not.
 */
export const isAppRoute = (target: string) =>
  /^\/(?:(?:dashboard|quiz|progress)(?:\?[\w=&%-]*)?|(?:concept|lesson)\/[a-zA-Z0-9_-]{1,100})$/.test(target)

interface Place {
  subject_id: string
  subject_name: string
  chapter_number: number
  term: number
}

/** The nearest chapter with a summary or a full lesson, or a sentence that says why there is none. */
export async function chapterBeside(from: Place, step: 1 | -1): Promise<{ path: string } | { reply: string }> {
  const direction = step === 1 ? 'next' : 'previous'
  try {
    const chapters = await fetchTermChapters(from.subject_id, from.term)
    const [nearest] = chapters
      .filter(chapter => (chapter.concept_count > 0 || chapter.lesson_id) && (chapter.chapter_number - from.chapter_number) * step > 0)
      .sort((a, b) => (a.chapter_number - b.chapter_number) * step)
    if (nearest?.concept_count > 0) {
      const [first] = (await fetchChapterDetail(nearest.id)).concepts
      if (first) return { path: `/concept/${encodeURIComponent(first.id)}` }
    }
    if (nearest?.lesson_id) return { path: `/lesson/${encodeURIComponent(nearest.lesson_id)}` }
    return { reply: `There is no ${direction} chapter with a lesson in ${from.subject_name}.` }
  } catch {
    return { reply: `I could not open the ${direction} chapter. Say ${direction} chapter to ask again.` }
  }
}

/** Goes back inside the app. On the first page it opens the dashboard instead of leaving. */
export function goBack(navigate: NavigateFunction) {
  // React Router counts the pages of this visit in the history state.
  if ((window.history.state?.idx ?? 0) > 0) navigate(-1)
  else navigate('/dashboard', { replace: true })
}
