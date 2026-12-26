/**
 * Hands the microphone sound to the page in pieces of 20 ms. It runs beside the page, so a busy
 * page delays the pieces and loses none. Nothing is stored or sent from here.
 */
class MicrophoneFrames extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frame = new Float32Array(Math.round(sampleRate * 0.02))
    this.filled = 0
  }

  process(inputs) {
    // Without a channel the microphone is not delivering anything. The page notices the gap.
    const sound = inputs[0][0]
    if (!sound) return true
    let used = 0
    while (used < sound.length) {
      const part = sound.subarray(used, used + this.frame.length - this.filled)
      this.frame.set(part, this.filled)
      this.filled += part.length
      used += part.length
      if (this.filled === this.frame.length) {
        this.port.postMessage(this.frame, [this.frame.buffer])
        this.frame = new Float32Array(Math.round(sampleRate * 0.02))
        this.filled = 0
      }
    }
    return true
  }
}

registerProcessor('microphone-frames', MicrophoneFrames)
