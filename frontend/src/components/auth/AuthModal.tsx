import { useEffect, useState } from 'react'
import { Check, Delete, Eye, EyeOff, KeyRound, Lock, LogIn, Mic, Sparkles, User, UserPlus } from 'lucide-react'
import { getHealth, loginStudent, registerStudent, remoteHost, type Health } from '../../api'
import { hasOnlyOnlineVoices } from '../../speech'
import { canRecord } from '../../voice/microphone'
import type { GradeBand, StudentProfile } from '../../types'

/** While the server does not answer, it is asked again after this long. */
const ASK_AGAIN_MS = 3000

/**
 * Says what starting voice means, before the learner chooses it. Nothing here opens the
 * microphone: that happens only after the PIN was right.
 */
function voiceChoice(health: Health | null | 'unreachable'): { ready: boolean; text: string } {
  if (!canRecord()) {
    return {
      ready: false,
      text: window.isSecureContext
        ? 'This browser cannot use a microphone, so voice is not available.'
        : 'Voice needs an address that starts with https, so it is not available here.',
    }
  }
  if (health === 'unreachable') {
    return { ready: false, text: 'I cannot reach Voice2Learn. Check that it is running. I will keep trying.' }
  }
  if (!health) return { ready: false, text: 'Checking whether voice is ready.' }
  const host = remoteHost()
  if (health.speech.state === 'unavailable') {
    return { ready: false, text: `Voice is not set up on ${host ?? 'this computer'}. Everything else works without it.` }
  }
  const where =
    health.speech.provider !== 'local'
      ? `Your voice is sent over the internet to ${health.speech.provider}, a company that turns speech into words.`
      : host
        ? `Your voice is sent to ${host}, which turns it into words. It keeps no recording.`
        : 'This computer turns your voice into words. No recording is kept or sent anywhere.'
  const silent = hasOnlyOnlineVoices()
    ? ' This computer has no English voice of its own, so I will write my answers and not say them.'
    : ''
  return {
    ready: true,
    text: `With voice, the microphone listens until you say “stop listening” or sign out. ${where} Your browser may ask you to allow the microphone.${silent}`,
  }
}

function useHealth() {
  const [health, setHealth] = useState<Health | null | 'unreachable'>(null)
  useEffect(() => {
    let timer = 0
    let closed = false
    const ask = () =>
      getHealth().then(
        found => {
          if (!closed) setHealth(found)
        },
        () => {
          if (closed) return
          setHealth('unreachable')
          timer = window.setTimeout(ask, ASK_AGAIN_MS)
        }
      )
    void ask()
    return () => {
      closed = true
      window.clearTimeout(timer)
    }
  }, [])
  return health
}

interface AuthModalProps {
  onSuccess: (student: StudentProfile, withVoice: boolean) => void
  initialMode?: 'login' | 'register'
  /** Set when a session ended and this learner has to enter the PIN again. */
  returningNickname?: string
}

export function AuthModal({ onSuccess, initialMode = 'login', returningNickname }: AuthModalProps) {
  const [mode, setMode] = useState<'login' | 'register'>(initialMode)
  const [nickname, setNickname] = useState(returningNickname ?? '')
  const [pin, setPin] = useState('')
  const [pinVisible, setPinVisible] = useState(false)
  const [gradeBand, setGradeBand] = useState<GradeBand>('6-7')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const voice = voiceChoice(useHealth())

  const handleKeypadPress = (digit: string) => {
    if (pin.length < 6) {
      setPin((prev) => prev + digit)
      setError(null)
    }
  }

  const handleKeypadBackspace = () => {
    setPin((prev) => prev.slice(0, -1))
    setError(null)
  }

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setError(null)
    // Enter and the keypad sign in without voice. Only its own button asks for the microphone.
    const withVoice = (e.nativeEvent as SubmitEvent).submitter?.id === 'btn-auth-voice'

    if (!nickname.trim()) {
      setError('Please enter your nickname')
      return
    }
    if (pin.length < 4) {
      setError('Please enter at least a 4-digit PIN')
      return
    }

    setLoading(true)
    try {
      if (mode === 'register') {
        const res = await registerStudent(nickname.trim(), pin, gradeBand)
        onSuccess(res.student, withVoice)
      } else {
        const res = await loginStudent(nickname.trim(), pin)
        onSuccess(res.student, withVoice)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="card auth-card" id="auth-modal">
      <div className="auth-tabs" role="tablist" aria-label="Sign in options">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'login'}
          className={`auth-tab ${mode === 'login' ? 'active' : ''}`}
          id="tab-auth-login"
          onClick={() => {
            setMode('login')
            setError(null)
          }}
        >
          <LogIn size={16} aria-hidden="true" />
          <span>Sign In</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          className={`auth-tab ${mode === 'register' ? 'active' : ''}`}
          id="tab-auth-register"
          onClick={() => {
            setMode('register')
            setError(null)
          }}
        >
          <UserPlus size={16} aria-hidden="true" />
          <span>New Student</span>
        </button>
      </div>

      <header className="auth-header">
        <p className="eyebrow">
          {mode === 'login' ? 'WELCOME BACK' : 'START LEARNING'}
        </p>
        <h2>{mode === 'login' ? 'Sign in to Voice2Learn' : 'Create your student profile'}</h2>
        <p className="muted">
          Class 6 · Tamil Nadu State Board (English-medium)
        </p>
      </header>

      {returningNickname && !error && (
        <div className="notice" role="status" id="auth-session-note">
          Please enter your PIN again. Your progress is saved.
        </div>
      )}

      {error && (
        <div className="notice error" role="alert" id="auth-error-msg">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="auth-form" noValidate>
        <div className="form-group">
          <label htmlFor="auth-nickname">
            <User size={15} aria-hidden="true" />
            <span>Student Nickname</span>
          </label>
          <input
            id="auth-nickname"
            name="username"
            autoComplete="username"
            type="text"
            className="input-field"
            placeholder="e.g. Santhosh"
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            disabled={loading}
            autoFocus={!returningNickname}
            required
          />
        </div>

        {mode === 'register' && (
          <fieldset className="grade-band-fieldset">
            <legend className="form-label">Select Grade</legend>
            <div className="grade-options">
              <label className={gradeBand === '6-7' ? 'selected' : ''}>
                <input
                  type="radio"
                  name="grade_band"
                  value="6-7"
                  checked={gradeBand === '6-7'}
                  onChange={() => setGradeBand('6-7')}
                />
                Class 6 (Ages 11–12)
              </label>
              <label className={gradeBand === '8-9' ? 'selected' : ''}>
                <input
                  type="radio"
                  name="grade_band"
                  value="8-9"
                  checked={gradeBand === '8-9'}
                  onChange={() => setGradeBand('8-9')}
                />
                Class 7 (Ages 12–13)
              </label>
            </div>
          </fieldset>
        )}

        <div className="form-group">
          <label htmlFor="auth-pin">
            <KeyRound size={15} aria-hidden="true" />
            <span>4-Digit Secret PIN</span>
          </label>
          <div className="pin-display-row">
            <input
              id="auth-pin"
              name="password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              aria-describedby="auth-pin-help"
              autoFocus={Boolean(returningNickname)}
              type={pinVisible ? 'text' : 'password'}
              className="input-field pin-input"
              maxLength={6}
              placeholder="••••"
              value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))}
              disabled={loading}
              inputMode="numeric"
            />
            <button
              type="button"
              className="pin-visibility-btn"
              aria-pressed={pinVisible}
              onClick={() => setPinVisible(visible => !visible)}
            >
              {pinVisible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
              <span>{pinVisible ? 'Hide PIN' : 'Show PIN'}</span>
            </button>
          </div>
          <p className="auth-pin-help" id="auth-pin-help">
            You stay signed in on this device for 30 days, unless you sign out. Your browser can remember the PIN.
          </p>

          {/* Accessible Large On-Screen Keypad for mobility/touch students */}
          <div className="pin-keypad" role="group" aria-label="PIN numeric keypad">
            {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((digit) => (
              <button
                key={digit}
                type="button"
                className="keypad-btn"
                id={`keypad-${digit}`}
                onClick={() => handleKeypadPress(digit)}
                disabled={loading}
              >
                {digit}
              </button>
            ))}
            <button
              type="button"
              className="keypad-btn action"
              onClick={handleKeypadBackspace}
              disabled={loading || pin.length === 0}
              aria-label="Delete digit"
            >
              <Delete size={18} />
            </button>
            <button
              type="button"
              className="keypad-btn"
              id="keypad-0"
              onClick={() => handleKeypadPress('0')}
              disabled={loading}
            >
              0
            </button>
            <button
              type="submit"
              className="keypad-btn submit"
              disabled={loading || pin.length < 4}
              aria-label="Submit PIN"
            >
              <Check size={20} />
            </button>
          </div>
        </div>

        <p className="auth-voice-help" id="auth-voice-help">
          {voice.text}
        </p>
        <button
          type="submit"
          className="button primary full-width"
          id="btn-auth-voice"
          aria-describedby="auth-voice-help"
          disabled={!voice.ready || loading || !nickname.trim() || pin.length < 4}
        >
          {mode === 'login' ? 'Sign in and start voice' : 'Start learning with voice'} <Mic size={16} aria-hidden="true" />
        </button>
        <button
          type="submit"
          className="button secondary full-width"
          id="btn-auth-submit"
          disabled={loading || !nickname.trim() || pin.length < 4}
        >
          {loading ? (
            <span className="spinner" />
          ) : mode === 'login' ? (
            <>
              Sign In <Lock size={16} aria-hidden="true" />
            </>
          ) : (
            <>
              Start Learning <Sparkles size={16} aria-hidden="true" />
            </>
          )}
        </button>
      </form>
    </div>
  )
}
