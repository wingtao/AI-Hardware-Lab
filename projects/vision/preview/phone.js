"use strict";
const el = id => document.getElementById(id);
const video = document.querySelector("video");
let current = null;

function stop(run, message) {
  if (current !== run) return;
  current = null;
  clearTimeout(run.timer);
  clearInterval(run.camera);
  run.controller.abort();
  run.socket?.close();
  run.stream?.getTracks().forEach(t => t.stop());
  if (run.recorder) run.recorder.onaudioprocess = null;
  run.audio?.close();
  video.srcObject = null;
  el("idle").hidden = false;
  el("status").textContent = message;
  el("stop").hidden = true;
  el("check").hidden = document.querySelector(".buttons").hidden = false;
}

function packet(tag, data) {
  const out = new Uint8Array(9 + data.byteLength);
  out[0] = tag.charCodeAt(0);
  new DataView(out.buffer).setUint32(5, Math.floor(performance.now()));
  out.set(new Uint8Array(data), 9);
  return out;
}

function capture(run) {
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  const ctx = canvas.getContext("2d");
  let pending = false, sent = 0;
  function frame() {
    if (current !== run || pending || run.socket.bufferedAmount > 64000) return;
    pending = true;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(async blob => {
      try {
        const buffer = await blob.arrayBuffer();
        if (current !== run) return;
        if (buffer.byteLength > 524288) throw Error();
        run.socket.send(packet("J", buffer));
        el("frames").textContent = "已发 " + (++sent) + " 帧";
      } catch { stop(run, "图像发送失败"); }
      finally { pending = false; }
    }, "image/jpeg", 0.75);
  }
  frame();
  run.camera = setInterval(frame, 500);
  const source = run.audio.createMediaStreamSource(run.stream);
  // The context resamples the microphone to the gateway's mono 24 kHz format.
  const recorder = run.recorder = run.audio.createScriptProcessor(1024, 1, 1);
  source.connect(recorder);
  recorder.connect(run.audio.destination);
  recorder.onaudioprocess = e => {
    if (!sent || current !== run || run.echoed) return;
    if (run.socket.bufferedAmount > 256000) return stop(run, "音频发送积压，请重试");
    const input = e.inputBuffer.getChannelData(0);
    const pcm = new Int16Array(input.length);
    for (let i = 0; i < input.length; i++)
      pcm[i] = Math.max(-32768, Math.min(32767, Math.round(input[i] * 32768)));
    run.socket.send(packet("A", pcm.buffer));
  };
}

function play(run, data) {
  const pcm = new Int16Array(data);
  const a = run.audio;
  const buffer = a.createBuffer(1, pcm.length, 24000);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) samples[i] = pcm[i] / 32768;
  const src = a.createBufferSource();
  src.buffer = buffer;
  src.connect(a.destination);
  const at = Math.max(run.next, a.currentTime);
  run.next = at + buffer.duration;
  run.sources.add(src);
  if (run.mode === "echo") {
    run.echoed = true;
    el("status").textContent = "正在回放两秒录音";
  }
  src.onended = () => {
    run.sources.delete(src);
    if (run.echoed) stop(run, "回声完成 · 请确认耳机声音");
  };
  src.start(at);
}

async function start(mode) {
  if (current) return;
  const run = current = {mode, controller:new AbortController(), sources:new Set(), next:0};
  const status = el("status");
  el("check").hidden = document.querySelector(".buttons").hidden = true;
  el("stop").hidden = false;
  el("frames").textContent = "";
  try {
    if (mode !== "check") {
      status.textContent = "请允许访问相机和麦克风";
      run.audio = new AudioContext({sampleRate:24000});
      if (run.audio.sampleRate !== 24000) throw Error();
      await run.audio.resume();
      if (current !== run) return;
      const stream = await navigator.mediaDevices.getUserMedia({
        video:{facingMode:{ideal:"environment"},width:{ideal:640},height:{ideal:480}},
        audio:{echoCancellation:true,noiseSuppression:true,channelCount:1}
      });
      if (current !== run) return stream.getTracks().forEach(t => t.stop());
      run.stream = stream;
      stream.getTracks().forEach(t => t.onended = () => stop(run, "采集中断"));
      video.srcObject = stream;
      await video.play();
      if (current !== run) return;
      el("idle").hidden = true;
    }
    status.textContent = "正在连接私人网关…";
    run.timer = setTimeout(() => stop(run, "连接超时，请重新打开预览"), 18000);
    const response = await fetch("/ticket", {method:"POST", headers:{"X-Vision":"phone"},
      signal:run.controller.signal, redirect:"error"});
    if (!response.ok) throw Error();
    const {ticket} = await response.json();
    if (current !== run) return;
    const url = new URL(mode === "live" ? "/phone/live" : "/phone/echo", location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = run.socket = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => { if (current === run) ws.send(ticket); };
    ws.onclose = e => stop(run, e.code === 1013 ? "已有会话，请先停止" : "连接中断或已到时，请重试");
    ws.onmessage = e => {
      if (current !== run) return;
      if (e.data === "ready") {
        if (mode === "check") return stop(run, "连接成功 · 可以测试回声");
        clearTimeout(run.timer);
        run.timer = setTimeout(() => stop(run, "已达到 5 分钟上限"), 300000);
        status.textContent = mode === "echo" ? "请说话 · 录制前两秒" : "对话中 · 请对准物品提问";
        try { capture(run); } catch { stop(run, "浏览器不支持当前采集方式"); }
      } else if (e.data === "interrupt") {
        for (const src of run.sources) src.stop();
        run.next = 0;
      } else if (typeof e.data !== "string") play(run, e.data);
      else if (e.data === "stale") stop(run, "画面延迟过高，请重试");
      else if (["model_error","no_key"].includes(e.data)) stop(run, "模型未就绪，请检查网关");
    };
  } catch {
    stop(run, run.stream || mode === "check" ? "无法连接，请重新打开私人预览" : "请检查浏览器的相机、麦克风权限和音频支持");
  }
}
for (const mode of ["check","echo","live"]) el(mode).onclick = () => start(mode);
el("stop").onclick = () => { if (current) stop(current, "已停止"); };
document.addEventListener("visibilitychange", () => { if (document.hidden && current) stop(current, "页面离开，已停止"); });
window.addEventListener("pagehide", () => { if (current) stop(current, "已停止"); });
