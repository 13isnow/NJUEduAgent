"use strict";

const key = location.hash.slice(1);
const $ = id => document.getElementById(id);
const video = $("avatar");
const portrait = $("portrait");
const fullscreenButton = $("fullscreen");
$("calm").checked = false;
let room, poll, audioContext, analyser, audioSource, silentTap, animation, recorder;
let ended = false, pending = false, polling = false, dialog = null, hasVideo = false;
let lastVoice = -Infinity;
let selectedMode = "manual", connected = false, continuousMic;
let idleActivity = null, idleSince = Infinity;

function renderMode() {
  const automatic = selectedMode === "continuous";
  $("mode-manual").setAttribute("aria-pressed", String(!automatic));
  $("mode-continuous").setAttribute("aria-pressed", String(automatic));
  $("manual-panel").hidden = automatic;
  $("continuous-panel").hidden = !automatic;
  if (!connected) $("conversation").hidden = !automatic;
  $("mode-description").textContent = automatic
    ? "连接后先听道尔顿问好，随后直接开口；停顿 1.5 秒自动发送。"
    : "点击录音，说完发送；也可以输入文字提问。";
  renderContinuous();
}

function renderContinuous() {
  const phase = continuousMic?.phase;
  const paused = continuousMic?.paused;
  let message = "正在准备麦克风与道尔顿…";
  if (paused) message = "对话已暂停，点击恢复后继续。";
  else if (dialog?.phase === "greeting") message = "道尔顿正在向同学们问好…";
  else if (dialog?.phase === "answering") message = "道尔顿正在回答，请稍候…";
  else if (dialog?.phase === "stopping") message = "正在停止本轮回答…";
  else if (phase === "recording") message = "正在听你说，停顿 1.5 秒后自动发送。";
  else if (phase === "sending" || dialog?.phase === "transcribing") message = "正在确认你的问题…";
  else if (phase === "listening") message = "我在听，请直接说出你的问题。";
  else if (dialog?.phase === "idle") message = "即将继续聆听…";
  if (!connected && !pending) message = "连接后，道尔顿会先向同学们问好。";
  if (ended) message = "本次对话已结束。";
  $("continuous-status").textContent = message;
  $("continuous-panel").classList.toggle("is-listening", !paused && ["listening", "recording"].includes(phase));
  $("auto-pause").textContent = paused ? "恢复对话" : "暂停对话";
}

async function prepareContinuous() {
  const active = new ContinuousMicrophone(local, () => { renderContinuous(); controls(); }, error => {
    errorMessage(error);
    active.pause().catch(() => {});
    renderContinuous(); controls();
  });
  await active.open(dialog?.maxSeconds || 60, audioContext);
  return active;
}

async function selectMode(mode) {
  if (pending || mode === selectedMode) return;
  if (!connected) { selectedMode = mode; renderMode(); return; }
  pending = true; controls();
  try {
    if (continuousMic) { await continuousMic.close(); continuousMic = null; }
    if (mode === "continuous") continuousMic = await prepareContinuous();
    await local("/mode", { mode });
    selectedMode = mode;
    idleActivity = null;
    $("input-error").textContent = "";
    renderMode();
  } catch (error) {
    if (continuousMic) { await continuousMic.close(); continuousMic = null; }
    errorMessage(error);
  } finally { pending = false; await refresh(); }
}
$("mode-manual").onclick = () => selectMode("manual");
$("mode-continuous").onclick = () => selectMode("continuous");
$("auto-pause").onclick = async () => {
  pending = true; controls();
  try {
    if (continuousMic?.paused || !continuousMic) {
      await local("/mode", { mode: "continuous" });
      if (!continuousMic) continuousMic = await prepareContinuous();
      else await continuousMic.resume();
      $("input-error").textContent = "";
      idleActivity = null;
    } else await continuousMic.pause();
  } catch (error) { errorMessage(error); }
  finally { pending = false; await refresh(); }
};

function syncFullscreen() {
  const expanded = document.fullscreenElement === portrait || portrait.classList.contains("is-expanded");
  const label = expanded ? "退出全屏" : "全屏显示数字人";
  fullscreenButton.setAttribute("aria-pressed", String(expanded));
  fullscreenButton.setAttribute("aria-label", label);
  fullscreenButton.title = label;
  $("fullscreen-label").textContent = expanded ? "退出全屏" : "全屏";
  if (!expanded) $("fullscreen-hint").hidden = true;
}

function expandInWindow(expanded) {
  portrait.classList.toggle("is-expanded", expanded);
  document.body.classList.toggle("avatar-expanded", expanded);
  $("fullscreen-hint").textContent = "已放大至窗口，按 Esc 或点击右上角退出。";
  $("fullscreen-hint").hidden = !expanded;
  syncFullscreen();
  if (!expanded) fullscreenButton.focus({ preventScroll: true });
}

fullscreenButton.onclick = async () => {
  if (document.fullscreenElement === portrait) {
    try { await document.exitFullscreen(); }
    catch (_) {
      $("fullscreen-hint").textContent = "请按 Esc 退出全屏。";
      $("fullscreen-hint").hidden = false;
    }
    return;
  }
  if (portrait.classList.contains("is-expanded")) {
    expandInWindow(false);
    return;
  }
  if (document.fullscreenEnabled && portrait.requestFullscreen) {
    try {
      await portrait.requestFullscreen();
      return;
    } catch (_) {
      // Embedded browsers can deny system fullscreen. Keep an in-window option.
    }
  }
  expandInWindow(true);
};

document.addEventListener("fullscreenchange", syncFullscreen);
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && portrait.classList.contains("is-expanded")) {
    event.preventDefault();
    expandInWindow(false);
  }
});

function status(text, connected = false) {
  $("status").textContent = text;
  $("indicator").classList.toggle("connected", connected);
}

async function local(path, body, extraHeaders = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    const options = { headers: { "X-Avatar-Viewer": key, ...extraHeaders }, cache: "no-store", signal: controller.signal };
    if (body !== undefined) {
      options.method = "POST";
      if (body instanceof ArrayBuffer) options.body = body;
      else { options.body = JSON.stringify(body); options.headers["Content-Type"] = "application/json"; }
    }
    const response = await fetch(path, options);
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "本地会话不可用，请重新连接。");
    return result;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("请求超时，请检查连接后重试。");
    throw error;
  } finally { clearTimeout(timer); }
}

function controls() {
  const idle = dialog?.phase === "idle" && !ended;
  $("mic").disabled = pending || ended || !dialog?.voiceEnabled || (!recorder && !idle);
  $("mic").textContent = recorder ? "结束录音并发送" : "开始说话";
  $("mic").classList.toggle("recording", !!recorder);
  $("send").disabled = pending || !idle;
  $("question").disabled = !idle || pending;
  $("cancel").disabled = pending || ended || !dialog || ["idle", "preparing", "stopping"].includes(dialog.phase);
  $("cancel").textContent = recorder ? "取消录音" : "停止回答";
  $("end").disabled = ended || pending;
  const autoBusy = continuousMic && ["recording", "sending", "awaiting"].includes(continuousMic.phase);
  const canSwitch = !pending && (!connected || (idle && !recorder && !autoBusy));
  $("mode-manual").disabled = !canSwitch;
  $("mode-continuous").disabled = !canSwitch;
  $("auto-pause").disabled = pending || ended || !connected || !continuousMic
    || (continuousMic.paused && !idle);
}

function errorMessage(error) { $("input-error").textContent = error.message || "操作失败，请重试。"; }

function quietFrame() {
  const samples = new Float32Array(1024);
  function draw() {
    if (ended) return;
    let level = 0;
    if (analyser && audioContext.state === "running") {
      analyser.getFloatTimeDomainData(samples);
      for (const sample of samples) level += sample * sample;
      if (Math.sqrt(level / samples.length) > .0018) lastVoice = performance.now();
    }
    const speaking = performance.now() - lastVoice < 650;
    // Keep both remote tracks playing. A cover only changes the idle picture.
    // If audio analysis is unavailable, show live video instead of hiding speech.
    const calm = $("calm").checked && (!hasVideo || (analyser && audioContext.state === "running" && !speaking));
    $("idle-portrait").hidden = !calm;
    animation = requestAnimationFrame(draw);
  }
  draw();
}

async function stopRecording(send) {
  if (!recorder || pending) return;
  pending = true;
  controls();
  const active = recorder;
  try { await active.stop(send); }
  catch (error) { errorMessage(error); }
  finally { recorder = null; pending = false; controls(); await refresh(); }
}

$("mic").onclick = async () => {
  if (recorder) return stopRecording(true);
  pending = true;
  $("input-error").textContent = "";
  controls();
  const active = new BrowserMicrophone(local, () => stopRecording(true), error => {
    errorMessage(error);
    stopRecording(false);
  });
  try {
    await active.start(dialog.maxSeconds);
    recorder = active;
  } catch (error) { errorMessage(error); }
  finally { pending = false; controls(); await refresh(); }
};

$("ask").onsubmit = async event => {
  event.preventDefault();
  const text = $("question").value.trim();
  if (!text || pending) return;
  pending = true;
  $("input-error").textContent = "";
  controls();
  try { await local("/text", { text }); $("question").value = ""; }
  catch (error) { errorMessage(error); }
  finally { pending = false; await refresh(); }
};
$("cancel").onclick = async () => {
  if (recorder) return stopRecording(false);
  pending = true; controls();
  try {
    if (selectedMode === "continuous" && continuousMic) await continuousMic.pause();
    else await local("/cancel", {});
  }
  catch (error) { errorMessage(error); }
  finally { pending = false; await refresh(); }
};
$("end").onclick = async () => {
  if (recorder) await stopRecording(false);
  if (continuousMic) { await continuousMic.close(); continuousMic = null; }
  try { await local("/end", {}); }
  catch (error) { errorMessage(error); }
  await disconnect("会话已结束。");
};

async function disconnect(message) {
  ended = true;
  connected = false;
  clearInterval(poll);
  cancelAnimationFrame(animation);
  if (recorder) {
    recorder.accepting = false;
    await recorder.close();
    recorder = null;
  }
  if (continuousMic) { await continuousMic.close(); continuousMic = null; }
  if (room) await room.disconnect();
  if (audioContext && audioContext.state !== "closed") await audioContext.close();
  video.pause(); video.srcObject = null;
  $("idle-portrait").hidden = false;
  controls(); renderContinuous(); status(message);
}

async function refresh() {
  if (ended || polling) return;
  polling = true;
  try {
    const state = await local("/status");
    if (state.ended) { await disconnect(state.error || "会话已结束。"); return; }
    dialog = state.dialog;
    const labels = { preparing: "正在准备道尔顿…", greeting: "道尔顿正在向同学们问好…", idle: "已就绪 · 可以开始说话", listening: selectedMode === "continuous" ? "正在聆听 · 停顿 1.5 秒自动发送" : "正在聆听 · 说完点击发送",
      transcribing: "正在确认识别结果…", answering: "道尔顿正在回答…", stopping: "正在停止回答…" };
    status(labels[dialog?.phase] || state.state, true);
    if (dialog) {
      $("voice-hint").textContent = dialog.voiceEnabled
        ? `点击开始说话，说完后点击发送；每次最多 ${dialog.maxSeconds} 秒。`
        : dialog.voiceError || "语音暂不可用，可以输入文字提问。";
      if (dialog.error) $("input-error").textContent = dialog.error;
      if (recorder && dialog.phase === "idle" && !pending) await stopRecording(false);
      if (dialog.phase !== "idle") idleActivity = null;
      else if (idleActivity !== dialog.activity) { idleActivity = dialog.activity; idleSince = performance.now(); }
      if (continuousMic && !pending) {
        // Wait for the server's actual playback ACK and a short quiet output tail.
        const quiet = hasVideo && room?.canPlaybackAudio && !video.paused
          && performance.now() - idleSince >= 500 && performance.now() - lastVoice >= 400;
        continuousMic.sync(dialog, quiet);
      }
    }
    controls(); renderContinuous();
  } catch (_) { await disconnect("本地服务已停止，请重新启动。"); }
  finally { polling = false; }
}

$("sound").onclick = async () => {
  try {
    await audioContext?.resume();
    await room.startAudio();
    video.muted = false;
    await video.play();
    $("sound").hidden = true;
  } catch (_) { status("请再次点击「开启声音」允许播放。"); }
};

$("join").onclick = async () => {
  $("join").disabled = true;
  pending = true; controls();
  status("正在连接…");
  try {
    audioContext = new AudioContext();
    status("正在开启声音…");
    await withAudioDeadline(audioContext.resume(), 5000, "浏览器尚未开启声音，请点击连接重试。");
    room = new LivekitClient.Room({ adaptiveStream: false });
    await withAudioDeadline(room.startAudio(), 5000, "浏览器尚未允许播放声音，请点击连接重试。");
    status("正在连接…");
    const config = await local("/config");
    const initial = await local("/status");
    dialog = initial.dialog;
    if (!config.interactive) { selectedMode = "manual"; renderMode(); }
    if (selectedMode === "continuous") {
      status("正在开启麦克风，请允许访问…");
      continuousMic = await prepareContinuous();
    }
    status("正在连接道尔顿…");
    if (config.interactive) await local("/mode", { mode: selectedMode });
    $("conversation").hidden = !config.interactive;
    $("end").hidden = !config.interactive;
    room.on(LivekitClient.RoomEvent.TrackSubscribed, (track, publication, participant) => {
      if (participant.identity !== config.avatarIdentity) return;
      track.attach(video);
      if (track.kind === "video") {
        hasVideo = true;
        publication.setVideoQuality(LivekitClient.VideoQuality.HIGH);
      } else {
        audioSource?.disconnect(); silentTap?.disconnect();
        audioSource = audioContext.createMediaStreamSource(new MediaStream([track.mediaStreamTrack]));
        analyser = audioContext.createAnalyser(); analyser.fftSize = 1024;
        silentTap = audioContext.createGain(); silentTap.gain.value = 0;
        audioSource.connect(analyser).connect(silentTap).connect(audioContext.destination);
      }
      video.play().catch(() => { $("sound").hidden = false; });
    });
    room.on(LivekitClient.RoomEvent.TrackUnsubscribed, track => track.detach());
    room.on(LivekitClient.RoomEvent.AudioPlaybackStatusChanged, () => { $("sound").hidden = room.canPlaybackAudio; });
    room.on(LivekitClient.RoomEvent.Reconnecting, () => status("连接中断，正在重连…"));
    room.on(LivekitClient.RoomEvent.Reconnected, () => refresh());
    room.on(LivekitClient.RoomEvent.Disconnected, () => { if (!ended) disconnect("会话已断开，请重新启动。"); });
    await room.connect(config.url, config.token);
    connected = true;
    pending = false;
    $("join").textContent = "已连接";
    quietFrame();
    await refresh();
    poll = setInterval(refresh, 500);
  } catch (error) {
    await disconnect("连接失败，请使用终端中最新的数字人地址重试。");
    ended = false;
    pending = false;
    $("join").disabled = false;
    errorMessage(error);
    controls();
  }
};

if (!key) { status("请使用启动后显示的完整数字人地址。"); $("join").disabled = true; }
window.addEventListener("pagehide", () => {
  ended = true; clearInterval(poll);
  recorder?.close(); room?.disconnect(); audioContext?.close();
  continuousMic?.close();
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && recorder && !pending) stopRecording(false);
  if (document.hidden && continuousMic) continuousMic.pause().catch(errorMessage);
});
