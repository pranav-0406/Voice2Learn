import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { AnimatePresence, MotionConfig } from 'framer-motion'

import { Navbar, MobileNav } from './components/layout/Navbar'
import { VoiceStatusBar } from './components/voice/VoiceStatusBar'
import { Welcome } from './pages/Welcome'
import { Dashboard } from './pages/Dashboard'
import { LessonView } from './pages/LessonView'
import { ConceptViewer } from './pages/ConceptViewer'
import { VoiceView } from './pages/VoiceView'
import { QuizView } from './pages/QuizView'
import { ProgressView } from './pages/ProgressView'
import { getProgress, logoutStudent, SESSION_ENDED_EVENT } from './api'
import type { Learner } from './types'

// ─── Storage helpers ─────────────────────────────────────────────────────────

function loadLearner(): Learner | null {
  try {
    return JSON.parse(localStorage.getItem('v2l-learner') || 'null')
  } catch {
    return null
  }
}

function saveLearner(learner: Learner) {
  localStorage.setItem('v2l-learner', JSON.stringify(learner))
}

function removeLearner() {
  localStorage.removeItem('v2l-learner')
}

function loadHighContrast() {
  return localStorage.getItem('v2l-high-contrast') === 'true'
}

// ─── Authenticated shell ──────────────────────────────────────────────────────

function AuthenticatedShell({
  learner,
  onLogout,
  highContrast,
  onToggleHighContrast,
  startVoice,
}: {
  learner: Learner
  onLogout: () => void
  highContrast: boolean
  onToggleHighContrast: () => void
  startVoice: boolean
}) {
  return (
    <div className={`app-shell ${highContrast ? 'high-contrast' : ''}`}>
      <Navbar
        learner={learner}
        onLogout={onLogout}
        highContrast={highContrast}
        onToggleHighContrast={onToggleHighContrast}
      />

      <main className="main-content" id="main-content" tabIndex={-1}>
        <AnimatePresence mode="wait">
          <Routes>
            <Route path="/dashboard" element={<Dashboard learner={learner} />} />
            <Route path="/lesson/:id" element={<LessonView />} />
            <Route path="/concept/:conceptId" element={<ConceptViewer />} />
            <Route path="/voice" element={<VoiceView />} />
            <Route path="/quiz" element={<QuizView learner={learner} />} />
            <Route path="/progress" element={<ProgressView learner={learner} />} />
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </AnimatePresence>
      </main>

      {/* Persistent voice control bar — always accessible from all screens */}
      <VoiceStatusBar onSignOut={onLogout} startNow={startVoice} />

      {/* Mobile bottom nav */}
      <MobileNav onLogout={onLogout} />
    </div>
  )
}

// ─── Root shell ───────────────────────────────────────────────────────────────

function Shell() {
  const [learner, setLearner] = useState<Learner | null>(null)
  const [storageChecked, setStorageChecked] = useState(false)
  const [highContrast, setHighContrast] = useState(loadHighContrast)
  // Set when a session ends by itself, so the learner can carry on after signing in.
  const [returning, setReturning] = useState<Learner | null>(null)
  // Only the sign-in button can set this. A session that is still open from yesterday, perhaps
  // on a shared computer, never starts the microphone.
  const [startVoice, setStartVoice] = useState(false)
  const navigate = useNavigate()

  useEffect(() => {
    const handleSessionEnded = () => {
      window.dispatchEvent(new Event('voice-stop'))
      // Several requests can fail together. Only the first still finds the learner.
      const ended = loadLearner()
      if (ended) setReturning(ended)
      setStartVoice(false)
      removeLearner()
      setLearner(null)
    }
    window.addEventListener(SESSION_ENDED_EVENT, handleSessionEnded)
    return () => window.removeEventListener(SESSION_ENDED_EVENT, handleSessionEnded)
  }, [])

  useEffect(() => {
    const storedLearner = loadLearner()
    if (!storedLearner) {
      setStorageChecked(true)
      return
    }

    getProgress(storedLearner.id)
      .then(() => setLearner(storedLearner))
      .catch(error => {
        const message = error instanceof Error ? error.message : ''
        if (message.includes('404') || message.toLowerCase().includes('learner not found')) {
          logoutStudent()
          removeLearner()
          return
        }
        // The session ended, so the sign-in page is shown instead.
        if (!loadLearner()) return
        setLearner(storedLearner)
      })
      .finally(() => setStorageChecked(true))
  }, [])

  // Another tab has signed out, or somebody else has signed in there. All tabs share one session,
  // so this one must not go on listening for the learner who has left.
  useEffect(() => {
    if (!learner) return
    const handleOtherTab = (event: StorageEvent) => {
      if (event.key !== null && event.key !== 'v2l-learner') return
      const stored = loadLearner()
      if (stored?.id === learner.id) return
      window.dispatchEvent(new Event('voice-stop'))
      setStartVoice(false)
      setLearner(stored)
      navigate(stored ? '/dashboard' : '/', { replace: true })
    }
    window.addEventListener('storage', handleOtherTab)
    return () => window.removeEventListener('storage', handleOtherTab)
  }, [learner, navigate])

  function handleLearnerReady(l: Learner, withVoice: boolean) {
    saveLearner(l)
    setStartVoice(withVoice)
    setLearner(l)
    // The same learner continues on the page they were on.
    if (returning?.id !== l.id) navigate('/dashboard', { replace: true })
    setReturning(null)
  }

  function handleLogout() {
    window.dispatchEvent(new Event('voice-stop'))
    logoutStudent()
    removeLearner()
    setStartVoice(false)
    setLearner(null)
    setReturning(null)
    navigate('/', { replace: true })
  }

  function toggleHighContrast() {
    setHighContrast((current) => {
      const next = !current
      localStorage.setItem('v2l-high-contrast', String(next))
      return next
    })
  }

  if (!storageChecked) {
    return null
  }

  if (!learner) {
    return (
      <Routes>
        <Route path="*" element={<Welcome onReady={handleLearnerReady} returningNickname={returning?.nickname} />} />
      </Routes>
    )
  }

  return (
    <AuthenticatedShell
      key={learner.id}
      learner={learner}
      onLogout={handleLogout}
      highContrast={highContrast}
      onToggleHighContrast={toggleHighContrast}
      startVoice={startVoice}
    />
  )
}

// ─── App root ─────────────────────────────────────────────────────────────────

export default function App() {
  return (
    <BrowserRouter>
      <MotionConfig reducedMotion="user">
        <Shell />
      </MotionConfig>
    </BrowserRouter>
  )
}
