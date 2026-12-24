// The liquid metal itself, shared by the orb (orb3d.js) and the droplets around it (drops.js).
import * as THREE from "/ui/vendor/three.module.min.js";
import { RoomEnvironment } from "/ui/vendor/RoomEnvironment.js";

// A scene with the light the metal reflects: a soft room, and two lamps in the theme's colors.
export function metalRoom(renderer) {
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
  return { scene, softLight, deepLight };
}

// Chrome on a sphere that's bent in the vertex shader.
export function makeMetal() {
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
  return { material: metal, uniforms };
}
