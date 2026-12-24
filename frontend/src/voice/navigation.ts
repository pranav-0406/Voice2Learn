import type { NavigateFunction } from 'react-router-dom'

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

/** Goes back inside the app. On the first page it opens the dashboard instead of leaving. */
export function goBack(navigate: NavigateFunction) {
  // React Router counts the pages of this visit in the history state.
  if ((window.history.state?.idx ?? 0) > 0) navigate(-1)
  else navigate('/dashboard', { replace: true })
}
