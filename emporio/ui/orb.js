// The orb's state and voice energy, plus the old 2D orb drawn when WebGL is
// missing (orb3d.js draws the liquid metal orb otherwise).
// The 2D orb: Calm when idle, alert when hearing,
// orbiting arcs while thinking, and pulsing with his voice while speaking.
(function () {
  const canvas = document.getElementById("orb");
  const ctx = canvas.getContext("2d");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const Orb = {
    state: "starting",
    energy: 0,         // smoothed 0..1
    target: 0,
    speech: null,      // { env, rate, start }
    setState(s) { this.state = s; },
    speak(env, rate) { this.speech = { env, rate, start: performance.now() }; },
  };
  // The Music theme hands the orb its own colors; null goes back to the theme's.
  Orb.tint = null;
  Orb.setTint = function (t) { Orb.tint = t; Orb.refreshPalette(); };
  window.Orb = Orb;

  let W = 0, H = 0, dpr = 1;
  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    const r = canvas.getBoundingClientRect();
    W = r.width; H = r.height;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  // Particles on tilted orbits.
  const particles = Array.from({ length: 90 }, () => ({
    a: Math.random() * Math.PI * 2,
    r: 0.36 + Math.random() * 0.14,
    tilt: (Math.random() - 0.5) * 1.2,
    speed: (0.04 + Math.random() * 0.1) * (Math.random() < 0.5 ? -1 : 1),
    size: 0.5 + Math.random() * 1.3,
    tw: Math.random() * Math.PI * 2,
  }));

  const palette = {
    gold: [216, 185, 122],
    soft: [241, 223, 180],
    deep: [120, 92, 50],
    core: [255, 247, 226],
    grey: [150, 145, 138],
  };
  const readVar = (name, fallback) => {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    const parts = v.split(",").map((x) => parseFloat(x));
    return parts.length === 3 && parts.every((x) => !isNaN(x)) ? parts : fallback;
  };
  // Theme colors, re-read when the theme changes.
  Orb.refreshPalette = function () {
    if (Orb.tint) {
      Object.assign(palette, { gold: Orb.tint.a, soft: Orb.tint.s, deep: Orb.tint.d, core: Orb.tint.c });
      return;
    }
    palette.gold = readVar("--accent-rgb", palette.gold);
    palette.soft = readVar("--soft-rgb", palette.soft);
    palette.deep = readVar("--glow-rgb", palette.deep);
    palette.core = readVar("--core-rgb", palette.core);
  };
  Orb.refreshPalette();
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  function speechLevel(now) {
    const s = Orb.speech;
    if (!s || Orb.state !== "speaking") return 0;
    const i = Math.floor(((now - s.start) / 1000) * s.rate);
    if (i < 0 || i >= s.env.length) return 0;
    return s.env[i];
  }

  function frame(now) {
    const t = now / 1000;
    const st = Orb.state;
    const muted = st === "muted";
    const base = {
      starting: 0.12, idle: 0.1, listening: 0.18, hearing: 0.42,
      thinking: 0.35, speaking: 0.3, muted: 0.04,
    }[st] ?? 0.15;
    Orb.target = base + speechLevel(now) * 0.7;
    Orb.energy += (Orb.target - Orb.energy) * (st === "speaking" ? 0.35 : 0.06);
    const e = Orb.energy;
    // The 3D orb (orb3d.js) draws instead when WebGL works; this keeps the energy.
    if (Orb.use3d) { requestAnimationFrame(frame); return; }

    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H / 2;
    const R = Math.min(W, H) / 2;
    const breathe = reduced ? 0 : Math.sin(t * 1.1) * 0.012;
    const core = R * (0.2 + breathe + e * 0.05);
    const tone = muted ? palette.grey : palette.gold;
    const toneSoft = muted ? palette.grey : palette.soft;

    // Outer halo
    let g = ctx.createRadialGradient(cx, cy, core * 0.5, cx, cy, R * 0.95);
    g.addColorStop(0, rgba(tone, 0.18 + e * 0.25));
    g.addColorStop(0.35, rgba(tone, 0.05 + e * 0.08));
    g.addColorStop(1, rgba(tone, 0));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);

    // Tilted rings
    ctx.save();
    ctx.translate(cx, cy);
    for (let k = 0; k < 3; k++) {
      ctx.save();
      ctx.rotate(t * (0.05 + k * 0.03) * (k % 2 ? -1 : 1) + k * 1.1);
      ctx.scale(1, 0.32 + k * 0.08);
      ctx.beginPath();
      ctx.arc(0, 0, R * (0.52 + k * 0.08), 0, Math.PI * 2);
      ctx.strokeStyle = rgba(tone, 0.1 + e * 0.12);
      ctx.lineWidth = 1 / (0.32 + k * 0.08) * 0.8;
      ctx.stroke();
      ctx.restore();
    }

    // Thinking: orbiting arcs
    if (st === "thinking") {
      for (let k = 0; k < 3; k++) {
        const start = t * (1.6 + k * 0.5) + k * 2.1;
        ctx.beginPath();
        ctx.arc(0, 0, R * (0.31 + k * 0.035), start, start + 0.9 + k * 0.3);
        ctx.strokeStyle = rgba(toneSoft, 0.55 - k * 0.12);
        ctx.lineWidth = 1.6 - k * 0.3;
        ctx.lineCap = "round";
        ctx.stroke();
      }
    }

    // Voice ring: a living waveform around the core
    const ringR = core * 1.45;
    const amp = R * (0.008 + e * 0.07);
    ctx.beginPath();
    const N = 160;
    for (let i = 0; i <= N; i++) {
      const a = (i / N) * Math.PI * 2;
      const n =
        Math.sin(a * 3 + t * 2.1) * 0.5 +
        Math.sin(a * 5 - t * 3.3) * 0.3 +
        Math.sin(a * 9 + t * 5.7) * 0.2;
      const r = ringR + n * amp;
      const x = Math.cos(a) * r, y = Math.sin(a) * r;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.closePath();
    ctx.strokeStyle = rgba(toneSoft, 0.35 + e * 0.5);
    ctx.lineWidth = 1.2;
    ctx.shadowColor = rgba(tone, 0.8);
    ctx.shadowBlur = 18 * e;
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Particles
    for (const p of particles) {
      if (!reduced) p.a += p.speed * (0.4 + e * 2.2) / 60;
      const x = Math.cos(p.a) * R * p.r;
      const y = Math.sin(p.a) * R * p.r * Math.cos(p.tilt) * 0.55;
      const depth = (Math.sin(p.a) + 1) / 2; // back particles dimmer
      const alpha = (0.15 + depth * 0.6) * (0.5 + 0.5 * Math.sin(t * 2 + p.tw)) * (0.4 + e);
      ctx.beginPath();
      ctx.arc(x, y, p.size * (0.7 + depth * 0.6), 0, Math.PI * 2);
      ctx.fillStyle = rgba(toneSoft, Math.min(alpha, 0.9));
      ctx.fill();
    }

    // Core sphere
    g = ctx.createRadialGradient(-core * 0.3, -core * 0.35, core * 0.05, 0, 0, core);
    g.addColorStop(0, muted ? "rgba(210,205,198,0.9)" : rgba(palette.core, 0.98));
    g.addColorStop(0.35, rgba(toneSoft, 0.85));
    g.addColorStop(0.75, rgba(tone, 0.55));
    g.addColorStop(1, rgba(muted ? palette.grey : palette.deep, 0.15));
    ctx.beginPath();
    ctx.arc(0, 0, core, 0, Math.PI * 2);
    ctx.fillStyle = g;
    ctx.shadowColor = rgba(tone, 0.9);
    ctx.shadowBlur = 40 + e * 60;
    ctx.fill();
    ctx.shadowBlur = 0;

    // Inner shimmer
    ctx.globalCompositeOperation = "lighter";
    g = ctx.createRadialGradient(0, 0, 0, 0, 0, core * 0.9);
    g.addColorStop(0, rgba(toneSoft, 0.12 + e * 0.25));
    g.addColorStop(1, rgba(toneSoft, 0));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(Math.sin(t * 0.7) * core * 0.15, Math.cos(t * 0.9) * core * 0.15, core * 0.9, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalCompositeOperation = "source-over";

    ctx.restore();
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
