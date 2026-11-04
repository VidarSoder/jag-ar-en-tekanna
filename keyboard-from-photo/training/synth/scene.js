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
// A board with `finder: 2` (from seed 620000) also gets, from a fifth stream: sun through blinds, coloured light, a dim
// room (a desk lamp, more noise), a phone's flash on glossy caps, hands resting on the keys, close-ups of part of the
// board, far shots and low angles. `scene2` in the photo's facts says which.
// A board with `finder: 3` (from seed 660000) is lit, from a sixth stream, the ways people photograph boards: a warm
// desk lamp, a gaming board's RGB backlight in a dark room (legends and plate glowing, one colour or a wave), a
// monitor's cool glow, night (a screen or a lamp, high ISO), sun through a window (a sharp patch, the frame's shadow),
// the flash, blinds, coloured or dim light as level 2, often shiny caps and at times a second light; `scene2.added`.
// A board with `finder: 4` (from seed 681000) keeps level 3's light but looks like a real desk (the owner, 2026-11-03,
// on level 3's sheets): always on a table or a plain surface (no pasted background photo, where boards floated), no
// capsule hands and no balls, and only what really lies about, in its own colours: a mug with a handle, a phone,
// a notebook; something lies on the keys in about one photo in eight, not two in five; close-ups keep keys in view.
// scene-v1.js is the look before this one, unchanged.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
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
    const finder = keys && !!board.finder, finder2 = keys && board.finder >= 2, ry = random(base ^ 0x1b873593);
    const finder4 = keys && board.finder >= 4;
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
    let ground = weighted(r, [["table", 45], ["plain", 27], ["photo", 28]]);
    if (finder4 && ground === "photo") ground = r() < 0.6 ? "table" : "plain";
    const onDesk = ground !== "photo";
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
    const finder3 = keys && board.finder >= 3, rz = random(base ^ 0x2545f491);
    const light = finder3 ? weighted(rz, [["room", 8], ["lamp", 14], ["rgb", 13], ["monitor", 12], ["night", 10], ["window", 13], ["flash", 12], ["blinds", 6], ["coloured", 6], ["dim", 6]])
      : finder2 ? weighted(ry, [["room", 34], ["blinds", 18], ["coloured", 16], ["dim", 15], ["flash", 17]]) : "room";
    const lights = [];
    if (light === "blinds") {                             // sun through blinds: stripes of hard light across the keys
      const c = new OffscreenCanvas(256, 256), g = c.getContext("2d"), period = between(ry, 14, 40), open = between(ry, 0.35, 0.7);
      g.fillStyle = "#000"; g.fillRect(0, 0, 256, 256);
      g.translate(128, 128); g.rotate(between(ry, 0, Math.PI)); g.fillStyle = "#fff";
      for (let y = -256; y < 256; y += period) g.fillRect(-256, y, 512, period * open);
      const stripes = new THREE.CanvasTexture(c);
      stripes.colorSpace = THREE.SRGBColorSpace;
      const spot = new THREE.SpotLight(sun.color.clone(), between(ry, 3, 6), 0, Math.min(1.3, Math.atan(radius * 5)), between(ry, 0.6, 0.95), 0);
      spot.position.copy(sun.position);
      spot.map = stripes;
      spot.castShadow = true;
      spot.shadow.mapSize.set(2048, 2048);
      spot.shadow.bias = -0.0005;
      scene.add(spot, spot.target);
      lights.push(spot);
      sun.intensity *= between(ry, 0.1, 0.35);
      scene.environmentIntensity *= between(ry, 0.35, 0.7);
    } else if (light === "coloured") {                   // a coloured lamp or a gaming setup's glow
      sun.color.setHSL(ry(), between(ry, 0.6, 1), 0.55);
      if (ry() < 0.6) {
        const glow = new THREE.PointLight(new THREE.Color().setHSL(ry(), between(ry, 0.7, 1), 0.55), between(ry, 0.3, 1.5), 0, 2);
        glow.position.set(between(ry, -0.7, 0.7) * extent.x, between(ry, 0.05, 0.3), between(ry, -0.7, 0.7) * extent.z);
        scene.add(glow);
        lights.push(glow);
      }
      scene.environmentIntensity *= between(ry, 0.3, 0.8);
    } else if (light === "dim") {                         // a dim room: little light, maybe a desk lamp; the phone turns up its gain
      scene.environmentIntensity *= between(ry, 0.06, 0.25);
      sun.intensity *= between(ry, 0.03, 0.25);
      if (ry() < 0.6) {
        const lamp = new THREE.PointLight(new THREE.Color().setHSL(between(ry, 0.06, 0.12), between(ry, 0.3, 0.8), 0.6), between(ry, 0.1, 0.5), 0, 2);
        const a = between(ry, 0, Math.PI * 2);
        lamp.position.set(Math.cos(a) * radius * 1.2, between(ry, 0.2, 0.5), Math.sin(a) * radius * 1.2);
        lamp.castShadow = true;
        scene.add(lamp);
        lights.push(lamp);
      }
    } else if (light === "flash") {                       // the phone's flash (placed with the camera below) on glossy caps
      const shine = between(ry, 0.05, 0.3);
      keyboard.traverse((o) => { if (o.isMesh && o.material?.name === "keys") { o.material.roughness = shine; o.material.needsUpdate = true; } });
      if (surface) surface.capRough = round(shine, 2);
      scene.environmentIntensity *= between(ry, 0.2, 0.6);
      sun.intensity *= between(ry, 0.1, 0.5);
    }
    // Level 3 (finder: 3): the light people really photograph their boards in, each from the sixth stream. Places
    // are in the board's frame (its back toward -z, the typist at +z); a light's strength is the light it puts on
    // the board's middle, so it holds against the room whatever its distance.
    const added = [], centre3 = holder.localToWorld(new THREE.Vector3(0, extent.y, 0));
    const aim = (l, x, y, z, strength) => {
      l.position.copy(holder.localToWorld(new THREE.Vector3(x, y, z)));
      l.intensity = strength * l.position.distanceToSquared(centre3);
      if (l.target) { l.target.position.copy(holder.localToWorld(new THREE.Vector3(between(rz, -0.25, 0.25) * extent.x, 0, between(rz, -0.25, 0.25) * extent.z))); scene.add(l.target); }
      scene.add(l);
      lights.push(l);
    };
    const cookie = (paint) => {                          // a light's pattern (its map), black at the cone's edge
      const c = new OffscreenCanvas(256, 256), g = c.getContext("2d");
      g.fillStyle = "#000"; g.fillRect(0, 0, 256, 256);
      g.translate(128, 128); g.rotate(between(rz, 0, Math.PI)); g.fillStyle = "#fff";
      paint(g);
      const t = new THREE.CanvasTexture(c);
      t.colorSpace = THREE.SRGBColorSpace;
      return t;
    };
    const shadowed = (l, soft) => { l.castShadow = true; l.shadow.mapSize.set(2048, 2048); l.shadow.bias = -0.0005; l.shadow.radius = soft; };
    const lamp = (strength) => {                          // a desk lamp: warm, close, to one side, shining down on the board
      const l = new THREE.SpotLight(new THREE.Color().setHSL(between(rz, 0.06, 0.11), between(rz, 0.35, 0.85), 0.6), 1, 0, between(rz, 0.6, 1.1), between(rz, 0.3, 0.8), 2);
      shadowed(l, between(rz, 1, 4));
      const side = rz() < 0.5 ? -1 : 1;
      aim(l, side * (extent.x / 2 + between(rz, 0.05, 0.3)), between(rz, 0.2, 0.5), between(rz, -0.6, 0.3) * extent.z, strength);
      added.push("lamp");
    };
    const monitor = (strength) => {                       // a screen behind the board: cool, broad, soft, from the front and above
      const l = new THREE.SpotLight(new THREE.Color().setHSL(between(rz, 0.56, 0.64), between(rz, 0.05, 0.45), 0.7), 1, 0, 1.2, 1, 2);
      shadowed(l, between(rz, 6, 12));
      aim(l, between(rz, -0.2, 0.2) * extent.x, between(rz, 0.15, 0.4), -extent.z / 2 - between(rz, 0.15, 0.45), strength);
      added.push("monitor");
    };
    const windowLight = (strength) => {                   // sun through a window: a sharp bright patch with the frame's shadow
      const panes = [1 + Math.floor(rz() * 2), 1 + Math.floor(rz() * 3)], pane = [between(rz, 35, 80), between(rz, 35, 90)], bar = between(rz, 3, 9);
      const off = [between(rz, -45, 45), between(rz, -45, 45)];
      const map = cookie((g) => {
        for (let i = 0; i < panes[0]; i++) for (let j = 0; j < panes[1]; j++)
          g.fillRect(off[0] + i * (pane[0] + bar) - (panes[0] * (pane[0] + bar)) / 2, off[1] + j * (pane[1] + bar) - (panes[1] * (pane[1] + bar)) / 2, pane[0], pane[1]);
      });
      const l = new THREE.SpotLight(new THREE.Color().setHSL(between(rz, 0.08, 0.14), between(rz, 0, 0.35), 1), 1, 0, Math.atan(radius * 1.5), 0, 0);
      l.map = map;
      shadowed(l, between(rz, 0.5, 1.5));
      const up = between(rz, 0.35, 0.9), turn = between(rz, 0, Math.PI * 2);
      l.position.set(Math.cos(turn) * Math.cos(up), Math.sin(up), Math.sin(turn) * Math.cos(up)).multiplyScalar(2);
      l.intensity = strength;
      scene.add(l, l.target);
      lights.push(l);
      added.push("window");
    };
    const glow = () => {                                  // a coloured lamp or LED strip near the board
      const l = new THREE.PointLight(new THREE.Color().setHSL(rz(), between(rz, 0.7, 1), 0.55), 1, 0, 2);
      const a = between(rz, 0, Math.PI * 2);
      aim(l, Math.cos(a) * radius * between(rz, 0.8, 1.4), between(rz, 0.03, 0.3), Math.sin(a) * radius * between(rz, 0.8, 1.4), between(rz, 0.5, 2));
      added.push("glow");
    };
    let gain3 = 1, evDark = 0;                            // a dark scene's noise, and the phone keeping it dark
    if (light === "lamp") {
      scene.environmentIntensity *= between(rz, 0.12, 0.45);
      sun.intensity *= between(rz, 0.05, 0.3);
      lamp(between(rz, 1.5, 4));
      gain3 = between(rz, 1, 2.5);
    } else if (light === "monitor" || light === "night") {   // a screen's glow in a dark room; at night, little else
      const night = light === "night";
      evDark = night ? between(rz, -1.4, -0.5) : between(rz, -0.7, 0);
      scene.environmentIntensity *= night ? between(rz, 0.02, 0.08) : between(rz, 0.1, 0.4);
      sun.intensity *= night ? between(rz, 0, 0.06) : between(rz, 0.05, 0.3);
      if (!night || rz() < 0.65) monitor(between(rz, 0.8, 2.5)); else lamp(between(rz, 0.4, 1.5));
      gain3 = night ? between(rz, 4, 10) : between(rz, 1.5, 3.5);
    } else if (light === "window") {
      scene.environmentIntensity *= between(rz, 0.4, 0.9);
      sun.intensity *= between(rz, 0.05, 0.2);
      sun.shadow.radius = between(rz, 0.5, 1.5);
      windowLight(between(rz, 3, 7));
    } else if (light === "rgb") {                         // a gaming board's backlight in a dark room: legends and the plate glow
      evDark = between(rz, -1.4, -0.5);
      scene.environmentIntensity *= between(rz, 0.03, 0.2);
      sun.intensity *= between(rz, 0.02, 0.15);
      const wave = rz() < 0.55, colour = new THREE.Color().setHSL(rz(), between(rz, 0.7, 1), 0.5), power = between(rz, 2, 6);
      const phase = rz(), spread = between(rz, 1, 6);
      keyboard.traverse((o) => {
        if (!o.isMesh) return;
        const m = o.material;
        if (m?.name === "keys" && m.map) {
          m.onBeforeCompile = (s) => {
            Object.assign(s.uniforms, { rgbColour: { value: colour }, rgbWave: { value: new THREE.Vector3(phase, spread, wave ? 1 : 0) }, rgbPower: { value: power } });
            s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vRgbAt;")
              .replace("#include <project_vertex>", "#include <project_vertex>\nvRgbAt = (modelMatrix * vec4(transformed, 1.0)).xyz;");
            // light shines through the legends (where the atlas is brighter than just round it), little through the cap
            s.fragmentShader = s.fragmentShader.replace("#include <common>", "#include <common>\nvarying vec3 vRgbAt; uniform vec3 rgbColour; uniform vec3 rgbWave; uniform float rgbPower;")
              .replace("#include <emissivemap_fragment>", `{
                vec2 px = 8.0 / vec2(textureSize(map, 0));
                float l = dot(texture2D(map, vMapUv).rgb, vec3(0.3, 0.59, 0.11));
                float around = 0.25 * dot(texture2D(map, vMapUv + vec2(px.x, 0.0)).rgb + texture2D(map, vMapUv - vec2(px.x, 0.0)).rgb
                  + texture2D(map, vMapUv + vec2(0.0, px.y)).rgb + texture2D(map, vMapUv - vec2(0.0, px.y)).rgb, vec3(0.3, 0.59, 0.11));
                float lit = clamp((l - around) * 4.0, 0.0, 1.0) + 0.015 * l;   // a legend's strokes, brighter than the cap round them
                vec3 hue = clamp(abs(mod((rgbWave.x + rgbWave.y * (vRgbAt.x + 0.5 * vRgbAt.z)) * 6.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
                totalEmissiveRadiance = mix(rgbColour, hue, rgbWave.z) * lit * rgbPower;
              }`);
          };
          m.customProgramCacheKey = () => "rgb-backlight";
          m.needsUpdate = true;
        } else if (m?.name === "deck") {                  // the plate between the keys
          m.emissive = wave ? new THREE.Color().setHSL(phase, 1, 0.5) : colour.clone();
          m.emissiveIntensity = power * between(rz, 0.03, 0.15);
          m.needsUpdate = true;
        }
      });
      gain3 = between(rz, 2, 5);
      added.push(wave ? "rgb-wave" : "rgb");
    }
    if (finder3 && light !== "rgb" && light !== "night" && rz() < 0.3) {   // shiny caps: glare where a hard light catches them
      const shine = between(rz, 0.03, 0.18);
      keyboard.traverse((o) => { if (o.isMesh && o.material?.name === "keys") { o.material.roughness = shine; o.material.needsUpdate = true; } });
      if (surface) surface.capRough = round(shine, 2);
      added.push("glossy");
    }
    if (finder3 && light !== "flash" && rz() < 0.35) {    // several lights at once
      const more = weighted(rz, [["lamp", 30], ["monitor", 25], ["window", 15], ["glow", 30]]);
      if (!added.includes(more)) ({ lamp: () => lamp(between(rz, 0.5, 2)), monitor: () => monitor(between(rz, 0.4, 1.5)), window: () => windowLight(between(rz, 1.5, 4)), glow })[more]();
    }

    // Level 4's things, as they really are: a mug with its handle, a phone (dark glass, a thin case), a notebook
    // or paper (pale, kraft or a dark cover). One mesh each, so the mask and the clean-up treat them as before.
    const prop = (kind, rand) => {
      if (kind === "mug") {
        const tall = between(rand, 0.08, 0.11), wide = between(rand, 0.036, 0.045);
        const handle = new THREE.TorusGeometry(tall * 0.27, 0.006, 10, 24, Math.PI);
        handle.rotateZ(-Math.PI / 2);
        handle.translate(wide, 0, 0);
        const geometry = mergeGeometries([new THREE.CylinderGeometry(wide, wide * 0.92, tall, 40).toNonIndexed(), handle.toNonIndexed()]);
        const colour = weighted(rand, [[() => new THREE.Color().setHSL(0, 0, between(rand, 0.85, 0.97)), 45], [() => new THREE.Color().setHSL(0, 0, between(rand, 0.04, 0.15)), 20],
          [() => new THREE.Color().setHSL(rand(), between(rand, 0.3, 0.7), between(rand, 0.35, 0.65)), 35]]);
        return new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: colour, roughness: between(rand, 0.15, 0.45) }));
      }
      if (rand() < 0.45) {                                // a phone, screen up or down
        const geometry = new THREE.BoxGeometry(between(rand, 0.068, 0.078), between(rand, 0.008, 0.011), between(rand, 0.14, 0.165));
        return new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(rand(), between(rand, 0, 0.25), between(rand, 0.02, 0.2)),
          roughness: between(rand, 0.08, 0.4), metalness: between(rand, 0, 0.4) }));
      }
      const a4 = rand() < 0.5, geometry = new THREE.BoxGeometry(a4 ? 0.21 : between(rand, 0.1, 0.16), between(rand, 0.0005, 0.012), a4 ? 0.297 : between(rand, 0.14, 0.22));
      const colour = weighted(rand, [[() => new THREE.Color().setHSL(between(rand, 0.1, 0.15), between(rand, 0, 0.2), between(rand, 0.85, 0.97)), 55],
        [() => new THREE.Color().setHSL(between(rand, 0.07, 0.1), between(rand, 0.3, 0.5), between(rand, 0.45, 0.65)), 15], [() => new THREE.Color().setHSL(rand(), between(rand, 0.2, 0.6), between(rand, 0.08, 0.5)), 30]]);
      return new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: colour, roughness: between(rand, 0.6, 0.95) }));
    };

    // Things on the desk: mugs, phones, notebooks, a hand-sized lump; some in front of the board.
    const things = [];
    const count = r() < 0.35 ? 1 + Math.floor(r() * 3) : 0;
    for (let i = 0; i < count; i++) {
      const kind = pick(r, finder4 ? ["mug", "slab"] : ["mug", "slab", "lump"]);
      const thing = finder4 ? prop(kind, r) : new THREE.Mesh(kind === "mug" ? new THREE.CylinderGeometry(0.04, 0.04, 0.09, 32) : kind === "slab" ? new THREE.BoxGeometry(between(r, 0.07, 0.25), between(r, 0.005, 0.02), between(r, 0.12, 0.3)) : new THREE.SphereGeometry(between(r, 0.03, 0.06), 24, 16),
        new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(r(), between(r, 0, 0.7), between(r, 0.1, 0.85)), roughness: between(r, 0.2, 0.9) }));
      const geometry = thing.geometry;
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
    if (finder && rx() < (finder4 ? 0.12 : 0.4)) {         // things lying on the keys: a hand, a phone or a notebook, a mug
      for (let i = 0, n = finder4 ? 1 : 1 + Math.floor(rx() * 3); i < n; i++) {
        const kind = finder4 ? "slab" : pick(rx, ["lump", "lump", "slab", "slab", "mug"]);
        const thing = finder4 ? prop(kind, rx) : new THREE.Mesh(kind === "mug" ? new THREE.CylinderGeometry(0.04, 0.04, 0.09, 32) : kind === "slab" ? new THREE.BoxGeometry(between(rx, 0.06, 0.2), between(rx, 0.004, 0.015), between(rx, 0.1, 0.22)) : new THREE.SphereGeometry(between(rx, 0.03, 0.06), 24, 16),
          new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(rx(), between(rx, 0, 0.6), between(rx, 0.1, 0.85)), roughness: between(rx, 0.2, 0.9) }));
        const geometry = thing.geometry;
        geometry.computeBoundingBox();
        // on the board, in its own frame (the holder turns with it), resting on the caps; partly over an edge at times
        thing.position.set(between(rx, -0.6, 0.6) * extent.x, extent.y - geometry.boundingBox.min.y, between(rx, -0.6, 0.6) * extent.z);
        thing.rotation.y = between(rx, 0, Math.PI);
        thing.castShadow = thing.receiveShadow = true;
        holder.add(thing);
        things.push(thing);
      }
    }

    // Hands resting on the keys: a palm, four fingers toward the back and a thumb, the wrist off the front edge.
    const hands = finder2 && ry() < 0.25 && !finder4 ? 1 + (ry() < 0.3 ? 1 : 0) : 0;   // level 4: capsules don't pass for hands
    const handParts = [];
    for (let h = 0; h < hands; h++) {
      const skin = new THREE.MeshStandardMaterial({ color: new THREE.Color().setHSL(between(ry, 0.03, 0.09), between(ry, 0.25, 0.6), between(ry, 0.2, 0.75)), roughness: between(ry, 0.45, 0.8) });
      const hand = new THREE.Group(), w = between(ry, 0.075, 0.095), bone = (r, l, x, y, z, tilt = 0, turn = 0) => {
        const m = new THREE.Mesh(new THREE.CapsuleGeometry(r, l, 6, 12), skin);
        m.rotation.set(Math.PI / 2 - tilt, 0, 0);
        m.rotateOnWorldAxis(new THREE.Vector3(0, 1, 0), turn);
        m.position.set(x, y, z);
        m.castShadow = m.receiveShadow = true;
        hand.add(m);
        handParts.push(m);
      };
      bone(w * 0.42, w * 0.5, 0, 0.016, 0);                                  // the palm, flattened below
      hand.children[0].scale.set(1.15, 1, 0.45);
      for (let f = 0; f < 4; f++) bone(w * 0.1, w * between(ry, 0.5, 0.75), (f - 1.5) * w * 0.24, 0.008, -w * between(ry, 0.8, 1.05), between(ry, 0.05, 0.35), between(ry, -0.15, 0.15));
      bone(w * 0.12, w * 0.5, w * 0.55 * (ry() < 0.5 ? 1 : -1), 0.008, -w * 0.2, 0.2, between(ry, 0.5, 0.9));
      bone(w * 0.3, 0.25, 0, 0.03, w * 0.9 + 0.12, -0.15);                    // the forearm, toward the typist
      hand.position.set(between(ry, -0.45, 0.45) * extent.x, extent.y, between(ry, -0.4, 0.45) * extent.z);
      hand.rotation.y = gauss(ry) * 0.35;
      holder.add(hand);
    }

    // The camera: mostly from the typist's side; from above, at an angle, low, or side-on (cap profiles show).
    // Either a phone's whole photo (4:3 or 16:9, either way up), or a photo cropped round the board, as
    // most of the gold set's are: the board spans most of the width (median 92 %) and the photo's shape
    // follows the board's.
    let cropped = rc() < (keys ? 0.85 : 0.55);
    if (finder && rx() < 0.35) cropped = false;           // a whole phone photo, the board small in it
    const framing = finder2 ? weighted(ry, [["usual", 60], ["close", 22], ["far", 18]]) : "usual";
    if (framing === "far") cropped = false;
    let aspect = cropped ? 1 : weighted(rc, PHONE_ASPECTS);
    const longFov = rc() < 0.7 ? between(rc, 50, 72) : between(rc, 25, 50);
    const fov = cropped ? between(rc, 14, 45) : aspect >= 1 ? 2 * Math.atan(Math.tan((longFov * Math.PI) / 360) / aspect) * 180 / Math.PI : longFov;
    let elevation = keys ? weighted(rc, [[() => between(rc, 0.96, 1.52), 70], [() => between(rc, 0.52, 0.96), 30]])   // 55-87 deg, or 30-55
      : weighted(rc, [[() => between(rc, 1.3, 1.52), 30], [() => between(rc, 1.05, 1.3), 18], [() => between(rc, 0.55, 1.05), 28], [() => between(rc, 0.28, 0.55), 14], [() => between(rc, 0.1, 0.28), 10]]);
    if (finder && rx() < 0.15) elevation = between(rx, 0.35, 0.52);   // 20-30 deg: rows hide each other's fronts
    const low = finder2 && ry() < 0.14;
    if (low) elevation = between(ry, 0.2, 0.35);         // 11-20 deg
    const azimuth = rc() < (elevation < 0.28 ? 0.5 : 0.85) ? between(rc, -0.6, 0.6) : between(rc, -Math.PI, Math.PI);
    const roll = between(rc, -1, 1) * (rc() < 0.5 ? 0.03 : 0.12);   // a phone held not quite level
    // How much of the frame the board takes: a whole photo by its larger side; a crop by its height, then its width.
    // (Photos for reading keys keep the whole board in the photo.)
    let fill = cropped ? between(rc, 0.55, 0.97) : weighted(rc, [[() => between(rc, 0.85, 1.0), 35], [() => between(rc, 0.65, 0.85), 40], [() => between(rc, 0.45, 0.65), 17], [() => between(rc, 1.0, 1.1), keys ? 0 : 8]]);
    if (finder && !cropped) fill = between(rx, 0.45, 0.9);
    if (framing === "far") fill = between(ry, 0.22, 0.45);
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
    if (framing === "close") {                            // a close-up: part of the board fills the photo
      camera.fov = fov / (finder4 ? between(ry, 1.4, 2.4) : between(ry, 1.5, 3.2));   // level 4: keys still fill it
      camera.updateProjectionMatrix();
    }
    const W = aspect >= 1 ? size : Math.round(size * aspect), H = aspect >= 1 ? Math.round(size / aspect) : size;
    place();
    // A crop, not a turn: the board moved off centre within the room the frame leaves (a shifted lens).
    const s = spans(), e = camera.projectionMatrix.elements;
    const to = [between(rc, -0.7, 0.7) * Math.max(0, 1 - s.x), between(rc, -0.7, 0.7) * Math.max(0, 1 - s.y)];
    // (level 4 keeps the middle of the keys in view, not a strip of the case's front edge)
    if (framing === "close") for (const [n, span] of [[0, s.x], [1, s.y]]) to[n] = between(ry, -1, 1) * (finder4 ? 0.45 : 1) * Math.max(0, span - 0.7);
    e[8] += s.cx - to[0];
    e[9] += s.cy - to[1];
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
    const focusAt = -target.clone().applyMatrix4(camera.matrixWorldInverse).z;
    if (light === "flash") {
      const flash = new THREE.PointLight(0xfff6ec, between(ry, 3, 9) * focusAt * focusAt, 0, 2);
      flash.position.copy(camera.position);
      scene.add(flash);
      lights.push(flash);
    }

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
    const gain = light === "dim" ? between(ry, 2, 6) : gain3;  // a dim or dark room's higher ISO: more noise
    Object.assign(fx, { iso: fx.iso * gain, shot: fx.shot * gain, read: fx.read * gain * gain });
    if (keys) {                                           // tuned at 512 px: a larger photo is less shrunk from the phone's
      const grow = size / 512;                            // blur and blotches in pixels grow with it, noise less (from fewer pixels averaged)
      Object.assign(fx, { aperture: fx.aperture * grow, motion: fx.motion.map((m) => m * grow), blotch: fx.blotch * grow,
        shot: fx.shot * grow ** (2 * NOISE_GROWTH), read: fx.read * grow ** (2 * NOISE_GROWTH) });
    }
    const bias = Math.max(-1, Math.min(0.8, gauss(rf) * 0.4)) + evDark;   // the scene fooling auto exposure, or the user's tap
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
      for (const t of [...things, ...handParts, ...(cable ? [cable] : [])]) { materials.set(t, t.material); t.material = black; }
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
    // the case's controls (knobs, rollers, buttons: describe.py control_labels) go through the same ID pass, numbered on
    // from the keys, and are said apart (`controls`), so what reads only keys never meets them
    const seen = keys ? seenKeys([...(board.keyTops ?? []), ...(board.controlTops ?? [])], keyboard, scene, camera, fx, W, H, size, shot.frame) : null;
    const keyTops = seen && seen.slice(0, (board.keyTops ?? []).length), controlTops = seen && seen.slice((board.keyTops ?? []).length);
    for (const t of [...things, ...handParts]) { t.geometry.dispose(); t.material.dispose(); }
    for (const l of lights) { l.shadow?.map?.dispose(); l.map?.dispose(); }
    desk.geometry.dispose(); desk.material.dispose();
    for (const o of [under, cable]) if (o) { o.geometry.dispose(); o.material.normalMap?.dispose(); o.material.dispose(); }
    desk.material.normalMap?.dispose();
    white.dispose(); black.dispose();
    sun.shadow.map?.dispose();
    keyboard.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); for (const m of [o.material].flat()) { m.map?.dispose(); m.dispose(); } } });
    return { jpg, png, meta: { look: "v2", area: area / (size * size), corners,
      camera: { fov: round(fov, 2), elevationDeg: round(elevation * 180 / Math.PI, 1), azimuthDeg: round(azimuth * 180 / Math.PI, 1), yawDeg: round(yaw * 180 / Math.PI, 1), aspect: round(aspect), fill: round(fill), cropped },
      ground, cable: !!cable, things: things.length, quality: round(fx.quality, 2), surface,
      ...(finder2 ? { scene2: { light, hands, framing, low, ...(finder3 ? { added } : {}) } } : {}),
      ...(keys ? { purpose: "keys", keys: keyTops, ...(controlTops.length ? { controls: controlTops } : {}), frame: [shot.frame.ox, shot.frame.oy, W, H],
        matrices: { model: keyboard.matrixWorld.elements.map((v) => round(v, 6)), view: camera.matrixWorldInverse.elements.map((v) => round(v, 6)),
          projection: camera.projectionMatrix.elements.map((v) => round(v, 6)), k: [round(fx.k1, 5), round(fx.k2, 5)] } } : {}),
      effects: { k1: round(fx.k1, 4), fringe: round(fx.fringe, 4), vignette: round(fx.vignette), aperturePx: round(fx.aperture, 2), motionPx: round(Math.hypot(...fx.motion), 2),
        ao: [round(fx.aoRadius, 4), round(fx.aoStrength, 2)], iso: Math.round(fx.iso), denoise: round(denoise, 2), sharpen: round(fx.sharpen, 2),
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
