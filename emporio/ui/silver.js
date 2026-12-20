/* Silver theme: everything black with a still, silver galaxy behind the app.
 *
 * Faint stars, a soft grey haze and a small spiral galaxy in the top right,
 * all in greys. It is drawn once (and again when the window changes size),
 * so it costs nothing while it sits there.
 */
(function () {
  const canvas = document.getElementById("silver");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  let active = false;

  function draw() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = window.innerWidth, H = window.innerHeight;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
    let seed = 11;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const haze = (cx, cy, rx, ry, rot, a) => {
      ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot); ctx.scale(1, ry / rx);
      const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
      g.addColorStop(0, `rgba(210,214,222,${a})`);
      g.addColorStop(0.4, `rgba(150,154,164,${a * 0.35})`);
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, rx, 0, Math.PI * 2); ctx.fill(); ctx.restore();
    };
    const gx = W * 0.82, gy = H * 0.18, k = Math.min(W, H) / 900;
    haze(gx, gy, 350 * k, 80 * k, -0.35, 0.12);
    haze(gx, gy, 110 * k, 30 * k, -0.35, 0.2);
    haze(W * 0.15, H * 0.87, 310 * k, 75 * k, 0.4, 0.08);
    haze(W / 2, H * 0.48, 550 * k, 260 * k, 0, 0.04);
    // Two arms of tiny stars make the spiral.
    for (let i = 0; i < 1400; i++) {
      const arm = i % 2, t = rnd() * 4.2, r = (9 + t * 35 + rnd() * 13) * k, ang = t * 1.05 + arm * Math.PI;
      ctx.fillStyle = `rgba(230,233,238,${0.15 + rnd() * 0.35})`;
      ctx.fillRect(gx + Math.cos(ang) * r, gy + Math.sin(ang) * r * 0.28, 0.8, 0.8);
    }
    const stars = Math.round(W * H / 3200);
    for (let i = 0; i < stars; i++) {
      const big = rnd() > 0.97, a = 0.12 + Math.pow(rnd(), 3) * 0.8;
      ctx.fillStyle = `rgba(225,228,235,${a})`;
      ctx.fillRect(rnd() * W, rnd() * H, big ? 1.4 : 0.7, big ? 1.4 : 0.7);
    }
  }

  window.addEventListener("resize", () => { if (active) draw(); });
  window.Silver = {
    setActive(on) {
      if (on === active) return;
      active = on;
      if (on) draw(); else ctx.clearRect(0, 0, canvas.width, canvas.height);
    },
  };
})();
