// Pass each full 32 ms detector window to the page without copying the samples.
class Ear extends AudioWorkletProcessor {
  constructor() {
    super()
    this.block = new Int16Array(512)
    this.filled = 0
  }
  process([input]) {
    for (const sample of input[0] ?? []) {
      this.block[this.filled++] = Math.max(-1, Math.min(1, sample)) * 32767
      if (this.filled === this.block.length) {
        this.port.postMessage(this.block, [this.block.buffer])
        this.block = new Int16Array(512)
        this.filled = 0
      }
    }
    return true
  }
}
registerProcessor('ear', Ear)
