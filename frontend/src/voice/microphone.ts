import { FRAME_MS } from './level'

/** Whisper works at this rate. Anything higher only makes the upload larger. */
const SPEECH_RATE = 16_000
/** No sound at all for this long, not even silence, means that the microphone has stopped. */
const LOST_AFTER_MS = 3000

/** The last part of the sound, in memory only. Older sound is overwritten and never stored. */
export class RecentSound {
  private readonly samples: Float32Array
  private written = 0

  constructor(readonly rate: number, keepMs: number) {
    this.samples = new Float32Array(Math.ceil((rate * keepMs) / 1000))
  }

  add(frame: Float32Array) {
    const at = this.written % this.samples.length
    const fits = Math.min(frame.length, this.samples.length - at)
    this.samples.set(frame.subarray(0, fits), at)
    this.samples.set(frame.subarray(fits), 0)
    this.written += frame.length
  }

  /** The sound from one moment to the end, or as much of it as is still kept. */
  since(fromMs: number): Float32Array {
    const oldest = Math.max(0, this.written - this.samples.length)
    const from = Math.min(this.written, Math.max(oldest, Math.round((fromMs * this.rate) / 1000)))
    const out = new Float32Array(this.written - from)
    const at = from % this.samples.length
    const first = this.samples.subarray(at, at + out.length)
    out.set(first)
    out.set(this.samples.subarray(0, out.length - first.length), first.length)
    return out
  }
}

export function loudness(frame: Float32Array): number {
  let sum = 0
  for (const sample of frame) sum += sample * sample
  return Math.sqrt(sum / frame.length)
}

/** A WAV file with one channel of 16-bit samples. Every browser can make it, unlike WebM. */
export function wavFile(samples: Float32Array, rate: number): Blob {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2))
  const text = (at: number, value: string) => [...value].forEach((char, i) => view.setUint8(at + i, char.charCodeAt(0)))
  text(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  text(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, rate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  text(36, 'data')
  view.setUint32(40, samples.length * 2, true)
  samples.forEach((sample, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sample)) * 0x7fff, true))
  return new Blob([view.buffer], { type: 'audio/wav' })
}

async function atSpeechRate(samples: Float32Array, rate: number): Promise<Float32Array> {
  if (rate <= SPEECH_RATE) return samples
  const converter = new OfflineAudioContext(1, Math.ceil((samples.length * SPEECH_RATE) / rate), SPEECH_RATE)
  const buffer = converter.createBuffer(1, samples.length, rate)
  buffer.getChannelData(0).set(samples)
  const source = converter.createBufferSource()
  source.buffer = buffer
  source.connect(converter.destination)
  source.start()
  return (await converter.startRendering()).getChannelData(0)
}

export const canRecord = () =>
  typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof AudioWorkletNode !== 'undefined'

export interface Microphone {
  /** The sound since a moment, as a file for the speech service. */
  clip(fromMs: number): Promise<Blob>
  close(): void
}

/**
 * Opens the microphone and reports the loudness of every 20 ms. Times count from the opening,
 * in sound and not on the clock, so a busy page never looks like a pause.
 */
export async function openMicrophone(
  keepMs: number,
  onFrame: (now: number, level: number) => void,
  onLost: () => void
): Promise<Microphone> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  })
  const context = new AudioContext()
  let open = true
  let heardAt = performance.now()
  let watch = 0
  const close = () => {
    open = false
    window.clearInterval(watch)
    stream.getTracks().forEach(track => track.stop())
    if (context.state !== 'closed') void context.close()
  }
  const lost = () => {
    if (!open) return
    close()
    onLost()
  }
  try {
    await context.audioWorklet.addModule(`${import.meta.env.BASE_URL}microphone-worklet.js`)
    const frames = new AudioWorkletNode(context, 'microphone-frames', { numberOfOutputs: 0, channelCount: 1, channelCountMode: 'explicit' })
    const recent = new RecentSound(context.sampleRate, keepMs)
    let now = 0
    frames.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
      if (!open) return
      heardAt = performance.now()
      now += FRAME_MS
      recent.add(data)
      onFrame(now, loudness(data))
    }
    context.createMediaStreamSource(stream).connect(frames)
    await context.resume()
    stream.getAudioTracks()[0]?.addEventListener('ended', lost)
    watch = window.setInterval(() => {
      if (performance.now() - heardAt > LOST_AFTER_MS) lost()
    }, 1000)
    return {
      clip: async fromMs => wavFile(await atSpeechRate(recent.since(fromMs), recent.rate), Math.min(recent.rate, SPEECH_RATE)),
      close,
    }
  } catch (cause) {
    close()
    throw cause
  }
}
