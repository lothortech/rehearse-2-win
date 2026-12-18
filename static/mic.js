// The context runs at 16 kHz. Batch 50 ms per message, with no speaker output.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(800);
    this.i = 0;
  }
  process(inputs) {
    for (const v of inputs[0]?.[0] || []) {
      this.block[this.i++] = Math.max(-32768, Math.min(32767, v * 32768));
      if (this.i === this.block.length) {
        this.port.postMessage(this.block);
        this.i = 0;
      }
    }
    return true;
  }
}
registerProcessor("capture", Capture);
