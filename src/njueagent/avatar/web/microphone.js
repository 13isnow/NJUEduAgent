"use strict";

class BrowserMicrophone {
  constructor(request, onLimit, onError) {
    this.request = request;
    this.onLimit = onLimit;
    this.onError = onError;
    this.pending = 0;
    this.sequence = 0;
    this.tail = Promise.resolve();
    this.accepting = true;
  }
  async start(maxSeconds) {
    try {
      // Resampling in the browser's audio engine is preferred; the worklet also
      // handles devices that retain 44.1/48 kHz instead of the requested rate.
      this.context = new AudioContext({ sampleRate: 16000 });
      await this.context.resume();
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        video: false,
      });
      await this.context.audioWorklet.addModule("/pcm-worklet.js");
      this.node = new AudioWorkletNode(this.context, "pcm-recorder", {
        channelCount: 1, channelCountMode: "explicit", processorOptions: { maxSamples: Math.floor(maxSeconds * 16000) },
      });
      const result = await this.request("/voice/start", {});
      this.voiceId = result.voiceId;
      this.node.port.onmessage = ({ data }) => {
        if (data.type === "audio" && this.accepting) this.enqueue(data.pcm);
        if (data.type === "flushed") this.flushed?.();
        if (data.type === "limit") this.onLimit();
      };
      this.node.onprocessorerror = () => this.fail(new Error("录音处理失败，请重新开始。"));
      this.source = this.context.createMediaStreamSource(this.stream);
      this.silent = this.context.createGain();
      this.silent.gain.value = 0;
      this.source.connect(this.node).connect(this.silent).connect(this.context.destination);
      for (const track of this.stream.getTracks()) track.onended = () => this.fail(new Error("麦克风已断开。"));
    } catch (error) {
      await this.close();
      if (this.voiceId) await this.request("/cancel", {}).catch(() => {});
      if (error.name === "NotAllowedError") throw new Error("麦克风权限未开启，请在浏览器中允许此页面使用麦克风。", { cause: error });
      if (error.name === "NotFoundError") throw new Error("未找到麦克风，请连接设备后重试。", { cause: error });
      throw error;
    }
  }
  fail(error) {
    if (this.failure) return;
    this.failure = error;
    this.onError(error);
  }
  enqueue(pcm) {
    if (++this.pending > 20) {
      this.pending--;
      this.fail(new Error("语音上传过慢，本轮未发送，请重试。"));
      return;
    }
    const sequence = this.sequence++;
    this.tail = this.tail.then(async () => {
      if (this.failure || !this.accepting) return;
      await this.request("/voice/audio", pcm, { "Content-Type": "application/octet-stream",
        "X-Voice-Id": this.voiceId, "X-Audio-Sequence": String(sequence) });
    }).catch(error => this.fail(error)).finally(() => { this.pending--; });
  }
  async stop(send) {
    if (this.stopping) return;
    this.stopping = true;
    try {
      if (send && this.node) {
        await new Promise((resolve, reject) => {
          const timer = setTimeout(() => reject(new Error("录音停止超时，请重试。")), 1500);
          this.flushed = () => { clearTimeout(timer); resolve(); };
          this.node.port.postMessage("flush");
        });
      } else {
        this.accepting = false;
      }
      await this.close();
      await this.tail;
      if (this.failure) throw this.failure;
      await this.request(send ? "/voice/stop" : "/cancel", send ? { voiceId: this.voiceId } : {});
    } catch (error) {
      this.accepting = false;
      await this.close();
      await this.request("/cancel", {}).catch(() => {});
      throw error;
    }
  }
  async close() {
    for (const track of this.stream?.getTracks() || []) {
      track.onended = null;
      track.stop();
    }
    this.source?.disconnect();
    this.node?.disconnect();
    this.silent?.disconnect();
    if (this.ownsContext !== false && this.context && this.context.state !== "closed") await this.context.close();
  }
}
window.BrowserMicrophone = BrowserMicrophone;
