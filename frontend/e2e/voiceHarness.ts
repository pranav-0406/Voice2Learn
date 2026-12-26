import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, type Page } from '@playwright/test'

/**
 * Drives the real capture code (getUserMedia -> audio worklet -> loudness -> turn listener)
 * with sound that the test plays into a synthetic microphone.
 *
 * Evidence level depends on `transcribe`:
 *  - 'scripted': /voice/transcribe is mocked, everything after it is real.
 *  - 'real': the recorded audio goes to the local Whisper model.
 *
 * Browser speech output is replaced by a recorder, so these tests do not show
 * how the app behaves with a loudspeaker near a physical microphone.
 */

const API = process.env.V2L_E2E_API
const WRITTEN_OPTIONS: string[][] = JSON.parse(
  readFileSync(path.join(import.meta.dirname, 'seeded-choices.json'), 'utf8')
)

interface HarnessWindow {
  __v2l: {
    spoken: string[]
    speechMs: number
    streams: MediaStream[]
    playTone: (ms: number) => Promise<void>
    playWav: (base64: string) => Promise<void>
  }
}

function installBrowserFakes() {
  const audio = new AudioContext()
  const mouth = audio.createGain()

  const play = (node: AudioScheduledSourceNode, ms?: number) =>
    new Promise<void>(resolve => {
      node.connect(mouth)
      node.onended = () => resolve()
      node.start()
      if (ms !== undefined) node.stop(audio.currentTime + ms / 1000)
    })

  const harness: HarnessWindow['__v2l'] = {
    spoken: [],
    speechMs: 60,
    streams: [],
    playTone: async ms => {
      const tone = audio.createOscillator()
      tone.frequency.value = 220
      await play(tone, ms)
    },
    playWav: async base64 => {
      const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0))
      const source = audio.createBufferSource()
      source.buffer = await audio.decodeAudioData(bytes.buffer)
      await play(source)
    },
  }
  ;(window as unknown as HarnessWindow).__v2l = harness

  const openMicrophone = async () => {
    await audio.resume()
    const microphone = audio.createMediaStreamDestination()
    mouth.connect(microphone)
    harness.streams.push(microphone.stream)
    return microphone.stream
  }
  // The browser has no "mediaDevices" on an address without HTTPS.
  if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = openMicrophone

  let timer = 0
  const synthesis = {
    speaking: false,
    getVoices: () => [],
    addEventListener: () => undefined,
    cancel: () => window.clearTimeout(timer),
    speak: (utterance: SpeechSynthesisUtterance) => {
      harness.spoken.push(utterance.text)
      window.setTimeout(() => utterance.onstart?.(new Event('start') as SpeechSynthesisEvent), 0)
      timer = window.setTimeout(
        () => utterance.onend?.(new Event('end') as SpeechSynthesisEvent),
        harness.speechMs
      )
    },
  }
  Object.defineProperty(window, 'speechSynthesis', { value: synthesis })
}

/**
 * The server gives every learner another order of options. Tests about hearing a letter need
 * to know which option it stands for, so the page gets the options in their written order.
 * Tests about the order itself start with `options: 'served'`.
 */
function showWrittenOrder(written: string[][]) {
  const wordsOf = (options: string[]) => JSON.stringify([...options].sort())
  const known = new Map(written.map(options => [wordsOf(options), options]))
  const send = window.fetch
  window.fetch = async (...request) => {
    const response = await send(...request)
    if (!response.ok || !response.url.includes('/api/quiz/next')) return response
    const body = await response.clone().json()
    const options = body.question && known.get(wordsOf(body.question.choices))
    if (!options) return response
    body.question.choices = options
    return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
  }
}

export interface InterpretCall {
  text: string
  context: { active_quiz?: boolean; screen?: string; [key: string]: unknown }
}

export class VoiceLearner {
  readonly interpretCalls: InterpretCall[] = []
  readonly answerPosts: string[] = []
  readonly agentCalls: string[] = []
  readonly heard: string[] = []
  learnerId = ''
  token = ''
  nickname = ''
  private nextTranscript = ''
  private readonly turns = new Map<string, string>()

  constructor(
    readonly page: Page,
    private readonly transcribe: 'scripted' | 'real' = 'scripted',
    private readonly api = API
  ) {}

  /** Puts the synthetic microphone, voice and recogniser in place. Nobody is signed in. */
  private async install(options: 'written' | 'served') {
    const { page } = this
    await page.addInitScript(installBrowserFakes)
    if (options === 'written') await page.context().addInitScript(showWrittenOrder, WRITTEN_OPTIONS)

    page.on('request', request => {
      if (request.method() !== 'POST') return
      const url = request.url()
      if (url.endsWith('/voice/interpret')) this.interpretCalls.push(request.postDataJSON())
      if (url.endsWith('/agent/run')) this.agentCalls.push(request.postDataJSON().prompt)
      if (url.endsWith('/quiz/answer')) this.answerPosts.push(request.postDataJSON().answer)
    })
    page.on('response', async response => {
      if (response.url().endsWith('/voice/transcribe') && response.ok()) {
        this.heard.push((await response.json()).text)
      }
    })
    if (this.transcribe === 'scripted') {
      await page.route('**/api/voice/transcribe', async route =>
        route.fulfill({ json: await this.recognised(this.nextTranscript) }).catch(() => undefined)
      )
      // A scripted recogniser is always ready, also where the real model is not installed.
      const speech = { provider: 'local', state: 'loaded' }
      await page.route('**/api/voice/prepare', route => route.fulfill({ json: speech }))
      await page.route('**/api/health', route => route.fulfill({ json: { speech } }))
    }
  }

  /** Opens the sign-in page for a new synthetic learner and types the nickname and PIN. */
  async fillSignIn(pin = '1234', address = '/') {
    await this.install('written')
    const { student, access_token: token } = await this.register()
    this.learnerId = student.id
    this.token = token
    await this.page.goto(address)
    await this.page.getByLabel('Student Nickname').fill(this.nickname)
    await this.page.getByLabel('4-Digit Secret PIN').fill(pin)
  }

  /** The way a learner starts: the last touch is the sign-in button. */
  async signInWithVoice() {
    await this.fillSignIn()
    await this.page.getByRole('button', { name: 'Sign in and start voice' }).click()
  }

  /**
   * Continues the session of a new synthetic learner and turns the microphone on.
   * `accept` picks a learner by the order of options that the server gives them.
   */
  async start(
    address = '/dashboard',
    { options = 'written', accept }: { options?: 'written' | 'served'; accept?: (shown: string[]) => boolean } = {}
  ) {
    const { page } = this
    await this.install(options)

    let { student, access_token: token } = await this.register()
    for (let tries = 0; accept && !accept(await this.served(student.id, token)); tries++) {
      expect(tries, 'no learner got the order that this test needs').toBeLessThan(60)
      ;({ student, access_token: token } = await this.register())
    }
    this.learnerId = student.id
    this.token = token
    await page.addInitScript(
      ([learner, accessToken]) => {
        localStorage.setItem('v2l-learner', learner)
        localStorage.setItem('voice2learn_auth_token', accessToken)
      },
      [JSON.stringify(student), token]
    )

    await page.goto(address)
    // An open session never starts the microphone by itself.
    await page.getByRole('button', { name: 'Start voice control' }).click()
  }

  /** A recogniser's reply for these words. The server's own rules say whether they are finished. */
  async recognised(text: string) {
    if (!this.turns.has(text)) {
      const response = await this.page.request.get(`${this.api}/api/test/turn`, { params: { text } })
      this.turns.set(text, (await response.json()).turn)
    }
    return { text, turn: this.turns.get(text), metadata: {} }
  }

  private async register() {
    const nickname = `synthetic-${Math.random().toString(36).slice(2, 10)}`
    const response = await this.page.request.post(`${this.api}/api/auth/register`, {
      data: { nickname, pin: '1234', grade_band: '6-7' },
    })
    expect(response.ok()).toBeTruthy()
    this.nickname = nickname
    return response.json()
  }

  /** The options of the first question, in the order the server gives this learner. */
  private async served(learnerId: string, token: string): Promise<string[]> {
    const response = await this.page.request.get(`${this.api}/api/quiz/next`, {
      params: { learner_id: learnerId, subject: 'science' },
      headers: { Authorization: `Bearer ${token}` },
    })
    return (await response.json()).question.choices
  }

  status() {
    return this.page.locator('.voice-status-text')
  }

  /** Waits until the microphone is open and calibrated. */
  async ready() {
    await expect(this.status()).toHaveText(/^Listening/, { timeout: 15_000 })
    // Let the detector hear the room first.
    await this.page.waitForTimeout(300)
  }

  /** Speaks one utterance and waits until the app has interpreted it. */
  async say(transcript: string) {
    await this.recognised(transcript)
    this.nextTranscript = transcript
    await this.ready()
    const interpreted = this.page.waitForResponse('**/api/voice/interpret')
    await this.page.evaluate(() => (window as unknown as HarnessWindow).__v2l.playTone(500))
    await interpreted
    // Give effects and any follow-up request time to run.
    await this.page.waitForTimeout(250)
  }

  async sayWav(base64: string) {
    await this.ready()
    const interpreted = this.page.waitForResponse('**/api/voice/interpret', { timeout: 45_000 })
    await this.page.evaluate(
      wav => (window as unknown as HarnessWindow).__v2l.playWav(wav),
      base64
    )
    await interpreted
    await this.page.waitForTimeout(250)
  }

  /** Plays audio into the microphone without waiting for the app to react. */
  play(base64: string) {
    return this.page.evaluate(
      wav => (window as unknown as HarnessWindow).__v2l.playWav(wav),
      base64
    )
  }

  /** Answers successive transcription requests, each after an optional delay. */
  async transcripts(replies: Array<{ text?: string; delay?: number; status?: number }>) {
    let calls = 0
    // Looked up now, so that no request is still under way when the test ends.
    for (const { text } of replies) if (text !== undefined) await this.recognised(text)
    await this.page.route('**/api/voice/transcribe', async route => {
      const reply = replies[Math.min(calls++, replies.length - 1)]
      if (reply.delay) await new Promise(resolve => setTimeout(resolve, reply.delay))
      // The app cancels a request when the learner speaks again.
      await route
        .fulfill({ status: reply.status ?? 200, json: reply.text === undefined ? {} : await this.recognised(reply.text) })
        .catch(() => undefined)
    })
    return () => calls
  }

  /** Makes a sound without waiting for the app to react. */
  tone(ms = 500) {
    return this.page.evaluate(
      length => (window as unknown as HarnessWindow).__v2l.playTone(length),
      ms
    )
  }

  spoken() {
    return this.page.evaluate(() => (window as unknown as HarnessWindow).__v2l.spoken)
  }

  async setSpeechDuration(ms: number) {
    await this.page.evaluate(value => {
      (window as unknown as HarnessWindow).__v2l.speechMs = value
    }, ms)
  }

  /** How often the page has asked the browser for the microphone. */
  microphoneRequests() {
    return this.page.evaluate(() => (window as unknown as HarnessWindow).__v2l.streams.length)
  }

  liveMicrophones() {
    return this.page.evaluate(
      () =>
        (window as unknown as HarnessWindow).__v2l.streams.filter(stream =>
          stream.getTracks().some(track => track.readyState === 'live')
        ).length
    )
  }

  async progress() {
    const response = await this.page.request.get(`${this.api}/api/progress/${this.learnerId}`, {
      headers: { Authorization: `Bearer ${this.token}` },
    })
    return response.json()
  }

  async attempts(): Promise<number> {
    const { topics } = await this.progress()
    return topics.reduce((sum: number, topic: { attempts: number }) => sum + topic.attempts, 0)
  }

  option(letter: 'A' | 'B' | 'C' | 'D') {
    return this.page.locator(`#quiz-option-${letter}`)
  }
}
