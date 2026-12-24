import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import { matchQuizChoice } from '../src/voice/quizAnswer'

/**
 * Every phrase below is tried with every choice of all 77 seeded questions.
 * A false selection changes the answer. A false rejection costs a repeat.
 * They are counted separately because they are not equally bad.
 */

const read = (name: string) => JSON.parse(readFileSync(path.join(import.meta.dirname, name), 'utf8'))
const questions: string[][] = read('seeded-choices.json')

interface Phrases { target: string[]; other: string[]; none: string[] }

// Used while the matcher was written.
const development: Phrases = {
  target: [
    '{T}', '{T}.', 'option {L}', '{L}.', 'I would choose {T}', 'I would choose option {L}',
    'I will go with {T}', 'I would probably choose {L}.', "I'll go with the {O} one.", "I think it's {T}",
    'umm {T}', 'option {L}, {T}', 'the the answer is {T}', 'the answer is definitely {L}',
    'okay so I want {T} please', 'the correct answer is {T}', 'Wait, no, option {L}.',
  ],
  other: [
    'Option {L}, sorry, I meant option {L2}.', 'Not {L}, {L2}.', '{T}, sorry, {T2}', '{T} wait no {T2}',
    'not {T} but {T2}', 'option {L}, no, option {L2}',
  ],
  none: [
    'Wait no option {L}', 'Sorry no option {L}', 'wait no {T}', 'anything except {T}', 'anything but {T}',
    "I don't think {L} is correct.", '{L} is definitely not my answer.', "Wait, no, don't choose {L}.",
    'I was going to say {L} but I changed my mind.', 'Is {L} correct?', 'Can you explain option {L}?',
    'What does option {L} mean?', 'Maybe {L} or {L2}.', 'Read option {L} again.', 'not {T}', '{T} is wrong',
    'is it {T}', '{T} or {T2}',
  ],
}

export function audit(phrases: Phrases) {
  const result = { selections: 0, falseRejections: [] as string[], refusals: 0, falseSelections: [] as string[] }
  for (const choices of questions) {
    choices.forEach((choice, index) => {
      const next = (index + 1) % choices.length
      const startsWithNo = /^no\b/i
      const fill = (phrase: string) =>
        phrase
          .replaceAll('{L2}', 'ABCD'[next]).replaceAll('{T2}', choices[next])
          .replaceAll('{L}', 'ABCD'[index]).replaceAll('{T}', choice)
          .replaceAll('{O}', ['first', 'second', 'third', 'fourth'][index])
      const check = (phrase: string, expected: number | null) => {
        // "Wait no No, because" can only be a repeated "no", so it proves nothing.
        if (/\bno \{T2?\}/.test(phrase) && (startsWithNo.test(choice) || startsWithNo.test(choices[next]))) return
        const spoken = fill(phrase)
        const actual = matchQuizChoice(spoken, choices)
        const note = `${phrase} -> ${JSON.stringify(spoken)} gave ${actual}, expected ${expected}`
        if (expected === null) result.refusals++
        else result.selections++
        if (actual === expected) return
        if (actual === null) result.falseRejections.push(note)
        else result.falseSelections.push(note)
      }
      phrases.target.forEach(phrase => check(phrase, index))
      phrases.other.forEach(phrase => check(phrase, next))
      phrases.none.forEach(phrase => check(phrase, null))
    })
  }
  return result
}

const summary = (r: ReturnType<typeof audit>) =>
  `${r.falseRejections.length} false rejections in ${r.selections} answers, ` +
  `${r.falseSelections.length} false selections in ${r.selections + r.refusals} phrases`

test('development phrases against every seeded choice', () => {
  const result = audit(development)
  console.log(`development: ${summary(result)}`)
  expect(result.falseSelections.slice(0, 10)).toEqual([])
  expect(result.falseRejections.slice(0, 10)).toEqual([])
})

/**
 * Phrases written before the matcher changed, then run once. Those first results are the
 * limits here: they may improve but not get worse. Do not add rules to pass more of these.
 * For a new estimate, write new phrases.
 * The first run also counted 2 false selections that check() now skips: "Actually no" before
 * the two choices that start with "No". They sound the same as choosing that option.
 */
test('holdout phrases do no worse than when they were first run', () => {
  const result = audit(read('answer-holdout.json'))
  console.log(`holdout: ${summary(result)}`)
  expect(result.falseSelections).toEqual([])
  expect(result.falseRejections.length).toBeLessThanOrEqual(908)
})
