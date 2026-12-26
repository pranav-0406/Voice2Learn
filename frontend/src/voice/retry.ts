import { useCallback, useEffect, useRef } from 'react'
import { showNote } from '../speech'
import { currentLearnerId } from '../useVoice'

/** How many pages or parts of a page are showing "Try again" now. */
let failures = 0
export const somethingFailed = () => failures > 0

const RETRY_WORDS = /^(?:please )?(?:try (?:that |it |loading )?again|retry|reload(?: the)?(?: page)?)(?: please| now)?$/

/** True for "try again" and its close forms, and false for "don't try again". */
export const isRetryRequest = (typed: string) =>
  RETRY_WORDS.test(typed.toLowerCase().replace(/[^a-z' ]/g, ' ').replace(/\s+/g, ' ').trim())

/**
 * One failed load can be retried once, by button, voice or typing. The next failure mounts
 * the message again. The listener lives only while that message is on screen, so a request
 * can never retry another page.
 */
export function useRetryOnce(onRetry: () => void) {
  const used = useRef(false)
  const latest = useRef(onRetry)
  latest.current = onRetry
  // Tabs share one session, so another tab can sign in as someone else.
  const learnerId = useRef(currentLearnerId())

  const retry = useCallback(() => {
    if (used.current) return
    if (currentLearnerId() !== learnerId.current) {
      showNote('Someone else has signed in on this device. Reload this page to carry on.', true)
      return
    }
    used.current = true
    showNote('Trying again.')
    latest.current()
  }, [])

  useEffect(() => {
    const handler = (event: Event) => {
      if ((event as CustomEvent<{ action: string }>).detail?.action !== 'TRY_AGAIN') return
      event.preventDefault()
      retry()
    }
    window.addEventListener('voice-command', handler)
    failures += 1
    return () => {
      window.removeEventListener('voice-command', handler)
      failures -= 1
    }
  }, [retry])

  return retry
}

/** Wraps a page's own load, and says when a retry has worked. `load` must only read. */
export function useLoadRetry(
  load: () => void,
  loaded: boolean,
  failed: boolean,
  ready = 'The page has loaded now.'
) {
  const waiting = useRef(false)

  useEffect(() => {
    if (failed) waiting.current = false
    if (!loaded || !waiting.current) return
    waiting.current = false
    showNote(ready, true)
  }, [failed, loaded, ready])

  return () => {
    waiting.current = true
    load()
  }
}
