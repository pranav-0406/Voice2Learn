/**
 * The controls for reading a lesson aloud. The page gives the text to `narrator`, and spoken
 * commands use the same reading, so the buttons and the voice always agree.
 */

import { useLayoutEffect, useRef } from 'react'
import { ChevronsLeft, ChevronsRight, Mic, Pause, Play, Square, Volume2 } from 'lucide-react'
import { speechSupported } from '../../speech'
import { controlReading, narrator, useNarration } from '../../voice/reading'

/** The main button. Its place never changes, so keyboard focus stays on it. */
const MAIN_BUTTON = {
  idle: { label: 'Listen', run: narrator.start },
  finished: { label: 'Listen again', run: narrator.start },
  preparing: { label: 'Pause', run: narrator.pause },
  speaking: { label: 'Pause', run: narrator.pause },
  listening: { label: 'Pause', run: narrator.pause },
  paused: { label: 'Continue', run: narrator.resume },
  failed: { label: 'Try again', run: narrator.resume },
}

export function AudioNarrationBar({ accentColor = '#6D28D9' }: { accentColor?: string }) {
  const { status, paragraph, total } = useNarration()
  const bar = useRef<HTMLDivElement>(null)
  const mainButton = useRef<HTMLButtonElement>(null)
  const isShown = speechSupported() && total > 0

  // Tells the page how much of the bottom edge this bar covers, whatever the text size is.
  useLayoutEffect(() => {
    const element = bar.current
    if (!element) return
    const root = document.documentElement
    const observer = new ResizeObserver(() =>
      root.style.setProperty('--narration-height', `${element.offsetHeight}px`)
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
      root.style.removeProperty('--narration-height')
    }
  }, [isShown])

  if (!isShown) return null

  const isOpen = status !== 'idle' && status !== 'finished'
  const main = MAIN_BUTTON[status]
  // In the gap for listening, `paragraph` is the one that comes next.
  const heard = status === 'listening' ? paragraph - 1 : paragraph
  const canGoBack = isOpen && heard > 0
  const canGoOn = isOpen && heard < total - 1
  const part = `Part ${paragraph + 1} of ${total}`
  const label = {
    idle: 'Listen to this lesson',
    finished: 'That was the whole reading',
    preparing: part,
    speaking: part,
    listening: `${part} is next. Listening to you`,
    paused: `Paused. ${part}`,
    failed: 'Could not read aloud',
  }[status]

  return (
    <div
      ref={bar}
      className="narration-bar"
      role="region"
      aria-label="Audio narration controls"
      data-voice-skip
      style={{ '--narration-accent': accentColor } as React.CSSProperties}
    >
      <div className="narration-bar__info">
        <Volume2 size={18} aria-hidden="true" className="narration-bar__icon" />
        <span className="narration-bar__label">{label}</span>
        {isOpen && (
          <span className="narration-bar__pip-track" aria-hidden="true">
            {Array.from({ length: total }, (_, i) => (
              <span
                key={i}
                className={`narration-bar__pip ${i === paragraph ? 'narration-bar__pip--active' : i < paragraph ? 'narration-bar__pip--done' : ''}`}
              />
            ))}
          </span>
        )}
      </div>

      <div className="narration-bar__controls">
        <button
          ref={mainButton}
          type="button"
          className="narration-btn narration-btn--play"
          onClick={() => main.run()}
          id="btn-narration-play"
        >
          {main.label === 'Pause' ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
          <span>{main.label}</span>
        </button>
        {/* These stay in place when they have nothing to do, so keyboard focus is never lost. */}
        <button
          type="button"
          className="narration-btn narration-btn--quiet"
          onClick={() => canGoBack && narrator.previousParagraph()}
          aria-label="Read the previous part"
          aria-disabled={!canGoBack}
        >
          <ChevronsLeft size={18} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="narration-btn narration-btn--quiet"
          onClick={() => canGoOn && narrator.nextParagraph()}
          aria-label="Read the next part"
          aria-disabled={!canGoOn}
        >
          <ChevronsRight size={18} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="narration-btn narration-btn--quiet"
          onClick={() => {
            narrator.stop()
            mainButton.current?.focus()
          }}
          aria-label="Stop narration"
          aria-disabled={!isOpen}
          id="btn-narration-stop"
        >
          <Square size={16} aria-hidden="true" />
        </button>
        <button type="button" className="narration-btn narration-btn--quiet" onClick={() => controlReading('SPEAK_SLOWER')}>
          Slower
        </button>
        <button type="button" className="narration-btn narration-btn--quiet" onClick={() => controlReading('SPEAK_FASTER')}>
          Faster
        </button>
        {!isOpen && (
          <span className="narration-bar__hint">
            <Mic size={12} aria-hidden="true" />
            Say "read lesson"
          </span>
        )}
      </div>
    </div>
  )
}
