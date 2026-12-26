import type { AnswerResult } from '../types'

/**
 * Turns a spoken quiz response into one of the choices on screen.
 *
 * This works from a list of accepted sentence shapes. A sentence that is not on
 * the list gives null and the app asks again. Listing the ways to say "no" does
 * not work: "anything but Mars", "Mars is wrong" and "I hate Mars" all contain a
 * choice, and there is always one more. A missed shape costs a repeat, while a
 * wrong guess changes the learner's answer.
 *
 * There is no fuzzy matching, and nothing here submits an answer.
 */

const DIGITS: Record<string, number> = {
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
  eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17,
  eighteen: 18, nineteen: 19,
}
const TENS: Record<string, number> = {
  twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90,
}

const SIGN_WORDS: Record<string, string> = {
  '+': 'plus', '−': 'minus', '×': 'times', '÷': 'divided by', '=': 'equals', '≠': 'does not equal',
  '₹': '', '°': '',
}

const LETTERS = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h']
const POSITIONS = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth']

/** The letter beside an option. The card, the voice and the matcher all count the same way. */
export const optionLetter = (index: number) => String.fromCharCode(65 + index)

// Spellings a recogniser produces for a letter. Trusted only right after "option".
const LETTER_SOUNDS: Record<string, string> = {
  ay: 'a', hay: 'a', be: 'b', bee: 'b', see: 'c', sea: 'c', dee: 'd',
}

const FILLERS = /\b(?:um+|uh+|er+|erm|hmm+|ah)\b/g
// A repeated start of "option". Whisper writes "o, o, option" as "OO, option".
const PARTIAL_OPTION = /\bo+p?(?= (?:o+p? )*option\b)/g

/*
 * The accepted sentences, built from small parts:
 *
 *   opening   "okay so", "could you please"
 *   choosing  "I would probably choose", "let's go with"      (who, how, verb)
 *   stating   "I'm sure it is", "the correct answer must be"  (subject, verb)
 *   ending    "is my answer", "please"
 *
 * Every word around the choice must fit one of these parts. "Not", "was", "or" and
 * question words fit none, so a refusal, a report or a question selects nothing.
 */
const HOW = '(?:(?:probably|definitely|maybe|perhaps|just|really|actually|now|still) )*'
const OPENING =
  '(?:(?:yes|yeah|okay|ok|so|well|right|alright|please|then|(?:can|could|will|would) you) )*'
const WHO = "(?:i|we|let's|let us|let me|i'm|i am|i'd|i'll|i've)"
const HELPER = "(?:will|would|want to|would like to|like to|going to|gonna|have to|need to)"
const VERB =
  '(?:choose|pick|select|take|say|want|like|prefer|mark|have|choosing|picking|selecting|taking|saying|' +
  'chose|picked|selected|(?:go|going|went) (?:with|for)|change (?:it|my answer|that) to|change to|' +
  'make (?:it|that)|switch to)'
const CHOOSING = `(?:(?:${WHO} )?${HOW}(?:${HELPER} )*${HOW}${VERB} )`
const SURE = "(?:i think|i believe|i guess|i feel|i'm (?:pretty |quite |very )?sure|i am (?:pretty |quite |very )?sure)"
const SUBJECT =
  '(?:it|that|this|(?:the|my) (?:final |correct |right )*(?:answer|choice|option|one)|answer)'
const STATING = `(?:${SUBJECT}(?:'s| is| must be| should be| will be| would be| has to be) ${HOW}|its )`
const BEFORE = new RegExp(`^${OPENING}${HOW}(?:${SURE} (?:that )?${HOW})?(?:${CHOOSING}|${STATING})?`)
const AFTER =
  /(?: (?:is (?:definitely |probably )?(?:the|my) (?:final |correct |right )*(?:answer|choice|one)|is (?:correct|right)|for me|(?:only )?i want|i think|i guess|please|thank you|thanks))+$/

// Words after which the learner replaces what was said before.
const CORRECTION =
  / (?:sorry|i mean|i meant|actually|wait|rather|oops|(?:i )?changed my mind|§)(?= )/g
const NEGATIVE_WORDS = new Set(['no', 'not', 'non', 'none', 'never', 'nor'])

/** Turns spoken numbers into digits: "twenty five" is 25, "one hundred and fifty" is 150. */
function numbersToDigits(words: string[]): string[] {
  const out: string[] = []
  for (let i = 0; i < words.length; i++) {
    let value = DIGITS[words[i]] ?? TENS[words[i]]
    if (value === undefined) {
      out.push(words[i])
      continue
    }
    const unitAfter = (at: number) => {
      const tens = TENS[words[at]]
      const unit = DIGITS[words[tens === undefined ? at : at + 1]]
      if (tens === undefined) return { value: unit, used: unit === undefined ? 0 : 1 }
      return unit > 0 && unit < 10 ? { value: tens + unit, used: 2 } : { value: tens, used: 1 }
    }
    const first = unitAfter(i)
    value = first.value
    i += first.used - 1
    if (words[i + 1] === 'hundred' && value < 10) {
      value *= 100
      i += 1
      const rest = unitAfter(words[i + 1] === 'and' ? i + 2 : i + 1)
      if (rest.used) {
        value += rest.value
        i += rest.used + (words[i + 1] === 'and' ? 1 : 0)
      }
    }
    out.push(String(value))
  }
  return out
}

export function normalise(text: string): string {
  const words = text
    .toLowerCase()
    .replace(/’/g, "'")
    // "2:3" is spoken "two to three", or "two is to three".
    .replace(/(\d)\s*:\s*(?=\d)/g, '$1 to ')
    // "n + 5" and "n − 5" must stay different, and match how they are spoken.
    .replace(/[+−×÷=≠₹°]/g, sign => ` ${SIGN_WORDS[sign]} `)
    // "1,000" is one number.
    .replace(/(\d),(?=\d{3}\b)/g, '$1')
    .replace(/[^\p{L}\p{N}\p{M}'./%§-]+/gu, ' ')
    // Keep 2.5, 3/4 and -7, but drop punctuation that is not part of a number.
    .replace(/[./-](?!\d)|(?<!\d)[./]/g, ' ')
    // "twenty-five" is one number.
    .replace(/(?<=ty)-(?=[a-z])/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
  return numbersToDigits(words)
    .join(' ')
    .replace(/\bmultiplied by\b/g, 'times')
    // A recogniser often writes "vapor" and "meter". Both sides change, so nothing else does.
    .replace(/\b(vap|col|fav|flav|harb|lab|neighb)our/g, '$1or')
    .replace(/(met|lit|cent|theat|fib)re(s?)\b/g, '$1er$2')
    .replace(/(\d) is to (?=\d)/g, '$1 to ')
    .replace(/\b(\d{1,3}) thousand\b/g, '$1000')
    // Units that a choice shows as a symbol, and may be left out.
    .replace(/(\d) (?:degrees?|rupees?)\b/g, '$1')
    // "3 n" is how a recogniser may write "3n".
    .replace(/(\d) ([nxy])\b/g, '$1$2')
}

/**
 * Joins repeated speech: "the the answer is m- m- mars" becomes "the answer is mars".
 * Numbers are left alone, because "2 2" may mean 22, and so are negative words,
 * because "no" is also the start of "normal".
 */
export function joinRepeats(text: string): string {
  const words: string[] = []
  for (const word of text.split(' ')) {
    const last = words[words.length - 1]
    const isStart =
      last !== undefined && last.length <= 3 && word.startsWith(last) && !NEGATIVE_WORDS.has(last)
    if (last !== undefined && !/\d/.test(last) && (last === word || isStart)) words.pop()
    words.push(word)
    // "option b option b", up to four words long
    for (let size = 2; size <= 4; size++) {
      const end = words.slice(-size)
      const before = words.slice(-2 * size, -size)
      if (end.join(' ') === before.join(' ') && !end.some(part => /\d/.test(part))) {
        words.splice(-size)
        break
      }
    }
  }
  return words.join(' ')
}

function namedLetter(text: string): number | null {
  const match = text.match(/^(?:the )?(?:(?:option|letter) )?(\S+)$/)
  if (!match) return null
  const word = match[1]
  const letter = /\b(?:option|letter) /.test(text) ? (LETTER_SOUNDS[word] ?? word) : word
  const index = LETTERS.indexOf(letter)
  return index === -1 ? null : index
}

/** "the second one", "third option", "the last answer", "the second last one" */
function namedPosition(text: string, count: number): number | null {
  const match = text.match(/^(?:the )?(second last|\w+) (?:1|option|choice|answer)$/)
  if (!match) return null
  const index = match[1].endsWith('last') ? count - (match[1] === 'last' ? 1 : 2) : POSITIONS.indexOf(match[1])
  return index >= 0 && index < count ? index : null
}

const withoutArticle = (text: string) => text.replace(/^(?:the|an?) (?=.)/, '')

/** The choice named by one statement, with no corrections in it. */
function namedChoice(statement: string, options: string[], bare = false): number | null {
  const exact = (text: string) => {
    const matches = options.flatMap((option, index) =>
      [option, withoutArticle(option), joinRepeats(option)].includes(text) ||
      withoutArticle(option) === withoutArticle(text)
        ? [index]
        : []
    )
    return matches.length === 1 ? matches[0] : null
  }
  const name = (text: string): number | null => {
    if (!text) return null
    const byText = exact(text)
    if (byText !== null) return byText
    const byLetter = namedLetter(text)
    if (byLetter !== null) return byLetter < options.length ? byLetter : null
    const byPosition = namedPosition(text, options.length)
    if (byPosition !== null) return byPosition
    // "option B, Venus" is accepted when both parts name the same choice.
    const both = text.match(/^((?:option|letter) \S+) (.+)$/)
    if (!both) return null
    const letter = namedLetter(both[1])
    return letter !== null && letter === exact(both[2]) ? letter : null
  }

  const plain = statement.replace(FILLERS, ' ').replace(/\s+/g, ' ').trim()
  // As spoken first, because a choice may itself repeat a word or start with "it is".
  for (const text of [plain, joinRepeats(plain.replace(PARTIAL_OPTION, '').trim())]) {
    if (bare) return name(text)
    const found =
      name(text) ?? name(text.replace(BEFORE, '')) ?? name(text.replace(BEFORE, '').replace(AFTER, ''))
    if (found !== null) return found
  }
  return null
}

/** The choice in "not B", "it's not B" or "no, not B". */
function refusedChoice(clause: string, options: string[]): number | null {
  const match = normalise(clause).match(/^(?:no )?(?:(?:it is|it's|that's|that is) )?(?:definitely )?not (.+)$/)
  return match ? namedChoice(match[1], options) : null
}

/** Returns the index of the one choice the learner named, or null. */
export function matchQuizChoice(spoken: string, choices: string[]): number | null {
  const options = choices.map(normalise)

  // The whole phrase comes first. A choice may contain "no", such as "It has no mass".
  const text = normalise(spoken)
  const whole = namedChoice(text, options)
  if (whole !== null) {
    // "The answer is B?" is still a question. A bare "B?" is only a rising voice.
    const isBare = namedChoice(text, options, true) !== null
    const isRequest = /^(?:can|could|will|would) you /.test(text)
    return !/\?\s*$/.test(spoken) || isBare || isRequest ? whole : null
  }
  if (/\?\s*$/.test(spoken)) return null

  // "Not B, C" and "not B but C": exactly one choice refused, then a different one named.
  for (const gap of spoken.matchAll(/[,.;:!…]+\s+(?:but\s)?|\sbut\s/gi)) {
    const refused = refusedChoice(spoken.slice(0, gap.index), options)
    const named = namedChoice(normalise(spoken.slice(gap.index + gap[0].length)), options)
    if (refused !== null && named !== null && named !== refused) return named
  }

  // "option B, sorry, D" means D. "No," counts as a correction only when it is set
  // apart by punctuation, because "no option B" can also be a refusal.
  const marked = ` ${normalise(spoken.replace(/\bno\s*[,.!?;:…]+\s/gi, ' § '))} `
  // The unmarked words come first, because a choice may start with "No, because".
  for (const words of [` ${text} `, marked]) {
    const parts = words.split(CORRECTION).map(part => part.trim())
    if (parts.length === 1) continue
    const last = parts[parts.length - 1]
    const corrected = namedChoice(last, options)
    if (corrected !== null) return corrected
    // "Mars, wait, no Venus" replaces Mars. With no answer to replace, as in
    // "wait no Venus", it may be a refusal, so the app has to ask.
    if (last.startsWith('no ') && parts.slice(0, -1).some(part => namedChoice(part, options) !== null)) {
      return namedChoice(last.slice(3), options)
    }
    if (words === marked) return null
  }

  // "option A no option C": without punctuation, both sides must name a choice.
  const sides = marked.trim().split(' no ')
  if (sides.length === 2 && namedChoice(sides[0], options) !== null) {
    return namedChoice(sides[1], options)
  }

  // "Option B. Yes, option B." Every sentence must name the same choice.
  const sentences = spoken.split(/[.;!…]+(?:\s+|$)/).filter(Boolean)
  const named = sentences.map(sentence => namedChoice(normalise(sentence), options))
  return sentences.length > 1 && named.every(index => index === named[0]) ? named[0] : null
}

export type UnclearAnswer = 'question' | 'refusal' | 'several' | 'unknown'

/** Why speech did not select anything. Used only to word the reply, never to act. */
export function whyUnclear(spoken: string, choices: string[]): UnclearAnswer {
  const text = normalise(spoken)
  if (/\?\s*$/.test(spoken) || /^(?:what|why|how|when|where|who|which|is|are|does|do|can|could|should|tell|read|explain)\b/.test(text)) {
    return 'question'
  }
  if (/\b(?:no|not|none|never|neither|nor|wrong|except|without|\w+n't)\b/.test(text)) return 'refusal'
  const mentioned = choices.filter((choice, index) =>
    ` ${text} `.includes(` ${normalise(choice)} `) || new RegExp(`\\b${LETTERS[index]}\\b`).test(text)
  )
  return mentioned.length > 1 ? 'several' : 'unknown'
}

const YES = new Set([
  'yes', 'yeah', 'yep', 'yes please', 'yes submit', 'yes submit it', 'yes submit answer',
  'yes submit my answer', 'yes i am sure', "yes i'm sure", 'confirm', 'yes confirm',
])
const NO = new Set([
  'no', 'nope', 'no thank you', 'no thanks', 'not yet', 'no change it', 'change it', 'change answer',
  'change my answer', 'no change my answer', 'no wait', 'wait no', 'no stop', 'stop', "don't submit", 'do not submit', 'cancel', 'wait', 'go back',
])

/** The reply to "Say yes to submit". Anything else is null and submits nothing. */
export function yesOrNo(spoken: string): boolean | null {
  const text = joinRepeats(normalise(spoken).replace(FILLERS, ' ').replace(/\s+/g, ' ').trim())
  if (YES.has(text)) return true
  return NO.has(text) ? false : null
}

/** A request to leave the quiz, as opposed to an answer that was not understood. */
export function isNavigationRequest(spoken: string): boolean {
  const text = normalise(spoken)
  return /^(?:please )?(?:open|go to|take me to|show|start)\b/.test(text) || /\b(?:unit|chapter) \d+\b/.test(text)
}

/** The result as it is said when the answer comes back, and again for "repeat that". */
export function resultSpeech(result: AnswerResult): string {
  if (result.duplicate_submission) return `You already answered this question. ${recordedAnswer(result)}`
  if (result.correct) return `Correct! You earned ${result.points_awarded} points.`
  return `Not quite. ${result.explanation || result.message || 'Review the lesson and keep practicing!'}`
}

/** For a question that was answered earlier, perhaps in another tab. */
export const recordedAnswer = (result: AnswerResult) =>
  `Your first answer, “${result.recorded_answer}”, ${result.correct ? 'was right' : 'was not right'}. The answer you just gave was not counted, and your points did not change.`

export function questionSpeech(prompt: string, choices: string[]): string {
  const options = choices.map(
    (choice, index) => `Option ${optionLetter(index)}: ${choice.replace(/[.\s]+$/, '')}.`
  )
  return [prompt, ...options].join(' ')
}
