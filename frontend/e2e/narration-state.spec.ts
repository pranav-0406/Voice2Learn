import { expect, test } from '@playwright/test'
import { createNarrator, isOwnSpeech, sentencesOf, type SpeechOutcome } from '../src/voice/narration'

/** A speech engine that the test drives by hand, so late and repeated callbacks can be tried. */
function setup({ listens = false, available = true } = {}) {
  const spoken: Array<{ text: string; slower: boolean; onStart: () => void; onEnd: (o: SpeechOutcome) => void }> = []
  let stops = 0
  const engine = {
    available,
    speak(text: string, options: { slower: boolean; onStart: () => void; onEnd: (o: SpeechOutcome) => void }) {
      if (!engine.available) return false
      spoken.push({ text, ...options })
      return true
    },
    stop: () => void (stops += 1),
  }
  const narrator = createNarrator(engine)
  narrator.setPausesToListen(listens)
  const close = narrator.open({ title: 'Matter', paragraphs: ['A one. A two.', 'B one.', 'C one. C two.'] })
  const finish = (outcome: SpeechOutcome = 'ended') => {
    const current = spoken.at(-1)!
    current.onStart()
    current.onEnd(outcome)
  }
  return { narrator, engine, spoken, finish, close, texts: () => spoken.map(s => s.text), stops: () => stops, status: () => narrator.state().status }
}

test('reads every sentence once, in order', () => {
  const { narrator, finish, texts, status } = setup()
  narrator.start()
  expect(status()).toBe('preparing')
  for (let i = 0; i < 5; i++) finish()
  expect(texts()).toEqual(['A one.', 'A two.', 'B one.', 'C one.', 'C two.'])
  expect(status()).toBe('finished')
})

test('with voice control on it waits after each paragraph', () => {
  const { narrator, finish, texts, status } = setup({ listens: true })
  narrator.start()
  finish()
  finish()
  expect(status()).toBe('listening')
  expect(texts()).toHaveLength(2)
  narrator.proceed()
  narrator.proceed()
  expect(texts()).toEqual(['A one.', 'A two.', 'B one.'])
  finish()
  narrator.setPausesToListen(false)
  expect(texts().at(-1)).toBe('C one.')
})

test('pause keeps the sentence, and pausing or resuming twice changes nothing', () => {
  const { narrator, finish, spoken, texts, stops, status } = setup()
  narrator.start()
  finish()
  spoken.at(-1)!.onStart()
  expect(narrator.pause()).toBe(true)
  expect(narrator.pause()).toBe(false)
  expect(stops()).toBe(1)
  expect(status()).toBe('paused')
  expect(narrator.resume()).toBe(true)
  expect(narrator.resume()).toBe(false)
  expect(texts()).toEqual(['A one.', 'A two.', 'A two.'])
})

test('a late callback from an earlier sentence is ignored', () => {
  const { narrator, spoken, texts, status } = setup()
  narrator.start()
  const first = spoken[0]
  narrator.nextParagraph()
  first.onStart()
  first.onEnd('ended')
  first.onEnd('failed')
  expect(texts()).toEqual(['A one.', 'B one.'])
  expect(status()).toBe('preparing')
  narrator.stop()
  spoken.at(-1)!.onEnd('ended')
  expect(status()).toBe('idle')
  expect(texts()).toHaveLength(2)
})

test('something else speaking pauses, and a speech error can be retried', () => {
  const { narrator, engine, finish, texts, status } = setup()
  narrator.start()
  finish('interrupted')
  expect(status()).toBe('paused')
  narrator.resume()
  finish('failed')
  expect(status()).toBe('failed')
  engine.available = false
  narrator.resume()
  expect(status()).toBe('failed')
  engine.available = true
  narrator.resume()
  expect(status()).toBe('preparing')
  expect(texts().every(text => text === 'A one.')).toBe(true)
})

test('moving between paragraphs stops at both ends', () => {
  const { narrator, finish, texts } = setup({ listens: true })
  narrator.start()
  expect(narrator.previousParagraph()).toBe(false)
  narrator.nextParagraph()
  finish() // The gap after B.
  narrator.repeatSentence()
  expect(texts().at(-1)).toBe('B one.')
  finish()
  narrator.nextParagraph()
  expect(texts().at(-1)).toBe('C one.')
  expect(narrator.nextParagraph()).toBe(false)
  narrator.previousParagraph()
  expect(texts().at(-1)).toBe('B one.')
})

test('repeating a point before a reading reads that point only', () => {
  const { narrator, finish, texts, status } = setup()
  narrator.repeatParagraph()
  finish()
  expect(texts()).toEqual(['B one.'])
  expect(status()).toBe('finished')
  narrator.explainAgain()
  expect(texts().at(-1)).toBe('B one.')
})

test('explaining again is slower, and the next reading is not', () => {
  const { narrator, spoken } = setup()
  narrator.explainAgain()
  expect(spoken.at(-1)!.slower).toBe(true)
  narrator.start()
  expect(spoken.at(-1)!.slower).toBe(false)
})

test('a new speed says the sentence again only while it is being said', () => {
  const { narrator, texts } = setup()
  narrator.speedChanged()
  expect(texts()).toHaveLength(0)
  narrator.start()
  narrator.speedChanged()
  expect(texts()).toEqual(['A one.', 'A one.'])
  narrator.pause()
  narrator.speedChanged()
  expect(texts()).toHaveLength(2)
})

test('closing a page clears its text, but not the text of the next page', () => {
  const { narrator, close } = setup()
  narrator.start()
  const closeNext = narrator.open({ title: 'Next', paragraphs: ['N one.'] })
  close()
  expect(narrator.state()).toMatchObject({ status: 'idle', title: 'Next', total: 1 })
  closeNext()
  expect(narrator.start()).toBe(false)
  expect(narrator.repeatParagraph()).toBe(false)
  expect(narrator.repeatSentence()).toBe(false)
  expect(narrator.resume()).toBe(false)
})

test('random commands and callbacks never break the reading', () => {
  let seed = 20261225
  const random = (below: number) => {
    seed = (seed * 1103515245 + 12345) % 2147483648
    return Math.floor((seed / 2147483648) * below)
  }
  for (let round = 0; round < 300; round++) {
    const { narrator, engine, spoken, status } = setup({ listens: round % 2 === 0 })
    const actions = [
      narrator.start, narrator.pause, narrator.resume, narrator.stop, narrator.proceed, narrator.nextParagraph,
      narrator.previousParagraph, narrator.repeatParagraph, narrator.repeatSentence, narrator.explainAgain,
      narrator.speedChanged, () => (engine.available = random(5) > 0),
      () => narrator.setPausesToListen(random(2) > 0),
    ]
    for (let step = 0; step < 60; step++) {
      if (random(2) && spoken.length) {
        const which = spoken[random(spoken.length)]
        if (random(2)) which.onStart()
        else which.onEnd((['ended', 'failed', 'interrupted'] as const)[random(3)])
      } else actions[random(actions.length)]()
      const { paragraph, sentence, total } = narrator.state()
      expect(paragraph).toBeGreaterThanOrEqual(0)
      expect(paragraph).toBeLessThan(total)
      expect(sentence).toBeLessThan(2)
      // Sound can only be expected from the newest request.
      if (status() === 'speaking') expect(spoken.length).toBeGreaterThan(0)
    }
    // From wherever it is, stop is silent and start works.
    narrator.stop()
    const count = spoken.length
    spoken.forEach(s => s.onEnd('ended'))
    expect(spoken).toHaveLength(count)
    engine.available = true
    narrator.start()
    expect(spoken.at(-1)!.text).toBe('A one.')
  }
})

test('the end of the app\'s own sentence is not taken as a request', () => {
  const said = 'Matter is anything that has mass and takes up space.'
  expect(isOwnSpeech('has mass and takes up space', said)).toBe(true)
  expect(isOwnSpeech('takes up space', said)).toBe(false)
  expect(isOwnSpeech('stop', 'Say stop.')).toBe(false)
  expect(isOwnSpeech('please go to the next idea', said)).toBe(false)
  expect(sentencesOf('It is 3.5 cm long. Is it? Yes!')).toEqual(['It is 3.5 cm long.', 'Is it?', 'Yes!'])
})

test('explaining a part during a reading keeps the place, and only that part is slow', () => {
  const { narrator, finish, spoken } = setup()
  narrator.start()
  finish()
  finish()
  narrator.explainAgain()
  expect(spoken.at(-1)).toMatchObject({ text: 'B one.', slower: true })
  finish()
  expect(spoken.at(-1)).toMatchObject({ text: 'C one.', slower: false })
})
