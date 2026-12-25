import { useSyncExternalStore } from 'react'
import { changeSpeechRate, repeatableText, speakText, stopSpeaking } from '../speech'
import { createNarrator, sentencesOf } from './narration'
import type { ScreenReply } from './scroll'

/** The one reading in the app. Pages give it text, and buttons and voice commands control it. */
export const narrator = createNarrator({
  speak: (text, { slower, onStart, onEnd }) => speakText(text, onEnd, { onStart, slower }),
  stop: stopSpeaking,
})

export const useNarration = () => useSyncExternalStore(narrator.subscribe, narrator.state)

const shown = (text: string): ScreenReply => ({ text, spoken: false })
const said = (text: string): ScreenReply => ({ text, spoken: true })
const NOTHING_TO_READ = said('There is no lesson to read on this screen.')

function changeSpeed(change: 'slower' | 'faster' | 'normal'): ScreenReply {
  const changed = changeSpeechRate(change)
  if (!changed && change !== 'normal') {
    return said(change === 'slower' ? 'This is the slowest I can speak.' : 'This is the fastest I can speak.')
  }
  const text = change === 'normal' ? 'I will speak at the normal speed.' : `I will speak ${change}.`
  narrator.speedChanged()
  // During a reading the next words show the new speed. Otherwise this sentence does.
  return { text, spoken: !narrator.isActive() }
}

function repeatSentence(): ScreenReply {
  // An answer or a message may have been spoken after the reading stopped.
  const wasReading = repeatableText() === narrator.lastSentence()
  if (wasReading && narrator.repeatSentence()) return shown('Reading the last sentence again.')
  const last = sentencesOf(repeatableText()).at(-1)
  return said(last ?? 'I have not read anything yet.')
}

const hasText = () => narrator.state().total > 0

const COMMANDS: Record<string, () => ScreenReply> = {
  RESUME_READING: () => {
    if (narrator.resume()) return shown('Reading on.')
    if (narrator.state().status === 'listening') {
      narrator.proceed()
      return shown('Reading on.')
    }
    return said(hasText() ? 'Nothing is paused. Say read lesson to start.' : 'Nothing is paused.')
  },
  REPEAT_SENTENCE: repeatSentence,
  READ_PREVIOUS_PARAGRAPH: () => {
    if (!hasText()) return NOTHING_TO_READ
    return narrator.previousParagraph() ? shown('Reading the paragraph before.') : said('This is the first paragraph.')
  },
  SKIP_PARAGRAPH: () => {
    if (!hasText()) return NOTHING_TO_READ
    return narrator.nextParagraph() ? shown('Reading the next paragraph.') : said('This is the last paragraph.')
  },
  SPEAK_SLOWER: () => changeSpeed('slower'),
  SPEAK_FASTER: () => changeSpeed('faster'),
  SPEAK_NORMAL: () => changeSpeed('normal'),
}

/** Carries out a request about reading aloud. Null when the command is about something else. */
export const controlReading = (command: string): ScreenReply | null =>
  Object.hasOwn(COMMANDS, command) ? COMMANDS[command]() : null

/** Requests that belong to a reading. Any other request pauses it. */
export const KEEPS_READING = /^(?:SCROLL_|SHOW_(?!PROGRESS)|SPEAK_|NEXT_SECTION$)/
