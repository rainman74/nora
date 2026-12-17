/* Nora avatar renderer.
 * A still portrait is animated in three layers:
 *   1. base portrait with a gentle idle sway and breathing
 *   2. optional rendered mouth states, cross-faded by the audio envelope
 *   3. optional eyelid state for blinking
 * If no mouth states exist, a masked vertical warp of the mouth region is used.
 */
(function () {
  const cfg = {
    mouth: { x: 0.5, y: 0.625, w: 0.30, h: 0.16 }, // fractions of the canvas
    jaw: 0.16,          // max vertical stretch of the mouth region
    sway: 2.4,          // px horizontal idle sway
    breath: 0.006,      // scale amplitude of the breathing
    blinkEvery: [2000, 4500],
    blinkLength: 150,   // close, hold, open - all of it inside one blink
    blinkDouble: 0.30,  // every third blink is a double blink
    blinkClose: 0.32,   // eyelid down quickly, then open a little more slowly
    gazeShift: 6,
  };

  const canvas = document.getElementById("avatar");
  const ctx = canvas.getContext("2d", { alpha: false });
  const W = canvas.width;
  const H = canvas.height;

  const layer = document.createElement("canvas");
  layer.width = W; layer.height = H;
  const lctx = layer.getContext("2d");

  const stage = document.createElement("canvas");
  stage.width = W; stage.height = H;
  const sctx = stage.getContext("2d", { alpha: false });

  const mask = document.createElement("canvas");
  mask.width = W; mask.height = H;
  const mctx = mask.getContext("2d");

  const patch = document.createElement("canvas");
  const pctx = patch.getContext("2d");
  let patchMask = null;
  let patchSize = 0;

  // eyelids live in their own layer: the blink portrait is masked down to the
  // two eye openings, so no skin, hair or background from that photo can flash
  const blinkLayer = document.createElement("canvas");
  blinkLayer.width = W; blinkLayer.height = H;
  const bctx = blinkLayer.getContext("2d");

  // mouth fallback images are full portraits; only their mouth region may be
  // drawn over the base. The fine-tuned variants differ slightly everywhere,
  // and drawing them whole made the avatar jump whenever no model frame was
  // active (start/end of each streamed passage).
  const mouthLayer = document.createElement("canvas");
  mouthLayer.width = W; mouthLayer.height = H;
  const mlctx = mouthLayer.getContext("2d");

  // Static portrait images (base, blink, mouth states) can be softened a
  // little so they do not look much sharper than the Wav2Lip mouth frames.
  // The Wav2Lip frames themselves are deliberately not blurred.
  const originals = { base: null, blink: null, mouthOpen: null, mouthHalf: null, mouthWide: null };
  let imageBlur = 0;

  function blurImage(img, px) {
    if (!img || px <= 0.01) return img;
    const c = document.createElement("canvas");
    c.width = img.naturalWidth || img.width;
    c.height = img.naturalHeight || img.height;
    const x = c.getContext("2d");
    x.filter = `blur(${px}px)`;
    x.drawImage(img, 0, 0);
    return c;
  }

  function refreshImages() {
    state.base = blurImage(originals.base, imageBlur);
    state.blink = blurImage(originals.blink, imageBlur);
    state.mouthOpen = blurImage(originals.mouthOpen, imageBlur);
    state.mouthHalf = blurImage(originals.mouthHalf, imageBlur);
    state.mouthWide = blurImage(originals.mouthWide, imageBlur);
    state.gazeLayers = {};
  }

  function buildPatchMask(w, h) {
    if (patchMask && patchSize === w + h) return patchMask;
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const x = c.getContext("2d");
    // elliptical, aspect-correct falloff: a circular gradient leaves hard top and
    // bottom edges on a wide patch, which shows up as a horizontal seam
    x.save();
    x.translate(w / 2, h * 0.54);
    x.scale(w / 2, h / 2);
    const g = x.createRadialGradient(0, 0, 0.12, 0, 0, 1);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.45, "rgba(255,255,255,1)");
    g.addColorStop(0.72, "rgba(255,255,255,0.75)");
    g.addColorStop(0.9, "rgba(255,255,255,0.28)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g;
    x.fillRect(-1.05, -1.05, 2.1, 2.1);
    x.restore();
    patchMask = c;
    patchSize = w + h;
    return c;
  }

  function drawFaceFrame(target, frame, rect, alpha = 1) {
    if (!frame || !rect || !frame.naturalWidth || alpha <= 0) return false;
    const s = W / 1024;
    const rx = rect[0] * s, ry = rect[1] * s, rw = rect[2] * s, rh = rect[3] * s;
    if (patch.width !== Math.round(rw) || patch.height !== Math.round(rh)) {
      patch.width = Math.round(rw);
      patch.height = Math.round(rh);
      patchMask = null;
    }
    pctx.clearRect(0, 0, patch.width, patch.height);
    pctx.imageSmoothingEnabled = true;
    pctx.drawImage(frame, 0, 0, patch.width, patch.height);
    pctx.globalCompositeOperation = "destination-in";
    pctx.drawImage(buildPatchMask(patch.width, patch.height), 0, 0);
    pctx.globalCompositeOperation = "source-over";
    // the patch follows the same head transform as the portrait, so its rim
    // never swims against the skin underneath
    target.imageSmoothingEnabled = true;
    const oldAlpha = target.globalAlpha;
    target.globalAlpha = Math.max(0, Math.min(1, alpha));
    target.drawImage(patch, rx, ry, rw, rh);
    target.globalAlpha = oldAlpha;
    target.imageSmoothingEnabled = true;
    return true;
  }

  function buildGazeLayer(direction) {
    if (!state.base || !state.eyeMask) return null;
    const key = direction < 0 ? "left" : "right";
    if (state.gazeLayers[key]) return state.gazeLayers[key];
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const x = c.getContext("2d");
    x.drawImage(state.base, direction * cfg.gazeShift, 0, W, H);
    x.globalCompositeOperation = "destination-in";
    x.drawImage(state.eyeMask, 0, 0, W, H);
    x.globalCompositeOperation = "source-over";
    state.gazeLayers[key] = c;
    return c;
  }

  // ellipses around the eye openings (mask_eyes.png, built from landmarks).
  // Pasting the whole eye band used to move eyebrows, hair and background with
  // every blink - that is the flash that read as flicker.
  //
  // The lid is wiped down and back up instead of being cross-faded: a fade shows
  // the open iris through the closed lid for a frame or two, a wipe shows the
  // eyelid moving.
  function eyeBand() {
    if (!state.eyeMask) return null;
    const s = 160;
    const c = document.createElement("canvas");
    c.width = s; c.height = s;
    const x = c.getContext("2d");
    x.drawImage(state.eyeMask, 0, 0, s, s);
    const px = x.getImageData(0, 0, s, s).data;
    let top = s, bottom = 0;
    for (let y = 0; y < s; y++) {
      for (let i = 0; i < s; i++) {
        if (px[(y * s + i) * 4 + 3] > 24) {
          if (y < top) top = y;
          if (y > bottom) bottom = y;
          break;
        }
      }
    }
    if (bottom <= top) return null;
    return { top: (top / s) * H, bottom: (bottom / s) * H };
  }

  function drawBlink(target, now) {
    if (!state.blink || !state.eyeMask) return;
    const len = state.blinkLen || cfg.blinkLength;
    const p = (now - state.blinkStart) / len;
    if (p < 0 || p >= 1) return;
    // A saccade happens while the lids are nearly closed, never as a visible
    // jump of both irises in the middle of an open blink.
    if (state.pendingGaze !== null && p >= 0.38) {
      state.gaze = state.pendingGaze;
      state.pendingGaze = null;
    }
    const band = state.band || (state.band = eyeBand());
    if (!band) return;
    // 0 = open, 1 = shut, 0 = open again
    const close = cfg.blinkClose;
    const hold = 0.12;
    const shut = p < close ? p / close
      : p < close + hold ? 1
      : 1 - (p - close - hold) / (1 - close - hold);
    const edge = band.top - H * 0.01 + (band.bottom - band.top + H * 0.02) * shut;
    bctx.clearRect(0, 0, W, H);
    bctx.drawImage(state.blink, 0, 0, W, H);
    bctx.globalCompositeOperation = "destination-in";
    bctx.drawImage(state.eyeMask, 0, 0, W, H);
    // soft lid edge: opaque above, transparent below
    const feather = H * 0.014;
    const g = bctx.createLinearGradient(0, edge - feather, 0, edge + feather);
    g.addColorStop(0, "rgba(0,0,0,1)");
    g.addColorStop(1, "rgba(0,0,0,0)");
    bctx.fillStyle = g;
    bctx.fillRect(0, 0, W, H);
    bctx.globalCompositeOperation = "source-over";
    target.drawImage(blinkLayer, 0, 0);
  }

  function scheduleBlink(now) {
    if (!state.blink || !state.eyeMask) return;
    if (state.doubleAt && now >= state.doubleAt) {
      state.doubleAt = 0;
      state.blinkStart = now;
      state.blinkLen = cfg.blinkLength;
      return;
    }
    if (now >= state.blinkAt) {
      state.blinkStart = now;
      state.blinkLen = cfg.blinkLength;
      const roll = Math.random();
      state.pendingGaze = roll < 0.34 ? -1 : roll < 0.68 ? 1 : 0;
      const [lo, hi] = state.listening ? [3200, 6500]
        : state.speaking ? [1800, 4000] : cfg.blinkEvery;
      state.blinkAt = now + lo + Math.random() * (hi - lo);
      if (Math.random() < cfg.blinkDouble) state.doubleAt = now + cfg.blinkLength + 110;
    }
  }

  const state = {
    base: null,
    blink: null,
    eyeMask: null,
    mouthMask: null,
    band: null,
    mouthOpen: null,
    mouthHalf: null,
    mouthWide: null,
    mIndex: 0,
    level: 0,
    target: 0,
    speaking: false,
    listening: false,
    external: false,
    faceFrame: null,
    faceRect: null,
    blinkStart: -1e9,
    blinkLen: cfg.blinkLength,
    blinkAt: performance.now() + 1800,
    doubleAt: 0,
    t0: performance.now(),
    headX: 0,
    headY: 0,
    headTx: 0,
    headTy: 0,
    headNext: 0,
    leanLevel: 0,
    gaze: 0,
    gazeLayers: {},
    pendingGaze: null,
    frameInStart: 0,
    holdFrame: null,
    holdRect: null,
    holdStart: -1e9,
    idleNodAt: performance.now() + 5000,
    nodStart: -1e9,
    lastFrame: 0,
    lastView: null,
    frozen: false,
    freezeCanvas: null,
    debug: new URLSearchParams(location.search).has("debug")
  };

  function load(src) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = src;
    });
  }

  async function boot() {
    const [base, blink, eyeMask, mouthMask, open, half, wide] = await Promise.all([
      load("/assets/avatar_base.jpg?v=160"),
      load("/assets/avatar_blink.jpg?v=160"),
      load("/assets/mask_eyes.png?v=160"),
      load("/assets/mask_mouth.png?v=160"),
      load("/assets/avatar_mouth_open.jpg?v=160"),
      load("/assets/avatar_mouth_half.jpg?v=160"),
      load("/assets/avatar_mouth_wide.jpg?v=160")
    ]);
    state.base = base;
    state.blink = blink;
    state.eyeMask = eyeMask;
    state.mouthMask = mouthMask;
    originals.base = base;
    originals.blink = blink;
    originals.mouthOpen = open;
    originals.mouthHalf = half;
    originals.mouthWide = wide;
    refreshImages();
    window.dispatchEvent(new CustomEvent("nora:avatar-ready", {
      detail: { base: !!base, blink: !!blink, eyes: !!eyeMask, open: !!open, half: !!half, wide: !!wide }
    }));
    requestAnimationFrame(frame);
  }

  function mouthRect() {
    const w = W * cfg.mouth.w;
    const h = H * cfg.mouth.h;
    return { x: W * cfg.mouth.x - w / 2, y: H * cfg.mouth.y - h / 2, w, h };
  }

  function buildMask(r) {
    mctx.clearRect(0, 0, W, H);
    const cx = r.x + r.w / 2;
    const cy = r.y + r.h / 2;
    const g = mctx.createRadialGradient(cx, cy, r.w * 0.10, cx, cy, r.w * 0.62);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.55, "rgba(255,255,255,0.85)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    mctx.fillStyle = g;
    mctx.fillRect(r.x - r.w, r.y - r.h, r.w * 3, r.h * 3);
  }

  function drawWarpedMouth(target, source, amp, r) {
    buildMask(r);
    lctx.clearRect(0, 0, W, H);
    // stretch the mouth strip downward around its upper edge: a continuous
    // in-between motion on top of the discrete states, without a second mouth
    const stretch = 1 + cfg.jaw * amp;
    lctx.drawImage(source, r.x, r.y, r.w, r.h, r.x, r.y, r.w, r.h * stretch);
    lctx.globalCompositeOperation = "destination-in";
    lctx.drawImage(mask, 0, 0);
    lctx.globalCompositeOperation = "source-over";
    target.drawImage(layer, 0, 0);
  }

  function drawMouthState(target, image) {
    if (!image || !state.mouthMask) return;
    mlctx.clearRect(0, 0, W, H);
    mlctx.drawImage(image, 0, 0, W, H);
    mlctx.globalCompositeOperation = "destination-in";
    mlctx.drawImage(state.mouthMask, 0, 0, W, H);
    mlctx.globalCompositeOperation = "source-over";
    target.drawImage(mouthLayer, 0, 0);
  }

  function drawStateOverlay(image, alpha) {
    if (!image || alpha <= 0.01) return;
    ctx.globalAlpha = Math.min(1, alpha);
    ctx.drawImage(image, 0, 0, W, H);
    ctx.globalAlpha = 1;
  }

  const LEVELS = ["", "mouthHalf", "mouthOpen", "mouthWide"];
  const THRESH = [0.06, 0.26, 0.62];

  function desiredState(amp) {
    if (amp < THRESH[0]) return 0;
    if (amp < THRESH[1]) return 1;
    if (amp < THRESH[2]) return 2;
    return 3;
  }

  // one mouth state at a time, with hysteresis so it does not flicker at the
  // thresholds - two overlaid mouth images produce a visible double lip
  function mouthState(amp) {
    const d = desiredState(amp);
    if (d > state.mIndex) {
      state.mIndex = d;
    } else if (state.mIndex > 0 && amp < THRESH[state.mIndex - 1] - 0.035) {
      state.mIndex = d;
    }
    const key = LEVELS[state.mIndex];
    return key ? state[key] : null;
  }

  function frame(now) {
    if (!state.base) return requestAnimationFrame(frame);
    if (state.frozen && state.freezeCanvas) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.drawImage(state.freezeCanvas, 0, 0);
      requestAnimationFrame(frame);
      return;
    }

    // envelope: fast attack, slow release, so the mouth follows speech and
    // does not flap shut between syllables
    const target = state.target;
    const coeff = target > state.level ? 0.55 : 0.12;
    state.level += (target - state.level) * coeff;
    const amp = state.external
      ? Math.min(1, state.level)
      : Math.min(1, Math.pow(state.level, 0.6) * 1.4);

    const t = (now - state.t0) / 1000;
    const speak = Math.min(1, state.level * 3);
    // idle life: slow sway, a breathing bob, a slight head tilt and a small
    // nod that follows the speaking rhythm — a still portrait reads as dead.
    // While the user talks she leans in a little and tilts her head. Ease the
    // lean smoothly: switching it instantly (when recording stops or starts)
    // snapped the whole portrait zoom/tilt/position in a single frame.
    const dt = Math.min(0.1, Math.max(0, (now - (state.lastFrame || now)) / 1000));
    state.lastFrame = now;
    const leanTarget = state.listening ? 1 : 0;
    state.leanLevel += (leanTarget - state.leanLevel) * (1 - Math.exp(-dt * 6.0));
    const lean = state.leanLevel;
    // organic head drift: a slow random target every few seconds, eased into,
    // on top of the breathing sway - pure sine reads as a machine
    if (now > state.headNext) {
      state.headTx = (Math.random() * 2 - 1) * 12;
      state.headTy = (Math.random() * 2 - 1) * 8;
      state.headNext = now + 1800 + Math.random() * 2400;
    }
    state.headX += (state.headTx - state.headX) * 0.03;
    state.headY += (state.headTy - state.headY) * 0.03;

    const sway = Math.sin(t * 0.42) * 6 + Math.sin(t * 1.13) * 2 + state.headX
      + lean * Math.sin(t * 0.7) * 2;
    if (!state.speaking && !state.listening && now >= state.idleNodAt) {
      state.nodStart = now;
      state.idleNodAt = now + 6000 + Math.random() * 8000;
    }
    const nodPhase = (now - state.nodStart) / 420;
    const nod = nodPhase >= 0 && nodPhase < 1 ? Math.sin(Math.PI * nodPhase) * 2.4 : 0;
    const bob = Math.sin(t * 0.31 + 1.2) * 4 + Math.sin(t * 2.6) * 3 * speak + state.headY + nod
      + lean * Math.sin(t * 0.9) * 2;
    const tilt = Math.sin(t * 0.27) * 0.010 + Math.sin(t * 0.11) * 0.004
      + state.headX * 0.0004 + lean * 0.012 + Math.sin(t * 1.7) * 0.002;
    // one single transform for the whole portrait, slightly overscanned so the
    // sway never uncovers an edge. Drawing a second, masked copy for the head
    // used to leave a ghost contour along chin and hair.
    const zoom = 1.07 + Math.sin(t * 0.47) * 0.008 + speak * 0.006 + lean * 0.012;
    state.lastView = { zoom, sway, bob, tilt };

    // --- compose the face without any transform first
    sctx.drawImage(state.base, 0, 0, W, H);
    if (state.gaze) {
      const gazeLayer = buildGazeLayer(state.gaze);
      if (gazeLayer) sctx.drawImage(gazeLayer, 0, 0);
    }

    // blink: eyelids only, feathered, so nothing else on the face can flash
    scheduleBlink(now);
    drawBlink(sctx, now);

    // mouth: rendered lip sync frame is drawn AFTER the head transform, so it is
    // never resampled - that resampling was what made the lips look soft
    if (!state.faceFrame) {
      const chosen = mouthState(amp);
      if (chosen) {
        sctx.globalAlpha = 1;
        drawMouthState(sctx, chosen);
      }
    }

    // --- continuous mouth motion only when no rendered mouth states exist;
    // warping over a rendered state smears the lips into a ghost contour
    const r = mouthRect();
    if (!state.mouthOpen && amp > 0.04) {
      const frac = amp - Math.floor(amp / 0.25) * 0.25;
      drawWarpedMouth(sctx, stage, 0.35 + 0.65 * (frac / 0.25), r);
    }

    // --- one draw, one transform: no second copy, therefore no ghosting
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#05060a";
    ctx.fillRect(0, 0, W, H);
    ctx.save();
    ctx.translate(W / 2 + sway, H / 2 + bob);
    ctx.rotate(tilt);
    ctx.scale(zoom, zoom);
    ctx.translate(-W / 2, -H / 2);
    ctx.drawImage(stage, 0, 0);
    // Cross-fade between fallback portrait and Wav2Lip patch at block edges.
    // Consecutive active frames still switch immediately to keep lip sync crisp.
    if (state.holdFrame) {
      const elapsed = now - state.holdStart;
      const holdAlpha = elapsed < 30 ? 1 : Math.max(0, 1 - (elapsed - 30) / 80);
      if (holdAlpha > 0) drawFaceFrame(ctx, state.holdFrame, state.holdRect, holdAlpha);
      else state.holdFrame = null;
    }
    if (state.faceFrame) {
      const inAlpha = Math.min(1, Math.max(0, (now - state.frameInStart) / 90));
      drawFaceFrame(ctx, state.faceFrame, state.faceRect, inAlpha);
    }
    ctx.restore();

    if (state.debug) {
      ctx.strokeStyle = "rgba(0,255,140,0.9)";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x, r.y, r.w, r.h);
    }

    ctx.restore();
    requestAnimationFrame(frame);
  }

  function cleanCanvas(view) {
    const v = view || { zoom: 1.07, sway: 0, bob: 0, tilt: 0 };
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const x = c.getContext("2d", { alpha: false });
    x.fillStyle = "#05060a";
    x.fillRect(0, 0, W, H);
    x.save();
    x.translate(W / 2 + v.sway, H / 2 + v.bob);
    x.rotate(v.tilt);
    x.scale(v.zoom, v.zoom);
    x.translate(-W / 2, -H / 2);
    x.drawImage(state.base, 0, 0, W, H);
    x.restore();
    return c;
  }

  function mappedBaseBox(cleanView, sx, sy, cropX, cropY, visW, visH, outW, outH) {
    const box = window.__noraBaseBox;
    if (!box || !state.base || box.length !== 4) return null;
    const bw = state.base.width || 1024;
    const bh = state.base.height || 1024;
    const xScale = W / bw, yScale = H / bh;
    const cos = Math.cos(cleanView.tilt), sin = Math.sin(cleanView.tilt);
    const pts = [[box[0], box[1]], [box[0] + box[2], box[1]],
                 [box[0], box[1] + box[3]], [box[0] + box[2], box[1] + box[3]]]
      .map(([px, py]) => {
        const u = px * xScale, v = py * yScale;
        const dx = u - W / 2, dy = v - H / 2;
        const cx = W / 2 + cleanView.sway + cleanView.zoom * (dx * cos - dy * sin);
        const cy = H / 2 + cleanView.bob + cleanView.zoom * (dx * sin + dy * cos);
        return [(cx - cropX) * outW / visW, (cy - cropY) * outH / visH];
      });
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const x0 = Math.max(0, Math.round(Math.min(...xs)));
    const y0 = Math.max(0, Math.round(Math.min(...ys)));
    const x1 = Math.min(outW, Math.round(Math.max(...xs)));
    const y1 = Math.min(outH, Math.round(Math.max(...ys)));
    return x1 > x0 && y1 > y0 ? [x0, y0, x1 - x0, y1 - y0] : null;
  }

  function captureReference(opts) {
    if (!state.base) return null;
    const view = state.lastView || { zoom: 1.07, sway: 0, bob: 0, tilt: 0 };
    const clean = cleanCanvas(view);
    if (opts && opts.freeze) {
      state.freezeCanvas = clean;
      state.frozen = true;
    }
    // Match CSS object-fit: cover. contain keeps the complete 900-square
    // portrait (the browser letterboxes it exactly like the canvas).
    const fit = (window.getComputedStyle(canvas).objectFit || "cover").toLowerCase();
    const vw = window.innerWidth || W, vh = window.innerHeight || H;
    let cropX = 0, cropY = 0, visW = W, visH = H;
    if (fit === "cover") {
      const s = Math.max(vw / W, vh / H);
      visW = Math.min(W, vw / s);
      visH = Math.min(H, vh / s);
      cropX = (W - visW) / 2;
      cropY = (H - visH) / 2;
    }
    const outW = Math.max(2, Math.round(visW / 2) * 2);
    const outH = Math.max(2, Math.round(visH / 2) * 2);
    const out = document.createElement("canvas");
    out.width = outW; out.height = outH;
    const x = out.getContext("2d", { alpha: false });
    x.drawImage(clean, cropX, cropY, visW, visH, 0, 0, outW, outH);
    return {
      dataUrl: out.toDataURL("image/png"),
      width: outW,
      height: outH,
      box: mappedBaseBox(view, 1, 1, cropX, cropY, visW, visH, outW, outH)
    };
  }

  window.noraAvatar = {
    unfreeze() { state.frozen = false; state.freezeCanvas = null; },
    captureReference,
    setLevel(v) { if (state.external) return; state.target = Math.max(0, Math.min(1, v)); },
    driveFromScript(v) {
      state.external = true;
      state.target = Math.max(0, Math.min(1, v));
    },
    driveFromAudio() { if (state.external) { state.external = false; state.target = 0; } },
    setSpeaking(on) {
      if (state.speaking !== !!on) state.blinkAt = performance.now();
      state.speaking = !!on;
      if (!on) state.target = 0;
    },
    setListening(on) {
      if (state.listening !== !!on) state.blinkAt = performance.now();
      state.listening = !!on;
    },
    setImageBlur(px) {
      imageBlur = Math.max(0, Number(px) || 0);
      if (originals.base) refreshImages();
    },
    setMouthFrame(img, rect) {
      if (img) {
        if (!state.faceFrame) state.frameInStart = performance.now();
        state.faceFrame = img;
        state.faceRect = rect;
      } else {
        if (state.faceFrame) {
          state.holdFrame = state.faceFrame;
          state.holdRect = state.faceRect;
          state.holdStart = performance.now();
        }
        state.faceFrame = null;
        state.faceRect = null;
      }
    },
    setMouthPoint(x, y, w, h) { Object.assign(cfg.mouth, { x, y, w, h }); },
    // test hook: trigger one blink right now, optionally stretched in time
    blinkNow(len) {
      state.blinkStart = performance.now();
      state.blinkLen = len || cfg.blinkLength;
      state.doubleAt = 0;
      state.blinkAt = performance.now() + 4000;
    },
    getConfig() {
      return {
        loaded: { base: !!state.base, blink: !!state.blink, eyes: !!state.eyeMask,
                  open: !!state.mouthOpen, half: !!state.mouthHalf, wide: !!state.mouthWide },
        hasFrame: !!state.faceFrame,
        rect: state.faceRect,
        mouth: cfg.mouth
      };
    }
  };

  boot();
})();
