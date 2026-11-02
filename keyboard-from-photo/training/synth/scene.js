// A synthetic photo of a keyboard, taken the way a phone takes one (look v2, 2026-10-31): the board's
// GLB (describe.py) on a desk or in front of a background photo, lit by a room panorama and one hard
// light with its shadow, with contact shadows under it, sometimes with things on the desk that hide
// part of it. Its caps and case get the surface of real plastic or metal (surfaces.js). The camera
// frames it as people do (the board filling most of the photo, in the photo shapes the gold set and
// phones have), from above, at an angle, low or side-on, and the photo then goes through a phone's
// lens, sensor and processing (phone-camera.js) and the reader's letterbox: a square photo with the
// grey bars the reader pads a photo with.
// The mask is drawn exactly: the keyboard's visible pixels (what stands in front of it hides it), warped
// by the same lens. Every choice comes from the scene's seed (board seed and view number), in three
// separate streams (scene, camera, effects), so a scene redraws the same.
// A board may instead be a downloaded model (`mesh`: a branded keyboard from Sketchfab, scaled to
// `widthM`); it has no corners, as which side is its back is not known.
// A board with `purpose: "keys"` (the second pass's photos, docs/pass-two-renders.md) is framed for
// reading its keys: mostly cropped round it, from above or at an angle (never low), every corner in the
// photo; the effects measured in pixels grow with the photo's size; and every key's cap top (`keyTops`)
// is projected into the photo with how much of it is visible (an ID pass over what can hide it).
// A board with `finder: true` (the key finder's boards, describe.py from seed 600000) also gets, from a fourth
// stream of its own so the other three draw as they did: whole phone photos with the board small in them, things
// lying on the keys (a hand, a phone, a notebook), and glossy caps under a hard light (glare).
// scene-v1.js is the look before this one, unchanged.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { createCamera } from "./phone-camera.js";
import { createSurfaces } from "./surfaces.js";

// mulberry32: a small seeded generator.
function random(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const pick = (r, list) => list[Math.floor(r() * list.length)];
const between = (r, lo, hi) => lo + (hi - lo) * r();
const gauss = (r) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
// One of [value, weight] pairs; a value may be a function, called only when chosen.
const weighted = (r, pairs) => {
  let x = r() * pairs.reduce((s, [, w]) => s + w, 0);
  const [v] = pairs.find(([, w]) => (x -= w) < 0) ?? pairs.at(-1);
  return typeof v === "function" ? v() : v;
};
const round = (v, d = 3) => +v.toFixed(d);

// A whole phone photo's shape (width / height). Cropped photos take the board's shape (see the camera).
const PHONE_ASPECTS = [[1, 4], [4 / 3, 40], [16 / 9, 22], [3 / 4, 25], [9 / 16, 9]];
// How the noise's size grows with a key photo's size: sigma x (size / 512)^NOISE_GROWTH (0.5: white noise
// averaged over 4x fewer pixels per output pixel at twice the size, after the phone's denoising). To be
// fitted against gold at its own resolution (docs/pass-two-renders.md, run 2).
const NOISE_GROWTH = 0.5;

export async function createScenes(canvas, scenery) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;             // the phone's curve is drawn in phone-camera.js
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const lens = createCamera(renderer), surfaces = createSurfaces();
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

  // The soft dark patch a board leaves on the desk where light from the room cannot reach under it.
  const contact = (() => {
    const c = new OffscreenCanvas(128, 128), g = c.getContext("2d");
    g.fillStyle = "#000"; g.fillRect(0, 0, 128, 128);
    g.filter = "blur(9px)"; g.fillStyle = "#fff"; g.fillRect(18, 18, 92, 92);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.NoColorSpace;
    return t;
  })();

  async function draw(board, view, size) {
    const keys = board.purpose === "keys";
    const base = board.seed * 7919 + view * 104729 + 17;
    const r = random(base), rc = random(base ^ 0x5bd1e995), rf = random(base ^ 0x27d4eb2f), rx = random(base ^ 0x68e31da4);
    const finder = keys && !!board.finder;
    const scene = new THREE.Scene();
    const { panorama, env } = await room(pick(r, scenery.rooms));
    scene.environment = env;
    scene.environmentIntensity = between(r, 0.35, 1.4);
    scene.environmentRotation.y = between(r, 0, Math.PI * 2);

    const keyboard = (await gltf.loadAsync(board.mesh ?? board.glb ?? `/training/data/synth/glb/${board.seed}.glb`)).scene;
    if (board.mesh) {                                     // its own units: scaled to a real board's width
      const span = new THREE.Box3().setFromObject(keyboard).getSize(new THREE.Vector3());
      keyboard.scale.setScalar(board.widthM / Math.max(span.x, span.z));
      keyboard.updateMatrixWorld(true);
    }
    keyboard.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
    const surface = board.mesh ? null : surfaces.dress(keyboard, board, r);
    const yaw = weighted(r, [[() => between(r, -0.06, 0.06), 55], [() => between(r, -0.3, 0.3), 25], [() => between(r, -Math.PI, Math.PI), 20]]);
    const holder = new THREE.Group();
    const box = new THREE.Box3().setFromObject(keyboard), centre = box.getCenter(new THREE.Vector3());
    keyboard.position.set(-centre.x, -box.min.y, -centre.z);   // the board's middle on the desk at the origin
    holder.add(keyboard);
    holder.rotation.y = yaw;
    scene.add(holder);
    holder.updateMatrixWorld(true);
    const extent = box.getSize(new THREE.Vector3()), radius = 0.5 * Math.hypot(extent.x, extent.z);

    // The desk: a table surface, a plain one (white paper, a grey desk, a dark mat, a coloured sheet, as
    // in many gold photos), or a background photo with only the shadows drawn over it.
    const ground = weighted(r, [["table", 45], ["plain", 27], ["photo", 28]]), onDesk = ground !== "photo";
    const desk = new THREE.Mesh(new THREE.PlaneGeometry(12, 12), null);
    desk.rotation.x = -Math.PI / 2;
    desk.receiveShadow = true;
    if (ground === "table") {
      const top = (await texture(pick(r, scenery.tables))).clone();
      top.wrapS = top.wrapT = THREE.RepeatWrapping;
      top.repeat.set(12 / between(r, 0.4, 1.4), 12 / between(r, 0.4, 1.4));
      top.rotation = between(r, 0, Math.PI);
      top.needsUpdate = true;
      desk.material = new THREE.MeshStandardMaterial({ map: top, roughness: between(r, 0.35, 0.95), color: new THREE.Color().setHSL(0, 0, between(r, 0.6, 1)) });
    } else if (ground === "plain") {
      const colour = weighted(r, [[() => new THREE.Color().setHSL(between(r, 0.05, 0.15), between(r, 0, 0.15), between(r, 0.82, 0.97)), 45],
        [() => new THREE.Color().setHSL(r(), between(r, 0, 0.06), between(r, 0.45, 0.82)), 22], [() => new THREE.Color().setHSL(r(), between(r, 0, 0.08), between(r, 0.03, 0.2)), 15],
        [() => new THREE.Color().setHSL(between(r, 0.06, 0.12), between(r, 0.2, 0.45), between(r, 0.4, 0.75)), 9], [() => new THREE.Color().setHSL(r(), between(r, 0.4, 0.85), between(r, 0.35, 0.6)), 9]]);
      desk.material = new THREE.MeshStandardMaterial({ color: colour.convertSRGBToLinear(), roughness: between(r, 0.5, 0.95), normalMap: surfaces.plain(between(r, 30, 120)) });
      desk.material.normalScale.setScalar(between(r, 0, 0.2));
    } else {
      desk.material = new THREE.ShadowMaterial({ opacity: between(r, 0.15, 0.5) });
      scene.background = await texture(pick(r, scenery.backgrounds));
    }
    if (onDesk) {
      scene.background = r() < 0.5 ? panorama : new THREE.Color().setHSL(r(), between(r, 0, 0.12), between(r, 0.05, 0.6));
      scene.backgroundRotation.y = scene.environmentRotation.y;
    }
    scene.add(desk);
    let under = null;
    if (!board.mesh && !board.split) {                    // a split board's halves leave no patch between them
      under = new THREE.Mesh(new THREE.PlaneGeometry(extent.x * 128 / 92, extent.z * 128 / 92),
        new THREE.MeshBasicMaterial({ color: 0x000000, alphaMap: contact, transparent: true, opacity: between(r, 0.2, 0.65), depthWrite: false }));
      under.rotation.x = -Math.PI / 2;
      under.position.y = 0.0004;
      holder.add(under);
    }

    // The cable most boards have: from the back edge across the desk and out of the photo, straight-ish
    // or coiled. Not the keyboard: the mask leaves it out, as gold's masks do.
    let cable = null;
    if (!board.mesh && r() < 0.55) {
      const thick = between(r, 0.0015, 0.0028), start = new THREE.Vector3(between(r, -0.35, 0.35) * extent.x, thick, -extent.z / 2);
      const points = [new THREE.Vector3(start.x, extent.y * between(r, 0.2, 0.6), -extent.z / 2 + 0.004), start.clone()];
      let heading = Math.PI + gauss(r) * 0.3, at = start.clone();
      const coiled = r() < 0.2;
      for (let i = 0; i < 9; i++) {
        heading += gauss(r) * (coiled ? 1.2 : 0.45);
        const step = between(r, 0.05, 0.16);
        at = at.clone().add(new THREE.Vector3(Math.sin(heading) * step, 0, Math.cos(heading) * step));
        at.z = Math.min(at.z, -extent.z / 2 - 0.01);       // stays behind the board
        points.push(at);
      }
      const path = new THREE.CatmullRomCurve3(points);
      cable = new THREE.Mesh(new THREE.TubeGeometry(path, 240, thick, 8), new THREE.MeshStandardMaterial({
        color: weighted(r, [[() => new THREE.Color().setHSL(0, 0, between(r, 0.02, 0.08)), 60], [() => new THREE.Color().setHSL(between(r, 0.08, 0.14), between(r, 0, 0.2), between(r, 0.55, 0.9)), 30], [() => new THREE.Color().setHSL(r(), between(r, 0.4, 0.8), 0.45), 10]]),
        roughness: between(r, 0.35, 0.8) }));
      cable.castShadow = cable.receiveShadow = true;
      holder.add(cable);
    }

    const sun = new THREE.DirectionalLight(new THREE.Color().setHSL(between(r, 0.05, 0.6), between(r, 0, 0.25), 1), between(r, 0.3, 3));
    const up = between(r, 0.5, 1.4), turn = between(r, 0, Math.PI * 2);
    sun.position.set(Math.cos(turn) * Math.cos(up), Math.sin(up), Math.sin(turn) * Math.cos(up)).multiplyScalar(2);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -0.5, right: 0.5, top: 0.5, bottom: -0.5, near: 0.1, far: 5 });
    sun.shadow.radius = between(r, 1, 6);
    sun.shadow.bias = -0.0005;
    scene.add(sun, sun.target);
    if (surface && finder && rx() < 0.25) {               // glare: glossy caps under a hard light
      const shine = between(rx, 0.04, 0.2);
      keyboard.traverse((o) => { if (o.isMesh && o.material?.name === "keys") { o.material.roughness = shine; o.material.needsUpdate = true; } });
      surface.capRough = round(shine, 2);
      sun.intensity = between(rx, 2.5, 5);
    }

    // Things on the desk: mugs, phones, notebooks, a hand-sized lump; some in front of the board.
    const things = [];
    const count = r() < 0.35 ? 1 + Math.floor(r() * 3) : 0;
    for (let i = 0; i < count; i++) {
      const kind = pick(r, ["mug", "slab", "lump"]);
      const geometry = kind === "mug" ? new THREE.CylinderGeometry(0.04, 0.04, 0.09, 32) : kind === "slab" ? new THREE.BoxGeometry(between(r, 0.07, 0.25), between(r, 0.005, 0.02), between(r, 0.12, 0.3)) : new THREE.SphereGeometry(between(r, 0.03, 0.06), 24, 16);
      const thing = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(r(), between(r, 0, 0.7), between(r, 0.1, 0.85)), roughness: between(r, 0.2, 0.9) }));
      const angle = between(r, 0, Math.PI * 2);
      let away = radius * between(r, 0.6, 1.3);
      geometry.computeBoundingBox();
      // Never through the board: a lump (a hand) may lie on it, anything else is moved out past its edge.
      const half = geometry.boundingBox.getSize(new THREE.Vector3()).multiplyScalar(0.5), reach = Math.max(half.x, half.z);
      const inside = (d) => {
        const x = Math.cos(angle) * d, z = Math.sin(angle) * d * 0.5;
        const lx = x * Math.cos(yaw) - z * Math.sin(yaw), lz = x * Math.sin(yaw) + z * Math.cos(yaw);
        return Math.abs(lx) < extent.x / 2 + reach && Math.abs(lz) < extent.z / 2 + reach;
      };
      const onTop = kind === "lump" && r() < 0.5;
      if (!onTop) while (inside(away)) away *= 1.1;
      thing.position.set(Math.cos(angle) * away, -geometry.boundingBox.min.y + (onTop ? extent.y : 0), Math.sin(angle) * away * 0.5);
      thing.rotation.y = between(r, 0, Math.PI);
      thing.castShadow = thing.receiveShadow = true;
      scene.add(thing);
      things.push(thing);
    }
    if (finder && rx() < 0.4) {                           // things lying on the keys: a hand, a phone or a notebook, a mug
      for (let i = 0, n = 1 + Math.floor(rx() * 3); i < n; i++) {
        const kind = pick(rx, ["lump", "lump", "slab", "slab", "mug"]);
        const geometry = kind === "mug" ? new THREE.CylinderGeometry(0.04, 0.04, 0.09, 32) : kind === "slab" ? new THREE.BoxGeometry(between(rx, 0.06, 0.2), between(rx, 0.004, 0.015), between(rx, 0.1, 0.22)) : new THREE.SphereGeometry(between(rx, 0.03, 0.06), 24, 16);
        const thing = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(rx(), between(rx, 0, 0.6), between(rx, 0.1, 0.85)), roughness: between(rx, 0.2, 0.9) }));
        geometry.computeBoundingBox();
        // on the board, in its own frame (the holder turns with it), resting on the caps; partly over an edge at times
        thing.position.set(between(rx, -0.6, 0.6) * extent.x, extent.y - geometry.boundingBox.min.y, between(rx, -0.6, 0.6) * extent.z);
        thing.rotation.y = between(rx, 0, Math.PI);
        thing.castShadow = thing.receiveShadow = true;
        holder.add(thing);
        things.push(thing);
      }
    }

    // The camera: mostly from the typist's side; from above, at an angle, low, or side-on (cap profiles show).
    // Either a phone's whole photo (4:3 or 16:9, either way up), or a photo cropped round the board, as
    // most of the gold set's are: the board spans most of the width (median 92 %) and the photo's shape
    // follows the board's.
    let cropped = rc() < (keys ? 0.85 : 0.55);
    if (finder && rx() < 0.35) cropped = false;           // a whole phone photo, the board small in it
    let aspect = cropped ? 1 : weighted(rc, PHONE_ASPECTS);
    const longFov = rc() < 0.7 ? between(rc, 50, 72) : between(rc, 25, 50);
    const fov = cropped ? between(rc, 14, 45) : aspect >= 1 ? 2 * Math.atan(Math.tan((longFov * Math.PI) / 360) / aspect) * 180 / Math.PI : longFov;
    let elevation = keys ? weighted(rc, [[() => between(rc, 0.96, 1.52), 70], [() => between(rc, 0.52, 0.96), 30]])   // 55-87 deg, or 30-55
      : weighted(rc, [[() => between(rc, 1.3, 1.52), 30], [() => between(rc, 1.05, 1.3), 18], [() => between(rc, 0.55, 1.05), 28], [() => between(rc, 0.28, 0.55), 14], [() => between(rc, 0.1, 0.28), 10]]);
    if (finder && rx() < 0.15) elevation = between(rx, 0.35, 0.52);   // 20-30 deg: rows hide each other's fronts
    const azimuth = rc() < (elevation < 0.28 ? 0.5 : 0.85) ? between(rc, -0.6, 0.6) : between(rc, -Math.PI, Math.PI);
    const roll = between(rc, -1, 1) * (rc() < 0.5 ? 0.03 : 0.12);   // a phone held not quite level
    // How much of the frame the board takes: a whole photo by its larger side; a crop by its height, then its width.
    // (Photos for reading keys keep the whole board in the photo.)
    let fill = cropped ? between(rc, 0.55, 0.97) : weighted(rc, [[() => between(rc, 0.85, 1.0), 35], [() => between(rc, 0.65, 0.85), 40], [() => between(rc, 0.45, 0.65), 17], [() => between(rc, 1.0, 1.1), keys ? 0 : 8]]);
    if (finder && !cropped) fill = between(rx, 0.45, 0.9);
    const fillWidth = Math.min(keys ? 0.95 : 1.03, Math.max(0.75, 0.92 + gauss(rc) * 0.05));
    const camera = new THREE.PerspectiveCamera(fov, aspect, 0.02, 20);
    const target = new THREE.Vector3(0, extent.y * 0.4, 0);
    const toward = new THREE.Vector3(Math.cos(elevation) * Math.sin(azimuth), Math.sin(elevation), Math.cos(elevation) * Math.cos(azimuth));
    const local = [];                                     // the board's box corners, to frame it by
    for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) local.push(new THREE.Vector3(x, y, z));
    const spans = () => {
      const p = local.map((v) => v.clone().applyMatrix4(keyboard.matrixWorld).project(camera));
      const xs = p.map((v) => v.x), ys = p.map((v) => v.y);
      return { x: (Math.max(...xs) - Math.min(...xs)) / 2, y: (Math.max(...ys) - Math.min(...ys)) / 2, cx: (Math.max(...xs) + Math.min(...xs)) / 2, cy: (Math.max(...ys) + Math.min(...ys)) / 2 };
    };
    let distance = radius / Math.tan((fov * Math.PI) / 360);
    const place = () => {
      camera.position.copy(target).addScaledVector(toward, distance);
      camera.up.set(0, 1, 0);
      camera.lookAt(target);
      camera.rotateZ(roll);
      camera.updateMatrixWorld(true);
    };
    for (let i = 0; i < 6; i++) {                         // the distance at which the board fills `fill` of the frame
      place();
      const s = spans();
      // a crop: its height by fill, unless that would make it wider than 3.4:1
      distance = Math.max(radius * 1.1, distance * (cropped ? Math.max(s.y / fill, s.x / (3.4 * fillWidth)) : Math.max(s.x, s.y) / fill));
    }
    if (cropped) {                                        // the crop's width: the board's span over fillWidth
      place();
      aspect = Math.min(3.4, Math.max(0.75, spans().x / fillWidth));
      camera.aspect = aspect;
      camera.updateProjectionMatrix();
    }
    const W = aspect >= 1 ? size : Math.round(size * aspect), H = aspect >= 1 ? Math.round(size / aspect) : size;
    place();
    // A crop, not a turn: the board moved off centre within the room the frame leaves (a shifted lens).
    const s = spans(), e = camera.projectionMatrix.elements;
    const to = [between(rc, -0.7, 0.7) * Math.max(0, 1 - s.x), between(rc, -0.7, 0.7) * Math.max(0, 1 - s.y)];
    e[8] += s.cx - to[0];
    e[9] += s.cy - to[1];
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
    const focusAt = -target.clone().applyMatrix4(camera.matrixWorldInverse).z;

    // What the phone does (phone-camera.js), all from the effects stream: lens, hand, sensor, processing.
    const iso = weighted(rf, [[() => 2 ** between(rf, 5.6, 7.6), 60], [() => 2 ** between(rf, 7.6, 9.6), 30], [() => 2 ** between(rf, 9.6, 11.6), 10]]);
    const denoise = between(rf, 0.25, 0.9);               // how much noise the phone's denoiser leaves
    const fx = {
      seed: (board.seed * 31 + view) % 9973,
      k1: rf() < 0.85 ? gauss(rf) * 0.015 : between(rf, 0.04, 0.12),    // corrected main lens, or an ultrawide's barrel
      k2: 0,
      fringe: between(rf, -0.004, 0.004),
      vignette: rf() < 0.3 ? 0 : between(rf, 0, 0.35),
      aperture: weighted(rf, [[() => between(rf, 0, 0.6), 55], [() => between(rf, 0.6, 2), 30], [() => between(rf, 2, 6), 12], [() => between(rf, 6, 12), 3]]),
      focus: focusAt * (1 + gauss(rf) * 0.06),
      motion: (() => { const len = rf() < 0.7 ? 0 : between(rf, 0.5, 2.5), a = between(rf, 0, Math.PI); return [len * Math.cos(a), len * Math.sin(a)]; })(),
      aoRadius: between(rf, 0.004, 0.012),
      aoStrength: between(rf, 0.4, 1.0),
      iso,
      shot: 0.00001 * (iso / 100) * denoise,
      read: (0.00005 * (iso / 100) * denoise) ** 2,
      chroma: between(rf, 0.4, 1.0),
      blotch: between(rf, 1.5, 3.5),
      contrast: between(rf, 1.0, 1.25),
      saturation: between(rf, 0.7, 0.95),
      sharpen: rf() < 0.3 ? 0 : between(rf, 0.15, 0.7),
      quality: rf() < 0.2 ? between(rf, 0.6, 0.82) : between(rf, 0.82, 0.97),
    };
    fx.k2 = fx.k1 * between(rf, -0.3, 0.3);
    if (keys) {                                           // tuned at 512 px: a larger photo is less shrunk from the phone's
      const grow = size / 512;                            // blur and blotches in pixels grow with it, noise less (from fewer pixels averaged)
      Object.assign(fx, { aperture: fx.aperture * grow, motion: fx.motion.map((m) => m * grow), blotch: fx.blotch * grow,
        shot: fx.shot * grow ** (2 * NOISE_GROWTH), read: fx.read * grow ** (2 * NOISE_GROWTH) });
    }
    const bias = Math.max(-1, Math.min(0.8, gauss(rf) * 0.4));   // the scene fooling auto exposure, or the user's tap
    const awb = between(rf, 0.7, 1.0), warmth = gauss(rf) * 0.02 - 0.01, tint = gauss(rf) * 0.012;
    // Auto exposure (centre-weighted log average to a mid grey) and white balance (part of the cast removed).
    const expose = (cells) => {
      let logSum = 0, weightSum = 0;
      const mean = [0, 0, 0];
      for (let j = 0; j < 16; j++) for (let i = 0; i < 16; i++) {
        const k = (j * 16 + i) * 4, [cr, cg, cb] = [cells[k], cells[k + 1], cells[k + 2]];
        const w = Math.exp(-(((i + 0.5) / 16 - 0.5) ** 2 + ((j + 0.5) / 16 - 0.5) ** 2) / 0.12);
        logSum += w * Math.log(0.2126 * cr + 0.7152 * cg + 0.0722 * cb + 1e-4);
        weightSum += w;
        mean[0] += w * cr; mean[1] += w * cg; mean[2] += w * cb;
      }
      const exposure = (0.22 * 2 ** bias) / Math.exp(logSum / weightSum);
      const grey = (mean[0] + mean[1] + mean[2]) / 3;
      const gain = mean.map((m) => Math.min(1.4, Math.max(0.7, (grey / Math.max(m, 1e-6)) ** awb)));
      const balance = [gain[0] * (1 + warmth), gain[1] * (1 + tint), gain[2] * (1 - warmth)];
      return { exposure, balance };
    };

    // The mask: the keyboard white, what stands in front of it black, nothing else drawn.
    const white = new THREE.MeshBasicMaterial({ color: 0xffffff }), black = new THREE.MeshBasicMaterial({ color: 0x000000 });
    const maskScene = () => {
      const saved = { background: scene.background, environment: scene.environment };
      Object.assign(scene, { background: new THREE.Color(0x000000), environment: null });
      desk.visible = false;
      if (under) under.visible = false;
      const materials = new Map();
      keyboard.traverse((o) => { if (o.isMesh) { materials.set(o, o.material); o.material = white; } });
      for (const t of cable ? [...things, cable] : things) { materials.set(t, t.material); t.material = black; }
      renderer.shadowMap.enabled = false;
      renderer.render(scene, camera);
      renderer.shadowMap.enabled = true;
      for (const [o, m] of materials) o.material = m;
      Object.assign(scene, saved);
      desk.visible = true;
      if (under) under.visible = true;
    };

    renderer.setSize(size, size, false);
    const shot = lens.photograph({ scene, camera, maskScene, size, W, H, fx, expose });
    const jpg = canvas.toDataURL("image/jpeg", fx.quality).split(",")[1];
    const mask = new ImageData(size, size);
    let area = 0;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const v = shot.pixels[((size - 1 - y) * size + x) * 4] > 127 ? 255 : 0;
      area += v ? 1 : 0;
      mask.data.set([v, v, v, 255], (y * size + x) * 4);
    }
    const mc = new OffscreenCanvas(size, size); mc.getContext("2d").putImageData(mask, 0, 0);
    const png = await new Promise((ok) => mc.convertToBlob({ type: "image/png" }).then((b) => b.arrayBuffer()).then((a) => { let s = ""; const u = new Uint8Array(a); for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000)); ok(btoa(s)); }));

    // The case top's corners in the photo, as shares of the square's width and height (as gold's
    // `corners` are of a letterboxed photo): projected, through the lens, into the letterbox.
    const corners = (board.cornersGl ?? []).map(([x, y, z]) => {
      const p = new THREE.Vector3(x, y, z).applyMatrix4(keyboard.matrixWorld).project(camera);
      const [u, v] = lens.unwarp([0.5 + 0.5 * p.x, 0.5 + 0.5 * p.y], fx, W / H);
      return [round((shot.frame.ox + u * W) / size, 5), round((shot.frame.oy + (1 - v) * H) / size, 5)];
    });
    const keyTops = keys ? seenKeys(board.keyTops ?? [], keyboard, scene, camera, fx, W, H, size, shot.frame) : null;
    for (const t of things) { t.geometry.dispose(); t.material.dispose(); }
    desk.geometry.dispose(); desk.material.dispose();
    for (const o of [under, cable]) if (o) { o.geometry.dispose(); o.material.normalMap?.dispose(); o.material.dispose(); }
    desk.material.normalMap?.dispose();
    white.dispose(); black.dispose();
    sun.shadow.map?.dispose();
    keyboard.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); for (const m of [o.material].flat()) { m.map?.dispose(); m.dispose(); } } });
    return { jpg, png, meta: { look: "v2", area: area / (size * size), corners,
      camera: { fov: round(fov, 2), elevationDeg: round(elevation * 180 / Math.PI, 1), azimuthDeg: round(azimuth * 180 / Math.PI, 1), yawDeg: round(yaw * 180 / Math.PI, 1), aspect: round(aspect), fill: round(fill), cropped },
      ground, cable: !!cable, things: things.length, quality: round(fx.quality, 2), surface,
      ...(keys ? { purpose: "keys", keys: keyTops, frame: [shot.frame.ox, shot.frame.oy, W, H],
        matrices: { model: keyboard.matrixWorld.elements.map((v) => round(v, 6)), view: camera.matrixWorldInverse.elements.map((v) => round(v, 6)),
          projection: camera.projectionMatrix.elements.map((v) => round(v, 6)), k: [round(fx.k1, 5), round(fx.k2, 5)] } } : {}),
      effects: { k1: round(fx.k1, 4), fringe: round(fx.fringe, 4), vignette: round(fx.vignette), aperturePx: round(fx.aperture, 2), motionPx: round(Math.hypot(...fx.motion), 2),
        ao: [round(fx.aoRadius, 4), round(fx.aoStrength, 2)], iso: Math.round(iso), denoise: round(denoise, 2), sharpen: round(fx.sharpen, 2),
        exposure: round(shot.exposure, 3), evBias: round(bias, 2), balance: shot.balance.map((b) => round(b)), contrast: round(fx.contrast), saturation: round(fx.saturation) } } };
  }
  // Each key's cap top in the photo, as shares of the square (back-left, back-right, front-right,
  // front-left, through the lens like the corners), with how much of it shows: an ID pass draws the tops
  // (lifted half a millimetre) in their keys' numbers over the depth of everything but the keyboard
  // itself, so a mug, a cable, a hand or the photo's edge hides a key; the tops are drawn together, so
  // at an angle a cap top in front hides part of a pulled key's hole behind it. The pixels each key keeps
  // against its whole projected area. Also each top's width in photo pixels.
  const ID_SIZE = 512;
  const idMaterial = new THREE.ShaderMaterial({
    vertexShader: "attribute float key; varying float vKey; void main() { vKey = key; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    fragmentShader: "varying float vKey; void main() { float k = vKey + 1.0; gl_FragColor = vec4(mod(k, 256.0) / 255.0, floor(k / 256.0) / 255.0, 1.0, 1.0); }",
    side: THREE.DoubleSide,                              // the tops wind clockwise seen from above
  });
  const hidden = new THREE.MeshBasicMaterial({ color: 0x000000 });
  function seenKeys(tops, keyboard, scene, camera, fx, W, H, size, frame) {
    if (!tops.length) return [];
    const position = new Float32Array(tops.length * 18), key = new Float32Array(tops.length * 6);
    tops.forEach(([i, c], n) => {
      [0, 1, 2, 0, 2, 3].forEach((j, m) => { position.set([c[j][0], c[j][1] + 0.0005, c[j][2]], (n * 6 + m) * 3); key[n * 6 + m] = i; });
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(position, 3));
    geometry.setAttribute("key", new THREE.BufferAttribute(key, 1));
    const quads = new THREE.Mesh(geometry, idMaterial);
    quads.matrixAutoUpdate = false;
    quads.matrix.copy(keyboard.matrixWorld);
    quads.frustumCulled = false;
    const idScene = new THREE.Scene().add(quads);
    idScene.updateMatrixWorld(true);
    const iw = W >= H ? ID_SIZE : Math.round(ID_SIZE * W / H), ih = W >= H ? Math.round(ID_SIZE * H / W) : ID_SIZE;
    const target = new THREE.WebGLRenderTarget(iw, ih, { type: THREE.UnsignedByteType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    const saved = { background: scene.background, environment: scene.environment, override: scene.overrideMaterial, autoClear: renderer.autoClear };
    Object.assign(scene, { background: new THREE.Color(0x000000), environment: null, overrideMaterial: hidden });
    keyboard.visible = false;
    renderer.shadowMap.enabled = false;
    renderer.setRenderTarget(target);
    renderer.render(scene, camera);
    renderer.autoClear = false;
    renderer.render(idScene, camera);
    const pixels = new Uint8Array(iw * ih * 4);
    renderer.readRenderTargetPixels(target, 0, 0, iw, ih, pixels);
    renderer.setRenderTarget(null);
    renderer.autoClear = saved.autoClear;
    renderer.shadowMap.enabled = true;
    keyboard.visible = true;
    Object.assign(scene, { background: saved.background, environment: saved.environment, overrideMaterial: saved.override });
    target.dispose(); geometry.dispose();
    const counts = new Map();
    for (let p = 0; p < pixels.length; p += 4) if (pixels[p + 2] === 255 && (pixels[p] || pixels[p + 1])) {
      const k = pixels[p] + 256 * pixels[p + 1] - 1;
      counts.set(k, (counts.get(k) ?? 0) + 1);
    }
    return tops.map(([i, c]) => {
      const drawn = c.map(([x, y, z]) => new THREE.Vector3(x, y, z).applyMatrix4(keyboard.matrixWorld).project(camera));
      let area = 0;                                        // the whole top's area in the ID pass's pixels (off the photo too)
      drawn.forEach((a, j) => { const b = drawn[(j + 1) % 4]; area += (a.x * b.y - b.x * a.y) * (iw / 2) * (ih / 2); });
      const top = drawn.map((p) => {
        const [u, v] = lens.unwarp([0.5 + 0.5 * p.x, 0.5 + 0.5 * p.y], fx, W / H);
        return [round((frame.ox + u * W) / size, 5), round((frame.oy + (1 - v) * H) / size, 5)];
      });
      return { i, top, seen: round(Math.min(1, (counts.get(i) ?? 0) / Math.max(1, Math.abs(area / 2))), 3),
        px: round(Math.hypot(top[1][0] - top[0][0], top[1][1] - top[0][1]) * size, 1) };
    });
  }
  return { draw };
}
