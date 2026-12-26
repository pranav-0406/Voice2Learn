/// <reference types="vite/client" />
import type { Completeness } from './voice/endpoint'
import { voiceDiagnostic } from './voiceDiagnostics'

export type {
  GradeBand,
  Difficulty,
  SubjectId,
  Learner,
  Subject,
  Lesson,
  LessonContent,
  Question,
  Progress,
  TopicProgress,
  LessonProgress,
  VoiceContext,
  Interpretation,
  AnswerResult,
  VoiceCommandAction,
  CurriculumSourceMetadata,
  CurriculumAskRequest,
  CurriculumAskResponse,
  CurriculumResolveResponse,
  LearnerPositionResponse,
} from './types'

import type {
  GradeBand,
  Subject,
  Lesson,
  Question,
  Progress,
  VoiceContext,
  Interpretation,
  AnswerResult,
  CurriculumAskResponse,
  CurriculumResolveResponse,
  LearnerPositionResponse,
} from './types'

/** The built pages come from the same address as the API. Only `npm run dev` uses two. */
const baseUrl: string = import.meta.env.VITE_API_BASE_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')

/** The computer that recognises speech. Null when it is the one that the learner is using. */
export function remoteHost(): string | null {
  const { hostname } = new URL(baseUrl || '/', window.location.href)
  return ['localhost', '127.0.0.1', '[::1]'].includes(hostname) ? null : hostname
}

const TOKEN_KEY = 'voice2learn_auth_token'
export const getAuthToken = (): string | null => localStorage.getItem(TOKEN_KEY)
export const setAuthToken = (token: string): void => localStorage.setItem(TOKEN_KEY, token)
export const clearAuthToken = (): void => localStorage.removeItem(TOKEN_KEY)

/** Sent when the server no longer accepts this session. App.tsx then asks for the PIN again. */
export const SESSION_ENDED_EVENT = 'v2l-session-ended'

function authHeader(token = getAuthToken()): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {}
}

/** A 401 while signing in means a wrong PIN, not an ended session. */
function noticeEndedSession(path: string, response: Response, token: string | null) {
  if (response.status !== 401 || path === '/api/auth/login') return
  // A slow reply to an earlier session must not end the one that replaced it.
  if (token !== getAuthToken()) return
  clearAuthToken()
  window.dispatchEvent(new Event(SESSION_ENDED_EVENT))
}

/** The server answered, but not with success. */
export class RequestError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getAuthToken()
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authHeader(token), ...init?.headers },
  })
  noticeEndedSession(path, response, token)
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new RequestError(body?.detail || `Request failed (${response.status})`, response.status)
  }
  return response.json() as Promise<T>
}

/** What the server can do. It says so before anybody has signed in. */
export interface Health {
  speech: { provider: string; state: 'loaded' | 'available' | 'unavailable' | 'unknown' }
}
export const getHealth = () => request<Health>('/api/health', { signal: AbortSignal.timeout(5000) })
/** Loads the speech model, which can take a few seconds. Fails when there is none. */
export const prepareVoice = () =>
  request('/api/voice/prepare', { method: 'POST', signal: AbortSignal.timeout(60_000) })

export const getSubjects = () => request<{ subjects: Subject[] }>('/api/subjects')
export const getLesson = (id: string) => request<Lesson>(`/api/lessons/${encodeURIComponent(id)}`)
export const getProgress = (learnerId: string) => request<Progress>(`/api/progress/${encodeURIComponent(learnerId)}`)
export const getNextQuestion = (
  learnerId: string,
  subject = 'science',
  conceptId?: string | null,
  chapterId?: string | null,
) => {
  const params = new URLSearchParams({
    learner_id: learnerId,
    subject: subject,
  })
  if (conceptId) params.append('concept_id', conceptId)
  if (chapterId) params.append('chapter_id', chapterId)
  return request<{ question: Question | null; message: string; on_topic?: boolean }>(`/api/quiz/next?${params.toString()}`, {
    signal: AbortSignal.timeout(QUIZ_REPLY_LIMIT_MS),
  })
}

/** A quiz reply that takes longer than this is treated as lost. */
const QUIZ_REPLY_LIMIT_MS = 10_000

/** Works on plain http too, where crypto.randomUUID does not exist. */
export function newAttemptId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-')
}

export const submitAnswer = (learner_id: string, question_id: string, answer: string, attempt_id: string) =>
  request<AnswerResult>('/api/quiz/answer', {
    method: 'POST',
    body: JSON.stringify({ learner_id, question_id, answer, attempt_id }),
    signal: AbortSignal.timeout(QUIZ_REPLY_LIMIT_MS),
  })

/** Looks up an answer whose reply was lost. Null means the server has not saved it. */
export const findSavedAnswer = async (learnerId: string, attemptId: string) => {
  const params = new URLSearchParams({ learner_id: learnerId })
  const { result } = await request<{ result: AnswerResult | null }>(
    `/api/quiz/attempts/${encodeURIComponent(attemptId)}?${params}`,
    { signal: AbortSignal.timeout(QUIZ_REPLY_LIMIT_MS) }
  )
  return result
}
export async function interpretVoice(text: string, active_quiz = false, context: VoiceContext = {}, signal?: AbortSignal) {
  const startedAt = voiceDiagnostic('intent-classification-start')
  const result = await request<Interpretation>('/api/voice/interpret', { method: 'POST', body: JSON.stringify({ text, context: { ...context, active_quiz } }), signal })
  voiceDiagnostic('intent-classification-complete', startedAt)
  return result
}
export async function askCurriculumQuestion(
  question: string,
  options?: {
    subject_id?: string | null
    chapter_id?: string | null
    concept_id?: string | null
    context?: Record<string, unknown> | null
  }
) {
  return request<CurriculumAskResponse>('/api/curriculum/ask', {
    method: 'POST',
    body: JSON.stringify({
      question,
      subject_id: options?.subject_id,
      chapter_id: options?.chapter_id,
      concept_id: options?.concept_id,
      context: options?.context,
    }),
  })
}
export async function resolveCurriculum(options: {
  query?: string | null
  subject?: string | null
  unit_number?: number | null
  term?: number
}) {
  return request<CurriculumResolveResponse>('/api/curriculum/resolve', {
    method: 'POST',
    body: JSON.stringify(options),
  })
}
export async function saveActivePosition(
  learner_id: string,
  subject_id: string,
  chapter_id: string,
  concept_id: string
) {
  return request<LearnerPositionResponse>('/api/progress/position', {
    method: 'POST',
    body: JSON.stringify({ learner_id, subject_id, chapter_id, concept_id }),
  })
}
/** Remembers which full lesson is open. It does not count as progress. */
export async function saveLessonPosition(learner_id: string, lesson_id: string) {
  return request<LearnerPositionResponse>('/api/progress/position', {
    method: 'POST',
    body: JSON.stringify({ learner_id, lesson_id }),
  })
}
/** Null means that the learner has not opened a lesson yet. Any other reply without a lesson is an error. */
export async function getActivePosition(learner_id: string, subject_id?: string) {
  const query = subject_id ? `?subject_id=${encodeURIComponent(subject_id)}` : ''
  const position = await request<LearnerPositionResponse | null>(
    `/api/progress/${encodeURIComponent(learner_id)}/position${query}`,
    { signal: AbortSignal.timeout(10_000) }
  )
  if (position !== null && !position?.concept_id && !position?.lesson_id) throw new Error('The saved lesson could not be read.')
  return position
}
/**
 * Turns one recording into words. `turn` says whether the words are a finished request.
 *
 * Nothing is saved by this request, so a busy server gets the same recording again until the
 * caller gives up.
 */
export async function transcribeAudio(audio: Blob, signal: AbortSignal): Promise<{ text: string; turn?: Completeness }> {
  const form = new FormData()
  form.append('audio', new File([audio], 'speech.wav', { type: 'audio/wav' }))
  const uploadStartedAt = voiceDiagnostic('audio-upload-start')
  const path = '/api/voice/transcribe'
  const token = getAuthToken()
  const response = await fetch(`${baseUrl}${path}`, { method: 'POST', body: form, headers: authHeader(token), signal })
  noticeEndedSession(path, response, token)
  if (response.status === 429) {
    const seconds = Number(response.headers.get('Retry-After')) || 1
    await new Promise(resolve => setTimeout(resolve, Math.min(5, seconds) * 1000))
    signal.throwIfAborted()
    return transcribeAudio(audio, signal)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new RequestError(body?.detail || 'I could not recognise that. Please say it again.', response.status)
  }
  const result = await response.json() as { text: string; turn?: Completeness }
  voiceDiagnostic('transcription-complete', uploadStartedAt)
  return result
}

// ─────────────────────────────────────────────────────────────────────────────
// AI Browser Agent API
// ─────────────────────────────────────────────────────────────────────────────

export interface AgentRunContext {
  learner_id?: string
  current_url?: string
  page_title?: string
  dom_summary?: string | null
  interactive_elements?: Array<Record<string, unknown>>
  active_position?: Record<string, unknown> | null
  /** The ids that the last reply offered, while the learner is choosing between them. */
  choosing?: string[]
}

export interface AgentAction {
  action_type: 'navigate' | 'click' | 'scroll' | 'read_aloud' | 'speak_to_user' | 'complete_task' | 'ask_clarification'
  thought: string
  target_url?: string | null
  selector?: string | null
  element_text?: string | null
  scroll_direction?: string | null
  text_to_speak?: string | null
  message?: string | null
  success?: boolean
}

export interface AgentStep {
  step_number: number
  thought: string
  action: AgentAction
}

export interface AgentRunResponse {
  run_id: string
  status: 'completed' | 'needs_clarification' | 'failed'
  steps: AgentStep[]
  final_message: string
  target_url?: string | null
  choices?: string[]
  total_steps: number
}

export async function runAgent(prompt: string, context: AgentRunContext = {}) {
  const startedAt = voiceDiagnostic('agent-run-start')
  const result = await request<AgentRunResponse>('/api/agent/run', {
    method: 'POST',
    body: JSON.stringify({
      prompt,
      context: {
        learner_id: context.learner_id || 'demo-learner',
        current_url: context.current_url || (typeof window !== 'undefined' ? window.location.pathname : '/dashboard'),
        page_title: context.page_title || (typeof document !== 'undefined' ? document.title : 'Dashboard'),
        ...context,
      },
    }),
  })
  voiceDiagnostic('agent-run-complete', startedAt)
  return result
}

// ─────────────────────────────────────────────────────────────────────────────
// Dynamic Curriculum Engine API (M01)
// ─────────────────────────────────────────────────────────────────────────────

export type {
  CurriculumSubject,
  CurriculumChapter,
  CurriculumConcept,
  CurriculumChapterDetail,
} from './types'

import type {
  CurriculumSubject,
  CurriculumChapter,
  CurriculumConcept,
  CurriculumChapterDetail,
} from './types'

export const fetchCurriculumSubjects = () =>
  request<{ subjects: CurriculumSubject[] }>('/api/curriculum/subjects').then((res) => res.subjects)

export const fetchCurriculumSubject = (subjectId: string) =>
  request<CurriculumSubject>(`/api/curriculum/subjects/${encodeURIComponent(subjectId)}`)

export const fetchTermChapters = (subjectId: string, term: number = 1) =>
  request<{ subject_id: string; term: number; chapters: CurriculumChapter[] }>(
    `/api/curriculum/subjects/${encodeURIComponent(subjectId)}/terms/${term}`
  ).then((res) => res.chapters)

export const fetchChapterDetail = (chapterId: string) =>
  request<CurriculumChapterDetail>(`/api/curriculum/chapters/${encodeURIComponent(chapterId)}`)

export const fetchConceptDetail = (conceptId: string) =>
  request<CurriculumConcept>(`/api/curriculum/concepts/${encodeURIComponent(conceptId)}`)

// ─────────────────────────────────────────────────────────────────────────────
// Student Authentication API (M03)
// ─────────────────────────────────────────────────────────────────────────────

export type {
  StudentProfile,
  AuthResponse,
} from './types'

import type {
  StudentProfile,
  AuthResponse,
} from './types'

export const registerStudent = (
  nickname: string,
  pin: string,
  grade_band: GradeBand = '6-7'
) =>
  request<AuthResponse>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ nickname, pin, grade_band }),
  }).then((res) => {
    setAuthToken(res.access_token)
    return res
  })

export const loginStudent = (nickname: string, pin: string) =>
  request<AuthResponse>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ nickname, pin }),
  }).then((res) => {
    setAuthToken(res.access_token)
    return res
  })

export const fetchCurrentStudent = () =>
  request<StudentProfile>('/api/auth/me')

export const logoutStudent = () => {
  clearAuthToken()
}

// ─────────────────────────────────────────────────────────────────────────────
// M04 Concept-Lesson API
// ─────────────────────────────────────────────────────────────────────────────

export type { ConceptLesson, ConceptNavRef } from './types'
import type { ConceptLesson } from './types'

export const fetchConceptLesson = (conceptId: string) =>
  request<ConceptLesson>(`/api/curriculum/concepts/${encodeURIComponent(conceptId)}/lesson`)
