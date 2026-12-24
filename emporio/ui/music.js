/* Music theme (the default): whatever is playing on Spotify becomes the theme.
 *
 * - Two models: Vinyl (the cover as a record around the orb) and Album (the cover
 *   melting into the background, the orb under it).
 * - Back, pause and next are drops of the orb's metal on the right of the cover, next to
 *   the song's name and the line being sung. The lyrics button opens all the words, big.
 * - Screensaver (the big drop on the left): everything else goes away and it's
 *   just the song. It also starts by itself after a minute without using Emporio.
 *   Two styles, switched in its corner: Cover (cover, orb, clock and player) and Big
 *   clock (the hour across the screen, filled with the cover's own picture).
 *   Saying "Emporio" brings the normal screen back, unless the pin in the corner
 *   is on: then he answers and the screensaver stays.
 * - Colors: the background is the cover itself, very soft and slowly turning. The
 *   orb and the drops take the cover's strongest colors, and the buttons follow.
 */
(function () {
  const root = document.documentElement;
  const stage = document.getElementById("stage");
  const orbWrap = document.querySelector(".orb-wrap");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html) n.innerHTML = html; return n; };
  const ICON = {
    vinyl: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none"/></svg>',
    saver: '<svg viewBox="0 0 24 24"><rect x="3" y="4.5" width="18" height="12.5" rx="2.6"/><path d="M8.5 20.5h7"/></svg>',
    style: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2.6"/><path d="M9 9v6M13 9h2.5v6H13z"/></svg>',
    pin: '<svg viewBox="0 0 24 24"><path d="M9.5 3.5h5l-.8 5.2 3.3 3.3v1.5H7v-1.5l3.3-3.3z"/><path d="M12 13.5v7"/></svg>',
    close: '<svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17"/></svg>',
    card: '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none"/></svg>',
    prev: '<svg viewBox="0 0 24 24"><path d="M6 5v14" /><path d="M19 5.5v13a.6.6 0 0 1-.9.5L8.6 12.5a.6.6 0 0 1 0-1l9.5-6.5a.6.6 0 0 1 .9.5z" fill="currentColor"/></svg>',
    next: '<svg viewBox="0 0 24 24"><path d="M18 5v14" /><path d="M5 5.5v13a.6.6 0 0 0 .9.5l9.5-6.5a.6.6 0 0 0 0-1L5.9 5a.6.6 0 0 0-.9.5z" fill="currentColor"/></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="M7.5 4.8v14.4a.8.8 0 0 0 1.2.7l11-7.2a.8.8 0 0 0 0-1.4l-11-7.2a.8.8 0 0 0-1.2.7z" fill="currentColor" stroke="none"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><rect x="6" y="4.5" width="4" height="15" rx="1.2" fill="currentColor" stroke="none"/><rect x="14" y="4.5" width="4" height="15" rx="1.2" fill="currentColor" stroke="none"/></svg>',
    lyrics: '<svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h11M4 17h7"/></svg>',
  };

  // ----- elements -----
  const bg = el("canvas"); bg.id = "musicBg"; bg.setAttribute("aria-hidden", "true");
  const scrim = el("div", "music-scrim");
  document.body.prepend(scrim);
  document.body.prepend(bg);

  const head = el("div", "music-head", '<div class="m-title"></div><div class="m-artist"></div>');
  // The line being sung and the one after it.
  const LINES = '<div class="nl-now"></div><div class="nl-next"></div>';
  const nowLine = el("div", "now-line", LINES);
  stage.append(head, nowLine);

  // Vinyl, Album and the lyrics.
  const modes = el("div", "modes");
  const layouts = el("div", "music-layouts");
  layouts.setAttribute("role", "radiogroup");
  layouts.setAttribute("aria-label", "Music layout");
  const LAYOUTS = [["vinyl", "Vinyl"], ["card", "Album"]];
  for (const [id, name] of LAYOUTS) {
    const b = el("button", "mode ml-btn", ICON[id] + `<span class="tip">${name}</span>`);
    b.type = "button"; b.dataset.layout = id;
    b.setAttribute("role", "radio"); b.setAttribute("aria-label", name);
    layouts.appendChild(b);
  }
  const lyricsBtn = el("button", "mode mp-lyrics", ICON.lyrics + '<span class="tip">Lyrics</span>');
  lyricsBtn.type = "button";
  lyricsBtn.setAttribute("aria-label", "Lyrics");
  modes.append(layouts, lyricsBtn);
  stage.appendChild(modes);

  // The screensaver button: a big drop on its own.
  const saverBtn = el("button", "node", `<span class="drop" data-seed="14"><b class="ink">${ICON.saver}</b></span><span class="node-txt"><span class="node-name">Screensaver</span></span>`);
  saverBtn.type = "button";
  saverBtn.id = "saverCard";
  saverBtn.setAttribute("aria-label", "Screensaver");
  stage.appendChild(saverBtn);

  const disc = el("div", "music-disc");
  const discGlow = el("div", "music-disc-glow slot");
  const discArt = el("div", "spin slot");
  disc.appendChild(discArt);
  const card = el("div", "music-card");
  const cardGlow = el("div", "glow slot"), cardArt = el("div", "art slot");
  card.append(cardGlow, cardArt);
  orbWrap.prepend(card);
  orbWrap.prepend(disc);
  orbWrap.prepend(discGlow);
  const lyricsBox = el("div", "lyrics");
  const lyricsTrack = el("div", "lyrics-track");
  lyricsBox.appendChild(lyricsTrack);
  stage.appendChild(lyricsBox);

  const SEEK = '<span class="mp-time mp-cur">0:00</span>' +
    '<div class="mp-seek" role="slider" tabindex="0" aria-label="Song position"><div class="mp-rail"><b class="mp-fill"></b></div><i class="mp-thumb"></i><span class="mp-hover"></span></div>' +
    '<span class="mp-time mp-dur">0:00</span>';
  const dropBtn = (id, act, name, icon, seed) =>
    `<button class="node mp-btn${act === "play_pause" ? " mp-play" : ""}" id="${id}" data-act="${act}" type="button" aria-label="${name}" title="${name}"><span class="drop" data-seed="${seed}"><b class="ink mp-ico">${icon}</b></span></button>`;
  const player = el("div", "music-player",
    dropBtn("prevDrop", "previous", "Previous song", ICON.prev, 5) +
    dropBtn("playDrop", "play_pause", "Play or pause", ICON.pause, 8) +
    dropBtn("nextDrop", "next", "Next song", ICON.next, 12) +
    `<div class="music-bar">${SEEK}</div>`);
  stage.appendChild(player);

  // ----- screensaver: cover on the left, orb in the middle, player on the right -----
  const flatBtn = (cls, act, name, icon) => `<button class="mp-btn ${cls}" data-act="${act}" type="button" aria-label="${name}" title="${name}"><span class="mp-ico">${icon}</span></button>`;
  const FLAT = flatBtn("sv-btn", "previous", "Previous song", ICON.prev) + flatBtn("mp-play sv-play", "play_pause", "Play or pause", ICON.pause) + flatBtn("sv-btn", "next", "Next song", ICON.next);
  const svLeft = el("div", "saver-left",
    '<div class="sv-art"><div class="sv-glow slot"></div><div class="sv-img slot"></div></div>' +
    '<div class="sv-info"><div class="m-now"><span class="m-bars"><i></i><i></i><i></i></span><span class="sv-src">Now playing</span></div>' +
    '<div class="sv-title"></div><div class="sv-artist"></div></div>');
  const svRight = el("div", "saver-right",
    '<div class="sv-clock"><div class="sv-time"></div><div class="sv-date"></div></div>' +
    '<div class="sv-player">' +
    `<div class="sv-seekrow">${SEEK}</div>` +
    '<div class="sv-btns">' + FLAT +
    `<button class="mp-lyrics sv-lyrics" type="button" aria-pressed="false" aria-label="Lyrics" title="Lyrics">${ICON.lyrics}</button>` +
    '</div></div>');
  // The other style: the hour across the whole screen with the orb as its colon.
  const svClock = el("div", "saver-clock",
    '<div class="ck-digits" role="timer"></div>' +
    '<div class="ck-info"><div class="sv-title"></div><div class="sv-artist"></div></div>' +
    `<div class="now-line ck-line">${LINES}</div>` +
    `<div class="ck-btns">${FLAT}<button class="mp-lyrics sv-lyrics" type="button" aria-pressed="false" aria-label="Lyrics" title="Lyrics">${ICON.lyrics}</button></div>` +
    `<div class="ck-bar">${SEEK}</div>`);
  const svCorner = el("div", "saver-corner",
    `<button class="sv-pin" type="button" aria-pressed="false" aria-label="Keep the screensaver when you talk to Emporio">${ICON.pin}<span class="sv-tip">Stay here when I talk</span></button>` +
    `<button class="sv-style" type="button">${ICON.style}<span class="sv-name"></span></button>` +
    `<button class="sv-exit" type="button" aria-label="Leave the screensaver">${ICON.close}<span class="sv-tip">Leave</span></button>`);
  stage.append(svLeft, svRight, svClock);
  document.body.appendChild(svCorner);
  const slots = [discArt, discGlow, cardArt, cardGlow, svLeft.querySelector(".sv-img"), svLeft.querySelector(".sv-glow")];
  const svPin = svCorner.querySelector(".sv-pin"), svStyle = svCorner.querySelector(".sv-style");

  let sender = null;
  const send = (obj) => { if (sender) sender(obj); };

  // ----- layout and lyrics view -----
  let layout = "vinyl";
  let view = "cover";
  try {
    layout = localStorage.getItem("emporio-music-layout") || "vinyl";
    view = localStorage.getItem("emporio-music-view") || "cover";
    if (view === "both") view = "lyrics"; // the lyrics always show the cover now
  } catch (_) {}
  if (!LAYOUTS.some(([id]) => id === layout)) layout = "vinyl"; // "Full cover" is gone

  function setLayout(l) {
    if (!LAYOUTS.some(([id]) => id === l)) return;
    layout = l;
    if (!saver) root.dataset.mlayout = l;
    layouts.querySelectorAll(".ml-btn").forEach((b) => {
      const on = b.dataset.layout === l;
      b.classList.toggle("on", on);
      b.setAttribute("aria-checked", String(on));
    });
    try { localStorage.setItem("emporio-music-layout", l); } catch (_) {}
    requestAnimationFrame(() => centerLyrics(true));
  }
  layouts.addEventListener("click", (e) => { const b = e.target.closest(".ml-btn"); if (b) setLayout(b.dataset.layout); });

  // Lyrics are on or off ("lyrics" or "cover"), and the screensaver follows the same choice.
  const lyricBtns = [lyricsBtn, svRight.querySelector(".mp-lyrics"), svClock.querySelector(".mp-lyrics")];
  function setView(v) {
    if (v === "both") v = "lyrics"; // "cover and lyrics": the lyrics view has the cover too
    if (v !== "cover" && v !== "lyrics") return;
    view = v;
    if (!saver) root.dataset.mview = v;
    svRight.classList.toggle("with-lyrics", v === "lyrics");
    root.dataset.mlyrics = v === "lyrics" ? "1" : "0";
    for (const b of lyricBtns) {
      b.classList.toggle("on", v === "lyrics");
      b.setAttribute("aria-pressed", String(v === "lyrics"));
    }
    try { localStorage.setItem("emporio-music-view", v); } catch (_) {}
    buildLyrics();
  }
  for (const b of lyricBtns) b.addEventListener("click", () => setView(view === "lyrics" ? "cover" : "lyrics"));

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
    // A second strong color with a clearly different hue, for the light on the orb.
    const hue = rgbToHsl(...vivid.rgb)[0];
    const apart = (c) => { const d = Math.abs(rgbToHsl(...c.rgb)[0] - hue); return Math.min(d, 1 - d); };
    const second = list.filter((c) => c.n > 24 && c.s > 0.2 && apart(c) > 0.09).sort((a, b) => b.s * Math.sqrt(b.n) - a.s * Math.sqrt(a.n))[0] || vivid;
    let light = 0;
    for (let i = 0; i < px.length; i += 4) light += (px[i] * 0.3 + px[i + 1] * 0.59 + px[i + 2] * 0.11) / 255;
    return { main: list.slice(0, 6).map((c) => c.rgb), vivid: vivid.rgb, vividS: vivid.s, second: second.rgb, light: light / (px.length / 4) };
  }

  function paletteFrom(cols) {
    let v = cols.vivid;
    {
      // Red goes bubblegum pink when it's lightened, so it leans a little to coral first.
      const [h, s, l] = rgbToHsl(...v);
      if (s > 0.15 && (h > 0.93 || h < 0.02)) v = hslToRgb((h + 0.035) % 1, s, l);
    }
    const grey = cols.vividS < 0.15;
    const main = cols.main.length ? cols.main : [v];
    const [h, s] = rgbToHsl(...v);
    return {
      // The orb wears the cover's color stronger than the buttons do.
      orb: grey ? withL(v, 0.74) : hslToRgb(h, Math.min(0.95, Math.max(0.55, s * 1.25)), 0.6),
      orbLight: withL(cols.second || v, 0.74, 0.95),
      orbDeep: withL(main[1] || v, 0.34, 0.9),
      // Bright covers get a darker veil, so white text always reads.
      veil: Math.min(0.55, Math.max(0.12, ((cols.light ?? 0.3) - 0.2) * 0.9)),
      accent: withL(v, grey ? 0.8 : 0.7, 0.85),
      soft: withL(v, 0.86, 0.7),
      glow: withL(v, 0.3, 0.8),
      core: withL(v, 0.97, 0.6),
      ink: withL(v, 0.09, 0.75),
      base: withL(main[0], 0.07, 0.6),
      blobs: [0, 1, 2, 3, 4].map((i) => withL(main[i % main.length], [0.38, 0.32, 0.27, 0.34, 0.24][i], 0.85)),
    };
  }

  const DEFAULT = paletteFrom({ main: [[30, 185, 84], [80, 60, 160], [20, 90, 120], [40, 40, 60], [120, 40, 120]], vivid: [30, 215, 96], vividS: 0.7 });
  let shown = DEFAULT;
  let from = shown, to = shown, tweenStart = 0;
  const TWEEN_MS = 1100;
  const mix = (a, b, k) => Array.isArray(a) ? a.map((x, i) => Math.round(x + (b[i] - x) * k)) : a + (b - a) * k;

  // Repainting every button and card is the slow part, so that happens in a few steps;
  // the orb and the background are cheap and change on every frame.
  const VAR_STEPS = 8;
  let lastStep = -1;
  function applyVars(p) {
    const v = (c) => c.join(", ");
    root.style.setProperty("--accent-rgb", v(p.accent));
    root.style.setProperty("--soft-rgb", v(p.soft));
    root.style.setProperty("--glow-rgb", v(p.glow));
    root.style.setProperty("--core-rgb", v(p.core));
    root.style.setProperty("--btn-a", `rgb(${v(p.soft)})`);
    root.style.setProperty("--btn-b", `rgb(${v(p.accent)})`);
    root.style.setProperty("--btn-ink", `rgb(${v(p.ink)})`);
    root.style.setProperty("--m-base", `rgb(${v(p.base)})`);
    if (window.Orb) window.Orb.refreshPalette();
  }
  function tintOrb(p) {
    if (window.Orb) window.Orb.setTint(p ? { a: p.orb, s: p.orbLight, d: p.orbDeep, c: p.core } : null);
  }
  function clearVars() {
    for (const k of ["--accent-rgb", "--soft-rgb", "--glow-rgb", "--core-rgb", "--btn-a", "--btn-b", "--btn-ink", "--m-base"]) root.style.removeProperty(k);
  }
  function fadeTo(p) { from = shown; to = p; tweenStart = performance.now(); lastStep = -1; }

  // ----- background: the cover itself, tiny and soft, slowly turning -----
  const bx = bg.getContext("2d");
  const SCALE = 0.08; // it's blurred anyway
  function sizeBg() { bg.width = Math.ceil(innerWidth * SCALE); bg.height = Math.ceil(innerHeight * SCALE); }
  addEventListener("resize", sizeBg);
  sizeBg();
  function tiny(draw) {
    const c = document.createElement("canvas");
    c.width = c.height = 32;
    draw(c.getContext("2d"), 32);
    return c;
  }
  // With no cover: soft patches of the default colors.
  const PLAIN = tiny((x, n) => {
    x.fillStyle = `rgb(${DEFAULT.base.join(",")})`; x.fillRect(0, 0, n, n);
    DEFAULT.blobs.forEach((c, i) => {
      const a = i * 1.257, cx = n / 2 + Math.cos(a) * n * 0.32, cy = n / 2 + Math.sin(a) * n * 0.32;
      const g = x.createRadialGradient(cx, cy, 0, cx, cy, n * 0.42);
      g.addColorStop(0, `rgba(${c.join(",")},.9)`); g.addColorStop(1, `rgba(${c.join(",")},0)`);
      x.fillStyle = g; x.fillRect(0, 0, n, n);
    });
  });
  let bgNow = PLAIN, bgOld = null, bgStart = 0;
  const BG_MS = 1400;
  function setBg(c) { if (c === bgNow) return; bgOld = bgNow; bgNow = c; bgStart = performance.now(); }
  function paintCover(c, t, alpha) {
    const w = bg.width, h = bg.height, m = Math.hypot(w, h);
    const copy = (x, y, size, turn, a) => {
      bx.save(); bx.globalAlpha = a; bx.translate(x * w, y * h); bx.rotate(turn);
      bx.drawImage(c, -size / 2, -size / 2, size, size); bx.restore();
    };
    const drift = reduced ? 0 : t;
    copy(0.5, 0.5, m * 1.25, drift * 0.025, alpha);
    copy(0.78 + Math.sin(drift * 0.05) * 0.08, 0.3, m * 0.7, 2 - drift * 0.04, alpha * 0.5);
    copy(0.2, 0.75 + Math.cos(drift * 0.045) * 0.08, m * 0.62, 4 + drift * 0.035, alpha * 0.45);
  }
  function drawBg(now) {
    const k = Math.min(1, (now - bgStart) / BG_MS), t = now / 1000;
    if (k >= 1) bgOld = null;
    bx.globalAlpha = 1;
    if (bgOld) paintCover(bgOld, t, 1);
    paintCover(bgNow, t, bgOld ? k * k * (3 - 2 * k) : 1);
    bx.globalAlpha = 1;
    bx.fillStyle = `rgba(0,0,0,${shown.veil})`;
    bx.fillRect(0, 0, bg.width, bg.height);
  }

  // ----- covers: the new one fades in over the old one, so there's never a gap -----
  const FADE_MS = 900;
  function showArt(src) {
    for (const box of slots) {
      const old = [...box.children];
      if (!src) { old.forEach((i) => i.remove()); continue; }
      const img = new Image();
      img.alt = ""; img.src = src;
      box.appendChild(img);
      const clean = () => old.forEach((i) => i.remove());
      if (!old.length || reduced || !img.animate) { clean(); continue; }
      img.animate([{ opacity: 0, transform: "scale(1.05)" }, { opacity: 1, transform: "scale(1)" }],
        { duration: FADE_MS, easing: "cubic-bezier(.3,.1,.2,1)" }).onfinish = clean;
    }
    root.dataset.mart = src ? "1" : "0";
  }

  // ----- the big clock: the cover's own picture inside the numbers -----
  // Dark covers are lifted with light of their own color, so the hour always reads.
  function digitArt(img, cols, palette) {
    const n = Math.min(900, img.naturalWidth || 640);
    const c = document.createElement("canvas");
    c.width = c.height = n;
    const x = c.getContext("2d");
    x.drawImage(img, 0, 0, n, n);
    x.globalCompositeOperation = "screen";
    for (let light = cols.light, i = 0; light < 0.36 && i < 3; i++) { // the picture over itself: brighter, same details
      x.globalAlpha = 0.85;
      x.drawImage(c, 0, 0, n, n);
      light = 1 - (1 - light) * (1 - light * 0.85);
    }
    x.globalAlpha = Math.min(0.5, Math.max(0.2, (0.62 - cols.light) * 0.75));
    x.fillStyle = `rgb(${palette.accent.join(",")})`; // and a floor for what was black
    x.fillRect(0, 0, n, n);
    return c.toDataURL("image/jpeg", 0.92);
  }
  const ckDigits = svClock.querySelector(".ck-digits");
  function showDigits(src) {
    const old = [...ckDigits.children];
    const layer = el("div", "ck-layer", "<span></span><span></span>");
    if (src) for (const s of layer.children) s.style.backgroundImage = `url("${src}")`;
    else layer.classList.add("plain");
    ckDigits.appendChild(layer);
    tickClock();
    const clean = () => old.forEach((l) => l.remove());
    if (!old.length || reduced || !layer.animate) { clean(); return; }
    layer.animate([{ opacity: 0 }, { opacity: 1 }], { duration: FADE_MS }).onfinish = clean;
  }

  // A cover, downloaded and with its colors worked out. The next song's is loaded ahead of time.
  const arts = new Map();
  function loadArt(url) {
    if (arts.has(url)) return arts.get(url);
    const ready = (async () => {
      const img = new Image();
      img.src = url;
      await img.decode();
      const cols = coverColors(img), palette = paletteFrom(cols);
      return { src: img.src, palette, digits: digitArt(img, cols, palette), bg: tiny((x, n) => x.drawImage(img, 0, 0, n, n)) };
    })();
    arts.set(url, ready);
    ready.catch(() => arts.delete(url)); // try again next time
    while (arts.size > 6) arts.delete(arts.keys().next().value);
    return ready;
  }

  // ----- now playing -----
  let track = null, nextTrack = null, lyrics = null, posAt = 0, posMs = 0, lastLine = -2;
  let seeking = null; // ms while dragging the bar
  const fmt = (ms) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  function position() {
    if (!track) return 0;
    const p = posMs + (track.playing ? performance.now() - posAt : 0);
    return Math.min(p, track.duration_ms || p);
  }
  function setPlaying(on) {
    root.dataset.mplaying = on ? "1" : "0";
    for (const b of document.querySelectorAll(".mp-play .mp-ico")) b.innerHTML = on ? ICON.pause : ICON.play;
    const src = track ? (on ? "Now playing" : "Paused") : "Spotify";
    svLeft.querySelector(".sv-src").textContent = src;
  }

  function setText(node, text) {
    if ((node._want ?? node.textContent) === text) return; // already there, or on its way
    node._want = text;
    if (reduced || !node.animate || !node.textContent) { node.textContent = text; return; }
    const a = node.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-6px)" }], { duration: 140, fill: "forwards" });
    a.onfinish = () => {
      node.textContent = node._want;
      node.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 420, easing: "cubic-bezier(.2,.8,.2,1)" });
      a.cancel();
    };
  }

  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  let change = 0; // counts song changes, so a slow cover never lands on a later song
  function setTrack(t) {
    const changed = !track || !t || t.id !== track.id;
    track = t;
    posMs = t ? t.position_ms || 0 : 0;
    posAt = performance.now();
    svRight.classList.toggle("idle", !t);
    svClock.classList.toggle("idle", !t);
    setPlaying(!!(t && t.playing));
    player.classList.toggle("idle", !t);
    if (!t) {
      for (const b of bars) {
        b.cur.textContent = b.dur.textContent = "0:00";
        b.fill.style.width = "0";
        b.thumb.style.left = "0";
      }
    }
    if (changed) showSong(t);
  }

  // The name, cover and colors change together, as soon as the cover is here.
  async function showSong(t) {
    const mine = ++change;
    lyrics = null; buildLyrics();
    const art = t && t.art ? loadArt(t.art) : null;
    if (art) await Promise.race([art.catch(() => {}), wait(450)]);
    if (mine !== change) return;
    const title = t ? t.title : "Nothing playing", artist = t ? t.artist : "Play something on Spotify";
    for (const n of stage.querySelectorAll(".m-title, .sv-title")) n.classList.toggle("long", title.length > 26);
    setText(head.querySelector(".m-title"), title);
    setText(head.querySelector(".m-artist"), artist);
    for (const box of [svLeft, svClock]) {
      setText(box.querySelector(".sv-title"), title);
      setText(box.querySelector(".sv-artist"), artist);
    }
    let found = null;
    try { found = art && await art; } catch (_) {}
    if (mine !== change) return;
    showArt(found ? found.src : "");
    showDigits(found ? found.digits : "");
    fadeTo(found ? found.palette : DEFAULT);
    setBg(found ? found.bg : PLAIN);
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
    // The next song is usually known already: show it now, Spotify catches up in a moment.
    if (act === "next" && nextTrack) {
      const t = nextTrack;
      nextTrack = null;
      setTrack({ ...t, position_ms: 0, playing: true });
    }
  }
  player.addEventListener("click", onPlayerClick);
  svRight.addEventListener("click", onPlayerClick);
  svClock.addEventListener("click", onPlayerClick);

  // Every seek bar (the normal screen's and the screensavers') works the same way.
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
  const bars = [player, svRight, svClock].map((box) => ({
    seek: box.querySelector(".mp-seek"), cur: box.querySelector(".mp-cur"), dur: box.querySelector(".mp-dur"),
    fill: box.querySelector(".mp-fill"), thumb: box.querySelector(".mp-thumb"),
  }));
  for (const b of bars) bindSeek(b.seek);

  // ----- lyrics: a scrolling column, the line being sung in the middle -----
  function setLyrics(l) { lyrics = l; buildLyrics(); }

  let noteTimer = 0;
  function buildLyrics() {
    lastLine = -2;
    clearTimeout(noteTimer);
    lyricsTrack.replaceChildren();
    lyricsBox.classList.remove("note");
    if (!track) return;
    const note = (text) => {
      lyricsBox.classList.add("note");
      lyricsTrack.replaceChildren(Object.assign(el("div", "ln now"), { textContent: text }));
      lyricsTrack.style.removeProperty("--y");
    };
    // They usually arrive in a moment, so only say so if it takes a while.
    if (!lyrics) { noteTimer = setTimeout(() => { if (!lyrics && track) note("Finding the lyrics…"); }, 900); return; }
    if (lyrics.instrumental) { note("Instrumental"); return; }
    if (!lyrics.lines || !lyrics.lines.length) { note("No lyrics for this song"); return; }
    lyrics.lines.forEach((l) => {
      const d = el("div", "ln");
      if (l.text) d.textContent = l.text;
      else { d.classList.add("gap"); d.innerHTML = "<i></i><i></i><i></i>"; } // nobody singing
      if (lyrics.synced) {
        d.classList.add("tap");
        d.addEventListener("click", () => {
          posMs = l.t; posAt = performance.now();
          send({ type: "music_control", action: "seek", position_ms: l.t });
          lastLine = -2;
        });
      }
      lyricsTrack.appendChild(d);
    });
    centerLyrics(true);
    if (!reduced && lyricsTrack.animate) lyricsTrack.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 500 });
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

  // The line being sung sits a little above the middle. The lines follow it one after
  // another, like a soft wave, and get dimmer the further away they are.
  function centerLyrics(force) {
    if (view === "cover" || !lyrics || lyricsBox.classList.contains("note")) return;
    const i = currentLine();
    if (!force && i === lastLine) return;
    lastLine = i;
    const lines = lyricsTrack.children, at = Math.max(i, 0);
    for (let k = 0; k < lines.length; k++) {
      const away = Math.abs(k - at);
      lines[k].classList.toggle("now", k === i);
      lines[k].dataset.away = Math.min(away, 4);
      lines[k].style.transitionDelay = force || k < at || away > 7 ? "0s" : `${away * 0.035}s`;
    }
    const target = lines[at];
    if (!target) return;
    lyricsTrack.style.setProperty("--y", `${Math.round(lyricsBox.clientHeight * 0.42 - target.offsetTop - target.offsetHeight / 2)}px`);
  }
  addEventListener("resize", () => centerLyrics(true));

  // The two lines next to the song's name (and under the big clock).
  function showNow() {
    let now = "", next = "";
    if (track && lyrics && lyrics.synced && lyrics.lines) {
      const i = currentLine();
      now = i >= 0 ? lyrics.lines[i].text : "";
      const after = lyrics.lines.slice(i + 1).find((l) => l.text);
      next = after ? after.text : "";
    }
    for (const box of [nowLine, svClock.querySelector(".ck-line")]) {
      setText(box.firstElementChild, now);
      setText(box.lastElementChild, next);
    }
  }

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
    const [h, m] = t.split(":");
    for (const l of ckDigits.children) {
      if (l.firstChild.textContent !== h) l.firstChild.textContent = h;
      if (l.lastChild.textContent !== m) l.lastChild.textContent = m;
    }
  }

  function setPinned(on) {
    pinned = on;
    svPin.classList.toggle("on", on);
    svPin.setAttribute("aria-pressed", String(on));
    svPin.querySelector(".sv-tip").textContent = on ? "Staying here when I talk" : "Stay here when I talk";
    try { localStorage.setItem("emporio-music-pin", on ? "1" : "0"); } catch (_) {}
  }
  svPin.addEventListener("click", () => setPinned(!pinned));

  // Two styles: "cover" and "clock".
  let style = "cover";
  try { if (localStorage.getItem("emporio-music-saver") === "clock") style = "clock"; } catch (_) {}
  function dressSaver() {
    root.dataset.mstyle = style;
    // The middle keeps the look you came from: the record if it was Vinyl, just the orb otherwise.
    root.dataset.mlayout = style === "clock" || layout === "vinyl" ? "vinyl" : "none";
    if (style === "cover") svRight.insertBefore(lyricsBox, svRight.querySelector(".sv-player"));
    else stage.appendChild(lyricsBox);
    tickClock();
    requestAnimationFrame(() => centerLyrics(true));
  }
  function setSaverStyle(s) {
    if (s !== "cover" && s !== "clock") return;
    style = s;
    const other = s === "clock" ? "Album cover" : "Big clock";
    svStyle.querySelector(".sv-name").textContent = other;
    svStyle.setAttribute("aria-label", `Change to ${other}`);
    try { localStorage.setItem("emporio-music-saver", s); } catch (_) {}
    if (root.dataset.msaver) dressSaver();
  }
  svStyle.addEventListener("click", () => setSaverStyle(style === "clock" ? "cover" : "clock"));
  setSaverStyle(style);

  // In: the normal screen fades out, then the screensaver comes in.
  function enterSaver() {
    if (saver || !active) return;
    saver = true;
    clearTimeout(saverTimer);
    root.classList.remove("msaver-back");
    root.classList.add("msaver-out");
    saverTimer = setTimeout(() => {
      root.classList.remove("msaver-out");
      root.dataset.mview = "cover";
      root.dataset.msaver = "1";
      dressSaver();
    }, STEP_MS);
  }
  // Out: the screensaver fades, then the normal Music screen comes back as it was.
  function exitSaver() {
    touched();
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
      stage.appendChild(lyricsBox);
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
    stage.appendChild(lyricsBox);
  }
  saverBtn.addEventListener("click", enterSaver);
  svCorner.querySelector(".sv-exit").addEventListener("click", exitSaver);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && saver) exitSaver(); });
  setPinned(pinned);
  // A click anywhere that isn't a control leaves it too.
  document.addEventListener("click", (e) => {
    // (The path, not the target: pressing pause swaps the icon you clicked for the play one.)
    const onControl = e.composedPath().some((n) => n.matches && n.matches("button, .mp-seek, .sv-player, .ln, .panel-layer, .topbar"));
    if (saver && root.dataset.msaver && !onControl) exitSaver();
  });

  // It starts by itself after a minute without touching or talking to Emporio.
  const IDLE_MS = 60000;
  let lastUse = performance.now(), mouse = null;
  function touched() { lastUse = performance.now(); }
  for (const ev of ["pointerdown", "keydown", "wheel"]) addEventListener(ev, touched, { passive: true });
  addEventListener("pointermove", (e) => {
    // A mouse shaking on the desk with the bass doesn't count.
    if (mouse && Math.hypot(e.clientX - mouse.x, e.clientY - mouse.y) < 6) return;
    mouse = { x: e.clientX, y: e.clientY };
    touched();
  }, { passive: true });
  function restIfIdle(now) {
    if (saver || !track || now - lastUse < IDLE_MS) return;
    const busy = ["thinking", "speaking", "hearing"].includes(window.Orb && window.Orb.state) && now - lastUse < IDLE_MS * 3;
    const input = document.getElementById("input");
    if (busy || (input && input.value) || document.querySelector(".panel-layer.open, .theme-pop.open, .convo.open")) return;
    enterSaver();
  }

  // ----- loop -----
  let active = false, raf = 0, lastDraw = 0;
  function frame(now) {
    raf = requestAnimationFrame(frame);
    if (now - lastDraw < 33) return;
    lastDraw = now;
    if (from !== to) {
      const k = Math.min(1, (now - tweenStart) / TWEEN_MS), e = k * k * (3 - 2 * k);
      shown = k >= 1 ? to : Object.fromEntries(Object.keys(to).map((n) =>
        [n, n === "blobs" ? to.blobs : mix(from[n], to[n], e)]));
      tintOrb(shown);
      const step = Math.floor(k * VAR_STEPS);
      if (step !== lastStep) { lastStep = step; applyVars(shown); }
      if (k >= 1) from = to;
    }
    drawBg(now);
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
    if (saver) tickClock(); else restIfIdle(now);
    centerLyrics(false);
    showNow();
  }

  showDigits("");
  setLayout(layout);
  setView(view);

  window.Music = {
    setActive(on) {
      if (on === active) return;
      active = on;
      cancelAnimationFrame(raf);
      touched();
      if (on) { applyVars(shown); tintOrb(shown); setLayout(layout); setView(view); raf = requestAnimationFrame(frame); }
      else { resetSaver(); setLayout(layout); setView(view); clearVars(); tintOrb(null); if (window.Orb) window.Orb.refreshPalette(); }
    },
    // You said "Emporio": back to the normal screen, unless the pin keeps the screensaver.
    called() { touched(); if (saver && !pinned) exitSaver(); },
    // He's answering, or something was said: not idle.
    touched,
    setSaver(on) { if (on) enterSaver(); else exitSaver(); },
    get saver() { return saver; },
    setPinned,
    update(msg) {
      if ("track" in msg) setTrack(msg.track);
      if ("lyrics" in msg) setLyrics(msg.lyrics);
      if ("next" in msg) {
        nextTrack = msg.next;
        if (nextTrack && nextTrack.art) loadArt(nextTrack.art).catch(() => {});
      }
    },
    setView,
    setLayout,
    setSaverStyle,
    setSender(fn) { sender = fn; },
    // For checks and pictures.
    _palette: () => shown,
    // Jump straight to the new colors.
    _settle() { from = to; shown = to; applyVars(shown); tintOrb(shown); bgStart = -1e9; drawBg(performance.now()); centerLyrics(true); },
    _rest() { lastUse = -1e9; },
  };
})();
