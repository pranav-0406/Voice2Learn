import { Brand } from '../components/layout/Navbar'
import { AuthModal } from '../components/auth/AuthModal'
import type { Learner } from '../types'

export function Welcome({
  onReady,
  returningNickname,
}: {
  onReady: (learner: Learner, withVoice: boolean) => void
  returningNickname?: string
}) {
  return (
    <main className="welcome">
      <div className="welcome-copy">
        <Brand />
        <p className="eyebrow">CLASS 6 · TAMIL NADU STATE BOARD</p>
        <h1>What would you<br />like to <em>learn?</em></h1>
        <p>Choose a lesson, listen and ask questions in English.
          Use your voice, the keyboard or the screen.</p>
        <figure className="spoken-example">
          <figcaption>After you sign in with voice, try saying</figcaption>
          <blockquote>“Full lesson on plants.”</blockquote>
        </figure>
      </div>
      <section className="auth-section">
        <AuthModal onSuccess={onReady} returningNickname={returningNickname} />
      </section>
    </main>
  )
}
