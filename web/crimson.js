/* Crimson theme: a living red honeycomb behind the app.
 *
 * - On its own: slow waves of red light roll across the hexagons, single cells
 *   flare up now and then, and embers drift upward.
 * - With the mouse: cells near the cursor light up and follow it, and a click
 *   sends a shockwave through the grid.
 * Drawn only while the Crimson theme is on, at up to 30 frames a second.
 */
(function () {
  const canvas = document.getElementById("crimson");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  const R = 24;                       // hexagon radius (px)
  const W_STEP = Math.sqrt(3) * R;    // horizontal distance between centers
  const H_STEP = 1.5 * R;             // vertical distance between rows
  const FRAME_MS = 1000 / 30;

  let active = false, raf = 0, last = 0, start = performance.now();
  let width = 0, height = 0, dpr = 1;
  let cells = [];                     // {x, y, seed}
  let base = null;                    // pre-drawn dim grid
  const mouse = { x: -9999, y: -9999, seen: 0 };
  const ripples = [];                 // {x, y, t0}
  const flares = [];                  // {i, t0, dur}
  let embers = [];

  function hexPath(c, x, y, r) {
    c.beginPath();
    for (let k = 0; k < 6; k++) {
      const a = Math.PI / 6 + (k * Math.PI) / 3;   // pointy-top hexagons
      const px = x + r * Math.cos(a), py = y + r * Math.sin(a);
      if (k === 0) c.moveTo(px, py); else c.lineTo(px, py);
    }
    c.closePath();
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth; height = window.innerHeight;
    canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
    canvas.style.width = width + "px"; canvas.style.height = height + "px";

    cells = [];
    for (let row = -1, y = 0; y < height + R * 2; row++, y = row * H_STEP) {
      const offset = (row & 1) ? W_STEP / 2 : 0;
      for (let x = -W_STEP + offset; x < width + W_STEP; x += W_STEP) {
        cells.push({ x, y, seed: Math.random() });
      }
    }

    // The quiet grid is drawn once and reused every frame.
    base = document.createElement("canvas");
    base.width = canvas.width; base.height = canvas.height;
    const b = base.getContext("2d");
    b.scale(dpr, dpr);
    b.lineWidth = 1;
    b.strokeStyle = "rgba(190, 30, 45, 0.10)";
    for (const c of cells) { hexPath(b, c.x, c.y, R - 1.5); b.stroke(); }

    embers = Array.from({ length: Math.round((width * height) / 26000) }, () => newEmber(true));
  }

  function newEmber(anywhere) {
    return {
      x: Math.random() * width,
      y: anywhere ? Math.random() * height : height + 10,
      vy: 8 + Math.random() * 22,           // px per second, upward
      drift: (Math.random() - 0.5) * 10,
      size: 0.6 + Math.random() * 1.6,
      life: 0.4 + Math.random() * 0.6,
      phase: Math.random() * Math.PI * 2,
    };
  }

  // How bright one cell is right now (0..1).
  function glow(c, t) {
    // Two slow waves crossing the screen at different angles.
    const w1 = Math.cos((c.x * 0.8 + c.y * 0.6) * 0.012 - t * 0.9);
    const w2 = Math.cos((c.x * -0.5 + c.y * 0.85) * 0.009 - t * 0.55 + 1.7);
    let v = Math.pow(Math.max(0, w1), 16) * 0.38 + Math.pow(Math.max(0, w2), 20) * 0.28;

    // A soft breathing pulse from the center, where the orb is.
    const dcx = c.x - width / 2, dcy = c.y - height * 0.45;
    const dc = Math.sqrt(dcx * dcx + dcy * dcy);
    v += Math.pow(Math.max(0, Math.cos(dc * 0.02 - t * 1.6)), 30) * 0.25 * Math.max(0, 1 - dc / 900);

    // The cursor lights up its neighborhood (fades out a few seconds after it stops).
    const idle = Math.max(0, 1 - (t - mouse.seen) / 4);
    if (idle > 0) {
      const dx = c.x - mouse.x, dy = c.y - mouse.y;
      const d = Math.sqrt(dx * dx + dy * dy);
      if (d < 210) v += Math.pow(1 - d / 210, 1.4) * 1.0 * idle;
    }

    // Shockwaves from clicks.
    for (const r of ripples) {
      const age = t - r.t0;
      const radius = age * 520;
      const dx = c.x - r.x, dy = c.y - r.y;
      const d = Math.sqrt(dx * dx + dy * dy);
      const band = Math.abs(d - radius);
      if (band < 46) v += (1 - band / 46) * Math.max(0, 1 - age / 1.6) * 0.9;
    }
    return Math.min(1, v);
  }

  function frame(now) {
    if (!active) return;
    raf = requestAnimationFrame(frame);
    if (now - last < FRAME_MS) return;
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    const t = (now - start) / 1000;

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.drawImage(base, 0, 0, width, height);

    // Old ripples and flares go away; new random flares appear.
    while (ripples.length && t - ripples[0].t0 > 1.8) ripples.shift();
    for (let i = flares.length - 1; i >= 0; i--) if (t - flares[i].t0 > flares[i].dur) flares.splice(i, 1);
    if (Math.random() < 0.08 && cells.length) {
      flares.push({ i: (Math.random() * cells.length) | 0, t0: t, dur: 1.2 + Math.random() * 1.8 });
    }
    const flareAt = new Map();
    for (const f of flares) {
      const p = (t - f.t0) / f.dur;
      flareAt.set(f.i, Math.sin(Math.PI * p) * 0.8);
    }

    // Lit cells: edge in bright red, a faint fill inside.
    ctx.lineWidth = 1.3;
    for (let i = 0; i < cells.length; i++) {
      const c = cells[i];
      const v = Math.min(1, glow(c, t) + (flareAt.get(i) || 0));
      if (v < 0.05) continue;
      hexPath(ctx, c.x, c.y, R - 1.5);
      ctx.fillStyle = `rgba(200, 20, 35, ${(v * 0.13).toFixed(3)})`;
      ctx.fill();
      ctx.strokeStyle = `rgba(255, ${Math.round(40 + v * 60)}, ${Math.round(50 + v * 30)}, ${(0.15 + v * 0.75).toFixed(3)})`;
      ctx.stroke();
    }

    // A soft red light around the cursor.
    const idle = Math.max(0, 1 - (t - mouse.seen) / 4);
    if (idle > 0) {
      const g = ctx.createRadialGradient(mouse.x, mouse.y, 0, mouse.x, mouse.y, 260);
      g.addColorStop(0, `rgba(255, 40, 60, ${0.10 * idle})`);
      g.addColorStop(1, "rgba(255, 40, 60, 0)");
      ctx.fillStyle = g;
      ctx.fillRect(mouse.x - 260, mouse.y - 260, 520, 520);
    }

    // Embers drifting up.
    for (let i = 0; i < embers.length; i++) {
      const e = embers[i];
      e.y -= e.vy * dt;
      e.x += (e.drift + Math.sin(t * 1.3 + e.phase) * 6) * dt;
      if (e.y < -10) { embers[i] = newEmber(false); continue; }
      const fade = Math.min(1, e.y / height + 0.15) * e.life;
      const flicker = 0.7 + 0.3 * Math.sin(t * 6 + e.phase);
      ctx.fillStyle = `rgba(255, 70, 50, ${(0.12 * fade).toFixed(3)})`;
      ctx.beginPath(); ctx.arc(e.x, e.y, e.size * 3.2, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = `rgba(255, 170, 140, ${(0.85 * fade * flicker).toFixed(3)})`;
      ctx.beginPath(); ctx.arc(e.x, e.y, e.size, 0, Math.PI * 2); ctx.fill();
    }
  }

  window.addEventListener("pointermove", (e) => {
    mouse.x = e.clientX; mouse.y = e.clientY;
    mouse.seen = (performance.now() - start) / 1000;
  }, { passive: true });
  window.addEventListener("pointerdown", (e) => {
    if (!active) return;
    ripples.push({ x: e.clientX, y: e.clientY, t0: (performance.now() - start) / 1000 });
  }, { passive: true });
  window.addEventListener("resize", () => { if (active) resize(); });
  document.addEventListener("visibilitychange", () => {
    if (!active) return;
    if (document.hidden) cancelAnimationFrame(raf);
    else { last = 0; raf = requestAnimationFrame(frame); }
  });

  window.Crimson = {
    setActive(on) {
      if (on === active) return;
      active = on;
      cancelAnimationFrame(raf);
      if (on) { resize(); last = 0; raf = requestAnimationFrame(frame); }
      else ctx.clearRect(0, 0, canvas.width, canvas.height);
    },
    // For checks: how many cells are lit right now.
    _litCount() {
      const t = (performance.now() - start) / 1000;
      return cells.filter((c) => glow(c, t) >= 0.05).length;
    },
  };
})();
