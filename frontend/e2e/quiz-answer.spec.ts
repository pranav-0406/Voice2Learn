import { expect, test } from '@playwright/test'
import { isNavigationRequest, matchQuizChoice, questionSpeech, whyUnclear, yesOrNo } from '../src/voice/quizAnswer'

const GAS = ['Its particles spread out', 'It has a fixed shape', 'It has no mass']
const STATES = ['Solid', 'Liquid', 'Gas', 'Solid and liquid']
const NUMBERS = ['2.5', '25', '3/4', '12']
const PLANETS = ['Mars', 'Venus', 'Earth', 'The Moon']
const SHORT_NUMBERS = ['2', '22', '3', '4']

const cases: Array<[spoken: string, choices: string[], expected: number | null]> = [
  // Letters, including how a recogniser writes them
  ['option B', STATES, 1],
  ['B.', STATES, 1],
  ['The answer is C.', STATES, 2],
  ['option be', STATES, 1],
  ['option see', STATES, 2],
  ['um, option D please', STATES, 3],
  ['option D', GAS, null],
  // Repetition and self-correction
  ['o-option b-b-B', STATES, 1],
  ['OO, option B, B, B', STATES, 1],
  ['option B ... sorry D', STATES, 3],
  ['option A, no, option C', STATES, 2],
  ['solid, I mean liquid', STATES, 1],
  ['option B or option C', STATES, null],
  // Choice text, including choices that contain a negative
  ['Liquid.', STATES, 1],
  ["I think it's liquid", STATES, 1],
  ['solid and liquid', STATES, 3],
  ['it has no mass', GAS, 2],
  ['I think it has no mass', GAS, 2],
  // Refusals and unclear speech never select anything
  ['not option B', STATES, null],
  ["don't submit my answer", STATES, null],
  ['no', STATES, null],
  ['maybe', STATES, null],
  ['', STATES, null],
  ['no option B', STATES, null],
  // "No" after a pause word may refuse or correct. Without an earlier answer, ask.
  ['Wait no option B', STATES, null],
  ['Sorry no option B', STATES, null],
  ['oh wait no liquid', STATES, null],
  ['sorry, no Mars', PLANETS, null],
  ['Wait, no, option B.', STATES, 1],
  ['option A wait no option B', STATES, 1],
  ["Wait, no, don't choose B.", STATES, null],
  ['I was going to say B but I changed my mind.', STATES, null],
  ['B, I changed my mind, C', STATES, 2],
  ['Option B, sorry, I meant option C.', STATES, 2],
  ['Not B, C.', STATES, 2],
  ['not Mars but Venus', PLANETS, 1],
  ["It's not Mars, it's Venus.", PLANETS, 1],
  ['Not B, C or D.', STATES, null],
  ['Not B, B.', STATES, null],
  // Sentences around a choice
  ['I would choose option B', STATES, 1],
  ['I will go with option B', STATES, 1],
  ['I would probably choose B.', STATES, 1],
  ["I'll go with the second one.", STATES, 1],
  ['the last option', GAS, 2],
  ['the fourth one', GAS, null],
  ["I'm sure it must be liquid", STATES, 1],
  ['can you choose option B please', STATES, 1],
  ['Option B. Yes, option B.', STATES, 1],
  ['Option B. Option C.', STATES, null],
  ['Option B. No.', STATES, null],
  // Questions and requests
  ['Is B correct?', STATES, null],
  ['The answer is B?', STATES, null],
  ['Did I mean B?', STATES, null],
  ['B?', STATES, 1],
  ['Can you explain option B?', STATES, null],
  ['What does option B mean?', STATES, null],
  ['Read option B again.', STATES, null],
  // Several, or none
  ['Maybe B or C.', STATES, null],
  ['None of those.', STATES, null],
  ["I don't think B is correct.", STATES, null],
  ['B is definitely not my answer.', STATES, null],
  // Unfinished
  ['I would choose', STATES, null],
  ["I'll go with the", STATES, null],
  // A correction, in the forms a recogniser writes it
  ['No, option C.', STATES, 2],
  ['No. Liquid.', STATES, 1],
  ['option A no option C', STATES, 2],
  ['Mars wait no, Venus', PLANETS, 1],
  ['Mars wait no Venus', PLANETS, 1],
  ['anything except Mars, sorry, Venus', PLANETS, 1],
  ['Mars, sorry, not Venus', PLANETS, null],
  ['option B, sorry', STATES, null],
  // Repeated sounds, words and phrases
  ['M-M-Mars', PLANETS, 0],
  ['Ma, Mars', PLANETS, 0],
  ['the the answer is is Venus', PLANETS, 1],
  ['option B option B', STATES, 1],
  ['no normal', ['Normal', 'Tall'], null],
  // Everyday ways to state a choice
  ['the moon', PLANETS, 3],
  ['Moon', PLANETS, 3],
  ['Venus is the answer', PLANETS, 1],
  ['Maybe Venus', PLANETS, 1],
  ['Option B, Venus.', PLANETS, 1],
  ['Option B, Mars.', PLANETS, null],
  ['change my answer to option C', STATES, 2],
  // Numbers are matched exactly
  ['25', NUMBERS, 1],
  ['2.5', NUMBERS, 0],
  ['three', SHORT_NUMBERS, 2],
  ['2 2', SHORT_NUMBERS, null],
  ['22', SHORT_NUMBERS, 1],
  ['twelve', NUMBERS, 3],
  ['n minus five', ['5n', 'n − 5', 'n + 5', '5 ÷ n'], 1],
  ['twenty five', NUMBERS, 1],
  ['two point five', NUMBERS, null],
  ['I will go with ninety degrees', ['45°', '90°', '180°', '360°'], 1],
  ['one hundred and eighty degrees', ['45°', '90°', '180°', '360°'], 2],
  ['three hundred and sixty', ['45°', '90°', '180°', '360°'], 3],
  ['one hundred and fifty rupees', ['₹120', '₹150', '₹180', '₹100'], 1],
  ['two to three', ['6:9', '2:3', '4:6', '3:2'], 1],
  ['two is to three', ['6:9', '2:3', '4:6', '3:2'], 1],
  ['ten thousand', ['10', '100', '1000', '10000'], 3],
  ['1,000', ['10', '100', '1000', '10000'], 2],
  ['three n plus one', ['4n', '3n + 1', '4n − 1', 'n + 4'], 1],
  ['ten million', ['1 million', '10 million', '1 billion', '100 thousand'], 1],
  ['one hundred thousand', ['1 million', '10 million', '1 billion', '100 thousand'], 3],
  ['n + 5', ['5n', 'n − 5', 'n + 5', '5 ÷ n'], 2],
]

for (const [spoken, choices, expected] of cases) {
  test(`"${spoken}" against [${choices.join(', ')}]`, () => {
    expect(matchQuizChoice(spoken, choices)).toBe(expected)
  })
}

// Each of these contains a choice and does not choose it.
for (const spoken of [
  'anything except Mars', 'anything but Mars', 'all but Mars', 'everything except Mars', 'other than Mars',
  'not Mars', "it isn't Mars", "it's not Mars", 'never Mars', 'without Mars', 'avoid Mars', 'rule out Mars',
  'Mars is wrong', 'Mars is not the answer', 'Mars, no', 'I hate Mars', 'is it Mars', 'what about Mars',
  'instead of Mars', 'my friend said Mars', "I don't think it's Mars", 'Mars or Venus', 'Mars and Venus',
  'neither Mars nor Venus', 'not Mars, not Venus', 'not Mars Venus', 'anything except option A', 'anything but A', 'not A',
  'there is no option A', "I can't choose option A", 'option A is wrong', 'A or B', 'unless Mars',
]) {
  test(`"${spoken}" selects nothing`, () => {
    expect(matchQuizChoice(spoken, PLANETS)).toBeNull()
  })
}

test('the reply can say why nothing was selected', () => {
  expect(whyUnclear('Is B correct?', STATES)).toBe('question')
  expect(whyUnclear('Read option B again.', STATES)).toBe('question')
  expect(whyUnclear("I don't think B is correct.", STATES)).toBe('refusal')
  expect(whyUnclear('None of those.', STATES)).toBe('refusal')
  expect(whyUnclear('Maybe B or C.', STATES)).toBe('several')
  expect(whyUnclear('the bus is here', STATES)).toBe('unknown')
})

test('only a clear yes confirms', () => {
  for (const text of ['Yes.', 'yes, submit', 'Y-yes', 'yes yes', 'um, yes', 'Confirm.']) {
    expect(yesOrNo(text), text).toBe(true)
  }
  for (const text of ['No.', 'no no', "don't submit", 'change my answer', 'not yet']) {
    expect(yesOrNo(text), text).toBe(false)
  }
  for (const text of ['submit', 'okay', 'yes or no', 'yesterday', 'yes but wait', 'she said yes', 'no yes', '']) {
    expect(yesOrNo(text), text).toBeNull()
  }
})

test('navigation requests are separated from unclear answers', () => {
  expect(isNavigationRequest('Open mathematics.')).toBe(true)
  expect(isNavigationRequest('opening of a leaf')).toBe(false)
  expect(isNavigationRequest('the starting point')).toBe(false)
})

test('a question is read with every option in order', () => {
  expect(questionSpeech('Which is a gas?', ['Ice.', 'Steam'])).toBe(
    'Which is a gas? Option A: Ice. Option B: Steam.'
  )
})
