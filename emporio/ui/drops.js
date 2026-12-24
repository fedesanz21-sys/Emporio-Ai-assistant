// The droplets: small drops of the orb's metal that hold a number or a button.
//
// Anything with the class "drop" gets one, in the theme's (or the cover's) color.
// One small WebGL canvas draws them one after another and each is copied into its
// own little canvas, so a droplet moves, fades and grows with its button.
// Without WebGL they are plain round shaded buttons (layout.css).
import * as THREE from "/ui/vendor/three.module.min.js";
import { makeMetal, metalRoom } from "/ui/metal.js";

const Orb = window.Orb;
const stage = document.getElementById("stage");
const FRAME_MS = 33;
const MARGIN = 1.14; // room around the drop for its wobble

// The little ones that float between the orb and the big drops, just for looks.
for (const [i, seed] of [2, 4, 8, 1, 6, 3].entries()) {
  const bead = document.createElement("span");
  bead.className = `bead bead-${i + 1} drop`;
  bead.dataset.seed = seed;
  bead.setAttribute("aria-hidden", "true");
  stage.prepend(bead);
}

function start() {
  const shared = document.createElement("canvas");
  const renderer = new THREE.WebGLRenderer({ canvas: shared, antialias: true, alpha: true, preserveDrawingBuffer: true, powerPreference: "low-power" });
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.setPixelRatio(1);
  renderer.setScissorTest(true);
  const { scene, softLight, deepLight } = metalRoom(renderer);
  const { material, uniforms } = makeMetal();
  material.roughness = 0.24; // a bit softer than the orb, so what's written on it is easy to read
  const blob = new THREE.Mesh(new THREE.IcosahedronGeometry(1, 24), material);
  blob.scale.setScalar(0.5);
  scene.add(blob);
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
  camera.position.set(0, 0, 6.1);
  camera.zoom = 1 / MARGIN / 0.3069; // the drop fills its canvas
  camera.updateProjectionMatrix();

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const drops = [];
  let side = 0;

  function fit(d) {
    const css = d.box.clientWidth * MARGIN;
    const px = Math.round(css * Math.min(window.devicePixelRatio || 1, 2));
    if (px === d.px) return;
    d.px = px;
    if (!px) return; // not on screen in this theme
    d.canvas.width = d.canvas.height = px;
    if (px > side) { side = px; renderer.setSize(side, side, false); }
    paint(d); // a new size empties the canvas: fill it at once, so it never blinks
  }
  const sizes = new ResizeObserver((list) => { for (const e of list) { const d = drops.find((x) => x.box === e.target); if (d) fit(d); } });

  document.querySelectorAll(".drop").forEach((box) => {
    const canvas = document.createElement("canvas");
    canvas.className = "metal";
    canvas.setAttribute("aria-hidden", "true");
    box.prepend(canvas);
    box.classList.add("live");
    const seed = Number(box.dataset.seed) || 1;
    drops.push({ box, canvas, ctx: canvas.getContext("2d"), px: 0, seed });
  });

  let time = 0;
  function paint(d) {
    const c = Orb.metal;
    if (!d.px || !c) return;
    material.color.copy(c.a);
    softLight.color.copy(c.s);
    deepLight.color.copy(c.d);
    uniforms.uTime.value = d.seed * 5 + time;
    uniforms.uWobble.value = 0.55;
    scene.environmentRotation.set(0.9, 0.5 + d.seed * 0.13, 0);
    blob.rotation.y = d.seed + time * 0.12;
    renderer.setViewport(0, 0, d.px, d.px);
    renderer.setScissor(0, 0, d.px, d.px);
    renderer.render(scene, camera);
    d.ctx.clearRect(0, 0, d.px, d.px);
    d.ctx.drawImage(shared, 0, side - d.px, d.px, d.px, 0, 0, d.px, d.px);
  }
  for (const d of drops) sizes.observe(d.box);

  let last = 0, worn = null;
  function frame(now) {
    requestAnimationFrame(frame);
    if (now - last < FRAME_MS) return;
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    if (reduced) { if (Orb.metal === worn) return; } else time += dt;
    worn = Orb.metal;
    for (const d of drops) paint(d);
  }
  requestAnimationFrame(frame);
}

try { start(); } catch (err) {
  console.warn("Droplets drawn flat:", err);
  document.querySelectorAll(".drop.live").forEach((b) => b.classList.remove("live"));
}
