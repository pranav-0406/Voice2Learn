/**
 * Moves the screen for spoken requests such as "scroll down" or "show my answer".
 *
 * Nothing here clicks a control or moves keyboard focus. Pages mark what can be asked for with
 * `data-voice-target`, so this module does not know how any page is built. Distances are shares
 * of the area the learner can see, and `scroll-padding` in the styles says how much of the edge
 * is covered by the voice bar and the menu.
 */

import { sentencesOf } from './narration'

export interface ScreenReply {
  text: string
  /** Said aloud when nothing moved, or when the words are the answer. Otherwise only shown. */
  spoken: boolean
}

type Direction = 1 | -1

const NORMAL_STEP = 0.8 // Some of the old text stays in view, so the place is not lost.
const LITTLE_STEP = 0.3
/** Browsers report positions in fractions of a pixel. */
const ROUNDING = 1

const PARAGRAPHS = 'p, li, dd, blockquote'
const SECTIONS = 'h1, h2, h3, section[aria-label]'
const TEXT_BLOCKS = 'h1, h2, h3, h4, p, li, dt, dd, blockquote, button, a, label, td, th, div, section, article'
const NOT_CONTENT = '[aria-hidden="true"], [hidden], [inert], [data-voice-skip], script, style'

const TARGETS: Record<string, { name: string; missing: string }> = {
  question: { name: 'question', missing: 'There is no question on this screen now.' },
  options: { name: 'options', missing: 'There are no options on this screen now.' },
  answer: { name: 'answer', missing: 'You have not chosen an option yet.' },
  explanation: { name: 'explanation', missing: 'The explanation comes after you answer a question.' },
  submit: { name: 'submit button', missing: 'There is no submit button on this screen now.' },
}

let last: { page: string; direction: Direction; shown: Element | null } = { page: '', direction: 1, shown: null }

/** What was done last counts for one page only. */
function memory() {
  const page = window.location.pathname
  if (last.page !== page) last = { page, direction: 1, shown: null }
  return last
}

const page = () => document.scrollingElement ?? document.documentElement

function openDialog(): Element | null {
  const dialogs = [...document.querySelectorAll('[role="dialog"][aria-modal="true"]')]
  return dialogs.filter(dialog => dialog.getClientRects().length > 0).at(-1) ?? null
}

/** What the learner can work with now: the open dialog, or else the page without its menus. */
const activeArea = (): Element => openDialog() ?? document.querySelector('main') ?? document.body

const room = (box: Element, direction: Direction) =>
  direction === 1 ? box.scrollHeight - box.clientHeight - box.scrollTop : box.scrollTop

const scrolls = (box: Element) =>
  box === page() || (/auto|scroll/.test(getComputedStyle(box).overflowY) && box.scrollHeight > box.clientHeight + ROUNDING)

/** The boxes that can scroll, innermost first. The box with keyboard focus comes before the page. */
function scrollBoxes(): Element[] {
  const area = activeArea()
  const boxes: Element[] = []
  const focused = document.activeElement
  if (focused && area.contains(focused)) {
    for (let box: Element | null = focused; box && box !== area; box = box.parentElement) {
      if (scrolls(box)) boxes.push(box)
    }
  }
  if (openDialog()) {
    // The page behind a dialog must stay where it is.
    boxes.push(...[area, ...area.querySelectorAll('*')].filter(box => scrolls(box) && !boxes.includes(box)))
  } else {
    boxes.push(page())
  }
  return boxes
}

const pixels = (value: string) => Number.parseFloat(value) || 0

/** The part of a box that nothing covers, in window coordinates. */
function visiblePart(box: Element) {
  const style = getComputedStyle(box)
  const edges = box === page() ? { top: 0, bottom: window.innerHeight } : box.getBoundingClientRect()
  // The bars at the edges of the page lie behind an open dialog.
  const padded = box !== page() || !openDialog()
  const top = Math.max(0, edges.top) + (padded ? pixels(style.scrollPaddingTop) : 0)
  const bottom = Math.min(window.innerHeight, edges.bottom) - (padded ? pixels(style.scrollPaddingBottom) : 0)
  // With very large text the bars can cover almost everything. A step must still move.
  return bottom - top > box.clientHeight / 4 ? { top, bottom } : { top: edges.top, bottom: edges.bottom }
}

const behavior = (): ScrollBehavior =>
  window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'

/** Where a box is going while a smooth scroll is still running, so "scroll down" twice moves twice. */
const goingTo = new WeakMap<Element, number>()

function moveTo(box: Element, wanted: number) {
  const top = Math.min(Math.max(0, wanted), box.scrollHeight - box.clientHeight)
  const how = behavior()
  // Without `scrollend` the end of a smooth scroll is not known, so nothing is remembered.
  if (how === 'smooth' && 'onscrollend' in window && Math.abs(top - box.scrollTop) > ROUNDING) {
    goingTo.set(box, top)
    const target = box === page() ? document : box
    const forget = () => {
      goingTo.delete(box)
      target.removeEventListener('scrollend', forget)
      window.removeEventListener('wheel', forget)
      window.removeEventListener('touchmove', forget)
    }
    target.addEventListener('scrollend', forget)
    window.addEventListener('wheel', forget, { passive: true })
    window.addEventListener('touchmove', forget, { passive: true })
  }
  box.scrollTo({ top, behavior: how })
}

const edgeReply = (direction: Direction): ScreenReply => {
  const place = openDialog() ? 'box' : 'page'
  return {
    text: scrollBoxes().every(box => room(box, 1) <= ROUNDING && room(box, -1) <= ROUNDING)
      ? `Everything in this ${place} is already on the screen.`
      : `This is the ${direction === 1 ? 'bottom' : 'top'} of the ${place}.`,
    spoken: true,
  }
}

function step(direction: Direction, share: number): ScreenReply {
  memory().direction = direction
  for (const box of scrollBoxes()) {
    const from = goingTo.get(box) ?? box.scrollTop
    const left = direction === 1 ? box.scrollHeight - box.clientHeight - from : from
    if (left <= ROUNDING) continue
    const view = visiblePart(box)
    moveTo(box, from + direction * share * (view.bottom - view.top))
    return { text: direction === 1 ? 'Moved down.' : 'Moved up.', spoken: false }
  }
  return edgeReply(direction)
}

function toEdge(direction: Direction): ScreenReply {
  memory().direction = direction
  const box = scrollBoxes().find(candidate => room(candidate, direction) > ROUNDING)
  if (!box) return edgeReply(direction)
  moveTo(box, direction === 1 ? box.scrollHeight : 0)
  return { text: direction === 1 ? 'Moved to the bottom.' : 'Moved to the top.', spoken: false }
}

/** The boxes around an element, so that "visible" also means not hidden inside a scrolled list. */
function isVisible(element: Element, whole: boolean): boolean {
  const rect = element.getBoundingClientRect()
  if (!rect.height) return false
  for (let box: Element | null = element.parentElement; box; box = box.parentElement) {
    if (!scrolls(box)) continue
    const view = visiblePart(box)
    const inside = whole
      ? rect.top >= view.top - ROUNDING && rect.bottom <= view.bottom + ROUNDING
      : rect.bottom > view.top && rect.top < view.bottom
    if (!inside) return false
  }
  return true
}

function show(element: Element, atTop = false) {
  if (atTop || !isVisible(element, true)) {
    const view = visiblePart(page())
    const fits = element.getBoundingClientRect().height <= view.bottom - view.top
    element.scrollIntoView({ block: fits && !atTop ? 'center' : 'start', inline: 'nearest', behavior: behavior() })
  }
  memory().shown = element
  // The styles draw a short outline. It is removed when the drawing ends.
  element.removeAttribute('data-voice-shown')
  requestAnimationFrame(() => element.setAttribute('data-voice-shown', ''))
  element.addEventListener('animationend', () => element.removeAttribute('data-voice-shown'), { once: true })
}

const contentIn = (area: Element, selector: string) =>
  [...area.querySelectorAll(selector)].filter(
    element =>
      element.getClientRects().length > 0 && !element.closest(NOT_CONTENT) && (element.textContent ?? '').trim() !== ''
  )

/** The next or previous paragraph or section, counted from the one shown last if it is still in view. */
function neighbour(items: Element[], direction: Direction): Element | undefined {
  const { shown } = memory()
  const at = shown && isVisible(shown, false) ? items.indexOf(shown) : -1
  if (at >= 0) return items[at + direction]
  const view = visiblePart(page())
  return direction === 1
    ? items.find(item => item.getBoundingClientRect().bottom > view.bottom + ROUNDING)
    : items.filter(item => item.getBoundingClientRect().top < view.top - ROUNDING).at(-1)
}

function showNeighbour(kind: 'paragraph' | 'section', direction: Direction): ScreenReply {
  const area = activeArea()
  let items = contentIn(area, kind === 'paragraph' ? PARAGRAPHS : SECTIONS)
  // A menu is not a part of the text.
  items = items.filter(item => !item.closest('nav'))
  // A list item that holds a paragraph, or a named section that has a heading, is counted once.
  items = items.filter(item => !items.some(other => other !== item && item.contains(other)))
  const next = neighbour(items, direction)
  if (!next) {
    return {
      text: direction === 1 ? `There is no ${kind} after this one.` : `There is no ${kind} before this one.`,
      spoken: true,
    }
  }
  show(next, true)
  return { text: `This is the ${direction === 1 ? 'next' : 'previous'} ${kind}.`, spoken: false }
}

function showTarget(target: string): ScreenReply {
  const { name, missing } = TARGETS[target]
  const element = activeArea().querySelector<HTMLElement>(`[data-voice-target~="${target}"]`)
  if (!element) return { text: missing, spoken: true }

  if (target === 'options') {
    const partly = [...element.children].filter(option => !isVisible(option, true))
    const view = visiblePart(page())
    // Asked again, the next ones are shown. With large text one option can fill the screen.
    const hidden = partly.find(option => option.getBoundingClientRect().top > view.top + ROUNDING) ?? partly[0]
    if (!hidden) {
      show(element)
      return { text: 'All the options are on the screen.', spoken: true }
    }
    const fits = element.getBoundingClientRect().height <= view.bottom - view.top
    show(fits ? element : hidden, !fits)
    return { text: 'Here are the options.', spoken: false }
  }

  show(element)
  // The page can add words, for example which option was chosen.
  if (element.dataset.voiceSays) return { text: element.dataset.voiceSays, spoken: true }
  return { text: `Here is the ${name}.${target === 'submit' ? ' I did not press it.' : ''}`, spoken: false }
}

const COMMANDS: Record<string, () => ScreenReply> = {
  SCROLL_DOWN: () => step(1, NORMAL_STEP),
  SCROLL_UP: () => step(-1, NORMAL_STEP),
  SCROLL_DOWN_LITTLE: () => step(1, LITTLE_STEP),
  SCROLL_UP_LITTLE: () => step(-1, LITTLE_STEP),
  SCROLL_MORE: () => step(memory().direction, NORMAL_STEP),
  SCROLL_TOP: () => toEdge(-1),
  SCROLL_BOTTOM: () => toEdge(1),
  SHOW_NEXT_PARAGRAPH: () => showNeighbour('paragraph', 1),
  NEXT_SECTION: () => showNeighbour('section', 1),
  SHOW_PREVIOUS_SECTION: () => showNeighbour('section', -1),
  SHOW_QUESTION: () => showTarget('question'),
  SHOW_OPTIONS: () => showTarget('options'),
  SHOW_ANSWER: () => showTarget('answer'),
  SHOW_EXPLANATION: () => showTarget('explanation'),
  SHOW_SUBMIT: () => showTarget('submit'),
}

const stillLoading = () => {
  const busy = activeArea().querySelector('[aria-busy="true"]')
  return busy !== null && busy.getClientRects().length > 0
}

/** Carries out a request about the screen. Null when the command is about something else. */
export function moveScreen(command: string): ScreenReply | null {
  const run = Object.hasOwn(COMMANDS, command) ? COMMANDS[command] : null
  if (!run) return null
  if (/^(?:SHOW_|NEXT_SECTION|SCROLL_BOTTOM)/.test(command) && stillLoading()) {
    return { text: 'This page is still loading. Please ask again in a moment.', spoken: true }
  }
  return run()
}

/** The sentences of a text of which at least half can be seen, or which fill the screen. */
function visibleSentences(node: Node, view: { top: number; bottom: number }): string {
  const range = document.createRange()
  let from = 0
  return sentencesOf(node.textContent ?? '')
    .filter(sentence => {
      const start = node.textContent?.indexOf(sentence, from) ?? 0
      from = start + sentence.length
      range.setStart(node, start)
      range.setEnd(node, from)
      const rect = range.getBoundingClientRect()
      const seen = Math.min(rect.bottom, view.bottom) - Math.max(rect.top, view.top)
      return seen > 0 && seen >= Math.min(rect.height, view.bottom - view.top) / 2
    })
    .join(' ')
}

/** The words that can be seen now, in reading order. Text under the bars and in menus is left out. */
export function visibleText(): string {
  const area = activeArea()
  const view = visiblePart(page())
  const walker = document.createTreeWalker(area, NodeFilter.SHOW_TEXT)
  const parts: Array<{ block: Element; text: string }> = []
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const parent = node.parentElement
    if (!node.textContent?.trim() || !parent || parent.closest(NOT_CONTENT) || !isVisible(parent, false)) continue
    const text = visibleSentences(node, view)
    if (!text) continue
    const block = parent.closest('[data-voice-label]') ?? parent.closest(TEXT_BLOCKS) ?? parent
    const before = parts.at(-1)
    if (before?.block === block) before.text += ` ${text}`
    else {
      const label = block.getAttribute('data-voice-label')
      parts.push({ block, text: label ? `${label}: ${text}` : text })
    }
  }
  return parts.map(({ text }) => (/[.!?:]$/.test(text) ? text : `${text}.`)).join(' ')
}
