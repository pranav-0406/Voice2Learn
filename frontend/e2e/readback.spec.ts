import { expect, test } from '@playwright/test'
import { Readback } from '../src/voice/readback'

/** When a spoken "yes" may send an answer. No browser is needed. */

test('"yes" counts once after the whole choice was read', () => {
  const readback = new Readback()
  expect(readback.use()).toBe(false)
  readback.begin()('ended')
  expect(readback.use()).toBe(true)
  expect(readback.use()).toBe(false)
})

test('a reading that was cut off does not count', () => {
  const readback = new Readback()
  readback.begin()('interrupted')
  expect(readback.use()).toBe(false)
})

test('something heard during the reading uses it up', () => {
  const readback = new Readback()
  const finished = readback.begin()
  readback.use()
  finished('ended')
  expect(readback.use()).toBe(false)
})

test('the end of an earlier reading does not count for the new one', () => {
  const readback = new Readback()
  const first = readback.begin()
  readback.begin()
  first('ended')
  expect(readback.use()).toBe(false)
})

test('when speech fails twice, the words on the screen count', () => {
  const readback = new Readback()
  readback.begin()('failed')
  expect(readback.use()).toBe(false)
  readback.begin()('failed')
  expect(readback.use()).toBe(true)
})
