/* AstroSync browser simulator, Web Audio analyzer, and Web Serial micro:bit bridge. */
(() => {
  "use strict";

  const canvas = document.getElementById("ceiling-canvas");
  const ctx = canvas.getContext("2d");

  const ui = {
    linkDot: document.getElementById("link-dot"),
    linkText: document.getElementById("link-text"),
    sceneBanner: document.getElementById("scene-banner"),
    sceneName: document.getElementById("scene-name"),
    swatchA: document.getElementById("swatch-a"),
    swatchB: document.getElementById("swatch-b"),
    meterBass: document.getElementById("meter-bass"),
    meterMid: document.getElementById("meter-mid"),
    meterHigh: document.getElementById("meter-high"),
    valBass: document.getElementById("val-bass"),
    valMid: document.getElementById("val-mid"),
    valHigh: document.getElementById("val-high"),
    matrix: document.getElementById("microbit-matrix"),
    wireFrame: document.getElementById("wire-frame"),
    btnWebSerial: document.getElementById("btn-web-serial"),
    serialStatus: document.getElementById("serial-status"),
    beatLamp: document.getElementById("beat-lamp"),
    audioNote: document.getElementById("audio-note"),
    audioFile: document.getElementById("audio-file"),
    toggleAutomation: document.getElementById("toggle-automation"),
    toggleRing: document.getElementById("toggle-ring"),
    sliderReactivity: document.getElementById("slider-reactivity"),
    sliderSpeed: document.getElementById("slider-speed"),
    outReactivity: document.getElementById("out-reactivity"),
    outSpeed: document.getElementById("out-speed"),
    colorA: document.getElementById("color-a"),
    colorB: document.getElementById("color-b"),
    briA: document.getElementById("bri-a"),
    briB: document.getElementById("bri-b"),
    outBriA: document.getElementById("out-bri-a"),
    outBriB: document.getElementById("out-bri-b"),
    motorA: document.getElementById("motor-a"),
    motorB: document.getElementById("motor-b"),
    outMotorA: document.getElementById("out-motor-a"),
    outMotorB: document.getElementById("out-motor-b"),
    laserA: document.getElementById("laser-a"),
    laserB: document.getElementById("laser-b"),
    btnLaserMaster: document.getElementById("btn-laser-master"),
    laserMasterLabel: document.getElementById("laser-master-label"),
  };

  // Build the 5x5 virtual BBC micro:bit V2 LED grid once.
  const matrixCells = [];
  for (let row = 0; row < 5; row += 1) {
    for (let col = 0; col < 5; col += 1) {
      const cell = document.createElement("span");
      cell.className = "matrix-led";
      ui.matrix.appendChild(cell);
      matrixCells.push(cell);
    }
  }

  // Deterministic diffraction-grating star coordinates for both projectors.
  function createStarfield(seed, count) {
    let s = seed >>> 0;
    const rand = () => {
      s = (1664525 * s + 1013904223) >>> 0;
      return s / 4294967296;
    };
    const stars = [];
    for (let i = 0; i < count; i += 1) {
      stars.push({
        x: rand(),
        y: rand(),
        r: 0.9 + rand() * 1.45,
        phase: rand() * Math.PI * 2,
      });
    }
    return stars;
  }

  const starsA = createStarfield(1337, 92);
  const starsB = createStarfield(4242, 74);

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const state = {
    connected: false,
    ws: null,
    serialPort: null,
    serialWriter: null,
    lastSerialSendMs: 0,
    audioSource: "server",
    showRing: true,
    seq: 0,
    angleA: 0,
    angleB: 0,
    lastDrawMs: performance.now(),
    laserMasterEnabled: false,
    mode: "ncs",
    audioReactivity: 0.9,
    speed: 1.0,
    automationEnabled: false,
    projectorA: { r: 60, g: 140, b: 255, motor: 115, laser: 0 },
    projectorB: { r: 255, g: 68, b: 178, motor: 90, laser: 0 },
    overrideA: { color: "#3c8cff", brightness: 1.0, motorSpeed: 0.45, laserEnabled: true },
    overrideB: { color: "#ff44b2", brightness: 0.95, motorSpeed: 0.35, laserEnabled: true },
    audio: { bass: 0, mid: 0, high: 0, energy: 0, beat: 0, spectrum: Array(8).fill(0), matrix: [0, 0, 0, 0, 0] },
    wireLine: "AS,0,0,0,0,0,0,0,0,0,0,0,00",
    // Local browser audio engine handles audible Web Audio synth, MP3, or mic input.
    audioCtx: null,
    analyser: null,
    freqBins: null,
    localBeat: 0,
    localBassAvg: 0,
    lastLocalBeatMs: 0,
    dropPaletteIdx: 0,
    wasHighBeat: false,
    synthTimer: null,
    micStream: null,
    fileAudioEl: null,
    fileNode: null,
  };

  function crc8Hex(text) {
    let crc = 0;
    for (let i = 0; i < text.length; i += 1) {
      crc ^= text.charCodeAt(i);
      for (let bit = 0; bit < 8; bit += 1) {
        crc = crc & 0x80 ? ((crc << 1) ^ 0x07) & 0xff : (crc << 1) & 0xff;
      }
    }
    return crc.toString(16).toUpperCase().padStart(2, "0");
  }

  function buildWireLine(seq, a, b) {
    const body = `AS,${seq},${a.r},${a.g},${a.b},${a.motor},${a.laser},${b.r},${b.g},${b.b},${b.motor},${b.laser}`;
    return `${body},${crc8Hex(body)}`;
  }

  function clampByte(n) {
    return Math.max(0, Math.min(255, Math.round(n)));
  }

  function hexToRgb(hex) {
    const clean = hex.replace("#", "");
    return {
      r: parseInt(clean.slice(0, 2), 16) || 0,
      g: parseInt(clean.slice(2, 4), 16) || 0,
      b: parseInt(clean.slice(4, 6), 16) || 0,
    };
  }

  function hsvToRgb(h, s, v) {
    const hue = ((h % 1) + 1) % 1;
    const x = hue * 6;
    const i = Math.floor(x) % 6;
    const f = x - Math.floor(x);
    const p = v * (1 - s);
    const q = v * (1 - s * f);
    const t = v * (1 - s * (1 - f));
    const table = [
      [v, t, p],
      [q, v, p],
      [p, v, t],
      [p, q, v],
      [t, p, v],
      [v, p, q],
    ][i];
    return { r: clampByte(table[0] * 255), g: clampByte(table[1] * 255), b: clampByte(table[2] * 255) };
  }

  function sendControl(patch) {
    Object.assign(state, patch);
    if (patch.projectorA) Object.assign(state.overrideA, patch.projectorA);
    if (patch.projectorB) Object.assign(state.overrideB, patch.projectorB);

    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(patch));
      return;
    }
    fetch("/api/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).catch(() => {});
  }

  function connectWebSocket() {
    if (location.protocol === "file:") {
      ui.linkText.textContent = "Standalone preview";
      return;
    }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    state.ws = ws;

    ws.addEventListener("open", () => {
      state.connected = true;
      ui.linkDot.classList.add("is-live");
      ui.linkText.textContent = "Studio live · 60 fps";
    });

    ws.addEventListener("message", (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch {
        return;
      }
      if (data.type !== "frame") return;
      syncSettingsFromServer(data.settings, data.automation);
      // When the browser plays its own synth/MP3/mic audio, keep rendering locally from Web Audio FFT.
      if (state.audioSource === "server") {
        state.seq = data.seq;
        state.projectorA = data.projectors[0];
        state.projectorB = data.projectors[1];
        state.audio = data.audio;
        state.wireLine = data.serialLine;
        forwardSerial(state.wireLine);
      }
    });

    ws.addEventListener("close", () => {
      state.connected = false;
      ui.linkDot.classList.remove("is-live");
      ui.linkText.textContent = "Reconnecting";
      window.setTimeout(connectWebSocket, 1500);
    });
  }

  function syncSettingsFromServer(settings, automation) {
    if (!settings) return;
    state.mode = settings.mode;
    state.laserMasterEnabled = Boolean(settings.laserMasterEnabled);
    state.automationEnabled = Boolean(settings.automationEnabled);
    document.querySelectorAll(".mode-btn").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.mode === state.mode);
    });
    ui.toggleAutomation.checked = state.automationEnabled;
    ui.btnLaserMaster.classList.toggle("is-armed", state.laserMasterEnabled);
    ui.btnLaserMaster.setAttribute("aria-pressed", String(state.laserMasterEnabled));
    ui.laserMasterLabel.textContent = state.laserMasterEnabled
      ? "Laser master armed (live)"
      : "Laser master off (safe mode)";

    if (automation && automation.enabled) {
      ui.sceneBanner.hidden = false;
      ui.sceneName.textContent = automation.activeLabel;
    } else {
      ui.sceneBanner.hidden = true;
    }
  }

  function ensureAudioContext() {
    if (!state.audioCtx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      state.audioCtx = new AudioCtx();
      state.analyser = state.audioCtx.createAnalyser();
      state.analyser.fftSize = 1024;
      state.analyser.smoothingTimeConstant = 0.65;
      state.freqBins = new Uint8Array(state.analyser.frequencyBinCount);
    }
    if (state.audioCtx.state === "suspended") {
      state.audioCtx.resume();
    }
  }

  function stopLocalAudio() {
    if (state.synthTimer !== null) {
      window.clearInterval(state.synthTimer);
      state.synthTimer = null;
    }
    if (state.micStream) {
      state.micStream.getTracks().forEach((track) => track.stop());
      state.micStream = null;
    }
    if (state.fileAudioEl) {
      state.fileAudioEl.pause();
    }
  }

  function startBrowserSynth() {
    stopLocalAudio();
    ensureAudioContext();
    const ctxAudio = state.audioCtx;
    const master = ctxAudio.createGain();
    master.gain.value = 0.28;
    master.connect(state.analyser);
    state.analyser.connect(ctxAudio.destination);

    let step = 0;
    const notes = [220, 261.63, 329.63, 392, 196, 246.94, 293.66, 392];
    const playStep = () => {
      const now = ctxAudio.currentTime;
      if (step % 2 === 0) {
        // Punchy sub kick
        const osc = ctxAudio.createOscillator();
        const gain = ctxAudio.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(140, now);
        osc.frequency.exponentialRampToValueAtTime(42, now + 0.14);
        gain.gain.setValueAtTime(0.95, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.26);
        osc.connect(gain);
        gain.connect(master);
        osc.start(now);
        osc.stop(now + 0.27);
      } else {
        // Crisp off-beat hat
        const buf = ctxAudio.createBuffer(1, 2205, ctxAudio.sampleRate);
        const ch = buf.getChannelData(0);
        for (let i = 0; i < ch.length; i += 1) ch[i] = (Math.random() * 2 - 1) * Math.exp(-i / 360);
        const src = ctxAudio.createBufferSource();
        src.buffer = buf;
        const hp = ctxAudio.createBiquadFilter();
        hp.type = "highpass";
        hp.frequency.value = 5200;
        const g = ctxAudio.createGain();
        g.gain.value = 0.45;
        src.connect(hp);
        hp.connect(g);
        g.connect(master);
        src.start(now);
      }
      // Melodic synth pulse
      const lead = ctxAudio.createOscillator();
      const lg = ctxAudio.createGain();
      lead.type = "triangle";
      lead.frequency.setValueAtTime(notes[step % notes.length], now);
      lg.gain.setValueAtTime(0.001, now);
      lg.gain.linearRampToValueAtTime(0.24, now + 0.03);
      lg.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
      lead.connect(lg);
      lg.connect(master);
      lead.start(now);
      lead.stop(now + 0.23);
      step += 1;
    };
    playStep();
    state.synthTimer = window.setInterval(playStep, 234); // ~128 BPM eighth notes
    state.audioSource = "synth";
    ui.audioNote.textContent = "Playing built-in 128 BPM NCS beat";
  }

  async function startMic() {
    stopLocalAudio();
    ensureAudioContext();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.micStream = stream;
      const src = state.audioCtx.createMediaStreamSource(stream);
      src.connect(state.analyser);
      state.audioSource = "mic";
      ui.audioNote.textContent = "Live microphone active";
    } catch {
      ui.audioNote.textContent = "Mic permission denied — keeping studio feed";
      setAudioTab("server");
    }
  }

  function startAudioFile(file) {
    stopLocalAudio();
    ensureAudioContext();
    if (!state.fileAudioEl) {
      state.fileAudioEl = new Audio();
      state.fileNode = state.audioCtx.createMediaElementSource(state.fileAudioEl);
      state.fileNode.connect(state.analyser);
      state.analyser.connect(state.audioCtx.destination);
    }
    state.fileAudioEl.src = URL.createObjectURL(file);
    state.fileAudioEl.loop = true;
    state.fileAudioEl.play();
    state.audioSource = "file";
    ui.audioNote.textContent = `Playing ${file.name}`;
    document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("is-active"));
  }

  function setAudioTab(source) {
    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.audio === source);
    });
    if (source === "server") {
      stopLocalAudio();
      state.audioSource = "server";
      ui.audioNote.textContent = "Using 128 BPM demo stream";
    } else if (source === "synth") {
      startBrowserSynth();
    } else if (source === "mic") {
      startMic();
    }
  }

  function sampleLocalAudio(nowMs) {
    if (!state.analyser || !state.freqBins) return;
    state.analyser.getByteFrequencyData(state.freqBins);
    const avg = (from, to) => {
      let sum = 0;
      for (let i = from; i < to; i += 1) sum += state.freqBins[i] || 0;
      return sum / Math.max(1, (to - from) * 255);
    };
    const bass = Math.min(1, avg(1, 5) * 1.15);
    const mid = Math.min(1, avg(5, 46) * 1.55);
    const high = Math.min(1, avg(46, 210) * 2.2);
    state.localBassAvg = state.localBassAvg * 0.94 + bass * 0.06;
    if (bass > 0.32 && bass > state.localBassAvg * 1.25 + 0.06 && nowMs - state.lastLocalBeatMs > 200) {
      state.localBeat = 1;
      state.lastLocalBeatMs = nowMs;
    } else {
      state.localBeat *= 0.82;
    }
    const edges = [1, 3, 6, 12, 24, 52, 110, 210, 320];
    const spectrum = [];
    for (let i = 0; i < 8; i += 1) spectrum.push(Math.min(1, avg(edges[i], edges[i + 1]) * (1.2 + i * 0.14)));
    const matrix = [bass, bass * 0.45 + mid * 0.55, mid, mid * 0.4 + high * 0.6, high].map((v) =>
      Math.max(0, Math.min(5, Math.round(v * 5)))
    );
    state.audio = { bass, mid, high, energy: bass * 0.5 + mid * 0.32 + high * 0.18, beat: state.localBeat, spectrum, matrix };
    computeLocalProjectors(nowMs / 1000);
  }

  function computeLocalProjectors(t) {
    const a = state.audio;
    const react = state.audioReactivity;
    const spd = state.speed;
    const oa = state.overrideA;
    const ob = state.overrideB;
    let rgbA = hexToRgb(oa.color);
    let rgbB = hexToRgb(ob.color);
    let lvlA = oa.brightness;
    let lvlB = ob.brightness;
    let lA = oa.laserEnabled ? 0.8 : 0;
    let lB = ob.laserEnabled ? 0.8 : 0;

    if (state.mode === "ncs") {
      const h = (t * 0.055 * spd + a.mid * 0.2 * react + a.beat * 0.06 * react) % 1;
      rgbA = hsvToRgb(h, 0.9, 1);
      rgbB = hsvToRgb(h + 0.38, 0.92, 1);
      lvlA *= Math.min(1, 0.16 + a.bass * 0.72 + a.beat * 0.42);
      lvlB *= Math.min(1, 0.18 + a.mid * 0.78 + a.high * 0.3);
      lA = oa.laserEnabled ? 0.3 + 0.7 * Math.min(1, a.beat * 0.9 + a.high * 0.5) : 0;
      lB = ob.laserEnabled ? 0.25 + 0.75 * Math.min(1, a.mid * 0.7 + a.high * 0.6) : 0;
    } else if (state.mode === "ncs_drop") {
      const palettes = [
        [{ r: 0, g: 145, b: 255 }, { r: 255, g: 25, b: 165 }],
        [{ r: 155, g: 35, b: 255 }, { r: 255, g: 195, b: 15 }],
        [{ r: 0, g: 255, b: 215 }, { r: 255, g: 35, b: 65 }],
        [{ r: 255, g: 95, b: 0 }, { r: 40, g: 80, b: 255 }],
        [{ r: 0, g: 235, b: 130 }, { r: 205, g: 0, b: 255 }],
        [{ r: 255, g: 255, b: 255 }, { r: 0, g: 165, b: 255 }],
      ];
      const beatHigh = a.beat >= 0.72;
      if (beatHigh && !state.wasHighBeat) {
        state.dropPaletteIdx = (state.dropPaletteIdx + 1) % palettes.length;
      }
      state.wasHighBeat = beatHigh;
      const [baseA, baseB] = palettes[state.dropPaletteIdx];
      const kick = Math.max(a.beat, a.bass * 0.85);
      const flash = Math.max(0, (a.beat - 0.82) / 0.18) * 0.42 * react;
      rgbA = {
        r: clampByte(baseA.r + (255 - baseA.r) * flash),
        g: clampByte(baseA.g + (255 - baseA.g) * flash),
        b: clampByte(baseA.b + (255 - baseA.b) * flash),
      };
      rgbB = {
        r: clampByte(baseB.r + (255 - baseB.r) * flash * 0.85),
        g: clampByte(baseB.g + (255 - baseB.g) * flash * 0.85),
        b: clampByte(baseB.b + (255 - baseB.b) * flash * 0.85),
      };
      lvlA *= 0.5 * (1 - react) + (0.04 + Math.min(1, Math.pow(kick, 1.35) * 1.18) * 0.96) * react;
      lvlB *= 0.5 * (1 - react) + (0.04 + Math.min(1, Math.pow(Math.max(a.beat * 0.92, a.mid * 0.82 + a.high * 0.45), 1.3) * 1.15) * 0.96) * react;
      const burst = a.beat >= 0.6 ? 1.0 : 0.06 + a.high * 0.45;
      lA = oa.laserEnabled ? burst : 0;
      lB = ob.laserEnabled ? burst : 0;
    } else if (state.mode === "aurora") {
      rgbA = hsvToRgb(0.48 + 0.16 * Math.sin(t * 0.28 * spd), 0.9, 1);
      rgbB = hsvToRgb(0.74 + 0.14 * Math.cos(t * 0.22 * spd), 0.92, 1);
      lvlA *= 0.58 + 0.42 * a.bass * react;
      lvlB *= 0.52 + 0.48 * a.mid * react;
    } else if (state.mode === "breathe") {
      const w = 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(t * spd * 0.85));
      lvlA *= Math.min(1, w + a.bass * 0.45 * react);
      lvlB *= Math.min(1, 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(t * spd * 0.85 + 2.0)) + a.bass * 0.35 * react);
    } else if (state.mode === "strobe") {
      const hit = Math.max(a.beat * react, 0.12);
      rgbA = hsvToRgb(0.54, 0.95, 1);
      rgbB = hsvToRgb(0.86, 0.96, 1);
      lvlA *= hit;
      lvlB *= Math.max(hit * 0.85, a.high * react);
    } else if (state.mode === "split") {
      lvlA *= 0.2 + Math.min(1, a.bass * 0.85 + a.beat * 0.45) * 0.8;
      lvlB *= 0.18 + Math.min(1, a.mid * 0.75 + a.high * 0.55) * 0.82;
    }

    state.projectorA = {
      r: clampByte(rgbA.r * lvlA),
      g: clampByte(rgbA.g * lvlA),
      b: clampByte(rgbA.b * lvlA),
      motor: clampByte((oa.motorSpeed + a.high * 0.3 * react) * 255),
      laser: state.laserMasterEnabled ? clampByte(lA * 255) : 0,
    };
    state.projectorB = {
      r: clampByte(rgbB.r * lvlB),
      g: clampByte(rgbB.g * lvlB),
      b: clampByte(rgbB.b * lvlB),
      motor: clampByte((ob.motorSpeed + a.high * 0.25 * react) * 255),
      laser: state.laserMasterEnabled ? clampByte(lB * 255) : 0,
    };
    state.seq = (state.seq + 1) & 0xff;
    state.wireLine = buildWireLine(state.seq, state.projectorA, state.projectorB);
    forwardSerial(state.wireLine);
  }

  async function toggleWebSerial() {
    if (!("serial" in navigator)) {
      ui.serialStatus.textContent = "Use Chrome/Edge for USB Web Serial";
      return;
    }
    if (state.serialWriter) {
      await state.serialWriter.releaseLock();
      await state.serialPort.close();
      state.serialWriter = null;
      state.serialPort = null;
      ui.btnWebSerial.textContent = "Connect micro:bit USB";
      ui.serialStatus.textContent = "Disconnected";
      return;
    }
    try {
      const port = await navigator.serial.requestPort();
      await port.open({ baudRate: 115200 });
      state.serialPort = port;
      state.serialWriter = port.writable.getWriter();
      ui.btnWebSerial.textContent = "Disconnect micro:bit";
      ui.serialStatus.textContent = "Streaming 115200 baud";
    } catch {
      ui.serialStatus.textContent = "Connection canceled";
    }
  }

  function forwardSerial(line) {
    if (!state.serialWriter) return;
    const now = performance.now();
    if (now - state.lastSerialSendMs < 18) return;
    state.lastSerialSendMs = now;
    const encoded = new TextEncoder().encode(`${line}\n`);
    state.serialWriter.write(encoded).catch(() => {});
  }

  function resizeCanvas() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.floor(rect.width * dpr));
    canvas.height = Math.max(1, Math.floor(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function drawNebula(cx, cy, radius, proj, angle, lobeCount) {
    const intensity = Math.max(proj.r, proj.g, proj.b) / 255;
    if (intensity <= 0.01) return;
    for (let i = 0; i < lobeCount; i += 1) {
      const theta = angle + (i * Math.PI * 2) / lobeCount;
      const ox = cx + Math.cos(theta) * radius * 0.28;
      const oy = cy + Math.sin(theta * 1.12) * radius * 0.21;
      const lobeRadius = radius * (0.68 + 0.14 * Math.sin(theta * 2));
      const grad = ctx.createRadialGradient(ox, oy, 8, ox, oy, lobeRadius);
      grad.addColorStop(0, `rgba(${proj.r}, ${proj.g}, ${proj.b}, ${(0.42 + intensity * 0.22).toFixed(3)})`);
      grad.addColorStop(0.52, `rgba(${proj.r}, ${proj.g}, ${proj.b}, ${(0.18 + intensity * 0.12).toFixed(3)})`);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(ox, oy, lobeRadius, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function drawLaserStars(stars, width, height, level, timeS) {
    if (level <= 0) return;
    const alphaBase = level / 255;
    for (let i = 0; i < stars.length; i += 1) {
      const star = stars[i];
      const twinkle = reducedMotion ? 0.9 : 0.72 + 0.28 * Math.sin(timeS * 2.2 + star.phase);
      const alpha = Math.min(1, alphaBase * twinkle * 0.95);
      const sx = star.x * width;
      const sy = star.y * height;
      ctx.fillStyle = `rgba(52, 245, 150, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(sx, sy, star.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = `rgba(52, 245, 150, ${(alpha * 0.22).toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(sx, sy, star.r * 3.1, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function drawNcsRing(cx, cy, baseRadius, spectrum, beat, projA, projB) {
    const bars = 48;
    const kick = baseRadius * (1 + beat * 0.08);
    ctx.save();
    ctx.strokeStyle = `rgba(${projA.r}, ${projA.g}, ${projA.b}, 0.55)`;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, cy, kick, 0, Math.PI * 2);
    ctx.stroke();

    for (let i = 0; i < bars; i += 1) {
      const ang = (i / bars) * Math.PI * 2 - Math.PI / 2;
      const specIdx = Math.floor((i / bars) * spectrum.length) % spectrum.length;
      const mag = spectrum[specIdx] || 0;
      const inner = kick + 5;
      const outer = inner + 6 + mag * 58 + beat * 12;
      const mix = i / bars;
      const r = Math.round(projA.r * (1 - mix) + projB.r * mix);
      const g = Math.round(projA.g * (1 - mix) + projB.g * mix);
      const b = Math.round(projA.b * (1 - mix) + projB.b * mix);
      ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${(0.35 + mag * 0.65).toFixed(2)})`;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * inner, cy + Math.sin(ang) * inner);
      ctx.lineTo(cx + Math.cos(ang) * outer, cy + Math.sin(ang) * outer);
      ctx.stroke();
    }
    ctx.restore();
  }

  function updateTelemetryUi() {
    const { bass, mid, high, beat, matrix } = state.audio;
    ui.meterBass.style.width = `${Math.round(bass * 100)}%`;
    ui.meterMid.style.width = `${Math.round(mid * 100)}%`;
    ui.meterHigh.style.width = `${Math.round(high * 100)}%`;
    ui.valBass.textContent = bass.toFixed(2);
    ui.valMid.textContent = mid.toFixed(2);
    ui.valHigh.textContent = high.toFixed(2);
    ui.beatLamp.classList.toggle("is-beat", beat > 0.55);
    ui.wireFrame.textContent = state.wireLine;

    ui.swatchA.style.background = `rgb(${state.projectorA.r},${state.projectorA.g},${state.projectorA.b})`;
    ui.swatchB.style.background = `rgb(${state.projectorB.r},${state.projectorB.g},${state.projectorB.b})`;

    for (let col = 0; col < 5; col += 1) {
      const height = matrix[col] || 0;
      for (let row = 0; row < 5; row += 1) {
        const lit = 5 - row <= height;
        matrixCells[row * 5 + col].classList.toggle("is-on", lit);
      }
    }
  }

  function frameLoop(nowMs) {
    const dt = Math.min(0.05, Math.max(0.001, (nowMs - state.lastDrawMs) / 1000));
    state.lastDrawMs = nowMs;

    if (state.audioSource !== "server") {
      sampleLocalAudio(nowMs);
    }

    if (!reducedMotion) {
      state.angleA += (state.projectorA.motor / 255) * dt * 1.15;
      state.angleB -= (state.projectorB.motor / 255) * dt * 1.05;
    }

    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = "#07090e";
    ctx.fillRect(0, 0, width, height);

    ctx.globalCompositeOperation = "lighter";
    const radius = Math.min(width, height) * 0.56;
    drawNebula(width * 0.36, height * 0.48, radius, state.projectorA, state.angleA, 4);
    drawNebula(width * 0.64, height * 0.52, radius * 0.94, state.projectorB, state.angleB, 4);

    drawLaserStars(starsA, width, height, state.projectorA.laser, nowMs / 1000);
    drawLaserStars(starsB, width, height, state.projectorB.laser, nowMs / 1000 + 1.3);

    if (state.showRing) {
      drawNcsRing(
        width * 0.5,
        height * 0.5,
        Math.min(width, height) * 0.14,
        state.audio.spectrum,
        state.audio.beat,
        state.projectorA,
        state.projectorB
      );
    }

    updateTelemetryUi();
    window.requestAnimationFrame(frameLoop);
  }

  // Bind UI controls
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => setAudioTab(btn.dataset.audio));
  });

  ui.audioFile.addEventListener("change", (event) => {
    const file = event.target.files?.[0];
    if (file) startAudioFile(file);
  });

  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      sendControl({ mode: btn.dataset.mode, automationEnabled: false });
    });
  });

  ui.toggleAutomation.addEventListener("change", () => {
    sendControl({ automationEnabled: ui.toggleAutomation.checked });
  });

  ui.toggleRing.addEventListener("change", () => {
    state.showRing = ui.toggleRing.checked;
  });

  ui.sliderReactivity.addEventListener("input", () => {
    const val = Number(ui.sliderReactivity.value);
    ui.outReactivity.textContent = `${Math.round(val * 100)}%`;
    sendControl({ audioReactivity: val });
  });

  ui.sliderSpeed.addEventListener("input", () => {
    const val = Number(ui.sliderSpeed.value);
    ui.outSpeed.textContent = `${val.toFixed(1)}×`;
    sendControl({ speed: val });
  });

  function bindProjector(which, colorEl, briEl, outBriEl, motorEl, outMotorEl, laserEl) {
    colorEl.addEventListener("input", () => sendControl({ [which]: { color: colorEl.value } }));
    briEl.addEventListener("input", () => {
      const val = Number(briEl.value);
      outBriEl.textContent = `${Math.round(val * 100)}%`;
      sendControl({ [which]: { brightness: val } });
    });
    motorEl.addEventListener("input", () => {
      const val = Number(motorEl.value);
      outMotorEl.textContent = `${Math.round(val * 100)}%`;
      sendControl({ [which]: { motorSpeed: val } });
    });
    laserEl.addEventListener("change", () => {
      sendControl({ [which]: { laserEnabled: laserEl.checked } });
    });
  }

  bindProjector("projectorA", ui.colorA, ui.briA, ui.outBriA, ui.motorA, ui.outMotorA, ui.laserA);
  bindProjector("projectorB", ui.colorB, ui.briB, ui.outBriB, ui.motorB, ui.outMotorB, ui.laserB);

  ui.btnLaserMaster.addEventListener("click", () => {
    const next = !state.laserMasterEnabled;
    sendControl({ laserMasterEnabled: next });
    ui.btnLaserMaster.classList.toggle("is-armed", next);
    ui.btnLaserMaster.setAttribute("aria-pressed", String(next));
    ui.laserMasterLabel.textContent = next
      ? "Laser master armed (live)"
      : "Laser master off (safe mode)";
  });

  ui.btnWebSerial.addEventListener("click", toggleWebSerial);

  window.addEventListener("resize", resizeCanvas);
  resizeCanvas();
  connectWebSocket();
  window.requestAnimationFrame(frameLoop);
})();
