"use strict";

// Browser audio is converted to bounded 16 kHz mono PCM16 packets in memory.
class PCMRecorder extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.step = sampleRate / 16000;
    this.weight = this.sum = this.count = this.total = 0;
    this.limit = options.processorOptions.maxSamples;
    this.packet = new Int16Array(3200);
    this.stopped = false;
    this.continuous = options.processorOptions.continuous === true;
    this.armed = false;
    this.resetVoice();
    this.port.onmessage = ({ data }) => {
      if (this.continuous && data?.type === "arm") {
        this.armed = data.enabled === true;
        this.weight = this.sum = this.count = this.total = 0;
        this.resetVoice();
        return;
      }
      if (data === "flush") {
        this.stopped = true;
        this.flush();
        this.port.postMessage({ type: "flushed" });
      }
    };
  }
  resetVoice() {
    this.voiceFrame = new Float32Array(320); // 20 ms at the normalized 16 kHz rate
    this.voiceCount = this.onset = this.silence = 0;
    this.noise = .002;
    this.capturing = false;
    this.preRoll = [];
  }
  endUtterance(reason) {
    this.flush();
    this.armed = this.capturing = false;
    this.port.postMessage({ type: "utterance-end", reason });
  }
  appendSample(value) {
    this.packet[this.count++] = Math.round(value * (value < 0 ? 32768 : 32767));
    if (this.count === this.packet.length) this.flush();
    if (++this.total >= this.limit) {
      if (this.continuous) this.endUtterance("limit");
      else {
        this.stopped = true;
        this.flush();
        this.port.postMessage({ type: "limit" });
      }
      return false;
    }
    return true;
  }
  detectVoice(value) {
    this.voiceFrame[this.voiceCount++] = value;
    if (this.voiceCount < 320) return true;
    this.voiceCount = 0;
    let energy = 0;
    for (const sample of this.voiceFrame) energy += sample * sample;
    const rms = Math.sqrt(energy / 320);
    if (!this.capturing) {
      this.preRoll.push(this.voiceFrame.slice());
      if (this.preRoll.length > 15) this.preRoll.shift(); // preserve the first syllable
      const threshold = Math.max(.008, this.noise * 3.5);
      this.onset = rms >= threshold ? this.onset + 1 : 0;
      if (!this.onset) this.noise = .98 * this.noise + .02 * rms;
      if (this.onset < 4) return true; // ignore short clicks and transient noises
      this.capturing = true;
      this.port.postMessage({ type: "speech-start" });
      for (const frame of this.preRoll) {
        for (const sample of frame) if (!this.appendSample(sample)) return false;
      }
      this.preRoll = [];
      return true;
    }
    for (const sample of this.voiceFrame) if (!this.appendSample(sample)) return false;
    this.silence = rms >= Math.max(.005, this.noise * 2) ? 0 : this.silence + 320;
    if (this.silence >= 24000) { // exactly 1.5 s of non-speech, measured in audio samples
      this.endUtterance("silence");
      return false;
    }
    return true;
  }
  flush() {
    if (!this.count) return;
    const pcm = this.packet.slice(0, this.count).buffer;
    this.port.postMessage({ type: "audio", pcm }, [pcm]);
    this.count = 0;
  }
  process(inputs) {
    if (this.stopped || (this.continuous && !this.armed)) return true;
    const samples = inputs[0]?.[0];
    if (!samples) return true;
    for (const sample of samples) {
      let remaining = 1;
      while (remaining > 1e-8) {
        const weight = Math.min(remaining, this.step - this.weight);
        this.sum += sample * weight;
        this.weight += weight;
        remaining -= weight;
        if (this.weight >= this.step - 1e-8) {
          const value = Math.max(-1, Math.min(1, this.sum / this.weight));
          this.sum = this.weight = 0;
          if (!(this.continuous ? this.detectVoice(value) : this.appendSample(value))) return true;
        }
      }
    }
    return true;
  }
}
registerProcessor("pcm-recorder", PCMRecorder);
