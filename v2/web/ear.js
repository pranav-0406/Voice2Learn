// Runs in the audio thread. Sends 64 ms of 16-bit audio at a time.
class Ear extends AudioWorkletProcessor {
  constructor() {
    super()
    this.block = new Int16Array(1024)
    this.filled = 0
  }
  process([input]) {
    for (const sample of input[0] ?? []) {
      this.block[this.filled++] = Math.max(-1, Math.min(1, sample)) * 32767
      if (this.filled === this.block.length) {
        this.port.postMessage(this.block.slice())
        this.filled = 0
      }
    }
    return true
  }
}
registerProcessor('ear', Ear)
