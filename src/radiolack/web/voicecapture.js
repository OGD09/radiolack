// @ts-check
/**
 * The voice's capture (docs/design/outputs-and-transmit.md, Part 3, The
 * voice's path, step 1, and The voice's safeguards, 1): the microphone of
 * the page that presses TX, audio alone, never video, opened at TX's press
 * and closed at its release; voice-worklet.js gathers it into blocks of
 * 20 ms, which `Downsampler` brings to 12 kHz, mono, and `voiceFrame`
 * writes as the stream's binary message of kind 4.
 *
 * The only module of the interface that names the browser's microphone
 * call. `VoiceCapture.start`'s first statement returns while the hello's
 * `transmit` is false, which it always is so far: the page never asks for
 * the microphone while Radiolack does not transmit. Its tests run it on a
 * stand-in for the browser's media devices, never a real microphone.
 */

export const VOICE_KIND = 4;            // the binary message's kind (docs/design/protocol.md)
export const VOICE_VERSION = 1;
export const VOICE_RATE_HZ = 12000;
export const HEADER_BYTES = 8;
export const REFUSED = 'Radiolack does not transmit';
const CUTOFF_HZ = 5000;                 // the voice's band ends at 3 kHz; nothing from 6 kHz folds back
const TAPS_PER_SIDE = 32;               // of the input's samples at 48 kHz, more at higher rates
const WORKLET_URL = 'voice-worklet.js';
const PROCESSOR_NAME = 'radiolack-voice';

/**
 * The stream's binary message of the voice's audio: kind, version, a
 * reserved word, the first sample's position at 12 kHz, then the samples
 * as 16-bit integers, full scale 32767, little-endian.
 * @param {Float32Array | number[]} samples  at 12 kHz, within ±1
 * @param {number} position  wrapping at 2^32
 * @returns {ArrayBuffer}
 */
export function voiceFrame(samples, position) {
  const buffer = new ArrayBuffer(HEADER_BYTES + 2 * samples.length);
  const view = new DataView(buffer);
  view.setUint8(0, VOICE_KIND);
  view.setUint8(1, VOICE_VERSION);
  view.setUint16(2, 0, true);
  view.setUint32(4, position >>> 0, true);
  for (let i = 0; i < samples.length; i++) {
    const value = Math.max(-1, Math.min(32767 / 32768, samples[i]));
    view.setInt16(HEADER_BYTES + 2 * i, Math.round(value * 32768), true);
  }
  return buffer;
}

/**
 * A block's peak, in dBFS, for Mic level's meter: -Infinity for silence.
 * @param {Float32Array | number[]} samples
 */
export function peakDb(samples) {
  let peak = 0;
  for (const value of samples) peak = Math.max(peak, Math.abs(value));
  return peak > 0 ? 20 * Math.log10(peak) : -Infinity;
}

/**
 * From the device's rate to 12 kHz, block after block: a windowed-sinc
 * low-pass at 5 kHz read at each output sample's place among the input's.
 */
export class Downsampler {
  #step;            // input samples per output sample
  #taps;            // per side, in input samples
  #cutoff;          // of the input's rate
  /** @type {number[]} */
  #held = [];       // the input not yet read, from the first one a coming output sample needs
  #at = 0;          // the next output sample's place in #held

  /** @param {number} rateHz  the device's, at least 12 kHz */
  constructor(rateHz) {
    if (!(rateHz >= VOICE_RATE_HZ)) throw new RangeError('the microphone\'s rate lies below 12 kHz');
    this.#step = rateHz / VOICE_RATE_HZ;
    this.#taps = Math.ceil(TAPS_PER_SIDE * rateHz / 48000);
    this.#cutoff = CUTOFF_HZ / rateHz;
    this.#at = this.#taps;            // the first output sample has its past as silence
    this.#held = new Array(this.#taps).fill(0);
  }

  /**
   * The output samples that ``block`` completes.
   * @param {Float32Array | number[]} block
   * @returns {Float32Array}
   */
  process(block) {
    for (const value of block) this.#held.push(value);
    /** @type {number[]} */
    const out = [];
    while (this.#at + this.#taps < this.#held.length) {
      const centre = Math.floor(this.#at), fraction = this.#at - centre;
      let sum = 0;
      for (let k = -this.#taps + 1; k <= this.#taps; k++) {
        const x = k - fraction;                 // distance from the output sample, in input samples
        const window = 0.5 + 0.5 * Math.cos(Math.PI * x / this.#taps);
        const sinc = x === 0 ? 2 * this.#cutoff : Math.sin(2 * Math.PI * this.#cutoff * x) / (Math.PI * x);
        sum += this.#held[centre + k] * sinc * window;
      }
      out.push(sum);
      this.#at += this.#step;
    }
    const drop = Math.max(0, Math.floor(this.#at) - this.#taps);
    if (drop) {
      this.#held.splice(0, drop);
      this.#at -= drop;
    }
    return Float32Array.from(out);
  }
}

/**
 * What the capture needs of the browser, given so that the tests give
 * stand-ins: its media devices, and an audio context for a stream.
 * @typedef {object} CaptureHost
 * @property {() => boolean} transmit  the hello's `transmit`
 * @property {() => Pick<MediaDevices, 'getUserMedia'> | undefined} devices
 * @property {(stream: MediaStream, onBlock: (block: Float32Array, rateHz: number) => void) => Promise<() => void>} connect
 *   connects the stream to voice-worklet.js; returns what disconnects it
 * @property {(frame: ArrayBuffer) => void} send
 * @property {(db: number) => void} [level]  Mic level's meter
 */

/** The page's microphone while TX is pressed (module docstring). */
export class VoiceCapture {
  #host;
  /** @type {MediaStream | null} */
  #stream = null;
  /** @type {(() => void) | null} */
  #disconnect = null;
  /** @type {Downsampler | null} */
  #downsampler = null;
  #position = 0;

  /** @param {CaptureHost} host */
  constructor(host) {
    this.#host = host;
  }

  /** Whether the microphone is open. */
  get open() {
    return this.#stream !== null;
  }

  /**
   * Open the microphone and send its audio: the refusal, or null once open.
   * @returns {Promise<string | null>}
   */
  async start() {
    if (!this.#host.transmit()) return REFUSED;
    // Past the gate, reached only once the owner enables transmission.
    if (this.#stream) return null;
    const devices = this.#host.devices();
    if (!devices) return 'This browser gives no microphone to an insecure page';
    let stream;
    try {
      stream = await devices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: false,
        autoGainControl: false }, video: false });
    } catch (error) {
      return error instanceof Error && error.name === 'NotAllowedError' ? 'The microphone was not allowed'
        : 'The microphone cannot open';
    }
    this.#stream = stream;
    try {
      this.#disconnect = await this.#host.connect(stream, (block, rateHz) => this.#block(block, rateHz));
    } catch {
      this.stop();
      return 'The microphone cannot open';
    }
    return null;
  }

  /** Close the microphone: at TX's release, the page hidden or closed. */
  stop() {
    this.#disconnect?.();
    this.#disconnect = null;
    for (const track of this.#stream?.getTracks() ?? []) track.stop();
    this.#stream = null;
    this.#downsampler = null;
    this.#host.level?.(-Infinity);
  }

  /**
   * @param {Float32Array} block
   * @param {number} rateHz
   */
  #block(block, rateHz) {
    if (!this.#stream) return;
    this.#downsampler ??= new Downsampler(rateHz);
    const samples = this.#downsampler.process(block);
    this.#host.level?.(peakDb(samples));
    if (!samples.length) return;
    this.#host.send(voiceFrame(samples, this.#position));
    this.#position = (this.#position + samples.length) >>> 0;
  }
}

/**
 * The browser's own connection of a microphone's stream to
 * voice-worklet.js, for `CaptureHost.connect`.
 * @param {MediaStream} stream
 * @param {(block: Float32Array, rateHz: number) => void} onBlock
 * @returns {Promise<() => void>}
 */
export async function connectWorklet(stream, onBlock) {
  const context = new AudioContext();
  await context.audioWorklet.addModule(WORKLET_URL);
  const source = context.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(context, PROCESSOR_NAME, { numberOfInputs: 1, numberOfOutputs: 0 });
  node.port.onmessage = (event) => onBlock(event.data, context.sampleRate);
  source.connect(node);
  return () => {
    source.disconnect();
    node.port.onmessage = null;
    context.close();
  };
}
