/* Nora microphone capture.
 *
 * Batches 1024 mono samples and forwards them with their RMS to the main
 * thread.  The worklet keeps running in a background tab, where the old
 * requestAnimationFrame level meter was throttled to a few frames per second.
 */
class NoraMicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._size = 1024;
    this._buf = new Float32Array(this._size);
    this._len = 0;
  }

  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;
    for (let i = 0; i < channel.length; i++) {
      this._buf[this._len++] = channel[i];
      if (this._len < this._size) continue;
      let sum = 0;
      for (let j = 0; j < this._len; j++) sum += this._buf[j] * this._buf[j];
      const out = this._buf;
      this.port.postMessage(
        {samples: out, rms: Math.sqrt(sum / this._len)},
        [out.buffer]
      );
      this._buf = new Float32Array(this._size);
      this._len = 0;
    }
    return true;
  }
}

registerProcessor("nora-mic", NoraMicProcessor);
