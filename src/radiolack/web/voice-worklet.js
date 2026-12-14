/*
 * The voice's capture, in the browser's audio rendering thread
 * (docs/design/outputs-and-transmit.md, Part 3, The voice's path, step 1):
 * an AudioWorklet processor that gathers the microphone's first channel
 * into blocks of about 20 ms at the device's rate and hands each to
 * voicecapture.js, which resamples it to 12 kHz and sends it. It opens
 * nothing itself: voicecapture.js connects the microphone to it, which it
 * never does while Radiolack does not transmit.
 */

const PROCESSOR_NAME = 'radiolack-voice';
const BLOCK_S = 0.02;

const scope = /** @type {any} */ (globalThis);

class Capture extends scope.AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(Math.max(128, Math.round(scope.sampleRate * BLOCK_S)));
    this.filled = 0;
  }

  /** @param {Float32Array[][]} inputs */
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;
    let read = 0;
    while (read < channel.length) {
      const count = Math.min(channel.length - read, this.block.length - this.filled);
      this.block.set(channel.subarray(read, read + count), this.filled);
      this.filled += count;
      read += count;
      if (this.filled === this.block.length) {
        this.port.postMessage(this.block.slice());
        this.filled = 0;
      }
    }
    return true;
  }
}

scope.registerProcessor(PROCESSOR_NAME, Capture);

export {};      // a module, as AudioWorklet loads it: its names stay its own
