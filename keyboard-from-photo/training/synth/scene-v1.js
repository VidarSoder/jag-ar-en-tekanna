// Look v1: the scene as drawn up to 2026-10-31, kept unchanged so the photos drawn with it redraw the
// same (make-synth.mjs --look v1) and as the A/B check's baseline. New photos use scene.js (look v2).
//
// A synthetic photo of a keyboard: the board's GLB (describe.py) on a desk or in front of a
// background photo, lit by a room panorama and one hard light with its shadow, seen by a phone-like
// camera from above, at an angle or low, sometimes with things on the desk that hide part of it.
// The mask is drawn exactly: the keyboard's visible pixels (what stands in front of it hides it).
// Every choice comes from the scene's seed (board seed and view number), so a scene redraws the same.
// A board may instead be a downloaded model (`mesh`: a branded keyboard from Sketchfab, scaled to
// `widthM`); it has no corners, as which side is its back is not known.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

// mulberry32: a small seeded generator.
function random(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const pick = (r, list) => list[Math.floor(r() * list.length)];
const between = (r, lo, hi) => lo + (hi - lo) * r();

export async function createScenes(canvas, scenery) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const textures = new THREE.TextureLoader();
  const load = (url) => new Promise((ok, fail) => textures.load(url, ok, undefined, fail));
  const cache = new Map();
  const texture = async (url, colour = true) => {
    if (!cache.has(url)) cache.set(url, load(url).then((t) => { if (colour) t.colorSpace = THREE.SRGBColorSpace; return t; }));
    return cache.get(url);
  };
  const rooms = new Map();
  const room = async (url) => {
    if (!rooms.has(url)) rooms.set(url, texture(url).then((t) => { t.mapping = THREE.EquirectangularReflectionMapping; return { panorama: t, env: pmrem.fromEquirectangular(t).texture }; }));
    return rooms.get(url);
  };
  const gltf = new GLTFLoader();

  async function draw(board, view, size) {
    const r = random(board.seed * 7919 + view * 104729 + 17);
    renderer.setSize(size, size, false);
    const scene = new THREE.Scene();
    const { panorama, env } = await room(pick(r, scenery.rooms));
    scene.environment = env;
    scene.environmentIntensity = between(r, 0.35, 1.4);
    scene.environmentRotation.y = between(r, 0, Math.PI * 2);
    renderer.toneMappingExposure = between(r, 0.65, 1.35);

    const keyboard = (await gltf.loadAsync(board.mesh ?? `/training/data/synth/glb/${board.seed}.glb`)).scene;
    if (board.mesh) {                                     // its own units: scaled to a real board's width
      const span = new THREE.Box3().setFromObject(keyboard).getSize(new THREE.Vector3());
      keyboard.scale.setScalar(board.widthM / Math.max(span.x, span.z));
      keyboard.updateMatrixWorld(true);
    }
    keyboard.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
    const yaw = r() < 0.8 ? between(r, -0.25, 0.25) : between(r, -Math.PI, Math.PI);
    const holder = new THREE.Group();
    const box = new THREE.Box3().setFromObject(keyboard), centre = box.getCenter(new THREE.Vector3());
    keyboard.position.set(-centre.x, -box.min.y, -centre.z);   // the board's middle on the desk at the origin
    holder.add(keyboard);
    holder.rotation.y = yaw;
    scene.add(holder);
    holder.updateMatrixWorld(true);
    const extent = box.getSize(new THREE.Vector3()), radius = 0.5 * Math.hypot(extent.x, extent.z);

    // The desk: a table surface, or a background photo with only the shadow drawn over it.
    const onDesk = r() < 0.7;
    const desk = new THREE.Mesh(new THREE.PlaneGeometry(6, 6), null);
    desk.rotation.x = -Math.PI / 2;
    desk.receiveShadow = true;
    if (onDesk) {
      const surface = (await texture(pick(r, scenery.tables))).clone();
      surface.wrapS = surface.wrapT = THREE.RepeatWrapping;
      surface.repeat.set(6 / between(r, 0.4, 1.4), 6 / between(r, 0.4, 1.4));
      surface.rotation = between(r, 0, Math.PI);
      surface.needsUpdate = true;
      desk.material = new THREE.MeshStandardMaterial({ map: surface, roughness: between(r, 0.35, 0.95), color: new THREE.Color().setHSL(0, 0, between(r, 0.6, 1)) });
      scene.background = r() < 0.5 ? panorama : new THREE.Color().setHSL(r(), between(r, 0, 0.2), between(r, 0.05, 0.6));
      scene.backgroundRotation.y = scene.environmentRotation.y;
    } else {
      desk.material = new THREE.ShadowMaterial({ opacity: between(r, 0.15, 0.5) });
      scene.background = await texture(pick(r, scenery.backgrounds));
    }
    scene.add(desk);

    const sun = new THREE.DirectionalLight(new THREE.Color().setHSL(between(r, 0.05, 0.6), between(r, 0, 0.25), 1), between(r, 0.3, 3));
    const up = between(r, 0.5, 1.4), round = between(r, 0, Math.PI * 2);
    sun.position.set(Math.cos(round) * Math.cos(up), Math.sin(up), Math.sin(round) * Math.cos(up)).multiplyScalar(2);
    sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    Object.assign(sun.shadow.camera, { left: -0.5, right: 0.5, top: 0.5, bottom: -0.5, near: 0.1, far: 5 });
    sun.shadow.radius = between(r, 1, 6);
    sun.shadow.bias = -0.0005;
    scene.add(sun, sun.target);

    // Things on the desk: mugs, phones, notebooks, a hand-sized lump; some in front of the board.
    const things = [];
    const count = r() < 0.35 ? 1 + Math.floor(r() * 3) : 0;
    for (let i = 0; i < count; i++) {
      const kind = pick(r, ["mug", "slab", "lump"]);
      const geometry = kind === "mug" ? new THREE.CylinderGeometry(0.04, 0.04, 0.09, 32) : kind === "slab" ? new THREE.BoxGeometry(between(r, 0.07, 0.25), between(r, 0.005, 0.02), between(r, 0.12, 0.3)) : new THREE.SphereGeometry(between(r, 0.03, 0.06), 24, 16);
      const thing = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(r(), between(r, 0, 0.7), between(r, 0.1, 0.85)), roughness: between(r, 0.2, 0.9) }));
      const angle = between(r, 0, Math.PI * 2), away = radius * between(r, 0.6, 1.3);
      geometry.computeBoundingBox();
      thing.position.set(Math.cos(angle) * away, -geometry.boundingBox.min.y + (kind === "lump" && r() < 0.5 ? extent.y : 0), Math.sin(angle) * away * 0.5);
      thing.rotation.y = between(r, 0, Math.PI);
      thing.castShadow = thing.receiveShadow = true;
      scene.add(thing);
      things.push(thing);
    }

    // The camera: mostly from the typist's side, from above, at an angle or low.
    const fov = between(r, 30, 68);
    const elevation = pick(r, [between(r, 1.05, 1.57), between(r, 1.05, 1.57), between(r, 0.55, 1.05), between(r, 0.55, 1.05), between(r, 0.25, 0.55)]);
    const azimuth = r() < 0.85 ? between(r, -0.6, 0.6) : between(r, -Math.PI, Math.PI);
    const fill = between(r, 0.62, 1.05);                   // how much of the frame the board's span takes
    const distance = radius / Math.tan((fov * Math.PI) / 360) / fill;
    const camera = new THREE.PerspectiveCamera(fov, 1, 0.02, 20);
    const target = new THREE.Vector3(between(r, -0.12, 0.12) * radius, extent.y * 0.4, between(r, -0.12, 0.12) * radius);
    camera.position.set(target.x + distance * Math.cos(elevation) * Math.sin(azimuth), target.y + distance * Math.sin(elevation), target.z + distance * Math.cos(elevation) * Math.cos(azimuth));
    camera.up.set(0, 1, 0);
    camera.lookAt(target);
    camera.rotateZ(between(r, -0.12, 0.12));               // a phone held not quite level
    camera.updateMatrixWorld(true);

    renderer.render(scene, camera);
    const quality = between(r, 0.6, 0.95);
    const jpg = canvas.toDataURL("image/jpeg", quality).split(",")[1];

    // The mask: the keyboard white, what stands in front of it black, nothing else drawn.
    const white = new THREE.MeshBasicMaterial({ color: 0xffffff }), black = new THREE.MeshBasicMaterial({ color: 0x000000 });
    const saved = { background: scene.background, environment: scene.environment, tone: renderer.toneMapping };
    scene.background = new THREE.Color(0x000000);
    scene.environment = null;
    renderer.toneMapping = THREE.NoToneMapping;
    desk.visible = false;
    const materials = new Map();
    keyboard.traverse((o) => { if (o.isMesh) { materials.set(o, o.material); o.material = white; } });
    for (const t of things) { materials.set(t, t.material); t.material = black; }
    renderer.shadowMap.enabled = false;
    renderer.render(scene, camera);
    const gl = renderer.getContext(), pixels = new Uint8Array(size * size * 4);
    gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    renderer.shadowMap.enabled = true;
    for (const [o, m] of materials) o.material = m;
    Object.assign(scene, { background: saved.background, environment: saved.environment });
    renderer.toneMapping = saved.tone;
    const mask = new ImageData(size, size);
    let area = 0;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const v = pixels[((size - 1 - y) * size + x) * 4] > 127 ? 255 : 0;
      area += v ? 1 : 0;
      mask.data.set([v, v, v, 255], (y * size + x) * 4);
    }
    const mc = new OffscreenCanvas(size, size); mc.getContext("2d").putImageData(mask, 0, 0);
    const png = await new Promise((ok) => mc.convertToBlob({ type: "image/png" }).then((b) => b.arrayBuffer()).then((a) => { let s = ""; const u = new Uint8Array(a); for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000)); ok(btoa(s)); }));

    // The case top's corners in the photo, as shares of its width and height (as gold's `corners`).
    const corners = (board.cornersGl ?? []).map(([x, y, z]) => {
      const p = new THREE.Vector3(x, y, z).applyMatrix4(keyboard.matrixWorld).project(camera);
      return [+(0.5 + 0.5 * p.x).toFixed(5), +(0.5 - 0.5 * p.y).toFixed(5)];
    });
    for (const t of things) { t.geometry.dispose(); t.material.dispose(); }
    desk.geometry.dispose(); desk.material.dispose();
    keyboard.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); for (const m of [o.material].flat()) { for (const k of ["map"]) m[k]?.dispose(); m.dispose(); } } });
    return { jpg, png, meta: { area: area / (size * size), corners, camera: { fov: +fov.toFixed(2), elevationDeg: +(elevation * 180 / Math.PI).toFixed(1), azimuthDeg: +(azimuth * 180 / Math.PI).toFixed(1), yawDeg: +(yaw * 180 / Math.PI).toFixed(1) }, onDesk, things: count, quality: +quality.toFixed(2) } };
  }
  return { draw };
}
