/* Music theme: whatever is playing on Spotify becomes the theme.
 *
 * - Two layouts, picked with the buttons on the left: the cover as a record
 *   around the orb, or the cover as a floating card with the orb glowing under it.
 * - Screensaver (the big button under them): everything else goes away and it's
 *   just the song: a big cover and its name on the left, the orb in the middle,
 *   the player on the right. Saying "Emporio" brings the normal screen back,
 *   unless the pin in the corner is on: then he answers and the screensaver stays.
 * - Lyrics (button in the player bar): off → lyrics only → cover + lyrics.
 * - The player bar skips, pauses and jumps to any moment of the song.
 * - Colors: soft clouds made from the cover, and the orb, buttons and cards take
 *   its brightest color, lifted so it always reads on the dark background.
 */
(function () {
  const root = document.documentElement;
  const center = document.querySelector(".center");
  const orbWrap = document.querySelector(".orb-wrap");
  const caption = document.getElementById("caption");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html) n.innerHTML = html; return n; };
  const ICON = {
    vinyl: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5.2" opacity=".45"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/></svg>',
    saver: '<svg viewBox="0 0 24 24"><rect x="2.5" y="4" width="19" height="13" rx="2.6"/><rect x="5.2" y="6.7" width="6.6" height="7.6" rx="1.2" fill="currentColor" stroke="none" opacity=".55"/><path d="M14.5 9h4M14.5 12h2.8M8.5 20.5h7"/></svg>',
    pin: '<svg viewBox="0 0 24 24"><path d="M9.5 3.5h5l-.8 5.2 3.3 3.3v1.5H7v-1.5l3.3-3.3z"/><path d="M12 13.5v7"/></svg>',
    close: '<svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17"/></svg>',
    card: '<svg viewBox="0 0 24 24"><rect x="6" y="3" width="12" height="12" rx="2.5"/><circle cx="12" cy="19" r="2.4" fill="currentColor" stroke="none"/></svg>',
    prev: '<svg viewBox="0 0 24 24"><path d="M6 5v14" /><path d="M19 5.5v13a.6.6 0 0 1-.9.5L8.6 12.5a.6.6 0 0 1 0-1l9.5-6.5a.6.6 0 0 1 .9.5z" fill="currentColor"/></svg>',
    next: '<svg viewBox="0 0 24 24"><path d="M18 5v14" /><path d="M5 5.5v13a.6.6 0 0 0 .9.5l9.5-6.5a.6.6 0 0 0 0-1L5.9 5a.6.6 0 0 0-.9.5z" fill="currentColor"/></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="M7.5 4.8v14.4a.8.8 0 0 0 1.2.7l11-7.2a.8.8 0 0 0 0-1.4l-11-7.2a.8.8 0 0 0-1.2.7z" fill="currentColor" stroke="none"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><rect x="6" y="4.5" width="4" height="15" rx="1.2" fill="currentColor" stroke="none"/><rect x="14" y="4.5" width="4" height="15" rx="1.2" fill="currentColor" stroke="none"/></svg>',
    lyrics: '<svg viewBox="0 0 24 24"><path d="M5 4.5h11a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3h-5l-4.5 3.5V16.5H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/><path d="M7.5 9h7M7.5 12h4.5"/></svg>',
  };

  // ----- elements -----
  const bg = el("canvas"); bg.id = "musicBg"; bg.setAttribute("aria-hidden", "true");
  const scrim = el("div", "music-scrim");
  document.body.prepend(scrim);
  document.body.prepend(bg);

  const head = el("div", "music-head",
    '<div class="m-now"><span class="m-bars"><i></i><i></i><i></i></span><span class="m-src">Now playing</span></div>' +
    '<div class="m-title"></div><div class="m-artist"></div>');
  center.prepend(head);

  const layouts = el("div", "music-layouts");
  layouts.setAttribute("role", "radiogroup");
  layouts.setAttribute("aria-label", "Music layout");
  layouts.appendChild(el("span", "ml-pill"));
  const LAYOUTS = [["vinyl", "Vinyl"], ["card", "Cover card"]];
  for (const [id, name] of LAYOUTS) {
    const b = el("button", "ml-btn", ICON[id] + `<span class="ml-tip">${name}</span>`);
    b.type = "button"; b.dataset.layout = id;
    b.setAttribute("role", "radio"); b.setAttribute("aria-label", name);
    layouts.appendChild(b);
  }
  // The screensaver button: on its own under the layouts, and bigger.
  const saverBtn = el("button", "ms-btn", ICON.saver + '<span class="ml-tip">Screensaver</span>');
  saverBtn.type = "button";
  saverBtn.setAttribute("aria-label", "Screensaver");
  const rail = el("div", "music-rail");
  rail.append(layouts, saverBtn);
  center.appendChild(rail);

  const disc = el("div", "music-disc");
  const discImg = el("img"); discImg.alt = "";
  disc.appendChild(discImg);
  const card = el("div", "music-card");
  const cardGlow = el("img", "glow"), cardImg = el("img", "art");
  cardGlow.alt = cardImg.alt = "";
  card.append(cardGlow, cardImg);
  orbWrap.prepend(card);
  orbWrap.prepend(disc);

  const lyricsBox = el("div", "lyrics");
  const lyricsTrack = el("div", "lyrics-track");
  lyricsBox.appendChild(lyricsTrack);
  caption.after(lyricsBox);

  const player = el("div", "music-player",
    `<button class="mp-btn" data-act="previous" type="button" aria-label="Previous song" title="Previous">${ICON.prev}</button>` +
    `<button class="mp-btn mp-play" data-act="play_pause" type="button" aria-label="Play or pause" title="Play / pause">${ICON.pause}</button>` +
    `<button class="mp-btn" data-act="next" type="button" aria-label="Next song" title="Next">${ICON.next}</button>` +
    '<span class="mp-time mp-cur">0:00</span>' +
    '<div class="mp-seek" role="slider" tabindex="0" aria-label="Song position"><div class="mp-rail"><b class="mp-fill"></b></div><i class="mp-thumb"></i><span class="mp-hover"></span></div>' +
    '<span class="mp-time mp-dur">0:00</span>' +
    `<button class="mp-lyrics" type="button" title="Lyrics">${ICON.lyrics}<span class="mp-lbl">Lyrics</span></button>`);
  center.appendChild(player);
  const $p = (s) => player.querySelector(s);

  // ----- screensaver: cover on the left, orb in the middle, player on the right -----
  const layoutEl = document.querySelector(".layout");
  const svLeft = el("div", "saver-left",
    '<div class="sv-art"><img class="sv-glow" alt=""><img class="sv-img" alt=""></div>' +
    '<div class="sv-info"><div class="m-now"><span class="m-bars"><i></i><i></i><i></i></span><span class="sv-src">Now playing</span></div>' +
    '<div class="sv-title"></div><div class="sv-artist"></div></div>');
  const svRight = el("div", "saver-right",
    '<div class="sv-clock"><div class="sv-time"></div><div class="sv-date"></div></div>' +
    '<div class="sv-player">' +
    '<div class="sv-seekrow"><span class="mp-time mp-cur">0:00</span>' +
    '<div class="mp-seek" role="slider" tabindex="0" aria-label="Song position"><div class="mp-rail"><b class="mp-fill"></b></div><i class="mp-thumb"></i><span class="mp-hover"></span></div>' +
    '<span class="mp-time mp-dur">0:00</span></div>' +
    '<div class="sv-btns">' +
    `<button class="mp-btn sv-btn" data-act="previous" type="button" aria-label="Previous song" title="Previous">${ICON.prev}</button>` +
    `<button class="mp-btn mp-play sv-play" data-act="play_pause" type="button" aria-label="Play or pause" title="Play / pause">${ICON.pause}</button>` +
    `<button class="mp-btn sv-btn" data-act="next" type="button" aria-label="Next song" title="Next">${ICON.next}</button>` +
    '</div></div>');
  const svCorner = el("div", "saver-corner",
    `<button class="sv-pin" type="button" aria-pressed="false" aria-label="Keep the screensaver when you talk to Emporio">${ICON.pin}<span class="sv-tip">Stay here when I talk</span></button>` +
    `<button class="sv-exit" type="button" aria-label="Leave the screensaver">${ICON.close}<span class="sv-tip">Leave</span></button>`);
  layoutEl.append(svLeft, svRight);
  document.body.appendChild(svCorner);
  const svImg = svLeft.querySelector(".sv-img"), svGlow = svLeft.querySelector(".sv-glow");
  const svPin = svCorner.querySelector(".sv-pin");

  let sender = null;
  const send = (obj) => { if (sender) sender(obj); };

  // ----- layout and lyrics view -----
  let layout = "vinyl";
  let view = "cover";
  try {
    layout = localStorage.getItem("emporio-music-layout") || "vinyl";
    view = localStorage.getItem("emporio-music-view") || "cover";
  } catch (_) {}
  if (!LAYOUTS.some(([id]) => id === layout)) layout = "vinyl"; // "Full cover" is gone

  function setLayout(l) {
    if (!LAYOUTS.some(([id]) => id === l)) return;
    layout = l;
    if (!saver) root.dataset.mlayout = l;
    layouts.querySelectorAll(".ml-btn").forEach((b, i) => {
      const on = b.dataset.layout === l;
      b.classList.toggle("on", on);
      b.setAttribute("aria-checked", String(on));
      if (on) layouts.style.setProperty("--ml-i", i);
    });
    try { localStorage.setItem("emporio-music-layout", l); } catch (_) {}
    requestAnimationFrame(() => centerLyrics(true));
  }
  layouts.addEventListener("click", (e) => { const b = e.target.closest(".ml-btn"); if (b) setLayout(b.dataset.layout); });

  const VIEWS = ["cover", "lyrics", "both"];
  const VIEW_LABEL = { cover: "Lyrics", lyrics: "Lyrics only", both: "Cover + lyrics" };
  function setView(v) {
    if (!VIEWS.includes(v)) return;
    view = v;
    if (!saver) root.dataset.mview = v;
    $p(".mp-lbl").textContent = VIEW_LABEL[v];
    $p(".mp-lyrics").classList.toggle("on", v !== "cover");
    try { localStorage.setItem("emporio-music-view", v); } catch (_) {}
    buildLyrics();
  }
  $p(".mp-lyrics").addEventListener("click", () => setView(VIEWS[(VIEWS.indexOf(view) + 1) % VIEWS.length]));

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
    const vivid = [...list].filter((c) => c.n > 12).sort((a, b) => b.s * Math.sqrt(b.n) - a.s * Math.sqrt(a.n))[0] || list[0];
    return { main: list.slice(0, 6).map((c) => c.rgb), vivid: vivid.rgb, vividS: vivid.s };
  }

  function paletteFrom(cols) {
    const v = cols.vivid;
    const grey = cols.vividS < 0.15;
    const main = cols.main.length ? cols.main : [v];
    return {
      accent: withL(v, grey ? 0.8 : 0.7, 0.85),
      soft: withL(v, 0.86, 0.7),
      glow: withL(v, 0.3, 0.8),
      core: withL(v, 0.97, 0.6),
      base: withL(main[0], 0.07, 0.6),
      blobs: [0, 1, 2, 3, 4].map((i) => withL(main[i % main.length], [0.38, 0.32, 0.27, 0.34, 0.24][i], 0.85)),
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

  // ----- covers: soft crossfades when the song changes -----
  function showArt(src) {
    const imgs = [discImg, cardImg, cardGlow, svImg, svGlow];
    if (!src) { for (const i of imgs) i.removeAttribute("src"); return; }
    for (const i of imgs) swapImg(i, src);
  }
  function swapImg(img, src) {
    if (!img.getAttribute("src") || reduced || !img.animate) { img.src = src; return; }
    const out = img.animate([{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(.94)" }],
      { duration: 260, easing: "cubic-bezier(.4,0,1,1)", fill: "forwards" });
    out.onfinish = () => {
      img.src = src;
      img.animate([{ opacity: 0, transform: "scale(1.04)" }, { opacity: 1, transform: "scale(1)" }],
        { duration: 520, easing: "cubic-bezier(.2,.8,.2,1)" });
      out.cancel();
    };
  }

  // ----- now playing -----
  let track = null, lyrics = null, posAt = 0, posMs = 0, lastLine = -2;
  let seeking = null; // ms while dragging the bar
  const fmt = (ms) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  function position() {
    if (!track) return 0;
    const p = posMs + (track.playing ? performance.now() - posAt : 0);
    return Math.min(p, track.duration_ms || p);
  }
  function setPlaying(on) {
    root.dataset.mplaying = on ? "1" : "0";
    for (const b of document.querySelectorAll(".mp-play")) b.innerHTML = on ? ICON.pause : ICON.play;
    const src = track ? (on ? "Now playing" : "Paused") : "Spotify";
    head.querySelector(".m-src").textContent = src;
    svLeft.querySelector(".sv-src").textContent = src;
  }

  function setText(node, text) {
    if (node.textContent === text) return;
    if (reduced || !node.animate || !node.textContent) { node.textContent = text; return; }
    const a = node.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-6px)" }], { duration: 200, fill: "forwards" });
    a.onfinish = () => {
      node.textContent = text;
      node.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 420, easing: "cubic-bezier(.2,.8,.2,1)" });
      a.cancel();
    };
  }

  function setTrack(t) {
    const changed = !track || !t || t.id !== track.id;
    track = t;
    posMs = t ? t.position_ms || 0 : 0;
    posAt = performance.now();
    setText(head.querySelector(".m-title"), t ? t.title : "Nothing playing");
    setText(head.querySelector(".m-artist"), t ? t.artist : "Play something on Spotify");
    setText(svLeft.querySelector(".sv-title"), t ? t.title : "Nothing playing");
    setText(svLeft.querySelector(".sv-artist"), t ? t.artist : "Play something on Spotify");
    svRight.classList.toggle("idle", !t);
    setPlaying(!!(t && t.playing));
    player.classList.toggle("idle", !t);
    if (!changed) return;
    lyrics = null; buildLyrics();
    if (t && t.art) {
      const img = new Image();
      img.onload = () => {
        showArt(img.src);
        try { fadeTo(paletteFrom(coverColors(img))); } catch (_) { fadeTo(DEFAULT); }
      };
      img.onerror = () => { showArt(""); fadeTo(DEFAULT); };
      img.src = t.art;
    } else {
      showArt("");
      fadeTo(DEFAULT);
    }
  }

  // ----- player bar -----
  function onPlayerClick(e) {
    const b = e.target.closest(".mp-btn");
    if (!b || !track) return;
    const act = b.dataset.act;
    b.animate && b.animate([{ transform: "scale(.86)" }, { transform: "scale(1)" }], { duration: 320, easing: "cubic-bezier(.2,.8,.2,1)" });
    if (act === "play_pause") {
      posMs = position(); posAt = performance.now();
      track.playing = !track.playing;
      setPlaying(track.playing);
    } else if (act === "previous" && position() > 3000) {
      // Like every music app: the first press goes back to the start of the song.
      posMs = 0; posAt = performance.now();
      send({ type: "music_control", action: "seek", position_ms: 0 });
      return;
    }
    send({ type: "music_control", action: act });
  }
  player.addEventListener("click", onPlayerClick);
  svRight.addEventListener("click", onPlayerClick);

  // Both seek bars (the player bar's and the screensaver's) work the same way.
  let seekEl = null; // the one being dragged
  function seekAt(bar, clientX) {
    const r = bar.getBoundingClientRect();
    const k = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
    return k * (track ? track.duration_ms || 0 : 0);
  }
  function bindSeek(bar) {
    bar.addEventListener("pointerdown", (e) => {
      if (!track || !track.duration_ms) return;
      bar.setPointerCapture(e.pointerId);
      seekEl = bar;
      seeking = seekAt(bar, e.clientX);
      bar.classList.add("drag");
    });
    bar.addEventListener("pointermove", (e) => {
      if (!track || !track.duration_ms) return;
      const r = bar.getBoundingClientRect();
      const hover = bar.querySelector(".mp-hover");
      hover.textContent = fmt(seekAt(bar, e.clientX));
      hover.style.left = `${Math.min(r.width, Math.max(0, e.clientX - r.left))}px`;
      if (seeking != null && seekEl === bar) seeking = seekAt(bar, e.clientX);
    });
    bar.addEventListener("pointerup", () => {
      if (seeking == null) return;
      posMs = seeking; posAt = performance.now();
      send({ type: "music_control", action: "seek", position_ms: Math.round(seeking) });
      seeking = null;
      bar.classList.remove("drag");
      lastLine = -2;
    });
    bar.addEventListener("pointercancel", () => { seeking = null; bar.classList.remove("drag"); });
    bar.addEventListener("keydown", (e) => {
      if (!track || !track.duration_ms) return;
      const step = e.key === "ArrowRight" ? 5000 : e.key === "ArrowLeft" ? -5000 : 0;
      if (!step) return;
      e.preventDefault(); e.stopPropagation();
      posMs = Math.min(track.duration_ms, Math.max(0, position() + step)); posAt = performance.now();
      send({ type: "music_control", action: "seek", position_ms: Math.round(posMs) });
    });
  }
  const bars = [player, svRight].map((box) => ({
    seek: box.querySelector(".mp-seek"), cur: box.querySelector(".mp-cur"), dur: box.querySelector(".mp-dur"),
    fill: box.querySelector(".mp-fill"), thumb: box.querySelector(".mp-thumb"),
  }));
  for (const b of bars) bindSeek(b.seek);

  // ----- lyrics: a scrolling column, the line being sung in the middle -----
  function setLyrics(l) { lyrics = l; buildLyrics(); }

  function buildLyrics() {
    lastLine = -2;
    lyricsTrack.replaceChildren();
    lyricsBox.classList.remove("note");
    const add = (text, cls) => { const d = el("div", "ln" + (cls ? " " + cls : "")); d.textContent = text; lyricsTrack.appendChild(d); return d; };
    if (!track) return;
    let note = "";
    if (!lyrics) note = "Finding the lyrics…";
    else if (lyrics.instrumental) note = "♪  Instrumental  ♪";
    else if (!lyrics.lines || !lyrics.lines.length) note = "No lyrics for this song";
    if (note) { lyricsBox.classList.add("note"); add(note, "now"); centerLyrics(true); return; }
    lyrics.lines.forEach((l, i) => {
      const d = add(l.text || "♪", "");
      if (lyrics.synced) {
        d.title = fmt(l.t);
        d.addEventListener("click", () => {
          posMs = l.t; posAt = performance.now();
          send({ type: "music_control", action: "seek", position_ms: l.t });
          lastLine = -2;
        });
        d.classList.add("tap");
      }
      d.dataset.i = i;
    });
    centerLyrics(true);
  }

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

  function centerLyrics(force) {
    if (view === "cover" || lyricsBox.classList.contains("note")) {
      lyricsTrack.style.transform = "";
      return;
    }
    const i = currentLine();
    if (!force && i === lastLine) return;
    lastLine = i;
    const lines = lyricsTrack.children;
    for (let k = 0; k < lines.length; k++) {
      lines[k].classList.toggle("now", k === i);
      lines[k].classList.toggle("past", k < i);
      lines[k].classList.toggle("far", Math.abs(k - Math.max(i, 0)) > 2);
    }
    const target = lines[Math.max(i, 0)];
    if (!target) return;
    const y = target.offsetTop + target.offsetHeight / 2 - lyricsBox.clientHeight / 2;
    lyricsTrack.style.transform = `translateY(${-y}px)`;
  }
  addEventListener("resize", () => centerLyrics(true));

  // ----- screensaver -----
  let saver = false, saverTimer = 0;
  let pinned = false;
  try { pinned = localStorage.getItem("emporio-music-pin") === "1"; } catch (_) {}
  const STEP_MS = reduced ? 0 : 420; // the normal screen leaving, then the screensaver arriving

  function tickClock() {
    const now = new Date();
    const t = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
    const d = now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    const ti = svRight.querySelector(".sv-time"), da = svRight.querySelector(".sv-date");
    if (ti.textContent !== t) ti.textContent = t;
    if (da.textContent !== d) da.textContent = d;
  }

  function setPinned(on) {
    pinned = on;
    svPin.classList.toggle("on", on);
    svPin.setAttribute("aria-pressed", String(on));
    svPin.querySelector(".sv-tip").textContent = on ? "Staying here when I talk" : "Stay here when I talk";
    try { localStorage.setItem("emporio-music-pin", on ? "1" : "0"); } catch (_) {}
  }
  svPin.addEventListener("click", () => setPinned(!pinned));

  // In: the normal screen fades out, then the screensaver slides in.
  // The middle keeps the look you came from: the record if it was Vinyl, just the orb otherwise.
  function enterSaver() {
    if (saver || !active) return;
    saver = true;
    clearTimeout(saverTimer);
    root.classList.remove("msaver-back");
    root.classList.add("msaver-out");
    saverTimer = setTimeout(() => {
      root.classList.remove("msaver-out");
      root.dataset.mlayout = layout === "vinyl" ? "vinyl" : "none";
      root.dataset.mview = "cover";
      root.dataset.msaver = "1";
      tickClock();
    }, STEP_MS);
  }
  // Out: the screensaver fades, then the normal Music screen comes back as it was.
  function exitSaver() {
    if (!saver) return;
    saver = false;
    clearTimeout(saverTimer);
    if (!root.dataset.msaver) { // still on the way in
      root.classList.remove("msaver-out");
      return;
    }
    root.classList.add("msaver-leaving");
    saverTimer = setTimeout(() => {
      root.classList.remove("msaver-leaving");
      delete root.dataset.msaver;
      root.dataset.mlayout = layout;
      root.dataset.mview = view;
      root.classList.add("msaver-back");
      requestAnimationFrame(() => centerLyrics(true));
      saverTimer = setTimeout(() => root.classList.remove("msaver-back"), 900);
    }, STEP_MS);
  }
  function resetSaver() {
    saver = false;
    clearTimeout(saverTimer);
    root.classList.remove("msaver-out", "msaver-leaving", "msaver-back");
    delete root.dataset.msaver;
  }
  saverBtn.addEventListener("click", enterSaver);
  svCorner.querySelector(".sv-exit").addEventListener("click", exitSaver);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && saver) exitSaver(); });
  setPinned(pinned);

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
      const p = seeking != null ? seeking : position();
      const pct = track.duration_ms ? (p / track.duration_ms) * 100 : 0;
      for (const b of bars) {
        b.cur.textContent = fmt(p);
        b.dur.textContent = fmt(track.duration_ms || 0);
        b.fill.style.width = `${pct}%`;
        b.thumb.style.left = `${pct}%`;
        b.seek.setAttribute("aria-valuenow", String(Math.round(p / 1000)));
      }
    }
    if (saver) tickClock();
    centerLyrics(false);
  }

  setLayout(layout);
  setView(view);

  window.Music = {
    setActive(on) {
      if (on === active) return;
      active = on;
      cancelAnimationFrame(raf);
      if (on) { applyVars(shown); setLayout(layout); setView(view); raf = requestAnimationFrame(frame); }
      else { resetSaver(); setLayout(layout); setView(view); clearVars(); if (window.Orb) window.Orb.refreshPalette(); }
    },
    // You said "Emporio": back to the normal screen, unless the pin keeps the screensaver.
    called() { if (saver && !pinned) exitSaver(); },
    setSaver(on) { if (on) enterSaver(); else exitSaver(); },
    get saver() { return saver; },
    setPinned,
    update(msg) {
      if ("track" in msg) setTrack(msg.track);
      if ("lyrics" in msg) setLyrics(msg.lyrics);
    },
    setView,
    setLayout,
    setSender(fn) { sender = fn; },
    // For checks and pictures.
    _palette: () => shown,
    // Jump straight to the new colors.
    _settle() { from = to; shown = to; applyVars(shown); drawBg(performance.now() / 1000); centerLyrics(true); },
  };
})();
