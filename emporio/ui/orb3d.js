// The liquid metal orb: Emporio's face in 3D.
//
// A small chrome blob in the theme's color that slowly wobbles, with soft
// specks of light drifting around it. When Emporio talks it stretches taller
// and ripples run up through it, following the voice. orb.js keeps the state
// and voice energy; this file only draws. If WebGL is missing, orb.js keeps
// drawing the old 2D orb.
import * as THREE from "/ui/vendor/three.module.min.js";
import { RoomEnvironment } from "/ui/vendor/RoomEnvironment.js";

const Orb = window.Orb;
const wrap = document.querySelector(".orb-wrap");
const flat = document.getElementById("orb");

function start() {
  const canvas = document.createElement("canvas");
  canvas.id = "orb3d";
  canvas.setAttribute("aria-hidden", "true");
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  } catch (_) {
    return; // no WebGL: the 2D orb stays
  }
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.NoToneMapping;
  wrap.appendChild(canvas);
  flat.style.display = "none";
  Orb.use3d = true;

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentRotation.set(0.9, 0.5, 0);
  scene.add(new THREE.AmbientLight(0xffffff, 0.25));
  const key = new THREE.DirectionalLight(0xffffff, 1.2);
  key.position.set(-2, 3, 4);
  scene.add(key);
  const softLight = new THREE.PointLight(0xffffff, 30, 0, 2);
  softLight.position.set(-2, 2, 3);
  scene.add(softLight);
  const deepLight = new THREE.PointLight(0xffffff, 25, 0, 2);
  deepLight.position.set(2, -2.5, 2);
  scene.add(deepLight);

  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
  camera.position.set(0, 0, 6.1);

  // ---- the blob: a sphere bent in the vertex shader ----
  const uniforms = { uTime: { value: 0 }, uTalk: { value: 0 }, uWobble: { value: 1 } };
  const metal = new THREE.MeshPhysicalMaterial({
    color: 0xffffff, metalness: 1, roughness: 0.14,
    clearcoat: 1, clearcoatRoughness: 0.03, envMapIntensity: 1.1,
  });
  metal.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, uniforms);
    sh.vertexShader = sh.vertexShader
      .replace("#include <common>", `#include <common>
uniform float uTime; uniform float uTalk; uniform float uWobble;
// Smooth, slow waves (a few sines folded together) for the liquid wobble.
float wob(vec3 q) { return sin(q.x * 1.7 + sin(q.y * 2.3)) * cos(q.y * 1.9 + sin(q.z * 1.3)) * sin(q.z * 2.1 + cos(q.x * 1.1)); }
vec3 blob(vec3 p) {
  vec3 n = normalize(p);
  vec3 drift = vec3(sin(uTime * 0.35), cos(uTime * 0.3), sin(uTime * 0.22)) * 0.8;
  float k = 1.0 + uWobble * 0.06 * wob(n * 1.5 + drift);
  k += uTalk * (0.035 * sin(n.y * 4.0 - uTime * 6.0) * (1.0 - abs(n.y)) + 0.02 * wob(n * 2.0 + drift * 1.7));
  return n * k * vec3(1.0 - 0.09 * uTalk, 1.0 + 0.22 * uTalk, 1.0 - 0.09 * uTalk);
}`)
      .replace("#include <beginnormal_vertex>", `
vec3 bn = normalize(position);
vec3 bt = normalize(abs(bn.y) < 0.99 ? cross(bn, vec3(0.0, 1.0, 0.0)) : cross(bn, vec3(1.0, 0.0, 0.0)));
vec3 bb = cross(bn, bt);
vec3 bp = blob(bn);
vec3 objectNormal = normalize(cross(blob(bn + bt * 0.01) - bp, blob(bn + bb * 0.01) - bp));
if (dot(objectNormal, bn) < 0.0) objectNormal = -objectNormal;
#ifdef USE_TANGENT
vec3 objectTangent = bt;
#endif`)
      .replace("#include <begin_vertex>", "vec3 transformed = bp;");
  };
  const blob = new THREE.Mesh(new THREE.IcosahedronGeometry(1, 48), metal);
  blob.scale.setScalar(0.5);
  scene.add(blob);

  // ---- floating light dust around it ----
  const N = 70;
  const dust = new Float32Array(N * 4), sizes = new Float32Array(N), tints = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    dust.set([Math.random() * Math.PI * 2, 0.55 + Math.pow(Math.random(), 0.8) * 0.95, (Math.random() - 0.5) * 0.7, Math.random() < 0.5 ? -1 : 1], i * 4);
    sizes[i] = 2 + Math.pow(Math.random(), 2) * 16;
    tints[i] = Math.random();
  }
  const dustGeo = new THREE.BufferGeometry();
  dustGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(N * 3), 3));
  dustGeo.setAttribute("size", new THREE.BufferAttribute(sizes, 1));
  dustGeo.setAttribute("tint", new THREE.BufferAttribute(tints, 1));
  const dustMat = new THREE.ShaderMaterial({
    uniforms: { uA: { value: new THREE.Color() }, uS: { value: new THREE.Color() }, uC: { value: new THREE.Color() },
      uPx: { value: 1 }, uTime: { value: 0 }, uAlpha: { value: 1 } },
    vertexShader: `attribute float size; attribute float tint; uniform float uPx; uniform float uTime;
      varying float vTint; varying float vBlur; varying float vTw;
      void main() { vTint = tint; vBlur = step(9.0, size); vTw = 0.6 + 0.4 * sin(uTime * 1.5 + tint * 40.0);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_PointSize = size * (vBlur > 0.5 ? 1.6 : 1.2) * uPx * 2.0; }`,
    fragmentShader: `uniform vec3 uA; uniform vec3 uS; uniform vec3 uC; uniform float uAlpha;
      varying float vTint; varying float vBlur; varying float vTw;
      void main() { float d = length(gl_PointCoord - 0.5) * 2.0; if (d > 1.0) discard;
        float f = exp(-d * d * 4.0);
        vec3 c = vTint < 0.5 ? uA : vTint < 0.75 ? uS : uC;
        gl_FragColor = vec4(c, f * (vBlur > 0.5 ? 0.22 : 0.85) * vTw * uAlpha); }`,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  });
  const points = new THREE.Points(dustGeo, dustMat);
  scene.add(points);

  // ---- colors follow the theme ----
  const readVar = (name, fb) => {
    const p = getComputedStyle(document.documentElement).getPropertyValue(name).split(",").map(parseFloat);
    return p.length === 3 && p.every((x) => !isNaN(x)) ? p : fb;
  };
  const toColor = (c) => new THREE.Color(c[0] / 255, c[1] / 255, c[2] / 255);
  let colors = {};
  function recolor() {
    const t = Orb.tint;
    if (t) { colors = { a: toColor(t.a), s: toColor(t.s), d: toColor(t.d), c: toColor(t.c) }; return; }
    colors = {
      a: toColor(readVar("--accent-rgb", [216, 185, 122])),
      s: toColor(readVar("--soft-rgb", [241, 223, 180])),
      d: toColor(readVar("--glow-rgb", [120, 90, 50])),
      c: toColor(readVar("--core-rgb", [255, 247, 226])),
    };
  }
  recolor();
  const flatRefresh = Orb.refreshPalette;
  Orb.refreshPalette = function () { flatRefresh.call(Orb); recolor(); };
  const GREY = new THREE.Color(0.55, 0.55, 0.56);

  // ---- size: follows the canvas's own box (the Music theme moves and resizes it) ----
  let px = 1;
  function resize() {
    const r = canvas.getBoundingClientRect();
    const w = Math.max(1, r.width), h = Math.max(1, r.height);
    px = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(px);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.zoom = Math.min(1, w / h); // a tall box keeps the orb the same width
    camera.updateProjectionMatrix();
    dustMat.uniforms.uPx.value = px * Math.min(w, h) / 900;
    renderer.render(scene, camera); // resizing empties the canvas: fill it at once, so the orb never blinks
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  // ---- animation ----
  let talk = 0, spin = 0, phase = 0, swell = 1, last = performance.now();
  const pos = dustGeo.attributes.position;
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const st = Orb.state, e = Orb.energy || 0, muted = st === "muted";
    const speaking = st === "speaking";
    // The stretch follows the voice: quick to rise, softer to settle.
    const want = speaking ? Math.min(1, Math.max(0, (e - 0.25) * 2.2)) : 0;
    talk += (want - talk) * (want > talk ? 0.4 : 0.12);
    const speed = reduced ? 0 : { thinking: 3, hearing: 1.6, speaking: 1.4, muted: 0.3 }[st] ?? 1;
    phase += dt * speed;
    spin += dt * speed * 0.25;

    uniforms.uTime.value = phase;
    uniforms.uTalk.value = talk;
    uniforms.uWobble.value = muted ? 0.4 : 1;
    const grow = st === "hearing" ? 1.06 : st === "listening" ? 1.02 : 1;
    swell += (grow - swell) * 0.08;
    blob.scale.setScalar(0.5 * swell);
    blob.rotation.y = spin * 0.6;

    metal.color.copy(muted ? GREY : colors.a);
    softLight.color.copy(muted ? GREY : colors.s);
    deepLight.color.copy(muted ? GREY : colors.d);
    dustMat.uniforms.uA.value.copy(colors.a);
    dustMat.uniforms.uS.value.copy(colors.s);
    dustMat.uniforms.uC.value.copy(colors.c);
    dustMat.uniforms.uTime.value = phase;
    dustMat.uniforms.uAlpha.value = muted ? 0.25 : 0.7 + Math.min(e, 1) * 0.5;

    for (let i = 0; i < N; i++) {
      const ang = dust[i * 4] + spin * dust[i * 4 + 3], rad = dust[i * 4 + 1] * (1 + talk * 0.12), yk = dust[i * 4 + 2];
      pos.setXYZ(i, Math.cos(ang) * rad, Math.sin(ang) * rad * 0.55 + yk * rad * 0.6, Math.sin(ang) * rad * 0.5);
    }
    pos.needsUpdate = true;

    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

if (Orb && wrap && flat) {
  try { start(); } catch (err) {
    console.warn("3D orb off:", err);
    const c = document.getElementById("orb3d");
    if (c) c.remove();
    flat.style.display = "";
    Orb.use3d = false;
  }
}
