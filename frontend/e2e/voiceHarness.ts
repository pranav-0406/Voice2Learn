import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, type Page } from '@playwright/test'

/**
 * Drives the real capture code (getUserMedia -> MediaRecorder -> RMS detector)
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

  navigator.mediaDevices.getUserMedia = async () => {
    await audio.resume()
    const microphone = audio.createMediaStreamDestination()
    mouth.connect(microphone)
    harness.streams.push(microphone.stream)
    return microphone.stream
  }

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
  private nextTranscript = ''

  constructor(
    readonly page: Page,
    private readonly transcribe: 'scripted' | 'real' = 'scripted',
    private readonly api = API
  ) {}

  /**
   * Creates a synthetic learner through the API, signs in and turns the microphone on.
   * `accept` picks a learner by the order of options that the server gives them.
   */
  async start(
    address = '/dashboard',
    { options = 'written', accept }: { options?: 'written' | 'served'; accept?: (shown: string[]) => boolean } = {}
  ) {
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
      await page.route('**/api/voice/transcribe', route =>
        route.fulfill({ json: { text: this.nextTranscript, metadata: {} } })
      )
    }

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
    // Browsers require one user gesture before the microphone can start.
    await page.getByRole('button', { name: 'Start voice control' }).click()
  }

  private async register() {
    const nickname = `synthetic-${Math.random().toString(36).slice(2, 10)}`
    const response = await this.page.request.post(`${this.api}/api/auth/register`, {
      data: { nickname, pin: '1234', grade_band: '6-7' },
    })
    expect(response.ok()).toBeTruthy()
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
    // Let the detector finish its 200 ms noise-floor sample.
    await this.page.waitForTimeout(300)
  }

  /** Speaks one utterance and waits until the app has interpreted it. */
  async say(transcript: string) {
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
    await this.page.route('**/api/voice/transcribe', async route => {
      const reply = replies[Math.min(calls++, replies.length - 1)]
      if (reply.delay) await new Promise(resolve => setTimeout(resolve, reply.delay))
      // The app cancels a request when the learner speaks again.
      await route
        .fulfill({ status: reply.status ?? 200, json: { text: reply.text, metadata: {} } })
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
