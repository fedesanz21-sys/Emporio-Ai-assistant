// Emporio on the phone: talk or type, he answers out loud.
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const THEMES = ["gold", "midnight", "space", "crimson"];
  const THEME_COLOR = { gold: "#060608", midnight: "#000000", space: "#02030a", crimson: "#050102" };

  // ------------------------------------------------------------ storage
  const store = {
    get(key, fallback) {
      try {
        const v = localStorage.getItem("emporio." + key);
        return v === null ? fallback : JSON.parse(v);
      } catch (_) { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem("emporio." + key, JSON.stringify(value)); } catch (_) { /* private mode */ }
    },
    del(key) { try { localStorage.removeItem("emporio." + key); } catch (_) { /* ignore */ } },
  };

  let passcode = store.get("pass", "");
  let history = store.get("history", []);      // [{role, content, links?}]
  let facts = store.get("facts", []);
  let speakOn = store.get("voice", true);
  let userName = store.get("name", "");
  let lastLang = store.get("lang", (navigator.language || "en").toLowerCase().startsWith("es") ? "es" : "en");
  let busy = false;

  // ------------------------------------------------------------ status + orb
  const statusEl = $("status"), captionEl = $("caption"), chipsEl = $("chips");
  let state = "idle";
  function setState(s, label) {
    state = s;
    const orbState = { idle: "idle", recording: "hearing", thinking: "thinking", speaking: "speaking" }[s] || "idle";
    window.Orb && window.Orb.setState(orbState);
    statusEl.textContent = label != null ? label : {
      idle: "Tap the orb to talk", recording: "Listening… tap to send", thinking: "Thinking", speaking: "Tap to stop",
    }[s] || "";
    $("micBtn").classList.toggle("live", s === "recording");
  }

  // ------------------------------------------------------------ themes
  function applyTheme(t, save = true) {
    if (!THEMES.includes(t)) return;
    document.documentElement.dataset.theme = t;
    document.querySelector('meta[name="theme-color"]').setAttribute("content", THEME_COLOR[t]);
    if (save) store.set("theme", t);
    window.Crimson && window.Crimson.setActive(t === "crimson");
    Stars.setActive(t === "space");
    requestAnimationFrame(() => window.Orb && window.Orb.refreshPalette());
    document.querySelectorAll("#themeSheet .opt").forEach((b) => b.classList.toggle("on", b.dataset.theme === t));
  }

  // A calm, twinkling star field for the Space theme.
  const Stars = (() => {
    const canvas = $("stars"), ctx = canvas.getContext("2d");
    let on = false, raf = 0, stars = [], w = 0, h = 0, dpr = 1;
    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = window.innerWidth; h = window.innerHeight;
      canvas.width = w * dpr; canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.round((w * h) / 2600);
      stars = Array.from({ length: n }, () => ({
        x: Math.random() * w, y: Math.random() * h,
        r: Math.random() < 0.08 ? 1.1 + Math.random() * 0.9 : 0.3 + Math.random() * 0.7,
        p: Math.random() * Math.PI * 2, s: 0.4 + Math.random() * 1.4,
        c: Math.random() < 0.15 ? "255,226,200" : Math.random() < 0.3 ? "200,214,255" : "255,255,255",
      }));
    }
    function frame(now) {
      const t = now / 1000;
      ctx.clearRect(0, 0, w, h);
      for (const s of stars) {
        const a = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * s.s + s.p));
        ctx.fillStyle = `rgba(${s.c},${(a * (s.r > 1 ? 1 : 0.8)).toFixed(3)})`;
        ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2); ctx.fill();
        if (s.r > 1.2) {
          ctx.fillStyle = `rgba(${s.c},${(a * 0.08).toFixed(3)})`;
          ctx.beginPath(); ctx.arc(s.x, s.y, s.r * 4, 0, Math.PI * 2); ctx.fill();
        }
      }
      raf = requestAnimationFrame(frame);
    }
    window.addEventListener("resize", () => on && resize());
    document.addEventListener("visibilitychange", () => {
      if (!on) return;
      if (document.hidden) cancelAnimationFrame(raf); else raf = requestAnimationFrame(frame);
    });
    return {
      setActive(v) {
        if (v === on) return;
        on = v; cancelAnimationFrame(raf);
        if (on) { resize(); raf = requestAnimationFrame(frame); } else ctx.clearRect(0, 0, w, h);
      },
    };
  })();

  // ------------------------------------------------------------ clock + greeting
  function tick() {
    const d = new Date();
    $("clock").textContent = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
    const hr = d.getHours();
    const es = lastLang === "es";
    const part = hr >= 5 && hr < 12 ? (es ? "Buenos días" : "Good morning")
      : hr < 20 && hr >= 12 ? (es ? "Buenas tardes" : "Good afternoon")
      : hr >= 20 && hr < 23 ? (es ? "Buenas noches" : "Good evening")
      : (es ? "Noche larga" : "Late night");
    $("greet").textContent = userName ? `${part}, ${userName}.` : `${part}.`;
  }

  // ------------------------------------------------------------ conversation
  const convoEl = $("convo");
  function linkChip(link) {
    const a = document.createElement("a");
    a.className = "chip" + (link.kind === "spotify" ? " spotify" : "");
    a.href = link.url; a.target = "_blank"; a.rel = "noopener";
    a.textContent = (link.kind === "spotify" ? "▶  " : "↗  ") + link.label;
    return a;
  }
  function renderMessage(m) {
    const div = document.createElement("div");
    div.className = "msg " + m.role;
    div.textContent = m.content;
    if (m.links && m.links.length) {
      for (const l of m.links) { div.appendChild(document.createElement("br")); div.appendChild(linkChip(l)); }
    }
    convoEl.appendChild(div);
  }
  function renderAll() {
    convoEl.textContent = "";
    history.slice(-30).forEach(renderMessage);
    convoEl.scrollTop = convoEl.scrollHeight;
  }
  function push(m) {
    if (m.role !== "note") {
      history.push(m);
      history = history.slice(-40);
      store.set("history", history);
    }
    renderMessage(m);
    convoEl.scrollTop = convoEl.scrollHeight;
  }
  const note = (text) => push({ role: "note", content: text });

  function showChips(links) {
    chipsEl.textContent = "";
    (links || []).forEach((l) => chipsEl.appendChild(linkChip(l)));
  }

  // ------------------------------------------------------------ language
  const ES_WORDS = /\b(que|qué|como|cómo|el|la|los|las|de|del|por|para|pon|ponme|quiero|tengo|hoy|mañana|tiempo|hace|está|estás|hola|gracias|buenas|modo|música|abre|dime|cuál|cuánto|sí|vale)\b|[ñ¿¡áéíóú]/i;
  const isSpanish = (t) => {
    const hits = (String(t).match(new RegExp(ES_WORDS.source, "gi")) || []).length;
    return hits >= 2 || /[ñ¿¡]/.test(t);
  };

  // ------------------------------------------------------------ speaking (the phone's own voices)
  const synth = window.speechSynthesis;
  let voices = [];
  function loadVoices() { voices = synth ? synth.getVoices() : []; }
  if (synth) { loadVoices(); synth.addEventListener && synth.addEventListener("voiceschanged", loadVoices); }
  function pickVoice(es) {
    const want = es ? ["es-ES", "es-MX", "es-US", "es"] : ["en-US", "en-GB", "en-AU", "en"];
    const good = /(premium|enhanced|natural|neural|siri|google)/i;
    for (const tag of want) {
      const list = voices.filter((v) => v.lang && v.lang.replace("_", "-").toLowerCase().startsWith(tag.toLowerCase()));
      if (list.length) return list.find((v) => good.test(v.name)) || list.find((v) => v.localService) || list[0];
    }
    return null;
  }
  let unlocked = false;
  function unlockSpeech() {
    if (unlocked || !synth) return;
    unlocked = true;
    try { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); } catch (_) { /* ignore */ }
  }
  let speakToken = 0;
  function sentences(text) {
    const parts = String(text).replace(/\s+/g, " ").match(/[^.!?…]+[.!?…]+["')\]]*|[^.!?…]+$/g) || [text];
    const out = [];
    for (const p of parts.map((s) => s.trim()).filter(Boolean)) {
      if (out.length && out[out.length - 1].length < 25) out[out.length - 1] += " " + p; else out.push(p);
    }
    return out;
  }
  function fakeEnvelope(seconds) {
    const n = Math.max(1, Math.round(seconds * 30));
    const env = [];
    for (let i = 0; i < n; i++) env.push(0.35 + 0.45 * Math.abs(Math.sin(i * 0.55) * Math.sin(i * 0.23 + 1)) + Math.random() * 0.2);
    return env;
  }
  function speak(text, es) {
    return new Promise((resolve) => {
      if (!speakOn || !synth || !text) return resolve();
      synth.cancel();
      const token = ++speakToken;
      const voice = pickVoice(es);
      const parts = sentences(text);
      let i = 0;
      const next = () => {
        if (token !== speakToken) return resolve();
        if (i >= parts.length) return resolve();
        const u = new SpeechSynthesisUtterance(parts[i++]);
        if (voice) u.voice = voice;
        u.lang = voice ? voice.lang : (es ? "es-ES" : "en-US");
        u.rate = 1.02;
        u.onstart = () => {
          setState("speaking");
          window.Orb && window.Orb.speak(fakeEnvelope(u.text.length / 14), 30);
        };
        u.onend = next;
        u.onerror = next;
        synth.speak(u);
      };
      next();
      // Safety net: some browsers never fire onend.
      setTimeout(() => { if (token === speakToken && state === "speaking") resolve(); }, 3000 + text.length * 120);
    });
  }
  function stopSpeaking() {
    speakToken++;
    synth && synth.cancel();
  }

  // ------------------------------------------------------------ recording
  const Rec = { ctx: null, stream: null, src: null, node: null, chunks: [], rate: 48000, on: false, timer: 0 };

  async function startRecording() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      note("This browser can't use the microphone here. Type instead, or open Emporio in Safari or Chrome.");
      return;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!Rec.ctx) Rec.ctx = new AC();
    const resumed = Rec.ctx.resume(); // inside the tap, so phones allow it
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch (e) {
      note(e && e.name === "NotAllowedError"
        ? "Emporio isn't allowed to use the microphone. Allow it in your browser's settings for this site."
        : "I couldn't open the microphone.");
      setState("idle");
      return;
    }
    await resumed.catch(() => {});
    Rec.stream = stream;
    Rec.rate = Rec.ctx.sampleRate;
    Rec.chunks = [];
    Rec.src = Rec.ctx.createMediaStreamSource(stream);
    Rec.node = Rec.ctx.createScriptProcessor(4096, 1, 1);
    const started = performance.now();
    let floor = 0, floorN = 0, speech = false, lastVoice = 0;
    Rec.node.onaudioprocess = (e) => {
      if (!Rec.on) return;
      const d = e.inputBuffer.getChannelData(0);
      Rec.chunks.push(new Float32Array(d));
      let sum = 0;
      for (let i = 0; i < d.length; i += 4) sum += d[i] * d[i];
      const rms = Math.sqrt(sum / (d.length / 4));
      const now = performance.now();
      if (now - started < 350) { floor += rms; floorN++; return; }
      const thresh = Math.max(0.012, (floorN ? floor / floorN : 0.005) * 3);
      if (rms > thresh) { speech = true; lastVoice = now; }
      if (speech && now - lastVoice > 1300) stopRecording(true);
      else if (!speech && now - started > 8000) stopRecording(false, "I didn't hear anything.");
      else if (now - started > 30000) stopRecording(true);
    };
    Rec.src.connect(Rec.node);
    Rec.node.connect(Rec.ctx.destination);
    Rec.on = true;
    setState("recording");
    captionEl.textContent = "";
    showChips([]);
  }

  function stopRecording(send, why) {
    if (!Rec.on) return;
    Rec.on = false;
    try { Rec.src && Rec.src.disconnect(); Rec.node && Rec.node.disconnect(); } catch (_) { /* ignore */ }
    if (Rec.stream) Rec.stream.getTracks().forEach((t) => t.stop());
    Rec.stream = null;
    const chunks = Rec.chunks; Rec.chunks = [];
    if (!send) {
      setState("idle");
      if (why) captionEl.textContent = why;
      return;
    }
    const samples = downsample(chunks, Rec.rate, 16000);
    if (samples.length < 16000 * 0.4) { setState("idle"); captionEl.textContent = "That was too short. Try again."; return; }
    ask({ audio: wavBase64(samples) });
  }

  function downsample(chunks, from, to) {
    let total = 0;
    for (const c of chunks) total += c.length;
    const all = new Float32Array(total);
    let o = 0;
    for (const c of chunks) { all.set(c, o); o += c.length; }
    if (from === to) return all;
    const ratio = from / to, n = Math.floor(total / ratio), out = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = Math.floor(i * ratio), b = Math.min(total, Math.floor((i + 1) * ratio));
      let s = 0; for (let j = a; j < b; j++) s += all[j];
      out[i] = b > a ? s / (b - a) : all[a];
    }
    return out;
  }

  function wavBase64(samples) {
    const rate = 16000, n = samples.length;
    const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    const str = (off, s) => { for (let i = 0; i < s.length; i++) v.setUint8(off + i, s.charCodeAt(i)); };
    // Make quiet phones louder (up to x4) so Gemini hears clearly.
    let peak = 0; for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(samples[i]));
    const gain = peak > 0 ? Math.min(4, 0.9 / peak) : 1;
    str(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); str(8, "WAVE"); str(12, "fmt ");
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    str(36, "data"); v.setUint32(40, n * 2, true);
    for (let i = 0; i < n; i++) {
      const s = Math.max(-1, Math.min(1, samples[i] * gain));
      v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    const bytes = new Uint8Array(buf);
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }

  // ------------------------------------------------------------ talking to the brain
  function nowLabel() {
    const d = new Date();
    let tz = "";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (_) { /* ignore */ }
    return d.toLocaleString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" }) + (tz ? ` (${tz})` : "");
  }

  async function api(body) {
    const r = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Emporio-Passcode": passcode },
      body: JSON.stringify(body),
    });
    let data = {};
    try { data = await r.json(); } catch (_) { /* not JSON */ }
    return { status: r.status, data };
  }

  function applyActions(actions) {
    const links = [];
    for (const a of actions || []) {
      if (a.type === "theme") applyTheme(a.theme);
      else if (a.type === "link" && /^https:\/\//.test(a.url)) links.push({ kind: a.kind, label: a.label, url: a.url });
      else if (a.type === "memory" && a.fact) {
        if (a.forget) {
          const low = a.fact.toLowerCase();
          facts = facts.filter((f) => !f.toLowerCase().includes(low) && !low.includes(f.toLowerCase()));
        } else if (!facts.includes(a.fact)) {
          facts.push(a.fact); facts = facts.slice(-100);
        }
        store.set("facts", facts);
      }
    }
    return links;
  }

  async function ask({ text = "", audio = "" }) {
    if (busy) return;
    busy = true;
    stopSpeaking();
    if (text) {
      lastLang = isSpanish(text) ? "es" : "en";
      store.set("lang", lastLang);
      push({ role: "user", content: text });
    }
    setState("thinking");
    captionEl.textContent = "";
    showChips([]);
    const prior = (text ? history.slice(-17, -1) : history.slice(-16)).map((m) => ({ role: m.role, content: m.content }));
    try {
      const { status, data } = await api({ text, audio, history: prior, facts, now: nowLabel(), lang: lastLang });
      if (status === 401) { busy = false; setState("idle"); lockScreen("That passcode didn't work. Enter it again."); return; }
      if (status === 503) { busy = false; setState("idle"); note(data.message || "Emporio isn't set up on Vercel yet."); return; }
      if (status === 413) { busy = false; setState("idle"); note("That recording was too long. Keep it under 30 seconds."); return; }
      if (status !== 200 || typeof data.reply !== "string") throw new Error("bad answer " + status);
      if (audio) {
        const heard = (data.heard || "").trim();
        if (heard) {
          lastLang = isSpanish(heard) ? "es" : "en";
          store.set("lang", lastLang);
        }
        push({ role: "user", content: heard || "(voice message)" });
      }
      const links = applyActions(data.actions);
      const es = isSpanish(data.reply) || (lastLang === "es" && data.reply.length < 40);
      push({ role: "assistant", content: data.reply, links });
      captionEl.textContent = data.reply;
      showChips(links);
      busy = false;
      await speak(data.reply, es);
    } catch (e) {
      busy = false;
      note(navigator.onLine === false ? "You're offline. Emporio needs the internet to think." : "I couldn't reach Emporio. Try again in a moment.");
    }
    busy = false;
    if (state !== "recording") setState("idle");
  }

  // ------------------------------------------------------------ controls
  function orbTap() {
    unlockSpeech();
    if (Rec.on) return stopRecording(true);
    if (state === "speaking") { stopSpeaking(); setState("idle"); return; }
    if (busy) return;
    startRecording();
  }
  $("orbBtn").addEventListener("click", orbTap);
  $("micBtn").addEventListener("click", orbTap);

  $("form").addEventListener("submit", (e) => {
    e.preventDefault();
    unlockSpeech();
    const input = $("input");
    const text = input.value.trim();
    if (!text || busy) return;
    if (Rec.on) stopRecording(false);
    input.value = "";
    input.blur();
    ask({ text });
  });

  const openSheet = (id) => { $(id).hidden = false; };
  const closeSheets = () => { document.querySelectorAll(".sheet").forEach((s) => { s.hidden = true; }); };
  document.querySelectorAll(".sheet").forEach((s) => s.addEventListener("click", (e) => { if (e.target === s) closeSheets(); }));
  $("themeBtn").addEventListener("click", () => openSheet("themeSheet"));
  document.querySelectorAll("#themeSheet .opt").forEach((b) => b.addEventListener("click", () => { applyTheme(b.dataset.theme); closeSheets(); }));
  $("menuBtn").addEventListener("click", () => {
    $("memCount").textContent = facts.length ? `${facts.length} thing${facts.length === 1 ? "" : "s"} saved` : "Nothing saved yet";
    $("optVoice").checked = speakOn;
    openSheet("menuSheet");
  });
  $("optVoice").addEventListener("change", (e) => { speakOn = e.target.checked; store.set("voice", speakOn); if (!speakOn) stopSpeaking(); });
  $("showMemory").addEventListener("click", () => {
    closeSheets();
    note(facts.length ? "He remembers:\n• " + facts.join("\n• ") : "He doesn't remember anything yet. Tell him something like “remember I have football on Tuesdays”.");
  });
  $("clearChat").addEventListener("click", () => {
    history = []; store.set("history", history); renderAll();
    captionEl.textContent = ""; showChips([]); closeSheets();
  });
  let installEvent = null;
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; });
  $("installHelp").addEventListener("click", async () => {
    closeSheets();
    if (installEvent) { installEvent.prompt(); installEvent = null; return; }
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    note(ios
      ? "On iPhone: open this page in Safari, tap the Share button, then “Add to Home Screen”."
      : "In Chrome: tap the ⋮ menu, then “Add to Home screen” or “Install app”.");
  });
  $("logout").addEventListener("click", () => { closeSheets(); passcode = ""; store.del("pass"); lockScreen(""); });

  // ------------------------------------------------------------ passcode
  function lockScreen(msg) {
    $("gate").hidden = false;
    $("gateMsg").textContent = msg || "";
    setTimeout(() => $("pass").focus(), 50);
  }
  $("gateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector("button");
    const value = $("pass").value.trim();
    if (!value) return;
    btn.disabled = true;
    $("gateMsg").textContent = "";
    passcode = value;
    try {
      const { status, data } = await api({ ping: true });
      if (status === 200) {
        store.set("pass", passcode);
        if (data.name) { userName = data.name; store.set("name", userName); tick(); }
        $("gate").hidden = true;
        $("pass").value = "";
      } else if (status === 401) {
        $("gateMsg").textContent = "Wrong passcode.";
      } else if (status === 503) {
        $("gateMsg").textContent = data.message || "Emporio isn't set up on Vercel yet.";
      } else {
        $("gateMsg").textContent = "Something went wrong. Try again.";
      }
    } catch (_) {
      $("gateMsg").textContent = "No connection. Check your internet.";
    }
    btn.disabled = false;
  });

  // ------------------------------------------------------------ start
  applyTheme(store.get("theme", "gold"), false);
  renderAll();
  tick();
  setInterval(tick, 15000);
  setState("idle");
  const lastReply = [...history].reverse().find((m) => m.role === "assistant");
  if (lastReply) { captionEl.textContent = lastReply.content; }
  if (!passcode) lockScreen("");
  else api({ ping: true }).then(({ status, data }) => {
    if (status === 401) lockScreen("Enter your passcode again.");
    else if (status === 200 && data.name && data.name !== userName) { userName = data.name; store.set("name", userName); tick(); }
  }).catch(() => {});

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }

  // For checks.
  window.__emporio = { ask, applyTheme, wavBase64, downsample, sentences, isSpanish, state: () => state };
})();
