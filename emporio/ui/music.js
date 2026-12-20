/* Music theme: whatever is playing on Spotify becomes the theme.
 *
 * - The background is soft moving clouds made from the cover's colors.
 * - The orb, buttons and cards take the cover's brightest color, lifted so it
 *   always reads on the dark background.
 * - The lyrics button cycles: Cover → Lyrics → Cover + lyrics.
 * - Play/pause, previous and next buttons, and the time line: tap or drag it
 *   to move in the song.
 */
(function () {
  const root = document.documentElement;
  const center = document.querySelector(".center");
  const orbWrap = document.querySelector(".orb-wrap");
  const caption = document.getElementById("caption");

  // ----- elements -----
  const bg = document.createElement("canvas");
  bg.id = "musicBg";
  bg.setAttribute("aria-hidden", "true");
  const scrim = document.createElement("div");
  scrim.className = "music-scrim";
  document.body.prepend(scrim);
  document.body.prepend(bg);

  const head = document.createElement("div");
  head.className = "music-head";
  head.innerHTML =
    '<div class="m-now"><span class="m-bars"><i></i><i></i><i></i></span><span class="m-src">Now playing</span></div>' +
    '<div class="m-title"></div><div class="m-artist"></div>' +
    '<div class="m-progress"><span class="m-cur">0:00</span><span class="bar" role="slider" aria-label="Song position" tabindex="0"><b></b><s></s></span><span class="m-dur">0:00</span></div>' +
    '<div class="m-ctl">' +
    '<button type="button" class="m-btn" data-m="previous" title="Previous" aria-label="Previous"><svg viewBox="0 0 24 24"><path d="M6 5v14"/><path d="M19 5.5v13L9 12z" fill="currentColor"/></svg></button>' +
    '<button type="button" class="m-btn m-play" data-m="play_pause" title="Play or pause" aria-label="Play or pause">' +
    '<svg class="i-pause" viewBox="0 0 24 24"><path d="M8 5v14M16 5v14"/></svg><svg class="i-play" viewBox="0 0 24 24"><path d="M8 5.5v13L19 12z" fill="currentColor"/></svg></button>' +
    '<button type="button" class="m-btn" data-m="next" title="Next" aria-label="Next"><svg viewBox="0 0 24 24"><path d="M18 5v14"/><path d="M5 5.5v13L15 12z" fill="currentColor"/></svg></button>' +
    '</div>' +
    '<button class="m-lyrics-btn" type="button" title="Lyrics">' +
    '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 11h11M4 16h8"/><circle cx="18" cy="17" r="2.2"/><path d="M20.2 17V9.5"/></svg>' +
    '<span class="m-lbl">Lyrics</span><span class="dots"><i></i><i></i><i></i></span></button>';
  center.prepend(head);

  const disc = document.createElement("div");
  disc.className = "music-disc";
  const discImg = document.createElement("img");
  discImg.alt = "";
  disc.appendChild(discImg);
  orbWrap.prepend(disc);

  const lyricsBox = document.createElement("div");
  lyricsBox.className = "lyrics";
  caption.after(lyricsBox);

  // ----- views -----
  const VIEWS = ["cover", "lyrics", "both"];
  const VIEW_LABEL = { cover: "Lyrics off", lyrics: "Lyrics", both: "Cover + lyrics" };
  let view = "cover";
  try { view = localStorage.getItem("emporio-music-view") || "cover"; } catch (_) {}
  function setView(v) {
    if (!VIEWS.includes(v)) return;
    view = v;
    root.dataset.mview = v;
    head.querySelector(".m-lbl").textContent = VIEW_LABEL[v];
    head.querySelectorAll(".dots i").forEach((d, i) => d.classList.toggle("on", i === VIEWS.indexOf(v)));
    try { localStorage.setItem("emporio-music-view", v); } catch (_) {}
    renderLyrics(true);
  }
  head.querySelector(".m-lyrics-btn").addEventListener("click", () =>
    setView(VIEWS[(VIEWS.indexOf(view) + 1) % VIEWS.length])
  );

  // ----- colors -----
  function rgbToHsl(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b);
    let h = 0, s = 0;
    const l = (max + min) / 2;
    if (max !== min) {
      const d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
      h /= 6;
    }
    return [h, s, l];
  }
  function hslToRgb(h, s, l) {
    if (s === 0) return [l * 255, l * 255, l * 255].map(Math.round);
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    const f = (t) => {
      if (t < 0) t += 1; if (t > 1) t -= 1;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    };
    return [f(h + 1 / 3), f(h), f(h - 1 / 3)].map((x) => Math.round(x * 255));
  }
  const withL = (c, l, sMax = 1) => { const [h, s] = rgbToHsl(...c); return hslToRgb(h, Math.min(s, sMax), l); };

  // The cover's main colors: a small copy of it, grouped by hue and lightness.
  function coverColors(img) {
    const c = document.createElement("canvas");
    c.width = c.height = 40;
    const x = c.getContext("2d", { willReadFrequently: true });
    x.drawImage(img, 0, 0, 40, 40);
    const px = x.getImageData(0, 0, 40, 40).data;
    const bins = new Map();
    for (let i = 0; i < px.length; i += 4) {
      const [h, s, l] = rgbToHsl(px[i], px[i + 1], px[i + 2]);
      const key = s < 0.12 ? `g${Math.round(l * 4)}` : `${Math.round(h * 14) % 14}-${Math.round(l * 3)}`;
      const b = bins.get(key) || { n: 0, r: 0, g: 0, b: 0, s: 0 };
      b.n++; b.r += px[i]; b.g += px[i + 1]; b.b += px[i + 2]; b.s += s;
      bins.set(key, b);
    }
    const list = [...bins.values()].map((b) => ({
      rgb: [b.r / b.n, b.g / b.n, b.b / b.n].map(Math.round), n: b.n, s: b.s / b.n,
    }));
    list.sort((a, b) => b.n - a.n);
    const main = list.slice(0, 6);
    const vivid = [...list].filter((c) => c.n > 12).sort((a, b) => b.s * Math.sqrt(b.n) - a.s * Math.sqrt(a.n))[0] || list[0];
    return { main: main.map((c) => c.rgb), vivid: vivid.rgb, vividS: vivid.s };
  }

  function paletteFrom(cols) {
    const v = cols.vivid;
    const grey = cols.vividS < 0.15;
    return {
      accent: withL(v, grey ? 0.8 : 0.7, 0.85),
      soft: withL(v, 0.86, 0.7),
      glow: withL(v, 0.3, 0.8),
      core: withL(v, 0.97, 0.6),
      base: withL(cols.main[0], 0.07, 0.6),
      blobs: cols.main.slice(0, 5).map((c, i) => withL(c, [0.38, 0.32, 0.27, 0.34, 0.24][i], 0.85)),
    };
  }

  const DEFAULT = paletteFrom({ main: [[30, 185, 84], [80, 60, 160], [20, 90, 120], [40, 40, 60], [120, 40, 120]], vivid: [30, 215, 96], vividS: 0.7 });
  let shown = JSON.parse(JSON.stringify(DEFAULT));
  let from = shown, to = shown, tweenStart = 0;
  const TWEEN_MS = 1600;
  const mix = (a, b, k) => a.map((x, i) => Math.round(x + (b[i] - x) * k));

  function applyVars(p) {
    const v = (c) => c.join(", ");
    root.style.setProperty("--accent-rgb", v(p.accent));
    root.style.setProperty("--soft-rgb", v(p.soft));
    root.style.setProperty("--glow-rgb", v(p.glow));
    root.style.setProperty("--core-rgb", v(p.core));
    root.style.setProperty("--btn-a", `rgb(${v(p.soft)})`);
    root.style.setProperty("--btn-b", `rgb(${v(p.accent)})`);
    root.style.setProperty("--m-base", `rgb(${v(p.base)})`);
    if (window.Orb) window.Orb.refreshPalette();
  }
  function clearVars() {
    for (const k of ["--accent-rgb", "--soft-rgb", "--glow-rgb", "--core-rgb", "--btn-a", "--btn-b", "--m-base"]) root.style.removeProperty(k);
  }
  function fadeTo(p) { from = shown; to = p; tweenStart = performance.now(); }

  // ----- background clouds -----
  const bx = bg.getContext("2d");
  const SCALE = 0.25;
  function sizeBg() { bg.width = Math.ceil(innerWidth * SCALE); bg.height = Math.ceil(innerHeight * SCALE); }
  addEventListener("resize", sizeBg);
  sizeBg();
  const ORBITS = [
    { x: 0.22, y: 0.28, r: 0.55, ax: 0.12, ay: 0.1, sp: 0.05 },
    { x: 0.78, y: 0.7, r: 0.6, ax: 0.1, ay: 0.12, sp: 0.04 },
    { x: 0.7, y: 0.2, r: 0.45, ax: 0.14, ay: 0.08, sp: 0.06 },
    { x: 0.25, y: 0.8, r: 0.5, ax: 0.1, ay: 0.1, sp: 0.045 },
    { x: 0.5, y: 0.5, r: 0.4, ax: 0.18, ay: 0.12, sp: 0.035 },
  ];
  function drawBg(t) {
    const w = bg.width, h = bg.height, m = Math.max(w, h);
    bx.globalCompositeOperation = "source-over";
    bx.fillStyle = `rgb(${shown.base.join(",")})`;
    bx.fillRect(0, 0, w, h);
    bx.globalCompositeOperation = "lighter";
    ORBITS.forEach((o, i) => {
      const c = shown.blobs[i % shown.blobs.length];
      const x = (o.x + Math.sin(t * o.sp + i * 1.7) * o.ax) * w;
      const y = (o.y + Math.cos(t * o.sp * 1.3 + i) * o.ay) * h;
      const g = bx.createRadialGradient(x, y, 0, x, y, o.r * m);
      g.addColorStop(0, `rgba(${c.join(",")},0.85)`);
      g.addColorStop(1, `rgba(${c.join(",")},0)`);
      bx.fillStyle = g;
      bx.fillRect(0, 0, w, h);
    });
  }

  // ----- now playing -----
  let track = null, lyrics = null, posAt = 0, posMs = 0, lastLine = -2;
  const fmt = (ms) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  function position() {
    if (!track) return 0;
    const p = posMs + (track.playing ? performance.now() - posAt : 0);
    return Math.min(p, track.duration_ms || p);
  }

  function setTrack(t) {
    const changed = !track || !t || t.id !== track.id;
    track = t;
    posMs = t ? t.position_ms || 0 : 0;
    posAt = performance.now();
    root.dataset.mplaying = t && t.playing ? "1" : "0";
    head.querySelector(".m-title").textContent = t ? t.title : "Nothing playing";
    head.querySelector(".m-artist").textContent = t ? t.artist : "Play something on Spotify";
    head.querySelector(".m-src").textContent = t ? (t.playing ? "Now playing" : "Paused") : "Spotify";
    head.querySelector(".m-progress").style.visibility = t ? "" : "hidden";
    if (!changed) return;
    lyrics = null; lastLine = -2; renderLyrics(true);
    if (t && t.art) {
      const img = new Image();
      img.onload = () => {
        discImg.src = img.src;
        try { fadeTo(paletteFrom(coverColors(img))); } catch (_) { fadeTo(DEFAULT); }
      };
      img.onerror = () => { discImg.removeAttribute("src"); fadeTo(DEFAULT); };
      img.src = t.art;
    } else {
      discImg.removeAttribute("src");
      fadeTo(DEFAULT);
    }
  }

  function setLyrics(l) { lyrics = l; lastLine = -2; renderLyrics(true); }

  // ----- controls: play/pause, skip, and tap or drag the line to move in the song -----
  const control = (action, extra) => window.emporioSend && window.emporioSend({ type: "music_control", action, ...extra });
  head.querySelectorAll(".m-btn").forEach((b) => b.addEventListener("click", () => {
    const action = b.dataset.m;
    if (track && action === "play_pause") {
      // Show it at once; the next check from Spotify confirms it.
      posMs = position(); posAt = performance.now();
      track.playing = !track.playing;
      root.dataset.mplaying = track.playing ? "1" : "0";
      head.querySelector(".m-src").textContent = track.playing ? "Now playing" : "Paused";
    }
    // For play/pause, say what it should be now (the toggle above already flipped it).
    control(action, action === "play_pause" && track ? { playing: track.playing } : {});
  }));
  const bar = head.querySelector(".m-progress .bar");
  let dragging = null; // the position being dragged to, in ms
  const atPointer = (e) => {
    const r = bar.getBoundingClientRect();
    return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * (track.duration_ms || 0);
  };
  bar.addEventListener("pointerdown", (e) => {
    if (!track || !track.duration_ms) return;
    dragging = atPointer(e);
    bar.setPointerCapture(e.pointerId);
    bar.classList.add("drag");
  });
  bar.addEventListener("pointermove", (e) => { if (dragging !== null) dragging = atPointer(e); });
  const drop = (e) => {
    if (dragging === null) return;
    if (e.type === "pointerup") dragging = atPointer(e);
    const ms = Math.round(dragging);
    dragging = null;
    bar.classList.remove("drag");
    if (e.type !== "pointerup") return;
    posMs = ms; posAt = performance.now(); lastLine = -2;
    control("seek", { position_ms: ms });
  };
  bar.addEventListener("pointerup", drop);
  bar.addEventListener("pointercancel", drop);
  bar.addEventListener("keydown", (e) => {
    if (!track || !track.duration_ms || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    e.preventDefault();
    const ms = Math.max(0, Math.min(track.duration_ms, position() + (e.key === "ArrowRight" ? 10000 : -10000)));
    posMs = ms; posAt = performance.now(); lastLine = -2;
    control("seek", { position_ms: Math.round(ms) });
  });

  // Which line is being sung: synced lyrics by time, plain ones spread over the song.
  function currentLine() {
    if (!lyrics || !lyrics.lines || !lyrics.lines.length) return -1;
    const p = position() + 250;
    if (lyrics.synced) {
      let i = -1;
      for (let k = 0; k < lyrics.lines.length; k++) { if (lyrics.lines[k].t <= p) i = k; else break; }
      return i;
    }
    if (!track.duration_ms) return 0;
    return Math.min(lyrics.lines.length - 1, Math.floor((p / track.duration_ms) * lyrics.lines.length));
  }

  function renderLyrics(force) {
    if (view === "cover") { lyricsBox.replaceChildren(); return; }
    const i = currentLine();
    if (!force && i === lastLine) return;
    lastLine = i;
    lyricsBox.replaceChildren();
    const line = (text, cls) => { const d = document.createElement("div"); d.className = "ln " + cls; d.textContent = text; lyricsBox.appendChild(d); };
    if (!track) return;
    if (!lyrics) return line("Finding the lyrics…", "");
    if (lyrics.instrumental) return line("♪ Instrumental ♪", "now");
    if (!lyrics.lines || !lyrics.lines.length) return line("No lyrics for this song", "");
    const before = view === "lyrics" ? 2 : 1, after = view === "lyrics" ? 3 : 1;
    for (let k = i - before; k <= i + after; k++) {
      const l = lyrics.lines[k];
      if (k < 0) { if (k === i) line("♪", "now"); continue; }
      if (!l) continue;
      line(l.text || "♪", k === i ? "now" : k < i ? "past" : "");
    }
  }

  // ----- loop -----
  let active = false, raf = 0, lastDraw = 0;
  function frame(now) {
    raf = requestAnimationFrame(frame);
    if (now - lastDraw < 33) return;
    lastDraw = now;
    const k = Math.min(1, (now - tweenStart) / TWEEN_MS);
    if (from !== to) {
      const e = k * k * (3 - 2 * k);
      shown = {
        accent: mix(from.accent, to.accent, e), soft: mix(from.soft, to.soft, e), glow: mix(from.glow, to.glow, e),
        core: mix(from.core, to.core, e), base: mix(from.base, to.base, e),
        blobs: to.blobs.map((b, i) => mix(from.blobs[i % from.blobs.length], b, e)),
      };
      applyVars(shown);
      if (k >= 1) from = to;
    }
    drawBg(now / 1000);
    if (track) {
      const p = dragging !== null ? dragging : position();
      head.querySelector(".m-cur").textContent = fmt(p);
      head.querySelector(".m-dur").textContent = fmt(track.duration_ms || 0);
      const pct = `${(p / (track.duration_ms || 1)) * 100}%`;
      head.querySelector(".bar b").style.width = pct;
      head.querySelector(".bar s").style.left = pct;
    }
    renderLyrics(false);
  }

  window.Music = {
    setActive(on) {
      if (on === active) return;
      active = on;
      cancelAnimationFrame(raf);
      if (on) { applyVars(shown); setView(view); raf = requestAnimationFrame(frame); }
      else { clearVars(); if (window.Orb) window.Orb.refreshPalette(); }
    },
    update(msg) {
      if ("track" in msg) setTrack(msg.track);
      if ("lyrics" in msg) setLyrics(msg.lyrics);
    },
    setView,
    // For checks and pictures.
    _palette: () => shown,
    // Jump straight to the new colors.
    _settle() { from = to; shown = to; applyVars(shown); drawBg(performance.now() / 1000); },
  };
})();
