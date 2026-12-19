/* Nora web client: microphone -> websocket -> streamed PCM playback -> avatar. */
(function () {
  // smartphone (not tablet): typing UI is hidden, only the microphone stays
  // visible at the bottom so the mouth is not covered. Tablets keep the text box.
  const PHONE = /Mobi|iPhone|iPod|Android.*Mobile|Windows Phone/i.test(navigator.userAgent)
    || (window.matchMedia && window.matchMedia("(pointer: coarse)").matches
        && Math.min(window.screen.width, window.screen.height) < 600);
  if (PHONE) document.documentElement.classList.add("phone");
  const IS_ANDROID = /Android/i.test(navigator.userAgent);
  // subtitle overlay over the portrait: configured via "ui": {"captions": true}
  let SHOW_CAPTION = false;
  // how long the browser waits in silence before it sends the recording
  // (stt.vad_silence_ms in config/nora.json, delivered by /api/health)
  let VAD_SILENCE_MS = 950;
  // Android speech interrupt: without echo cancellation Nora's own voice is in
  // the microphone. The gate calibrates the mic/speaker echo ratio against the
  // *delayed* TTS level (acoustic output lags the analyser), waits a warmup
  // period before allowing barge-in and then requires clearly more than that
  // echo for a sustained moment.
  let ANDROID_INTERRUPT_MARGIN = 1.35;
  let ANDROID_INTERRUPT_MIN = 0.07;
  let ANDROID_INTERRUPT_SUSTAIN_MS = 150;
  let ANDROID_INTERRUPT_THRESHOLD = 0.14; // absolute cap for the adaptive RMS gate (0 = off)
  let ANDROID_ECHO_DELAY_MS = 300;
  let ANDROID_ECHO_WARMUP_MS = 600;
  let ANDROID_ECHO_SAMPLES = 14;
  let ANDROID_VOICE_INTERRUPT = true;
  let PREWARM_MIC = true;
  let MIC_PROMISE = null;
  let VISION_MAX_SIDE = 1024;
  let VISION_JPEG_QUALITY = 0.8;
  let VISION_MIRROR = false;
  let AVATAR_NAME = "Nora";
  let VIDEO_CROSSFADE = true;
  let VIDEO_CROSSFADE_MS = 750;
  const DESKTOP_INTERRUPT_SUSTAIN_MS = 120;
  const DESKTOP_INTERRUPT_GRACE_MS = 80;
  const PLAYBACK_DUCK = 0.55;
  const VISION_INTENT_RE = /\b(?:seh\w*|sieh\w*|schau\w*|guck\w*|blick\w*|bild|foto|kamera|webcam|ausseh\w*|aussieh\w*|anhab\w*|trag\w*|auf dem kopf|vor mir|hier|das hier)\b/i;
  function visionIntent(text) {
    return VISION_INTENT_RE.test(String(text || ""));
  }
  let videoCleanupTimer = 0;
  let videoGuardTimer = 0;
  let videoTurnSeq = 0;
  const els = {
    dot: document.getElementById("statusDot"),
    metrics: document.getElementById("metrics"),
    stats: document.getElementById("stats"),
    name: document.getElementById("avatarName"),
    mic: document.getElementById("micBtn"),
    mute: document.getElementById("muteBtn"),
    videoBtn: document.getElementById("videoBtn"),
    eye: document.getElementById("eyeBtn"),
    video: document.getElementById("videoOut"),
    visionVideo: document.getElementById("visionVideo"),
    canvas: document.getElementById("avatar"),
    form: document.getElementById("textForm"),
    input: document.getElementById("textInput"),
    caption: document.getElementById("caption"),
    thinking: document.getElementById("thinking"),
    progressText: document.getElementById("progressText"),
    glow: document.getElementById("glow"),
    log: document.getElementById("log"),
    setupBtn: document.getElementById("setupBtn"),
    setupOverlay: document.getElementById("setupOverlay"),
    setupDialog: document.getElementById("setupDialog"),
    setupClose: document.getElementById("setupClose"),
    setupBody: document.getElementById("setupBody"),
    setupBuild: document.getElementById("setupBuild")
  };

  const STATE = {
    ws: null,
    rate: 22050,
    ctx: null,
    analyser: null,
    gain: null,
    playHead: 0,
    lead: 0.05,
    firstLead: 0.30,
    underruns: 0,
    sources: new Set(),
    segments: [],
    recorder: null,
    micStream: null,
    micAnalyser: null,
    micCtx: null,
    micCtxOwned: false,
    micSource: null,
    micNode: null,
    micSink: null,
    micRing: [],
    micRingSamples: 0,
    micRate: 16000,
    speechStarted: 0,
    lastVoice: 0,
    androidEchoSamples: [],
    androidEcho: null,
    androidLoudSince: 0,
    androidTtsSince: 0,
    bargeLoudSince: 0,
    bargeLastLoud: 0,
    ducking: false,
    ttsHistory: [],
    speaking: false,
    muted: false,
    alwaysOn: false,
    micWanted: false,
    visionOn: false,
    visionStream: null,
    visionStarting: false,
    visionFrameAtSpeech: null,
    videoMode: true,
    videoPlaying: false,
    videoFreeze: false,
    progress: { video: "dots", wav2lip: "dots" },
    thinkingMode: "dots",
    thinkingPercent: 0,
    replyText: "",
    prevSegmentText: "",
    timeline: null,
    turn: null
  };

  function avatarName() {
    return AVATAR_NAME || "Nora";
  }

  function applyAvatarName() {
    const name = avatarName();
    document.title = name;
    const label = document.querySelector(".brand .name");
    if (label) label.textContent = name;
  }

  function log(text, bold) {
    const line = document.createElement("div");
    if (bold) {
      const b = document.createElement("b");
      b.textContent = bold + " ";
      line.appendChild(b);
    }
    line.appendChild(document.createTextNode(text));
    els.log.prepend(line);
    while (els.log.children.length > 40) els.log.lastChild.remove();
  }

  function setDot(cls) {
    els.dot.className = "dot " + cls;
  }

  function metrics(text) {
    if (els.metrics) els.metrics.textContent = text;
    if (els.name) setTip(els.name, text, avatarName());
  }

  function stat(text) {
    els.stats.textContent = text;
  }

  // headline: voice · rate · stt · mode · enhancer (+ stumm)
  let lastHealth = null;

  function setTip(el, text, aria) {
    if (!el) return;
    el.dataset.tip = text;
    el.setAttribute("aria-label", aria || text);
    el.removeAttribute("title");
  }

  function renderMetrics() {
    const j = lastHealth;
    if (!j) return;
    const video = STATE.videoMode;
    // both Wav2Lip profiles always run as ONNX on TensorRT now, so the header
    // shows just the profile name (wav2lip / wav2lip256)
    const mode = video ? "video" : (j.lipsync || "?");
    const enh = video ? (j.video_enhancer || "?") : (j.enhancer || "?");
    metrics(`${j.voice} · ${j.rate} Hz · stt ${j.stt || "?"} · ${mode} · ${enh}`
      + (STATE.muted ? " · stumm" : ""));
  }

  async function health() {
    try {
      const r = await fetch("/api/health");
      const j = await r.json();
      if (j.avatar_name) {
        AVATAR_NAME = String(j.avatar_name).trim() || AVATAR_NAME;
        applyAvatarName();
      }
      if (j.crossfade !== undefined) VIDEO_CROSSFADE = !!j.crossfade;
      if (j.crossfade_duration !== undefined) {
        VIDEO_CROSSFADE_MS = Math.max(0, Number(j.crossfade_duration) || 0);
      }
      STATE.rate = j.rate || STATE.rate;
      SHOW_CAPTION = !!j.captions;
      if (j.vad_silence_ms) VAD_SILENCE_MS = Number(j.vad_silence_ms) || VAD_SILENCE_MS;
      if (j.android_interrupt_margin) ANDROID_INTERRUPT_MARGIN = Number(j.android_interrupt_margin) || ANDROID_INTERRUPT_MARGIN;
      if (j.android_interrupt_min) ANDROID_INTERRUPT_MIN = Number(j.android_interrupt_min) || ANDROID_INTERRUPT_MIN;
      if (j.android_interrupt_sustain_ms) ANDROID_INTERRUPT_SUSTAIN_MS = Number(j.android_interrupt_sustain_ms) || ANDROID_INTERRUPT_SUSTAIN_MS;
    if (j.android_interrupt_threshold !== undefined) ANDROID_INTERRUPT_THRESHOLD = Number(j.android_interrupt_threshold) || 0;
      if (j.android_echo_delay_ms) ANDROID_ECHO_DELAY_MS = Number(j.android_echo_delay_ms) || ANDROID_ECHO_DELAY_MS;
      if (j.android_echo_warmup_ms) ANDROID_ECHO_WARMUP_MS = Number(j.android_echo_warmup_ms) || ANDROID_ECHO_WARMUP_MS;
      if (j.android_voice_interrupt !== undefined) ANDROID_VOICE_INTERRUPT = !!j.android_voice_interrupt;
      if (j.prewarm_mic !== undefined) PREWARM_MIC = !!j.prewarm_mic;
      if (j.vision) {
        if (j.vision.max_side) VISION_MAX_SIDE = Number(j.vision.max_side) || VISION_MAX_SIDE;
        if (j.vision.jpeg_quality) VISION_JPEG_QUALITY = Number(j.vision.jpeg_quality) || VISION_JPEG_QUALITY;
        if (j.vision.mirror !== undefined) VISION_MIRROR = !!j.vision.mirror;
      }
      if (j.progress) {
        STATE.progress = {
          video: (j.progress.video === "percent" || j.progress.video === "none") ? j.progress.video : "dots",
          wav2lip: (j.progress.wav2lip === "percent" || j.progress.wav2lip === "none") ? j.progress.wav2lip : "dots"
        };
      }
      STATE.videoFreeze = !!j.video_freeze;
      if (j.object_fit) {
        els.canvas.style.objectFit = j.object_fit;
        els.video.style.objectFit = j.object_fit;
      }
      if (j.avatar_blur !== undefined && window.noraAvatar) {
        window.noraAvatar.setImageBlur(Number(j.avatar_blur) || 0);
      }
      window.__noraBaseBox = Array.isArray(j.base_box) ? j.base_box : null;
      lastHealth = j;
      renderMetrics();
      if (!j.groq_key || !j.llm_key) log("Schlüssel fehlen in der Konfiguration", "Fehler:");
      return j;
    } catch (e) {
      stat("Server nicht erreichbar");
      return null;
    }
  }

  function ensureAudio() {
    if (STATE.ctx) {
      if (STATE.ctx.state === "suspended") STATE.ctx.resume().catch(() => {});
      return STATE.ctx;
    }
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    STATE.ctx = ctx;
    STATE.gain = ctx.createGain();
    STATE.analyser = ctx.createAnalyser();
    STATE.analyser.fftSize = 1024;
    STATE.analyser.smoothingTimeConstant = 0.6;
    STATE.gain.connect(STATE.analyser);
    STATE.analyser.connect(ctx.destination);
    STATE.playHead = ctx.currentTime;
    pumpLevel();
    return ctx;
  }

  function setPlaybackDuck(on) {
    STATE.ducking = !!on;
    if (!STATE.ctx || !STATE.gain) return;
    const now = STATE.ctx.currentTime;
    try {
      const g = STATE.gain.gain;
      g.cancelScheduledValues(now);
      g.setValueAtTime(g.value, now);
      g.linearRampToValueAtTime(on ? PLAYBACK_DUCK : 1, now + (on ? 0.05 : 0.07));
    } catch (e) {}
  }

  function connectPlaybackSource(ctx, src) {
    // Per-source gain lets an interruption fade only the old audio; new audio
    // on the shared master gain is never muted by a pending fade.
    const fadeGain = ctx.createGain();
    src.connect(fadeGain);
    fadeGain.connect(STATE.gain);
    src._fadeGain = fadeGain;
  }

  function pumpLevel() {
    if (!STATE.analyser) return;
    const buf = new Uint8Array(STATE.analyser.fftSize);
    const loop = () => {
      STATE.analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) {
        const v = (buf[i] - 128) / 128;
        sum += v * v;
      }
      const rms = Math.sqrt(sum / buf.length);
      window.__lvl = rms;
      const now = performance.now();
      STATE.ttsHistory.push({ t: now, level: rms });
      while (STATE.ttsHistory.length && now - STATE.ttsHistory[0].t > 2500) {
        STATE.ttsHistory.shift();
      }
      if (window.noraAvatar) window.noraAvatar.setLevel(rms * 2.4);
      requestAnimationFrame(loop);
    };
    loop();
  }

  function logInterruptedSpeech() {
    const now = STATE.ctx ? STATE.ctx.currentTime : 0;
    const complete = [];
    let partial = "";
    for (const seg of STATE.segments || []) {
      const text = (seg.text || "").trim();
      if (!text) continue;
      if (seg.endsAt <= now) {
        complete.push(text);
      } else if (seg.startAt <= now && now < seg.endsAt) {
        const ratio = Math.max(0, Math.min(1,
          (now - seg.startAt) / Math.max(0.001, seg.endsAt - seg.startAt)));
        partial = text.slice(0, Math.round(text.length * ratio)).trim();
        break;
      } else if (seg.startAt > now) {
        break;
      }
    }
    const spoken = (complete.join(" ") + (partial ? " " + partial : "")).trim();
    if (spoken) {
      log(spoken + " …", `${avatarName()} (unterbrochen):`);
    } else if ((STATE.replyText || "").trim()) {
      log(STATE.replyText.trim() + " …",
          `${avatarName()} (unterbrochen, noch nicht gesprochen):`);
    }
  }

  function interruptSpeech() {
    if (STATE.speaking) logInterruptedSpeech();
    STATE.turn = null;          // drop everything the cancelled turn still sends
    const rec = STATE.recorder;
    promoteInterruptCandidate();
    stopPlayback(30);
    if (STATE.videoPlaying) stopVideoPlayback();
    send({ type: "interrupt" });
    if (rec && STATE.recorder === rec && !rec._candidate && !rec._txStarted) startAudioTx(rec);
  }

  function promoteInterruptCandidate() {
    const rec = STATE.recorder;
    if (!rec || !rec._candidate) return;
    // keep the take that began with the user's first speech frame; from now on
    // this is a normal take that ends with the next speech pause
    rec._candidate = false;
    const now = performance.now();
    STATE.speechStarted = now;
    STATE.lastVoice = now;
  }

  function discardInterruptCandidate() {
    const rec = STATE.recorder;
    if (!rec || !rec._candidate) return;
    rec._candidate = false;
    rec._discard = true;
    STATE.speechStarted = 0;
    STATE.recorder = null;
    els.mic.classList.remove("rec");
    if (window.noraAvatar) window.noraAvatar.setListening(false);
    if (rec._txStarted) send({type: "audio_cancel"});
  }

  function stopPlayback(fadeMs = 0) {
    const ctx = STATE.ctx;
    const sources = Array.from(STATE.sources);
    STATE.sources.clear();
    STATE.bargeLoudSince = 0;
    STATE.bargeLastLoud = 0;
    setPlaybackDuck(false);
    if (fadeMs > 0 && ctx && sources.length) {
      const now = ctx.currentTime;
      const end = now + fadeMs / 1000;
      for (const src of sources) {
        const g = src._fadeGain;
        if (!g) { try { src.stop(); } catch (e) {} continue; }
        try {
          g.gain.cancelScheduledValues(now);
          g.gain.setValueAtTime(g.gain.value, now);
          g.gain.linearRampToValueAtTime(0, end);
        } catch (e) {}
      }
      setTimeout(() => {
        for (const src of sources) {
          try { src.stop(); } catch (e) {}
        }
      }, fadeMs + 20);
    } else {
      for (const src of sources) {
        try { src.stop(); } catch (e) {}
      }
    }
    STATE.segments = [];
    STATE.prevSegmentText = "";
    if (window.noraAvatar) window.noraAvatar.setMouthFrame(null, null);
    if (ctx) STATE.playHead = ctx.currentTime;
    setSpeaking(false);
  }

  function setSpeaking(on) {
    const was = STATE.speaking;
    STATE.speaking = on;
    if (!on) {
      STATE.bargeLoudSince = 0;
      STATE.bargeLastLoud = 0;
      setPlaybackDuck(false);
    }
    els.glow.classList.toggle("on", on);
    if (window.noraAvatar) window.noraAvatar.setSpeaking(on);
    if (!STATE.alwaysOn) return;
    if (on !== was) STATE.androidTtsSince = 0;
    // her own voice must never end up in the next utterance: drop the running
    // recording the moment she starts, and listen again when she is done
    if (on && !was) {
      const userTalking = STATE.recorder && STATE.speechStarted &&
        performance.now() - STATE.lastVoice < VAD_SILENCE_MS;
      if (userTalking) {
        // the user was already speaking when the answer started: treat that as
        // an interruption and keep the take, instead of throwing their words away
        interruptSpeech();
        return;
      }
      discardRecording();
    }
    if (!on) {
      // an unresolved barge-in candidate only contains echo/leftover audio;
      // drop it and start a fresh normal take when the answer is finished
      discardInterruptCandidate();
    }
  }

  function decodeFrames(list) {
    return (list || []).map((b64) => {
      const img = new Image();
      img.decoding = "async";
      img.ready = false;
      img.onload = () => { img.ready = true; };
      img.onerror = () => { img.ready = false; img.failed = true; };
      img.src = "data:image/jpeg;base64," + b64;
      if (img.decode) img.decode().then(() => { img.ready = true; }).catch(() => { img.ready = false; });
      return img;
    });
  }

  function decodeFrameBuffers(buffers) {
    return buffers.map((bytes) => {
      const url = URL.createObjectURL(new Blob([bytes], {type: "image/jpeg"}));
      const img = new Image();
      img.decoding = "async";
      img.ready = false;
      const cleanup = () => { try { URL.revokeObjectURL(url); } catch (e) {} };
      img.onload = () => { img.ready = true; cleanup(); };
      img.onerror = () => { img.ready = false; img.failed = true; cleanup(); };
      img.src = url;
      return img;
    });
  }

  function findSegment(id, turn) {
    if (id === undefined) return null;
    return STATE.segments.find((item) => item.id === id &&
      (turn === undefined || item.turn === turn || item.turn === undefined)) || null;
  }

  function handleFrameBinary(buffer) {
    try {
      const view = new DataView(buffer);
      const metaLen = view.getUint32(0);
      let off = 4;
      const meta = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, off, metaLen)));
      off += metaLen;
      const frames = [];
      for (let i = 0; i < (meta.count || 0); i++) {
        const len = view.getUint32(off);
        off += 4;
        frames.push(new Uint8Array(buffer, off, len));
        off += len;
      }
      const seg = findSegment(meta.id, meta.turn);
      if (seg) seg.frames.push(...decodeFrameBuffers(frames));
    } catch (e) {
      console.error("frames binary:", e);
    }
  }

  function handleSegment(msg) {
    const ctx = ensureAudio();
    const pcm = b64ToInt16(msg.audio_b64 || "");
    if (!pcm.length) return;
    if (STATE.muted) return;
    const buffer = ctx.createBuffer(1, pcm.length, msg.rate || STATE.rate);
    const chan = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) chan[i] = pcm[i] / 32768;
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    connectPlaybackSource(ctx, src);
    let gap = 0;
    if (STATE.prevSegmentText && STATE.playHead >= ctx.currentTime + 0.02) {
      gap = /[.!?…]["'»«)\]]*$/.test(STATE.prevSegmentText) ? 0.20 : 0.08;
    }
    if (STATE.playHead < ctx.currentTime + 0.02) {
      STATE.playHead = ctx.currentTime + (STATE.firstAudio ? STATE.lead : STATE.firstLead);
    }
    else if (gap > 0) STATE.playHead += gap;
    const startAt = STATE.playHead;
    src.start(startAt);
    STATE.playHead = startAt + buffer.duration;
    STATE.prevSegmentText = (msg.text || "").trim();
    STATE.sources.add(src);
    // streaming segments (sentence-wise TTS) end here too: when the last
    // segment is done, speaking must be cleared so the mic is evaluated and a
    // new take starts again (otherwise the Android guard keeps the mic silent)
    src.onended = () => {
      STATE.sources.delete(src);
      if (STATE.sources.size === 0) setSpeaking(false);
    };

    const frames = decodeFrames(msg.frames);
    STATE.segments.push({
      id: msg.id,
      turn: msg.turn,
      startAt,
      endsAt: startAt + buffer.duration,
      text: (msg.text || "").trim(),
      fps: msg.fps || 25,
      box: msg.patch || msg.box || null,
      openness: msg.openness || null,
      frames,
      idx: -1
    });
    setSpeaking(true);
    if (!STATE.firstAudio) {
      STATE.firstAudio = performance.now() - STATE.turnStart;
      if (STATE.timeline) STATE.timeline.audio = Math.round(STATE.firstAudio);
      stat(`Audio ${Math.round(STATE.firstAudio)} ms · ${msg.frames_binary || frames.length} Frames`);
    }
  }

  function tickFrames() {
    if (STATE.ctx) {
      const now = STATE.ctx.currentTime;
      let active = null;
      for (const seg of STATE.segments) {
        // Wav2Lip frames are exact mouth images: show them only while their own
        // audio is playing. The 50 ms tail is for the openness fallback, where the
        // canvas closes the mouth smoothly; with frames it kept the last (often
        // open) mouth image one frame too long.
        const tail = (seg.frames && seg.frames.length) ? 0 : 0.05;
        if (now >= seg.startAt - 0.02 && now <= seg.endsAt + tail) { active = seg; break; }
      }
      STATE.segments = STATE.segments.filter((s) => s.endsAt > now - 1);
      if (active && active.frames.length && window.noraAvatar) {
        const idx = Math.max(0, Math.min(active.frames.length - 1,
          Math.floor((now - active.startAt) * active.fps)));
        const frame = active.frames[idx];
        if (idx !== active.idx && frame && frame.ready) {
          active.idx = idx;
          window.noraAvatar.setMouthFrame(frame, active.box);
        }
      } else if (active && active.openness && active.openness.length && window.noraAvatar) {
        // model-driven mouth timing, drawn with the sharp rendered states
        const idx = Math.max(0, Math.min(active.openness.length - 1,
          Math.floor((now - active.startAt) * active.fps)));
        active.idx = idx;
        window.noraAvatar.setMouthFrame(null, null);
        window.noraAvatar.driveFromScript(active.openness[idx]);
      } else if (window.noraAvatar) {
        window.noraAvatar.setMouthFrame(null, null);
        window.noraAvatar.driveFromAudio();
      }
    }
    requestAnimationFrame(tickFrames);
  }

  function playPcm(int16) {
    const ctx = ensureAudio();
    if (STATE.muted) return;
    const frames = int16.length;
    const buffer = ctx.createBuffer(1, frames, STATE.rate);
    const chan = buffer.getChannelData(0);
    for (let i = 0; i < frames; i++) chan[i] = int16[i] / 32768;
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    connectPlaybackSource(ctx, src);
    // fixed jitter buffer: the first chunk waits, the rest follow seamlessly.
    // A short lead starves on wifi and produces exactly the choppy audio.
    if (STATE.playHead < ctx.currentTime + 0.02) {
      if (STATE.playHead > 0) STATE.underruns++;
      STATE.playHead = ctx.currentTime + (STATE.firstAudio ? STATE.lead : STATE.firstLead);
    }
    const startAt = STATE.playHead;
    src.start(startAt);
    STATE.playHead = startAt + buffer.duration;
    STATE.sources.add(src);
    setSpeaking(true);
    src.onended = () => {
      STATE.sources.delete(src);
      if (STATE.sources.size === 0) setSpeaking(false);
    };
  }

  function b64ToInt16(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new Int16Array(bytes.buffer, bytes.byteOffset, bytes.length >> 1);
  }

  function int16ToB64(buffer) {
    const bytes = new Uint8Array(buffer);
    let bin = "";
    const step = 0x8000;
    for (let i = 0; i < bytes.length; i += step) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + step));
    }
    return btoa(bin);
  }

  function progressMode(kind) {
    return STATE.progress[kind] || "dots";
  }

  function showThinking(on, mode) {
    if (mode) STATE.thinkingMode = mode;
    els.thinking.classList.toggle("on", on);
    els.thinking.classList.toggle("percent", STATE.thinkingMode === "percent");
    els.thinking.classList.toggle("none", STATE.thinkingMode === "none");
    if (on && STATE.thinkingMode === "percent") setProgress(STATE.thinkingPercent);
  }

  function setProgress(value) {
    STATE.thinkingPercent = Math.max(0, Math.min(100, Math.round(Number(value) || 0)));
    if (els.progressText) els.progressText.textContent = STATE.thinkingPercent + " %";
  }

  function caption(text, sticky) {
    if (!SHOW_CAPTION) {
      els.caption.classList.remove("on");
      els.caption.textContent = "";
      return;
    }
    if (!text) {
      els.caption.classList.remove("on");
      els.caption.textContent = "";
      return;
    }
    els.caption.textContent = text;
    els.caption.classList.add("on");
    if (!sticky) {
      clearTimeout(caption._t);
      caption._t = setTimeout(() => els.caption.classList.remove("on"), 9000);
    }
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws`);
    ws.binaryType = "arraybuffer";
    STATE.ws = ws;

    ws.onopen = () => {
      if (STATE.ws !== ws) return;
      setDot("live");
      log("verbunden.", "WS:");
    };
    ws.onclose = () => {
      if (STATE.ws !== ws) return;
      STATE.ws = null;
      const lost = els.thinking.classList.contains("on");
      setDot("err");
      showThinking(false);
      if (lost) {
        caption("");
        STATE.turn = null;
        log("getrennt, Antwort verloren – neuer Versuch in 2 s.", "WS:");
      } else {
        log("getrennt, neuer Versuch in 2 s.", "WS:");
      }
      setTimeout(connect, 2000);
    };
    ws.onerror = () => { if (STATE.ws === ws) setDot("err"); };

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer || ev.data instanceof Blob) {
        if (ev.data instanceof Blob) ev.data.arrayBuffer().then(handleFrameBinary).catch(() => {});
        else handleFrameBinary(ev.data);
        return;
      }
      let msg;
      try { msg = JSON.parse(ev.data); } catch (e) { return; }
      // messages from a turn that was already interrupted must not restart the
      // old answer; user_text announces the turn id of a new turn
      if (msg.type === "user_text") {
        if (msg.turn !== undefined) STATE.turn = msg.turn;
      } else if (msg.turn !== undefined && msg.turn !== STATE.turn &&
                 (msg.type === "segment" || msg.type === "frames_more" ||
                  msg.type === "progress" || msg.type === "reply_delta" ||
                  msg.type === "audio")) {
        return;
      }
      if (msg.type === "user_text") {
        STATE.replyText = "";
        if (STATE.timeline) STATE.timeline.text = Math.round(performance.now() - STATE.turnStart);
        log(msg.text, "Du:");
        caption("", true);
        STATE.thinkingPercent = 0;
        showThinking(true, progressMode("wav2lip"));
        setDot("busy");
      } else if (msg.type === "progress") {
        if (els.thinking.classList.contains("on") && STATE.thinkingMode === "percent") {
          setProgress(msg.value);
        }
      } else if (msg.type === "reply_delta") {
        STATE.replyText += msg.text;
        if (STATE.timeline && STATE.timeline.token === undefined) {
          STATE.timeline.token = Math.round(performance.now() - STATE.turnStart);
        }
        caption(STATE.replyText, true);
      } else if (msg.type === "segment") {
        showThinking(false);
        handleSegment(msg);
      } else if (msg.type === "frames_more") {
        const seg = findSegment(msg.id, msg.turn);
        if (seg) {
          seg.frames.push(...decodeFrames(msg.frames));
          if (msg.openness) seg.openness = (seg.openness || []).concat(msg.openness);
        }
      } else if (msg.type === "audio") {
        showThinking(false);
        if (!STATE.firstAudio) {
          STATE.firstAudio = performance.now() - STATE.turnStart;
          if (STATE.timeline) STATE.timeline.audio = Math.round(STATE.firstAudio);
          stat(`Audio ${Math.round(STATE.firstAudio)} ms`);
        }
        playPcm(b64ToInt16(msg.data));
      } else if (msg.type === "sentence_done") {
        // keep playing; nothing to do
      } else if (msg.type === "done") {
        showThinking(false);
        setDot("live");
        if (typeof msg.reply === "string") {
          STATE.replyText = msg.reply;
          if (msg.reply) {
            log(msg.reply, `${avatarName()}:`);
            caption(msg.reply);
          } else {
            caption("");
          }
        }
        if (STATE.timeline) {
          STATE.timeline.done = Math.round(performance.now() - STATE.turnStart);
          if (msg.stats) {
            STATE.timeline.server = {
              stt_ms: msg.stats.stt_ms,
              llm_first_token_ms: msg.stats.llm_first_token_ms,
              llm_ms: msg.stats.llm_ms,
              tts_first_chunk_ms: msg.stats.tts_first_chunk_ms,
              tts_ms: msg.stats.tts_ms,
              first_frame_ms: msg.stats.first_frame_ms,
              first_audio_segment_ms: msg.stats.first_audio_segment_ms
            };
          }
          window.__noraTimeline = STATE.timeline;
        }
      } else if (msg.type === "error") {
        showThinking(false);
        setDot("err");
        log(msg.message, "Fehler:");
      }
    };
  }

  function beginTurn() {
    STATE.turnStart = performance.now();
    STATE.timeline = { start: STATE.turnStart };
    STATE.firstAudio = 0;
    STATE.prevSegmentText = "";
    STATE.bargeLoudSince = 0;
    STATE.bargeLastLoud = 0;
    setPlaybackDuck(false);
    STATE.turn = null;
    STATE.playHead = STATE.ctx ? Math.max(STATE.ctx.currentTime, STATE.playHead) : 0;
    // a new turn recalibrates the Android echo gate (not every streamed segment)
    STATE.androidEchoSamples = [];
    STATE.androidEcho = null;
    STATE.androidLoudSince = 0;
    STATE.androidTtsSince = 0;
  }

  function startVideoTurn(text, image = null) {
    if (!text) return;
    const turnSeq = ++videoTurnSeq;
    const currentTurn = () => turnSeq === videoTurnSeq;
    if (STATE.videoPlaying) stopVideoPlayback();
    STATE.thinkingPercent = 0;
    showThinking(true, progressMode("video"));
    setDot("busy");
    caption(`${avatarName()} rendert ein Video …`, true);
    const started = performance.now();
    let reference = null;
    try {
      if (window.noraAvatar) reference = window.noraAvatar.captureReference({ freeze: STATE.videoFreeze });
    } catch (e) { reference = null; }
    const body = { text };
    if (image) body.image = image;
    if (reference) {
      body.reference = reference.dataUrl;
      body.reference_width = reference.width;
      body.reference_height = reference.height;
      body.reference_box = reference.box;
      // Let the bridge load the avatar for exactly this reference while the
      // server runs LLM/TTS outside VIDEO_LOCK (warm-up is non-blocking here).
      sendVideoPrewarm(reference);
    }
    const unfreeze = () => { if (window.noraAvatar) window.noraAvatar.unfreeze(); };
    fetch("/api/video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json()).then(({ job, error }) => {
      if (error || !job) throw new Error(error || "kein Auftrag");
      if (!currentTurn()) return;
      const poll = async () => {
        if (!currentTurn()) return;
        let s;
        try {
          const res = await fetch("/api/video/" + job);
          if (res.status === 404) throw new Error("Auftrag verloren");
          s = await res.json();
        } catch (e) {
          if (!currentTurn()) return;
          showThinking(false);
          setDot("err");
          caption("");
          unfreeze();
          log("Das Rendering wurde unterbrochen (Server neu gestartet oder Verbindung weg). Bitte noch einmal senden.", "Fehler:");
          return;
        }
        if (!currentTurn()) return;
        if (s.status === "done") {
          playVideo(s.video, s.reply);
          health();
          return;
        }
        if (s.status === "error") {
          showThinking(false);
          setDot("err");
          caption("");
          unfreeze();
          log(s.error, "Fehler:");
          health();
          return;
        }
        if (s.progress !== undefined) setProgress(s.progress);
        const secs = Math.round((performance.now() - started) / 1000);
        caption(`${avatarName()} rendert ein Video … ${secs} s`, true);
        health();
        setTimeout(() => { if (currentTurn()) poll(); }, 1500);
      };
      setTimeout(poll, 1500);
      health();
    }).catch((e) => {
      if (!currentTurn()) return;
      showThinking(false);
      setDot("err");
      caption("");
      unfreeze();
      log(e.message, "Fehler:");
    });
  }

  function playVideo(url, reply) {
    showThinking(false);
    setDot("live");
    // A still-running live take or its pre-roll must not be mixed with the
    // video's own audio when the video starts.
    if (STATE.recorder) discardRecording();
    STATE.speechStarted = 0;
    STATE.lastVoice = 0;
    STATE.micRing = [];
    STATE.micRingSamples = 0;
    STATE.visionFrameAtSpeech = null;
    if (videoCleanupTimer) {
      clearTimeout(videoCleanupTimer);
      videoCleanupTimer = 0;
    }
    if (videoGuardTimer) {
      clearTimeout(videoGuardTimer);
      videoGuardTimer = 0;
    }
    const fadeMs = VIDEO_CROSSFADE ? VIDEO_CROSSFADE_MS : 0;
    els.video.style.setProperty("--video-crossfade", fadeMs + "ms");
    els.video.classList.remove("on");
    els.video.onended = null;
    els.video.onerror = null;
    els.video.onpause = null;
    els.video.onloadeddata = null;
    els.video.src = url + "?t=" + Date.now();
    els.video.load();
    els.video.currentTime = 0;
    // On Android the video element's audio is not visible to the WebAudio
    // analyser used for echo calibration. Treat video playback like Nora
    // speaking so the microphone cannot transcribe her own video audio.
    STATE.videoPlaying = true;
    const reveal = () => {
      requestAnimationFrame(() => {
        if (els.video.src) els.video.classList.add("on");
      });
    };
    if (els.video.readyState >= 2) reveal();
    else els.video.addEventListener("loadeddata", reveal, {once: true});
    els.video.onended = finishVideoPlayback;
    els.video.onerror = finishVideoPlayback;
    els.video.onpause = () => {
      // Some mobile browsers pause instead of firing ended when the app is
      // backgrounded. Once audio actually played, a pause must release the
      // microphone guard; otherwise Nora would appear deaf forever.
      if (STATE.videoPlaying && (els.video.ended || els.video.currentTime > 0.05)) {
        finishVideoPlayback();
      }
    };
    const armVideoGuard = () => {
      if (videoGuardTimer) clearTimeout(videoGuardTimer);
      const duration = Number.isFinite(els.video.duration) && els.video.duration > 0
        ? els.video.duration : 30;
      videoGuardTimer = setTimeout(() => {
        const v = els.video;
        if (!STATE.videoPlaying) return;
        if (v.ended || v.paused || !Number.isFinite(v.duration) ||
            v.currentTime >= v.duration - 0.1) {
          finishVideoPlayback();
        }
      }, duration * 1000 + 2500);
    };
    els.video.addEventListener("loadedmetadata", armVideoGuard, { once: true });
    els.video.play().then(armVideoGuard).catch(() => {
      finishVideoPlayback();
    });
    if (window.noraAvatar) window.noraAvatar.unfreeze();
    if (reply) {
      log(reply, `${avatarName()}:`);
      caption(reply);
    }
  }

  function finishVideoPlayback() {
    if (!STATE.videoPlaying && !els.video.classList.contains("on")) return;
    STATE.videoPlaying = false;
    if (videoGuardTimer) {
      clearTimeout(videoGuardTimer);
      videoGuardTimer = 0;
    }
    els.video.onended = null;
    els.video.onerror = null;
    els.video.onpause = null;
    els.video.classList.remove("on");
    // Never let the video's own tail become the start of a microphone take.
    STATE.micRing = [];
    STATE.micRingSamples = 0;
    STATE.speechStarted = 0;
    STATE.lastVoice = 0;
    STATE.visionFrameAtSpeech = null;
    const fadeMs = VIDEO_CROSSFADE ? VIDEO_CROSSFADE_MS : 0;
    const cleanup = () => {
      if (els.video.classList.contains("on")) return;
      els.video.removeAttribute("src");
      els.video.load();
    };
    if (videoCleanupTimer) clearTimeout(videoCleanupTimer);
    if (fadeMs > 0) videoCleanupTimer = setTimeout(cleanup, fadeMs + 50);
    else cleanup();
  }

  function stopVideoPlayback() {
    if (!STATE.videoPlaying && !els.video.src) return;
    STATE.videoPlaying = false;
    els.video.onended = null;
    els.video.onerror = null;
    els.video.onpause = null;
    if (videoGuardTimer) {
      clearTimeout(videoGuardTimer);
      videoGuardTimer = 0;
    }
    try { els.video.pause(); } catch (_) {}
    try { els.video.currentTime = 0; } catch (_) {}
    els.video.classList.remove("on");
    const fadeMs = VIDEO_CROSSFADE ? VIDEO_CROSSFADE_MS : 0;
    const cleanup = () => {
      if (els.video.classList.contains("on")) return;
      els.video.removeAttribute("src");
      els.video.load();
    };
    if (videoCleanupTimer) {
      clearTimeout(videoCleanupTimer);
      videoCleanupTimer = 0;
    }
    if (fadeMs > 0) videoCleanupTimer = setTimeout(cleanup, fadeMs + 50);
    else cleanup();
  }

  function send(obj) {
    if (STATE.ws && STATE.ws.readyState === 1) {
      STATE.ws.send(JSON.stringify(obj));
      return true;
    }
    log("keine Verbindung", "Fehler:");
    return false;
  }

  async function openDesktopMicrophone(baseAudio) {
    const badMic = /(phone|handy|telefon|android|iphone|ipad|ios|link to windows|phone link|your phone|samsung|galaxy|pixel|oneplus|xiaomi|huawei|honor|motorola|\bs\d{2}\b|nvidia broadcast|broadcast|virtual|virtuell|obs|manycam|droidcam|iriun|epoccam|camscanner|continuity|steam streaming|voicemeeter|vb-audio|virtual cable)/i;
    const listInputs = async () => {
      try {
        return (await navigator.mediaDevices.enumerateDevices())
          .filter((d) => d.kind === "audioinput" && d.deviceId);
      } catch (_) { return []; }
    };
    const usable = (devices) => devices.filter((d) => d.label && !badMic.test(d.label));
    const openExact = (device) => navigator.mediaDevices.getUserMedia({
      audio: { ...baseAudio, deviceId: { exact: device.deviceId } },
      video: false,
    });
    let lastError = null;
    for (const device of usable(await listInputs())) {
      try { return await openExact(device); }
      catch (error) { lastError = error; }
    }
    // Before mic permission labels are empty. Open the default once, inspect
    // the actual label, and replace a virtual/phone default with a physical PC
    // microphone (the default here is often the silent NVIDIA Broadcast mic).
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: baseAudio, video: false });
      const actual = (stream.getAudioTracks()[0] || {}).label || "";
      if (!badMic.test(actual)) return stream;
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
      const candidates = usable(await listInputs());
      for (const device of candidates) {
        try { return await openExact(device); }
        catch (error) { lastError = error; }
      }
      const noPhysical = new Error("Kein physisches PC-Mikrofon gefunden. Bitte in Windows das LifeCam-/PC-Mikrofon als Standardmikrofon wählen.");
      noPhysical.name = "NoPhysicalMicrophoneError";
      throw noPhysical;
    } catch (error) {
      if (stream) stream.getTracks().forEach((t) => t.stop());
      throw error || lastError || new Error("Mikrofon konnte nicht gestartet werden.");
    }
  }

  async function openMicStream() {
    if (STATE.micStream) return STATE.micStream;
    if (MIC_PROMISE) return MIC_PROMISE;
    MIC_PROMISE = (async () => {
      let stream = null;
      let mctx = null;
      try {
        const baseAudio = IS_ANDROID
            // Chrome on Android switches to "call" audio mode (MODE_IN_COMMUNICATION)
            // as soon as any input processing is enabled. The hardware volume keys
            // then control the call volume and the media stream stays at a fixed,
            // loud level. With all processing off Chrome stays in normal media mode,
            // so the volume keys adjust the media volume.
            ? { echoCancellation: false, noiseSuppression: false,
                autoGainControl: false, channelCount: 1 }
            : { echoCancellation: true, noiseSuppression: true,
                autoGainControl: true, channelCount: 1 };
        stream = IS_ANDROID
          ? await navigator.mediaDevices.getUserMedia({ audio: baseAudio, video: false })
          : await openDesktopMicrophone(baseAudio);
        STATE.micStream = stream;
        try {
          mctx = new (window.AudioContext || window.webkitAudioContext)({sampleRate: 16000});
        } catch (e) {
          mctx = ensureAudio();
        }
        if (mctx.state === "suspended") mctx.resume().catch(() => {});
        STATE.micCtx = mctx;
        STATE.micCtxOwned = mctx !== STATE.ctx;
        STATE.micRate = mctx.sampleRate || 16000;
        STATE.micRing = [];
        STATE.micRingSamples = 0;
        const src = mctx.createMediaStreamSource(stream);
        STATE.micSource = src;
        let node;
        if (mctx.audioWorklet && window.AudioWorkletNode) {
          await mctx.audioWorklet.addModule("/web/mic-worklet.js");
          node = new AudioWorkletNode(mctx, "nora-mic", {
            numberOfInputs: 1,
            numberOfOutputs: 1,
            channelCount: 1,
            channelCountMode: "explicit",
          });
          node.port.onmessage = (ev) => {
            handleMicBlock(ev.data.samples, Number(ev.data.rms) || 0);
          };
        } else {
          // Older browsers without AudioWorklet still get PCM capture; the
          // ScriptProcessor is deprecated but works everywhere relevant.
          node = mctx.createScriptProcessor(1024, 1, 1);
          node.onaudioprocess = (ev) => {
            const input = ev.inputBuffer.getChannelData(0);
            const samples = new Float32Array(input);
            let sum = 0;
            for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
            handleMicBlock(samples, Math.sqrt(sum / samples.length));
          };
        }
        const sink = mctx.createGain();
        sink.gain.value = 0;
        src.connect(node);
        node.connect(sink);
        sink.connect(mctx.destination);
        STATE.micNode = node;
        STATE.micSink = sink;
        return stream;
      } catch (e) {
        if (stream) stream.getTracks().forEach((t) => t.stop());
        if (STATE.micStream === stream) STATE.micStream = null;
        if (mctx && mctx !== STATE.ctx) { try { mctx.close(); } catch (err) {} }
        STATE.micCtx = null;
        STATE.micCtxOwned = false;
        STATE.micSource = null;
        STATE.micNode = null;
        STATE.micSink = null;
        MIC_PROMISE = null;
        throw e;
      }
    })();
    try {
      return await MIC_PROMISE;
    } catch (e) {
      MIC_PROMISE = null;
      throw e;
    }
  }

  function closeMicCapture() {
    try { if (STATE.micNode && STATE.micNode.port) STATE.micNode.port.onmessage = null; } catch (e) {}
    try { if (STATE.micNode) STATE.micNode.disconnect(); } catch (e) {}
    try { if (STATE.micSink) STATE.micSink.disconnect(); } catch (e) {}
    try { if (STATE.micSource) STATE.micSource.disconnect(); } catch (e) {}
    if (STATE.micCtx && STATE.micCtxOwned) { try { STATE.micCtx.close(); } catch (e) {} }
    STATE.micCtx = null;
    STATE.micCtxOwned = false;
    STATE.micSource = null;
    STATE.micNode = null;
    STATE.micSink = null;
    STATE.micAnalyser = null;
    STATE.micRing = [];
    STATE.micRingSamples = 0;
  }

  async function prewarmMic() {
    if (!PREWARM_MIC || IS_ANDROID || STATE.micStream || MIC_PROMISE ||
        STATE.alwaysOn || STATE.micWanted) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    if (!navigator.permissions || !navigator.permissions.query) return;
    try {
      const perm = await navigator.permissions.query({ name: "microphone" });
      if (perm.state !== "granted" || !PREWARM_MIC) return;
      const stream = await openMicStream();
      // hold the already-open stream but do not capture until the mic is switched on
      if (!STATE.alwaysOn && !STATE.micWanted && STATE.micStream === stream) {
        stream.getAudioTracks().forEach((t) => { t.enabled = false; });
      }
    } catch (e) {
      // no permission/device yet: the click will handle it as before
    }
  }

  async function startMic() {
    STATE.micWanted = true;
    try {
      if (!STATE.micStream) {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
          const secure = window.isSecureContext;
          log(secure
            ? "Dieser Browser gibt kein Mikrofon frei. Textfeld funktioniert."
            : "HTTP erlaubt kein Mikrofon. öffne https://" + location.hostname + ":8443/setup und installiere dort das Zertifikat.", "Mikrofon:");
          els.mic.classList.add("blocked");
          throw new Error(secure
            ? "Dieser Browser gibt kein Mikrofon frei."
            : "HTTP erlaubt kein Mikrofon - bitte über https://" + location.hostname + ":8443/ öffnen.");
        }
        await openMicStream();
      }
      STATE.micStream.getAudioTracks().forEach((t) => { t.enabled = true; });
      STATE.speechStarted = 0;
      STATE.lastVoice = 0;
      STATE.visionFrameAtSpeech = null;
    } catch (e) {
      STATE.micWanted = false;
      throw e;
    }
  }

  async function startVision() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error(window.isSecureContext
        ? "Dieser Browser gibt keine Kamera frei."
        : "HTTP erlaubt keine Kamera. Öffne https://" + location.hostname + ":8443/ und installiere dort das Zertifikat.");
    }
    // Release any stale stream from an earlier failed/aborted attempt before
    // asking Windows for the camera again.
    if (STATE.visionStream) {
      try { STATE.visionStream.getTracks().forEach((t) => t.stop()); } catch (_) {}
      STATE.visionStream = null;
    }
    if (els.visionVideo) {
      try { els.visionVideo.pause(); } catch (_) {}
      els.visionVideo.srcObject = null;
    }
    const PHONE_CAMERA_RE = /(phone|handy|telefon|android|iphone|ipad|ios|link to windows|phone link|your phone|smartphone|mobil|mobile|droidcam|iriun|epoccam|camscanner|continuity|ivcam|camo|samsung|galaxy|pixel|oneplus|xiaomi|huawei|honor|motorola|\bs\d{2}\b)/i;
    const VIRTUAL_CAMERA_RE = /(virtual|virtuell|obs|manycam|snap camera|nvidia broadcast|broadcast|reaction|dummy)/i;
    let devices = [];
    try {
      devices = (await navigator.mediaDevices.enumerateDevices())
        .filter((d) => d.kind === "videoinput" && d.deviceId);
    } catch (_) { /* labels/device ids may be restricted before permission */ }
    const usable = devices.filter((d) => !PHONE_CAMERA_RE.test(d.label || ""));
    if (devices.length && !usable.length) {
      const phoneOnly = new Error("Nur Handy-Kameras gefunden");
      phoneOnly.name = "PhoneCameraError";
      throw phoneOnly;
    }
    const physical = usable.filter((d) => !VIRTUAL_CAMERA_RE.test(d.label || ""));
    const selected = physical.length ? physical : usable;
    let attempts = selected.slice(0, 3).map((device) => ({
      video: { deviceId: { exact: device.deviceId }, width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    }));
    if (!attempts.length) {
      attempts = [
        { video: { facingMode: { ideal: "user" }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false },
        { video: true, audio: false },
      ];
    }
    async function openCameraWithTimeout(constraints, timeoutMs = 6000) {
      let timer = 0;
      const pending = navigator.mediaDevices.getUserMedia(constraints);
      try {
        return await Promise.race([
          pending,
          new Promise((_, reject) => {
            timer = setTimeout(() => {
              const error = new Error("Kamera antwortet nicht (Zeitüberschreitung)");
              error.name = "NotReadableError";
              reject(error);
            }, timeoutMs);
          }),
        ]);
      } catch (error) {
        // If a hung driver resolves after the timeout, release that late stream.
        pending.then((late) => late.getTracks().forEach((t) => t.stop())).catch(() => {});
        throw error;
      } finally {
        clearTimeout(timer);
      }
    }
    let stream = null;
    try {
      let lastError = null;
      for (let i = 0; i < attempts.length && !stream; i++) {
        try {
          const candidate = await openCameraWithTimeout(attempts[i], 6000);
          const actual = (candidate.getVideoTracks()[0] || {}).label || "";
          if (PHONE_CAMERA_RE.test(actual)) {
            candidate.getTracks().forEach((t) => t.stop());
            const phoneError = new Error("Handy-Kamera statt PC-Webcam");
            phoneError.name = "PhoneCameraError";
            lastError = phoneError;
            continue;
          }
          stream = candidate;
        } catch (error) {
          lastError = error;
          // A denied permission cannot be fixed by trying more constraints.
          if (error && (error.name === "NotAllowedError" || error.name === "SecurityError")) break;
          if (i + 1 < attempts.length) await new Promise((resolve) => setTimeout(resolve, 250));
        }
      }
      if (!stream) throw lastError || new Error("Kamera konnte nicht gestartet werden.");
      const video = els.visionVideo;
      if (!video) throw new Error("Kamera-Element fehlt.");
      video.srcObject = stream;
      video.muted = true;
      await video.play().catch(() => {});
      if (!video.videoWidth) {
        await new Promise((resolve) => {
          if (video.readyState >= 2) return resolve();
          let done = false;
          const finish = () => { if (!done) { done = true; resolve(); } };
          video.addEventListener("loadeddata", finish, { once: true });
          setTimeout(finish, 2000);
        });
      }
      if (!video.videoWidth) throw new Error("Kamera liefert kein Bild.");
      STATE.visionStream = stream;
      STATE.visionOn = true;
      els.eye.classList.add("on");
      setTip(els.eye, "Vision aus");
    } catch (e) {
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (els.visionVideo) els.visionVideo.srcObject = null;
      throw e;
    }
  }

  function stopVision() {
    if (STATE.visionStream) STATE.visionStream.getTracks().forEach((t) => t.stop());
    STATE.visionStream = null;
    STATE.visionOn = false;
    STATE.visionFrameAtSpeech = null;
    if (els.visionVideo) {
      try { els.visionVideo.pause(); } catch (e) {}
      els.visionVideo.srcObject = null;
    }
    els.eye.classList.remove("on");
    setTip(els.eye, "Vision ein");
  }

  function captureVisionFrame() {
    if (!STATE.visionOn || !STATE.visionStream) return null;
    const video = els.visionVideo;
    if (!video || !video.videoWidth || !video.videoHeight) return null;
    const scale = Math.min(1, VISION_MAX_SIDE / Math.max(video.videoWidth, video.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    if (VISION_MIRROR) {
      ctx.translate(canvas.width, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    try {
      return canvas.toDataURL("image/jpeg", VISION_JPEG_QUALITY);
    } catch (e) {
      return null;
    }
  }

  // TTS level from ANDROID_ECHO_DELAY_MS ago: the acoustic echo in the mic is
  // based on the speaker signal that was audible earlier, not on window.__lvl
  // at this instant.
  function ttsDelayed(now) {
    const target = now - ANDROID_ECHO_DELAY_MS;
    const h = STATE.ttsHistory;
    for (let i = h.length - 1; i >= 0; i--) {
      if (h[i].t <= target) return h[i].level;
    }
    return 0;
  }

  // Android speech interrupt without echo cancellation: learn how loud Nora's
  // own speaker signal arrives in the microphone, using the delayed TTS level,
  // then require clearly more than that for a sustained moment. Calibration
  // samples the first frames in which the delayed TTS signal is audible and
  // takes a high percentile (user speech can only add to the echo, never
  // subtract); the echo ratio then drifts slowly while listening.
  function androidThreshold(tts) {
    const adaptive = Math.max(ANDROID_INTERRUPT_MIN,
      STATE.androidEcho * tts * ANDROID_INTERRUPT_MARGIN);
    // android_interrupt_threshold is an absolute upper bound (0 = off). Lower
    // values make the mobile gate more sensitive without touching the desktop.
    return ANDROID_INTERRUPT_THRESHOLD > 0
      ? Math.min(adaptive, ANDROID_INTERRUPT_THRESHOLD)
      : adaptive;
  }

  function androidInterrupt(rms, now) {
    const ttsNow = Number(window.__lvl) || 0;
    const tts = ttsDelayed(now);
    if (ttsNow > 0.02 && !STATE.androidTtsSince) STATE.androidTtsSince = now;
    if (!STATE.androidTtsSince) return false;
    if (STATE.androidEcho === null) {
      if (tts > 0.03) {
        STATE.androidEchoSamples.push(Math.min(4, Math.max(0.02, rms / tts)));
        if (STATE.androidEchoSamples.length >= ANDROID_ECHO_SAMPLES) {
          const sorted = STATE.androidEchoSamples.slice().sort((a, b) => a - b);
          // upper quartile + 20 % safety margin: prefers missing a barge-in
          // over letting Nora interrupt herself
          const picked = sorted[Math.floor((sorted.length - 1) * 0.75)] * 1.2;
          STATE.androidEcho = Math.min(4, Math.max(0.08, picked));
        }
      }
      if (window.__noraMic) {
        window.__noraMic.echo = STATE.androidEcho;
        window.__noraMic.ttsDelayed = tts;
        window.__noraMic.delay = ANDROID_ECHO_DELAY_MS;
        window.__noraMic.warmup = ANDROID_ECHO_WARMUP_MS;
      }
      return false;
    }
    if (now - STATE.androidTtsSince < ANDROID_ECHO_WARMUP_MS) return false;
    const threshold = androidThreshold(tts);
    if (window.__noraMic) {
      window.__noraMic.echo = STATE.androidEcho;
      window.__noraMic.threshold = threshold;
      window.__noraMic.cap = ANDROID_INTERRUPT_THRESHOLD;
      window.__noraMic.ttsDelayed = tts;
      window.__noraMic.delay = ANDROID_ECHO_DELAY_MS;
      window.__noraMic.warmup = ANDROID_ECHO_WARMUP_MS;
    }
    if (rms > threshold) {
      if (!STATE.androidLoudSince) STATE.androidLoudSince = now;
      if (now - STATE.androidLoudSince >= ANDROID_INTERRUPT_SUSTAIN_MS) {
        STATE.androidLoudSince = 0;
        return true;
      }
    } else {
      STATE.androidLoudSince = 0;
      if (tts > 0.03) {
        const ratio = Math.min(4, Math.max(0.02, rms / tts));
        STATE.androidEcho = Math.min(4, Math.max(0.08,
          0.98 * STATE.androidEcho + 0.02 * ratio));
      }
    }
    return false;
  }

  function pushMicRing(samples) {
    STATE.micRing.push(samples);
    STATE.micRingSamples += samples.length;
    const max = Math.ceil((STATE.micRate || 16000) * 0.36);
    while (STATE.micRing.length > 1 && STATE.micRingSamples > max) {
      const dropped = STATE.micRing.shift();
      STATE.micRingSamples -= dropped.length;
    }
  }

  function micSamplesToInt16B64(samples) {
    const i16 = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
      i16[i] = Math.max(-1, Math.min(1, samples[i])) * 32767;
    }
    return int16ToB64(i16.buffer);
  }

  function sendAudioBlock(samples) {
    return send({ type: "audio_chunk", data: micSamplesToInt16B64(samples) });
  }

  function startAudioTx(rec) {
    if (!rec || rec._txStarted || STATE.videoMode) return;
    rec._txStarted = true;
    send({ type: "audio_start", rate: STATE.micRate || 16000 });
    for (const block of rec.blocks) sendAudioBlock(block);
  }

  function encodeWavBlocks(blocks, rate) {
    let total = 0;
    for (const block of blocks) total += block.length;
    const buf = new ArrayBuffer(44 + total * 2);
    const view = new DataView(buf);
    const str = (off, text) => {
      for (let i = 0; i < text.length; i++) view.setUint8(off + i, text.charCodeAt(i));
    };
    str(0, "RIFF");
    view.setUint32(4, 36 + total * 2, true);
    str(8, "WAVE");
    str(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    str(36, "data");
    view.setUint32(40, total * 2, true);
    let off = 44;
    for (const block of blocks) {
      for (let i = 0; i < block.length; i++, off += 2) {
        view.setInt16(off, Math.max(-1, Math.min(1, block[i])) * 32767, true);
      }
    }
    return new Uint8Array(buf);
  }

  function maybeStartInterruptCandidate(rms, now) {
    if (!STATE.speaking || !STATE.alwaysOn || STATE.recorder || !STATE.micStream) return;
    let gate = 0.04;
    if (IS_ANDROID) {
      const tts = ttsDelayed(now);
      gate = STATE.androidEcho !== null
        ? androidThreshold(tts)
        : ANDROID_INTERRUPT_MIN;
    }
    // Start a throw-away capture at the first loud frame while Nora speaks; it
    // already contains the pre-roll. If the voice gate confirms an interruption,
    // the same take is promoted and streamed from its beginning.
    if (rms > gate) beginRecording(true);
  }

  function handleMicBlock(samples, rms) {
    if (!STATE.micStream || !STATE.alwaysOn) return;
    // Video audio is played by the video element and can leak into the mic
    // (especially on desktop speakers). Ignore all mic input while a video is
    // playing; only an explicit mic tap interrupts the video and starts a
    // fresh take after playback has stopped.
    if (STATE.videoPlaying && els.video &&
        (els.video.ended || (els.video.paused && els.video.currentTime > 0.05))) {
      // Safety net: an ended/paused video must never keep the microphone
      // guard latched if an ended event was missed by the browser.
      finishVideoPlayback();
    }
    if (STATE.videoPlaying) {
      if (STATE.recorder) discardRecording();
      return;
    }
    const now = performance.now();
    const active = STATE.recorder;
    if (active) active.blocks.push(samples);
    pushMicRing(samples);
    window.__noraMic = { rms: Math.max(window.__noraMic ? window.__noraMic.rms : 0, rms),
                         cur: rms, recording: !!STATE.recorder };
    if (active && active._txStarted) sendAudioBlock(samples);
    if (IS_ANDROID && (STATE.speaking || STATE.videoPlaying)) {
      try {
        // Video playback uses the video element, not the WebAudio analyser
        // that calibrates the Android echo gate. Without this guard the
        // delayed TTS level looks like silence and Nora interrupts herself
        // on her own video audio in an endless loop. Live mode keeps the
        // existing automatic voice barge-in.
        if (ANDROID_VOICE_INTERRUPT && !STATE.videoMode && STATE.speaking) {
          maybeStartInterruptCandidate(rms, now);
          if (androidInterrupt(rms, now)) interruptSpeech();
        }
      } catch (e) {
        // never let a gate hiccup kill the microphone path
        console.error("Android echo gate:", e);
        STATE.androidEcho = null;
        STATE.androidEchoSamples = [];
      }
      return;
    }
    // while Nora speaks the microphone also hears her; echo cancellation takes
    // most of it, so interruption needs a clearly louder voice than normal
    // Android runs the microphone with echo cancellation, noise suppression
    // and AGC disabled (to keep Chrome out of call-audio mode). Its raw input
    // is therefore noticeably quieter than the processed desktop signal; the
    // desktop gate dropped normal first Android utterances as silence.
    const voiceGate = IS_ANDROID ? 0.022 : (STATE.speaking ? 0.04 : 0.045);
    if (rms > voiceGate) {
      if (!STATE.speechStarted) {
        STATE.speechStarted = now;
        if (window.noraAvatar) window.noraAvatar.setListening(true);
      }
      // Also capture for a take already started by a mic tap (video interrupt):
      // beginRecording() sets speechStarted before the first spoken frame, so
      // tying capture only to !speechStarted would send no/current image and the
      // LLM would fall back to old descriptions from chat history.
      if (STATE.visionOn && !STATE.visionFrameAtSpeech) {
        STATE.visionFrameAtSpeech = captureVisionFrame();
      }
      STATE.lastVoice = now;
      if (!STATE.recorder && !STATE.speaking) beginRecording(false);
      if (STATE.recorder) {
        STATE.recorder._voicedSamples =
          (STATE.recorder._voicedSamples || 0) + samples.length;
      }
      if (STATE.speaking) {
        maybeStartInterruptCandidate(rms, now);
        if (!STATE.bargeLoudSince) {
          STATE.bargeLoudSince = now;
          STATE.bargeLastLoud = now;
          setPlaybackDuck(true);
        } else {
          STATE.bargeLastLoud = now;
        }
        if (now - STATE.bargeLoudSince >= DESKTOP_INTERRUPT_SUSTAIN_MS) {
          STATE.bargeLoudSince = 0;
          STATE.bargeLastLoud = 0;
          setPlaybackDuck(false);
          interruptSpeech();
        }
      }
      els.mic.classList.add("rec");
    } else {
      if (STATE.bargeLoudSince && now - STATE.bargeLastLoud > DESKTOP_INTERRUPT_GRACE_MS) {
        STATE.bargeLoudSince = 0;
        STATE.bargeLastLoud = 0;
        setPlaybackDuck(false);
        discardInterruptCandidate();
      }
      if (STATE.speechStarted && now - STATE.lastVoice > VAD_SILENCE_MS) finishRecording();
    }
  }

  function beginRecording(candidate = false) {
    if (STATE.recorder || !STATE.micCtx) return;
    const now = performance.now();
    if (!candidate) STATE.speechStarted = now;
    else if (!STATE.speechStarted) STATE.speechStarted = now;
    STATE.lastVoice = now;
    STATE.recordStart = now;
    STATE.recorder = {
      _candidate: !!candidate,
      _discard: false,
      _txStarted: false,
      _voicedSamples: 0,
      blocks: STATE.micRing.slice(),
      startAt: now
    };
    setDot("live");
    if (!candidate) startAudioTx(STATE.recorder);
  }

  async function finishRecording() {
    const rec = STATE.recorder;
    if (!rec) return;
    STATE.recorder = null;
    STATE.speechStarted = 0;
    els.mic.classList.remove("rec");
    if (window.noraAvatar) window.noraAvatar.setListening(false);
    if (rec._candidate || rec._discard) {
      if (rec._txStarted) send({ type: "audio_cancel" });
      return;
    }
    // Ignore a lone click/pop or brief tail. Real speech needs at least
    // 200 ms of blocks above the voice gate before it may reach Whisper; this
    // prevents silence from becoming "Vielen Dank."/"Hohoho.".
    const minVoiced = Math.round((STATE.micRate || 16000) * 0.20);
    if ((rec._voicedSamples || 0) < minVoiced) {
      if (rec._txStarted) send({ type: "audio_cancel" });
      STATE.visionFrameAtSpeech = null;
      return;
    }
    // Use the frame from the END of the utterance. A user often raises or turns
    // the object while starting to speak; the first voiced block can still show
    // a closed/empty hand, while the latest frame shows what they mean.
    if (STATE.visionOn) {
      const latest = captureVisionFrame();
      if (latest) STATE.visionFrameAtSpeech = latest;
    }
    const image = STATE.visionFrameAtSpeech;
    STATE.visionFrameAtSpeech = null;
    if (STATE.videoMode) {
      const wav = encodeWavBlocks(rec.blocks, STATE.micRate || 16000);
      const fd = new FormData();
      fd.append("file", new Blob([wav], { type: "audio/wav" }), "mic.wav");
      try {
        const r = await fetch("/api/stt", { method: "POST", body: fd });
        const d = await r.json();
        if (d.text) {
          log(d.text, "Du:");
          startVideoTurn(d.text, image);
        }
      } catch (e) {
        log(e.message, "Fehler:");
      }
      return;
    }
    if (!rec._txStarted) startAudioTx(rec);
    beginTurn();
    const end = { type: "audio_end" };
    if (image) end.image = image;
    send(end);
  }

  function discardRecording() {
    const rec = STATE.recorder;
    if (!rec) return;
    STATE.recorder = null;
    STATE.speechStarted = 0;
    els.mic.classList.remove("rec");
    if (window.noraAvatar) window.noraAvatar.setListening(false);
    STATE.visionFrameAtSpeech = null;
    if (rec._txStarted) send({ type: "audio_cancel" });
  }

  async function interruptVideoForMic() {
    const micWasOn = STATE.alwaysOn;
    interruptSpeech();  // stops the video element before the fresh take starts
    if (STATE.recorder) discardRecording();
    STATE.micRing = [];
    STATE.micRingSamples = 0;
    STATE.speechStarted = 0;
    STATE.lastVoice = 0;
    STATE.visionFrameAtSpeech = null;
    log("Video unterbrochen.", "Info:");
    // Do not start a recorder here: it would finalize silence after VAD and
    // Whisper can hallucinate "Vielen Dank." from that. Wait for the first real
    // voiced block; handleMicBlock then starts the take and captures Vision.
    return micWasOn;
  }

  els.mic.addEventListener("click", async () => {
    ensureAudio();
    if (STATE.videoPlaying) {
      const micWasOn = STATE.alwaysOn;
      await interruptVideoForMic();
      if (micWasOn) return;
    }
    if (STATE.alwaysOn && STATE.speaking) {
      // reliable fallback on phones: tapping the mic while she speaks stops
      // the answer immediately and keeps listening (voice barge-in optional)
      const hadRecorder = !!STATE.recorder;
      interruptSpeech();
      if (!hadRecorder && STATE.micCtx && !STATE.recorder) {
        // Android has automatic voice interruption disabled (no echo
        // cancellation). Clear the old pre-roll; the next voiced block starts
        // the fresh take (starting one on tap would submit silence to STT).
        STATE.micRing = [];
        STATE.micRingSamples = 0;
        STATE.speechStarted = 0;
        STATE.lastVoice = 0;
      }
      log("Antwort unterbrochen.", "Info:");
      return;
    }
    if (STATE.alwaysOn) {
      STATE.alwaysOn = false;
      STATE.micWanted = false;
      els.mic.classList.remove("on", "rec");
      discardRecording();               // a take in progress is thrown away
      if (STATE.micStream) {
        STATE.micStream.getTracks().forEach((t) => t.stop());
        STATE.micStream = null;
        closeMicCapture();
        MIC_PROMISE = null;
      }
      log("Mikrofon aus.", "Info:");
      setTip(els.mic, "Mikrofon ein");
      return;
    }
    if (STATE.recorder) {
      finishRecording();
      return;
    }
    try {
      await startMic();
      STATE.alwaysOn = true;
      els.mic.classList.add("on");
      log("Mikrofon ein.", "Info:");
      setTip(els.mic, "Mikrofon aus");
    } catch (e) {
      log(e.message, "Mikrofon:");
    }
  });

  els.mute.addEventListener("click", () => {
    STATE.muted = !STATE.muted;
    // Audio ist standardmäßig aktiv; nur "Audio aus" ist stumm.
    els.mute.classList.toggle("on", !STATE.muted);
    setTip(els.mute, STATE.muted ? "Audio ein" : "Audio aus");
    if (STATE.muted) stopPlayback();
    renderMetrics();
    log(STATE.muted ? "Audio aus." : "Audio ein.", "Info:");
  });

  els.videoBtn.addEventListener("click", () => {
    STATE.videoMode = !STATE.videoMode;
    els.videoBtn.classList.toggle("on", STATE.videoMode);
    setTip(els.videoBtn, STATE.videoMode ? "Video-Modus aus" : "Video-Modus ein",
           STATE.videoMode ? "Video-Modus aus" : "Video-Modus ein");
    log(STATE.videoMode
      ? "Video-Modus ein."
      : "Video-Modus aus.", "Info:");
    setServerVideoMode(STATE.videoMode);
    if (STATE.videoMode) scheduleVideoPrewarm(60);
    renderMetrics();
  });

  function setServerVideoMode(enabled) {
    fetch("/api/video/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !!enabled }),
    }).catch(() => {});
  }

  let prewarmTimer = 0;
  let prewarmBusy = false;
  let prewarmQueuedRef = null;
  async function sendVideoPrewarm(reference) {
    if (!reference || !reference.width || !reference.height || !STATE.videoMode) return;
    if (prewarmBusy) {
      prewarmQueuedRef = reference; // always keep only the newest viewport/reference
      return;
    }
    prewarmBusy = true;
    try {
      await fetch("/api/video/prewarm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          width: reference.width,
          height: reference.height,
          reference: reference.dataUrl,
        }),
      });
    } catch (_) { /* prewarm is best-effort; the video job still works */ }
    finally {
      prewarmBusy = false;
      const next = prewarmQueuedRef;
      prewarmQueuedRef = null;
      if (next && STATE.videoMode) sendVideoPrewarm(next);
    }
  }
  async function prewarmVideoEngine() {
    if (!STATE.videoMode) return;
    // Wait until the avatar canvas exists, then warm AVTR-1 for the exact
    // browser viewport dimensions and the current clean reference frame.
    for (let attempt = 0; attempt < 40; attempt++) {
      if (!STATE.videoMode) return;
      try {
        const ref = window.noraAvatar ? window.noraAvatar.captureReference({ freeze: false }) : null;
        if (ref && ref.width && ref.height) {
          await sendVideoPrewarm(ref);
          return;
        }
      } catch (_) { /* retry while the avatar is still initializing */ }
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
  }
  function scheduleVideoPrewarm(delay = 500) {
    if (prewarmTimer) clearTimeout(prewarmTimer);
    prewarmTimer = 0;
    if (!STATE.videoMode) return;
    prewarmTimer = setTimeout(() => {
      prewarmTimer = 0;
      prewarmVideoEngine();
    }, Math.max(0, delay));
  }
  window.addEventListener("resize", () => {
    if (STATE.videoMode) scheduleVideoPrewarm(600);
  });

  els.eye.addEventListener("click", async () => {
    if (STATE.visionStarting) return;
    if (STATE.visionOn) {
      stopVision();
      log("Vision aus.", "Info:");
      return;
    }
    STATE.visionStarting = true;
    try {
      await startVision();
      log("Vision ein.", "Info:");
    } catch (e) {
      stopVision();
      const kind = e && e.name;
      const detail = e && e.message ? String(e.message) : "";
      let message = "Kamera nicht verfügbar.";
      if (kind === "NotAllowedError" || kind === "SecurityError") {
        message = "Kamerazugriff wurde verweigert. Bitte die Kamera-Berechtigung im Browser erlauben.";
      } else if (kind === "PhoneCameraError") {
        message = "Es wurde nur eine Handy-Kamera gefunden. Bitte die PC-Webcam als Standardkamera wählen oder freigeben und erneut versuchen.";
      } else if (kind === "NotFoundError" || kind === "DevicesNotFoundError") {
        message = "Keine Kamera gefunden.";
      } else if (kind === "NotReadableError" || kind === "TrackStartError" || /could not start video source/i.test(detail)) {
        message = "Kamera ist belegt oder konnte nicht gestartet werden. Bitte eine andere App/einen anderen Tab mit Kamerazugriff schließen und erneut versuchen.";
      } else if (kind === "OverconstrainedError") {
        message = "Die Kamera unterstützt die angeforderte Auflösung nicht.";
      } else if (detail) {
        message = detail;
      }
      log(message, "Kamera:");
    } finally {
      STATE.visionStarting = false;
    }
  });

  // Setup opens as an in-page modal: no navigation, no WebSocket reconnect and
  // no restart of microphone, camera or conversation state.
  let setupLoaded = false;
  let setupOpener = null;
  function isSetupOpen() {
    return !!(els.setupOverlay && !els.setupOverlay.hidden);
  }
  async function openSetup() {
    if (!els.setupOverlay || isSetupOpen()) return;
    setupOpener = document.activeElement;
    els.setupOverlay.hidden = false;
    document.body.classList.add("setup-open");
    if (els.setupClose) {
      requestAnimationFrame(() => {
        try { els.setupClose.focus({ preventScroll: true }); } catch (_) { els.setupClose.focus(); }
      });
    }
    if (setupLoaded) return;
    try {
      const response = await fetch("/setup", { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const body = doc.querySelector(".setup-body");
      if (!body) throw new Error("Setup-Inhalt fehlt");
      els.setupBody.innerHTML = body.innerHTML;
      const build = doc.querySelector(".build");
      els.setupBuild.textContent = build
        ? build.textContent.trim()
        : (lastHealth && lastHealth.build ? "Build " + lastHealth.build : "");
      setupLoaded = true;
    } catch (error) {
      els.setupBody.textContent = "";
      const p = document.createElement("p");
      p.textContent = "Setup konnte nicht geladen werden: " + error.message;
      els.setupBody.appendChild(p);
    }
  }
  function closeSetup() {
    if (!isSetupOpen()) return;
    els.setupOverlay.hidden = true;
    document.body.classList.remove("setup-open");
    if (setupOpener && typeof setupOpener.focus === "function") {
      try { setupOpener.focus({ preventScroll: true }); } catch (_) { setupOpener.focus(); }
    }
  }
  if (els.setupBtn) {
    els.setupBtn.addEventListener("click", (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      openSetup();
    });
  }
  if (els.setupOverlay) {
    els.setupOverlay.addEventListener("click", (event) => {
      if (event.target === els.setupOverlay) closeSetup();
    });
    if (els.setupClose) els.setupClose.addEventListener("click", closeSetup);
  }

  // Touch taps leave the button focused (and some mobile browsers keep a
  // synthetic :hover), which kept the custom tooltip visible. Blur pointer
  // clicks only; keyboard activation (detail === 0) keeps focus-visible.
  document.addEventListener("click", (event) => {
    const target = event.target;
    const button = target instanceof Element ? target.closest(".controls button") : null;
    if (button && event.detail > 0) button.blur();
  });

  els.form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = els.input.value.trim();
    if (!text) return;
    ensureAudio();
    els.input.value = "";
    const image = STATE.visionOn ? captureVisionFrame() : null;
    const sendButton = els.form.querySelector("button.send");
    if (sendButton) {
      sendButton.classList.add("flash");
      clearTimeout(els.form._flashTimer);
      els.form._flashTimer = setTimeout(() => sendButton.classList.remove("flash"), 260);
    }
    if (STATE.videoMode) {
      log(text, "Du:");
      startVideoTurn(text, image);
      return;
    }
    beginTurn();
    const msg = { type: "text", text };
    if (image) msg.image = image;
    send(msg);
  });

  window.addEventListener("keydown", (e) => {
    if (isSetupOpen()) {
      if (e.key === "Escape") {
        e.preventDefault();
        closeSetup();
      }
      return;
    }
    if (e.code === "Space" && document.activeElement !== els.input) {
      e.preventDefault();
      els.mic.click();
    }
  });

  health().then(() => {
    // Video is the default mode (like audio being on): own the GPU and warm
    // AVTR-1 immediately. Wav2Lip is enabled only when Video is turned off.
    setServerVideoMode(true);
    scheduleVideoPrewarm(0);
    prewarmMic();
    connect();
  });
  window.__nora = STATE;
  tickFrames();
  // keep the cached SadTalker alive while this page is open; on close it stops
  setInterval(() => {
    if (!document.hidden) fetch("/api/video/ping").catch(() => {});
  }, 20000);
  // Refresh transient worker/provider state. This also updates the avatar-name
  // tooltip when STT falls back from Groq to local Whisper (or recovers).
  setInterval(() => {
    if (!document.hidden) health();
  }, 4000);
  window.addEventListener("pagehide", () => {
    stopVision();
    try { navigator.sendBeacon("/api/video/bye"); } catch (err) { /* ignore */ }
  });
  if (!window.isSecureContext) {
    log("Mikrofon gesperrt: dieser Browser erlaubt es nur unter https oder auf localhost. Textfeld funktioniert.", "Hinweis:");
  }
})();
