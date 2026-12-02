"use strict";

function withAudioDeadline(operation, milliseconds, message) {
  let timer;
  return Promise.race([operation, new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), milliseconds);
  })]).finally(() => clearTimeout(timer));
}

// One microphone permission per connection; ASR opens only after speech starts.
class ContinuousMicrophone extends BrowserMicrophone {
  constructor(request, onChange, onError) {
    super(request, () => {}, onError);
    this.onChange = onChange;
    this.phase = "idle";
    this.paused = false;
    this.armed = false;
    this.closed = false;
    this.activity = null;
  }
  async open(maxSeconds, sharedContext = null) {
    try {
      this.ownsContext = !sharedContext;
      this.context = sharedContext || new AudioContext({ sampleRate: 16000 });
      await withAudioDeadline(this.context.resume(), 5000, "浏览器尚未开启声音，请点击连接重试。");
      let abandoned = false;
      const mediaRequest = navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        video: false,
      });
      mediaRequest.then(stream => {
        if (abandoned) for (const track of stream.getTracks()) track.stop();
      }, () => {});
      try {
        this.stream = await withAudioDeadline(mediaRequest, 30000, "尚未获得麦克风权限，请允许访问后重新连接。");
      } catch (error) { abandoned = true; throw error; }
      for (const track of this.stream.getTracks()) track.enabled = false;
      await this.context.audioWorklet.addModule("/pcm-worklet.js");
      this.node = new AudioWorkletNode(this.context, "pcm-recorder", {
        channelCount: 1, channelCountMode: "explicit",
        processorOptions: { maxSamples: Math.floor(maxSeconds * 16000), continuous: true },
      });
      this.node.port.onmessage = ({ data }) => {
        if (this.closed || this.paused) return;
        if (data.type === "speech-start") this.beginUtterance();
        if (data.type === "audio" && this.phase === "recording") this.enqueue(data.pcm);
        if (data.type === "utterance-end" && this.phase === "recording") this.finishUtterance();
      };
      this.node.onprocessorerror = () => this.fail(new Error("录音处理失败，请恢复对话后重试。"));
      this.source = this.context.createMediaStreamSource(this.stream);
      this.silent = this.context.createGain(); this.silent.gain.value = 0;
      this.source.connect(this.node).connect(this.silent).connect(this.context.destination);
      for (const track of this.stream.getTracks()) track.onended = () => this.fail(new Error("麦克风已断开，请重新连接。"));
    } catch (error) {
      await super.close();
      if (error.name === "NotAllowedError") throw new Error("请允许麦克风权限后，再连接连续对话。", { cause: error });
      if (error.name === "NotFoundError") throw new Error("未找到麦克风，请连接设备后重试。", { cause: error });
      throw error;
    }
  }
  capture(enabled) {
    if (this.armed === enabled) return;
    this.armed = enabled;
    for (const track of this.stream?.getTracks() || []) track.enabled = enabled;
    this.node?.port.postMessage({ type: "arm", enabled });
  }
  beginUtterance() {
    if (this.phase !== "listening" || this.paused || this.closed) return;
    this.phase = "recording";
    this.sequence = this.pending = 0;
    this.voiceId = this.activity = null;
    this.accepting = true;
    this.tail = this.request("/voice/start", {}).then(result => {
      this.voiceId = result.voiceId;
      this.activity = result.activity;
    }).catch(error => this.fail(error));
    this.onChange();
  }
  finishUtterance() {
    this.phase = "sending";
    this.capture(false);
    // All packets (including the 1.5-second tail) precede the end marker.
    this.tail = this.tail.then(async () => {
      if (!this.accepting || this.failure || !this.voiceId) return;
      await this.request("/voice/stop", { voiceId: this.voiceId });
      this.phase = "awaiting";
      this.onChange();
    }).catch(error => this.fail(error));
    this.onChange();
  }
  sync(state, playbackQuiet) {
    if (this.closed || this.paused || this.failure) return;
    if (state.error) { this.fail(new Error(state.error)); return; }
    if (this.phase === "awaiting") {
      // Never re-arm on a stale idle poll from before this recording started.
      if (state.activity !== this.activity || state.phase !== "idle") return;
      this.phase = "idle";
      this.voiceId = null;
    }
    if (["recording", "sending"].includes(this.phase)) return;
    if (state.phase === "idle" && playbackQuiet) {
      if (!this.armed) {
        this.phase = "listening";
        this.capture(true);
        this.onChange();
      }
    } else {
      this.capture(false);
      this.phase = "idle";
    }
  }
  async pause() {
    if (this.pausePromise) return this.pausePromise;
    this.paused = true;
    this.accepting = false;
    this.capture(false);
    this.onChange();
    this.pausePromise = (async () => {
      await this.tail;
      await this.request("/cancel", {});
      this.phase = "idle";
      this.voiceId = null;
    })();
    try { await this.pausePromise; }
    finally { this.pausePromise = null; }
  }
  async resume() {
    if (this.pausePromise) await this.pausePromise;
    if (this.closed) throw new Error("麦克风已关闭，请重新连接。");
    await this.context.resume();
    this.failure = null;
    this.accepting = true;
    this.paused = false;
    this.onChange();
  }
  async close() {
    this.closed = true;
    try { await this.pause(); }
    catch (_) { /* The local server may already have stopped. */ }
    finally { await super.close(); }
  }
}
window.ContinuousMicrophone = ContinuousMicrophone;
