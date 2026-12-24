import React, { useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { X } from 'lucide-react'
import { showNote } from '../../speech'
import { isRetryRequest, useRetryOnce } from '../../voice/retry'

export function Card({
  children,
  className = '',
  id,
}: {
  children: React.ReactNode
  className?: string
  id?: string
}) {
  return (
    <section className={`card ${className}`} id={id}>
      {children}
    </section>
  )
}

export function Button({
  children,
  className = '',
  variant = 'primary',
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'quiet'
}) {
  return (
    <button className={`button ${variant} ${className}`} {...props}>
      {children}
    </button>
  )
}

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return <span className="spinner" aria-label={label} role="status" />
}

export function Notice({
  children,
  tone = 'error',
}: {
  children: React.ReactNode
  tone?: 'error' | 'info'
}) {
  return (
    <p className={`notice ${tone}`} role="alert">
      {children}
    </p>
  )
}

export function Stat({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode
  label: string
  value: string | number
}) {
  return (
    <Card className="stat">
      <span>{icon}</span>
      <small>{label}</small>
      <strong>{value}</strong>
    </Card>
  )
}

export function Page({ children, id }: { children: React.ReactNode; id?: string }) {
  return (
    <motion.div
      className="page"
      id={id}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.2 }}
    >
      {children}
    </motion.div>
  )
}

/** "Try again" by button, voice or typing. Shown only while something has failed to load. */
export function RetryActions({ problem, onRetry }: { problem: string; onRetry: () => void }) {
  const retry = useRetryOnce(onRetry)
  const [typed, setTyped] = useState('')
  const [hint, setHint] = useState('')
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    showNote(`${problem} Say “try again”, or press Try again.`, true)
  }, [problem])

  const start = () => {
    // The button is about to disappear, so keyboard focus moves to the page it belongs to.
    if (box.current?.contains(document.activeElement)) {
      document.getElementById('main-content')?.focus({ preventScroll: true })
    }
    retry()
  }

  return (
    <div className="retry-actions" ref={box}>
      <Button variant="secondary" onClick={start}>
        Try again
      </Button>
      <form
        onSubmit={event => {
          event.preventDefault()
          if (isRetryRequest(typed)) start()
          else setHint('Nothing was loaded again. Type “try again” when you are ready.')
        }}
      >
        <label htmlFor="retry-input">Or type “try again” and press Enter</label>
        <input
          id="retry-input"
          type="text"
          autoComplete="off"
          value={typed}
          onChange={event => setTyped(event.target.value)}
        />
        <p role="status">{hint}</p>
      </form>
    </div>
  )
}

export function PageError({
  title = 'We couldn’t load this yet.',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry: () => void
}) {
  return (
    <Page>
      <Card className="empty">
        <X size={28} aria-hidden="true" />
        <h2>{title}</h2>
        <p>{message}</p>
        <RetryActions problem={title} onRetry={onRetry} />
      </Card>
    </Page>
  )
}

export function DashboardSkeleton() {
  return (
    <div className="skeleton-stack" aria-label="Loading content" aria-busy="true">
      <div className="skeleton stats" />
      <div className="skeleton hero" />
      <div className="skeleton block" />
    </div>
  )
}
