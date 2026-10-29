// SeeTangent's page: a click on an example "reads" its photo the way SeeKopp reads a cup (the
// photo large and scanned, the keyboard's outline and then every key traced on it, the verdict
// stamped), then the photo docks in the corner and the keyboard builds itself in 3D, part by part
// (the reference model's "build" animation). The examples are the 3D gold (eval/references/):
// read and built by hand, since the reading of one's own photos is still being trained. One's
// own photo is shown and scanned, then the page says so, honestly; it never leaves the browser.
//
// The stage, its classes and its flight of the photo are the shared ones (web-shell's stage.css,
// as SeeKopp's main.js drives them). The 3D view is model-viewer for now, until the shared viewer
// (web-shell) takes over with a keyboard material and the build as a shader hook.

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const num = (v) => v.toLocaleString("sv-SE");
const stage = $("stage"), viewEl = stage.querySelector(".view"), frame = $("frame"), mv = $("viewer");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
let comparing = false;   // the photo beside the model, rather than docked in the corner
let last = null;         // what was shown last, for "Gör om": { example } or { file }
let current = null;      // the example on screen: { id, name, keys }
let generation = 0;      // a newer click makes older work stale
const examplesInfo = fetch("examples/examples.json", { cache: "no-cache" }).then((r) => r.json());

// --- progress -------------------------------------------------------------------------

const LABELS = { read: "Läser fotot", keys: "Hittar tangenterna", build: "Bygger tangentbordet", done: "Klart" };
const SPANS = { read: [0, 0.35], keys: [0.35, 0.75], build: [0.75, 1], done: [1, 1] };
function progress(stageName, fraction) {
  const [a, b] = SPANS[stageName];
  const total = a + (b - a) * Math.min(Math.max(fraction, 0), 1);
  $("status").classList.add("on");
  $("status-text").textContent = LABELS[stageName];
  $("status-pct").textContent = `${Math.round(total * 100)} %`;
  $("status-bar").style.transform = `scaleX(${total.toFixed(3)})`;
}
const progressDone = () => { progress("done", 1); setTimeout(() => $("status").classList.remove("on"), 200); };
async function sweep(stageName, ms, stale) {
  const start = performance.now();
  for (;;) {
    if (stale()) return;
    const f = (performance.now() - start) / ms;
    progress(stageName, f);
    if (f >= 1) return;
    await new Promise(requestAnimationFrame);
  }
}

// --- an example: read, traced, built ----------------------------------------------------

async function fromExample(id) {
  last = { example: id };
  const gen = ++generation;
  const stale = () => gen !== generation;
  const info = (await examplesInfo).find((e) => e.id === id);
  begin();
  const [bitmap, trace, bytes] = await Promise.all([
    fetch(`examples/${id}/photo.webp?v=${info.v}`).then((r) => r.blob()).then(createImageBitmap),
    fetch(`examples/${id}/trace.json?v=${info.v}`).then((r) => r.json()),
    fetch(`examples/${id}/model.glb?v=${info.v}`).then((r) => r.arrayBuffer()),   // v: its content hash
  ]);
  if (stale()) return;
  const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
  const model = showModel(bytes);                          // loads while the photo is read
  showPhotoOnStage(bitmap);
  await sweep("read", reduced ? 200 : 1100, stale);       // the scan line runs over the photo
  if (stale()) return;
  frame.classList.add("traced");
  traceOnPhoto(trace);
  await sweep("keys", reduced ? 200 : 1300, stale);
  if (stale()) return;
  stamp(true);
  progress("build", 0);
  await loaded;
  if (stale()) return;
  current = { id, name: info.name, keys: info.keys, build: model.build, footprintMm: model.footprintMm,
              camera: trace.camera, photo: `examples/${id}/photo.webp?v=${info.v}`, description: `examples/${id}/description.json?v=${info.v}` };
  $("match-photo").src = current.photo;
  mv.pause();
  mv.currentTime = 0;
  await wait(reduced ? 0 : 500);                           // the verdict has its moment
  if (stale()) return;
  reveal();
}

// A built keyboard, from its GLB's bytes. Everything the page needs to show it and narrate its
// build comes from the file itself (the scene's extras.assembly, written by glb.py): the beats,
// the length, the stack's heights and the footprint. So a keyboard the reading model builds in the
// browser plays exactly as the examples do.
let modelUrl = null;
function showModel(bytes) {
  const n = new DataView(bytes).getUint32(12, true);
  const gltf = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 20, n)));
  const a = gltf.scenes?.[gltf.scene ?? 0]?.extras?.assembly ?? {};
  if (modelUrl) URL.revokeObjectURL(modelUrl);
  modelUrl = URL.createObjectURL(new Blob([bytes], { type: "model/gltf-binary" }));
  mv.src = modelUrl;
  return { build: { internals: a.internals, beats: a.beats ?? [], durationS: a.durationS, liftMm: a.liftMm ?? {}, anatomy: a.anatomy ?? {} },
           footprintMm: a.footprintMm };
}

function reveal() {
  if (!comparing) place({ docked: true });                 // the photo shrinks into the corner slot
  frame.disabled = false;
  stage.classList.remove("busy");
  stage.classList.add("has-mug");
  $("stamp").classList.remove("show");
  play();
  $("speed").textContent = num(current.keys);
  $("spec-text").textContent = current.standard ? "tangenter i vårt standardtangentbord – ditt foto läses inte än"
    : "tangenter, var och en på sin plats";
  $("spec").classList.add("on");
  setActions("ready");
  window.ready = true;                                     // for capturing the page when it is done
}

// The keyboard builds itself (the model's "build" animation, assembly.py): its plan drawn on the
// mat, every part grown in an exploded stack, the stack held, then assembled from the bottom up,
// and a word typed on it. The page narrates it in the status box, part by part, flies the camera
// from close and low over the stack out to the desk as it assembles, and brings the room's light
// up as the last cap lands.
const PARTS = { case: "Hölje", "layer:pcb": "Kretskort", "layer:plate": "Stålplatta", "layer:membrane": "Membran",
  "layer:domeweb": "Kupolmatta", "layer:backplate": "Bottenplatta", stabs: "stabilisatorer", keys: "tangenter" };
const SWITCHES = { "mx-plate-pcb": "brytare", "rubber-dome-membrane": "gummikupoler", "scissor-membrane": "saxar" };
const BEATS = { plan: "Ritar planen", traces: "Kopparbanorna trycks", components: "Dioder, rad för rad", controller: "Styrkrets och USB-C",
  anatomy: "Alla delar", assemble: "Monterar", power: "Ström på", type: "Skriver SEETANGENT", texture: "Fotot läggs på", done: "Klart" };
// Every shot is framed from the board itself (its footprint, the stack's height) and the view's
// shape, aimed at the keyboard (the setting centres it on the origin): the plan from above, the
// exploded stack from low at the side, the assembly with the caps still above it, the typing from
// close above, then the desk.
const SHOTS = {
  plan: { az: -34, polar: 52, h: () => 0.02, margin: 1.15 },
  stack: { az: -30, polar: 70, h: (b) => (b.liftMm?.key ?? 140) / 1000 + 0.02, margin: 1.12 },
  board: { az: -10, polar: 56, h: (b) => (b.liftMm?.key ?? 140) / 2000 + 0.02, margin: 1.06 },   // the caps still waiting above too
  keys: { az: -8, polar: 48, h: () => 0.035, margin: 1.04 },
  desk: { az: -14, polar: 62, h: () => 0.035, margin: 1.0, wide: true },
};
function shot(name, info) {
  const s = SHOTS[name];
  const w = (info.footprintMm?.width ?? 440) / 1000, d = (info.footprintMm?.depth ?? 140) / 1000;
  const h = s.h(info.build ?? {});
  const box = mv.getBoundingClientRect();
  const aspect = box.width / Math.max(box.height, 1);
  const a = s.az * Math.PI / 180, p = s.polar * Math.PI / 180;
  // the desk shot shows the room round the board where the view is wide enough for it
  const across = (w * Math.abs(Math.cos(a)) + d * Math.abs(Math.sin(a))) * (s.wide ? (aspect > 1.2 ? 2.1 : 1.3) : 1);
  const deep = d * Math.abs(Math.cos(a)) + w * Math.abs(Math.sin(a));
  const tall = h * Math.sin(p) + deep * Math.cos(p) * (s.wide ? 1.6 : 1);
  const tv = Math.tan((32 * Math.PI / 180) / 2), th = tv * aspect;
  const r = s.margin * Math.max(across / 2 / th, tall / 2 / tv) + deep / 2 * Math.sin(p);
  const radius = Math.min(Math.max(r, 0.2), 2.4);
  return { orbit: `${s.az}deg ${s.polar}deg ${radius.toFixed(3)}m`, target: `0m ${(h / 2).toFixed(3)}m ${s.wide ? "-0.03m" : "0m"}` };
}
// A close shot: the region w x h (mm) round a point of the board (x right, y back, z up, mm from
// its front-left corner), or round a point of the room (gl, metres), seen from az and polar.
function framed(info, { x = 0, y = 0, z = 0, gl = null, w, h, az, polar, margin = 1.08 }) {
  const W = info.footprintMm?.width ?? 440, D = info.footprintMm?.depth ?? 140;
  const box = mv.getBoundingClientRect(), aspect = box.width / Math.max(box.height, 1);
  const tv = Math.tan(16 * Math.PI / 180), th = tv * aspect;
  const r = Math.min(Math.max(margin * Math.max(w / 2000 / th, h / 2000 / tv), 0.18), 2.4);
  const [tx, ty, tz] = gl ?? [(x - W / 2) / 1000, z / 1000, -(y - D / 2) / 1000];
  return { orbit: `${az}deg ${polar}deg ${r.toFixed(3)}m`, target: `${tx.toFixed(4)}m ${ty.toFixed(4)}m ${tz.toFixed(4)}m` };
}

// The camera's script for a build, from its beats: the stack as it grows; on a board populated
// on the spot, close on its left half as the traces print, across to its right half as the rows
// of parts arrive, onto the chip as it lands, out to the stack as the plate comes; close on the
// board as it assembles; low as the light passes under the caps; the keyboard and the monitor
// together as it types; over the board as the photo is laid on.
function script(info, beats, end) {
  const at = (part) => beats.find((b) => b.part === part)?.at;
  const W = info.footprintMm?.width ?? 440, D = info.footprintMm?.depth ?? 140;
  const lift = info.build?.liftMm ?? {}, board = (lift["layer:pcb"] ?? 34) + 2;
  const chip = info.build?.anatomy?.controller?.atMm;
  const cues = [];
  const cue = (t, view) => { if (t != null) cues.push([t, view]); };
  if (at("traces") != null) {
    cue(at("layer:pcb"), () => framed(info, { x: W * 0.3, y: D / 2, z: board, w: W * 0.62, h: D * 1.3, az: -30, polar: 56 }));
    cue(at("components"), () => framed(info, { x: W * 0.68, y: D / 2, z: board, w: W * 0.62, h: D * 1.3, az: -14, polar: 52 }));
    if (chip) cue(at("controller"), () => framed(info, { x: chip[0], y: chip[1], z: board, w: 120, h: 90, az: -24, polar: 50 }));
    cue(at("layer:plate"), () => shot("stack", info));
  } else {
    cue(at("case") + 0.15, () => shot("stack", info));
  }
  cue(at("assemble"), () => shot("board", info));
  cue(at("power") != null ? at("power") - 0.3 : null, () => framed(info, { x: W / 2, y: D * 0.45, z: 18, w: W * 0.95, h: D * 1.6, az: -10, polar: 58 }));
  cue(at("type") != null ? at("type") - 0.25 : at("done") - 0.6, () => framed(info, { gl: [0, 0.15, -0.21], w: 860, h: 600, az: -6, polar: 73, margin: 1.02 }));
  cue(at("texture") != null ? at("texture") - 0.3 : null, () => framed(info, { x: W / 2, y: D * 0.5, z: 12, w: W * 1.02, h: D * 1.5, az: -8, polar: 50 }));
  return cues.sort((a, b) => a[0] - b[0]);
}
const DIM = 0.55;                                          // the room's light while the board is built
let playing = 0;

function beatLabels(build) {
  let n = 0;
  return (build?.beats ?? []).map((b) => {
    if (BEATS[b.part]) return { ...b, label: BEATS[b.part] };
    const no = String(++n).padStart(2, "0");
    const name = b.part === "switches" ? SWITCHES[build.internals] ?? "brytare" : PARTS[b.part] ?? b.part;
    return { ...b, label: `${no} · ${b.count ? `${num(b.count)} ${name}` : name}` };
  });
}

function play() {
  const run = ++playing;
  const build = current?.build;
  const beats = beatLabels(build);
  const end = build?.durationS ?? mv.duration;
  const aim = (name) => { if (current) { const v = shot(name, current); mv.cameraOrbit = v.orbit; mv.cameraTarget = v.target; } };
  mv.pause();
  mv.currentTime = 0;
  userMoved = false;
  hideMatch();
  if (reduced || !beats.length) {                           // no motion: the board as it stands
    mv.currentTime = end;
    mv.exposure = 1;
    aim("desk");
    mv.jumpCameraToGoal();
    progressDone();
    return;
  }
  const at = (part, fallback) => beats.find((b) => b.part === part)?.at ?? fallback;
  const assemble = at("assemble", end / 2), built = at("power", at("type", end)) + 0.6;   // the room lights up with the power
  mv.interpolationDecay = 260;                              // the camera glides rather than snaps
  aim("plan");
  mv.jumpCameraToGoal();
  mv.exposure = DIM;
  mv.play({ repetitions: 1 });
  const cues = script(current, beats, end);
  const tick = () => {
    if (run !== playing) return;
    const t = mv.currentTime;
    const beat = beats.filter((b) => b.at <= t).pop() ?? beats[0];
    $("status").classList.add("on");
    $("status-text").textContent = beat.label;
    const f = Math.min(t / end, 1);
    $("status-pct").textContent = `${Math.round(f * 100)} %`;
    $("status-bar").style.transform = `scaleX(${f.toFixed(3)})`;
    while (cues.length && t >= cues[0][0]) {               // the next shot, unless the visitor took the camera
      const [, view] = cues.shift();
      if (!userMoved) { const v = view(); mv.cameraOrbit = v.orbit; mv.cameraTarget = v.target; }
    }
    const light = Math.min(Math.max((t - (built - 0.9)) / 0.9, 0), 1);
    mv.exposure = DIM + (1 - DIM) * light * light * (3 - 2 * light);
    if (t >= end - 0.02 || (t > 0.2 && mv.paused)) {     // done: pull back to the whole desk
      mv.exposure = 1;
      if (!userMoved) {
        mv.interpolationDecay = 420;
        if (current?.camera) matchPhoto(run); else aim("desk");
        setTimeout(() => { if (run === playing && !userMoved) mv.interpolationDecay = 50; }, 2600);
      }
      progressDone();
      return;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

// --- the photo laid over the model ----------------------------------------------------------

// Where the photo was taken from, as model-viewer's camera: the fitted camera (a pinhole looking
// through the photo's centre; its focal length in photo pixels, its rotation and place in the
// board's millimetres, x right, y back, z up) turned into an orbit round the point it looks at,
// a field of view, and the photo's place over the view: drawn whole and centred (contain), and
// turned by the camera's roll, which model-viewer's camera cannot take.
function matchView(cam, footprint, box) {
  const [rx, ry, rz] = cam.rotvec, th = Math.hypot(rx, ry, rz);
  const [kx, ky, kz] = th ? [rx / th, ry / th, rz / th] : [0, 0, 1];
  const c = Math.cos(th), s = Math.sin(th), C = 1 - c;
  const Rr = [[c + kx * kx * C, kx * ky * C - kz * s, kx * kz * C + ky * s],
              [ky * kx * C + kz * s, c + ky * ky * C, ky * kz * C - kx * s],
              [kz * kx * C - ky * s, kz * ky * C + kx * s, c + kz * kz * C]];
  const R = Rr.map((r) => [r[0], -r[1], -r[2]]);            // world -> camera (times the top-down start)
  const [right, down, ahead] = R;                          // the camera's axes in the world
  const t = cam.translationMm;
  const P = [0, 1, 2].map((i) => -(t[0] * R[0][i] + t[1] * R[1][i] + t[2] * R[2][i]));
  const along = (12 - P[2]) / ahead[2];                    // where its axis meets the keys' height
  const T = P.map((v, i) => v + along * ahead[i]);
  const W = footprint?.width ?? 440, D = footprint?.depth ?? 140;
  const gl = (v) => [(v[0] - W / 2) / 1000, v[2] / 1000, -(v[1] - D / 2) / 1000];
  const dir = (v) => [v[0], v[2], -v[1]];
  const [p, q] = [gl(P), gl(T)];
  const d = p.map((v, i) => v - q[i]), r = Math.hypot(...d);
  const theta = Math.atan2(d[0], d[2]) * 180 / Math.PI, phi = Math.acos(d[1] / r) * 180 / Math.PI;
  const f = dir(ahead), up = [0, 1, 0];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const level = cross(f, up), n = Math.hypot(...level), mvRight = level.map((v) => v / n);
  const roll = Math.atan2(dot(cross(mvRight, dir(right)), f), dot(mvRight, dir(right))) * 180 / Math.PI;
  const [Wp, Hp] = cam.imagePx, sc = Math.min(box.width / Wp, box.height / Hp);
  const fov = 2 * Math.atan(box.height / sc / 2 / cam.focalPx) * 180 / Math.PI;
  return { orbit: `${theta.toFixed(3)}deg ${phi.toFixed(3)}deg ${r.toFixed(4)}m`,
           target: `${q[0].toFixed(4)}m ${q[1].toFixed(4)}m ${q[2].toFixed(4)}m`, fov: `${fov.toFixed(3)}deg`, roll,
           photo: { width: Wp * sc, height: Hp * sc, left: (box.width - Wp * sc) / 2, top: (box.height - Hp * sc) / 2 } };
}

let matching = false;
function layoutMatch() {
  const m = $("match"), view = viewEl.getBoundingClientRect(), box = mv.getBoundingClientRect();
  Object.assign(m.style, { left: `${box.left - view.left}px`, top: `${box.top - view.top}px`, width: `${box.width}px`, height: `${box.height}px` });
  m.style.setProperty("--w", box.width);
  const v = matchView(current.camera, current.footprintMm, box);
  const img = $("match-photo");
  Object.assign(img.style, { width: `${v.photo.width}px`, height: `${v.photo.height}px`, left: `${v.photo.left}px`,
                             top: `${v.photo.top}px`, transform: `rotate(${v.roll.toFixed(3)}deg)` });   // checked: the rows then lie as model-viewer draws them
  return v;
}

// After the build: fly to where the photo was taken, then lay the photo over the model and sweep
// the divider across to the middle, so the model shows under it.
async function matchPhoto(run) {
  const v = layoutMatch();
  mv.cameraOrbit = v.orbit;
  mv.cameraTarget = v.target;
  mv.fieldOfView = v.fov;
  const m = $("match");
  setCut(100);
  await arrived(v, reduced ? 0 : 3000);                    // the photo only goes on once the camera is there
  if (run !== playing || userMoved) return;
  mv.jumpCameraToGoal();
  matching = true;
  m.hidden = false;
  viewEl.classList.add("matching");
  m.getBoundingClientRect();
  m.classList.add("on");
  await wait(reduced ? 0 : 650);
  const start = performance.now(), span = reduced ? 1 : 1300;
  const sweep = () => {
    if (!matching || run !== playing) return;
    const f = Math.min((performance.now() - start) / span, 1);
    setCut(100 - 50 * (1 - (1 - f) ** 3));
    if (f < 1) requestAnimationFrame(sweep);
  };
  requestAnimationFrame(sweep);
}

// Wait until the camera has glided to the match view (within 0.3 % of its distance and field of
// view and 0.2 degrees), or the time is up; the last step is snapped by the caller.
async function arrived(v, ms) {
  const [theta, phi, radius] = v.orbit.split(" ").map(parseFloat);
  const fov = parseFloat(v.fov), start = performance.now();
  while (performance.now() - start < ms) {
    const o = mv.getCameraOrbit(), deg = 180 / Math.PI;
    if (Math.abs(o.radius - radius) / radius < 0.003 && Math.abs(mv.getFieldOfView() - fov) / fov < 0.003
        && Math.abs(o.theta * deg - theta) < 0.2 && Math.abs(o.phi * deg - phi) < 0.2) return;
    await new Promise(requestAnimationFrame);
  }
}

function setCut(v) {
  $("match").style.setProperty("--cut", v);
  $("match-split").value = String(v);
}

function hideMatch() {
  matching = false;
  const m = $("match");
  m.classList.remove("on");
  m.hidden = true;
  viewEl.classList.remove("matching");
  mv.fieldOfView = mv.getAttribute("field-of-view");
}

$("match-split").addEventListener("input", (e) => setCut(Number(e.target.value)));
$("match-leave").onclick = () => {
  hideMatch();
  if (!current) return;
  const v = shot("desk", current);
  mv.interpolationDecay = 420;
  mv.cameraOrbit = v.orbit;
  mv.cameraTarget = v.target;
  setTimeout(() => { mv.interpolationDecay = 50; }, 2600);
};
addEventListener("keydown", (e) => { if (e.key === "Escape" && matching) $("match-leave").click(); });
new ResizeObserver(() => {
  if (!matching || !current?.camera) return;
  const v = layoutMatch();
  mv.cameraOrbit = v.orbit;
  mv.cameraTarget = v.target;
  mv.fieldOfView = v.fov;
  mv.jumpCameraToGoal();
}).observe(mv);

// The visitor's own drag or zoom wins: the build stops moving the camera, which answers at once.
let userMoved = false;
mv.addEventListener("camera-change", (e) => {
  if (e.detail?.source !== "user-interaction") return;
  userMoved = true;
  mv.interpolationDecay = 50;
});

// --- one's own photo: shown and scanned, then told how it is ------------------------------

async function fromPhoto(file) {
  last = { file };
  const gen = ++generation;
  const stale = () => gen !== generation;
  begin();
  let bitmap;
  try { bitmap = await createImageBitmap(file); } catch {
    notice("Fotot gick inte att öppna", "Den här webbläsaren kan inte öppna bilden. Spara den som JPEG eller PNG och försök igen.");
    return;
  }
  if (stale()) return;
  showPhotoOnStage(bitmap);
  const bytes = fetch("standard/model.glb").then((r) => r.arrayBuffer());
  await sweep("read", reduced ? 200 : 1400, stale);
  if (stale()) return;
  // The reader is still being trained, so the photo is not read yet: the page builds the standard
  // keyboard (publishing/make-standard.py), the same build any read keyboard gets, and says so.
  // Once the reader can tell a keyboard, only photos it calls one get here.
  let model;
  try {
    const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
    model = showModel(await bytes);
    progress("build", 0);
    await loaded;
  } catch {
    $("status").classList.remove("on");
    notice("Egna foton kan SeeTangent inte läsa än", "Vi tränar läsningen just nu. Testa ett av exemplen nedanför så länge.");
    setActions("ready-photo");
    return;
  }
  if (stale()) return;
  current = { id: "standard", standard: true, name: "Standardtangentbord", keys: STANDARD_KEYS, build: model.build,
              footprintMm: model.footprintMm, camera: null, photo: null, description: "standard/description.json" };
  mv.pause();
  mv.currentTime = 0;
  reveal();
}
const STANDARD_KEYS = 88;                                  // description/standard/standard-keyboard.json: a TKL ISO

function begin() {
  playing++;                                               // a build still narrating stops
  hideMatch();
  $("notice").hidden = true;
  stage.classList.add("busy");
  stage.classList.remove("has-mug");
  $("spec").classList.remove("on");
  setActions("busy");
  if (comparing) setComparing(false);
}

let stampTimer = 0;
function stamp(yes) {
  const el = $("stamp");
  el.className = `stamp ${yes ? "yes" : "no"}`;
  el.querySelector("b").textContent = yes ? "✓" : "✕";
  el.querySelector("span").textContent = yes ? "Tangentbord!" : "Inte tangentbord!";
  el.getBoundingClientRect();
  el.classList.add("show");
  clearTimeout(stampTimer);
  stampTimer = setTimeout(() => el.classList.remove("show"), 1600);
}

function notice(title, text) {
  $("notice-title").textContent = title;
  $("notice-text").textContent = text;
  $("notice").hidden = false;
  stage.classList.remove("busy");
  frame.disabled = true;
}

// --- the photo on the stage -------------------------------------------------------------

// The new photo goes in while its layer is hidden: something appearing is not a layout shift,
// but a visible box changing its proportions would be.
function showPhotoOnStage(bitmap) {
  const layer = $("photo");
  layer.hidden = true;
  viewEl.classList.remove("docked");
  frame.disabled = true;
  frame.style.transition = "none";
  frame.style.transform = "";
  frame.classList.remove("traced");
  frame.querySelector("canvas")?.remove();
  const canvas = Object.assign(document.createElement("canvas"), { width: bitmap.width, height: bitmap.height });
  canvas.getContext("bitmaprenderer").transferFromImageBitmap(bitmap);
  frame.prepend(canvas);
  frame.style.setProperty("--ar", (canvas.width / canvas.height).toFixed(4));
  $("trace").replaceChildren();
  layer.hidden = false;
}

// The keyboard's outline drawn round it, then every key, in a wave from the middle outward.
function traceOnPhoto({ outline, keys }) {
  const svg = $("trace"), NS = "http://www.w3.org/2000/svg";
  const path = (pts, cls, delay) => {
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", pts.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ") + " Z");
    p.setAttribute("class", cls);
    if (delay != null) p.style.animationDelay = `${delay}s`;
    svg.append(p);
  };
  path(outline, "edge");
  const mid = keys.reduce((s, q) => [s[0] + q[0][0], s[1] + q[0][1]], [0, 0]).map((v) => v / keys.length);
  const far = Math.max(...keys.map((q) => Math.hypot(q[0][0] - mid[0], q[0][1] - mid[1])));
  for (const q of keys) path(q, "key", reduced ? 0 : 0.15 + 0.9 * Math.hypot(q[0][0] - mid[0], q[0][1] - mid[1]) / far);
}

// Comparing does move the box, but only on a click. Each change animates from where the photo
// was, as one transform (as SeeKopp's).
function place({ docked = false, compare = false }) {
  const before = frame.getBoundingClientRect();
  viewEl.classList.toggle("compare", compare);
  viewEl.classList.toggle("docked", docked);
  frame.style.transition = "none";
  frame.style.transform = "";
  const natural = frame.getBoundingClientRect();
  const end = docked ? dockedTransform(natural) : "";
  if (!natural.width || reduced) { frame.style.transform = end; return; }
  frame.style.transform = `translate(${before.left - natural.left}px, ${before.top - natural.top}px) scale(${before.width / natural.width})`;
  frame.getBoundingClientRect();
  frame.style.transition = "transform 0.6s cubic-bezier(0.2, 0.8, 0.2, 1)";
  frame.style.transform = end;
}

function dockedTransform(natural) {
  const slot = viewEl.querySelector(".slot").getBoundingClientRect();
  const s = Math.min(slot.width / natural.width, slot.height / natural.height);
  frame.style.setProperty("--s", s.toFixed(4));
  return `translate(${slot.left - natural.left}px, ${slot.bottom - natural.height * s - natural.top}px) scale(${s})`;
}

new ResizeObserver(() => {
  if (!viewEl.classList.contains("docked")) return;
  frame.style.transition = "none";
  frame.style.transform = "";
  frame.style.transform = dockedTransform(frame.getBoundingClientRect());
}).observe(viewEl);

function setComparing(on) {
  comparing = on;
  frame.setAttribute("aria-pressed", String(on));
  frame.setAttribute("aria-label", on ? "Lägg tillbaka fotot i hörnet" : "Jämför med fotot");
  place({ compare: on, docked: !on && stage.classList.contains("has-mug") });
}

// --- wiring -------------------------------------------------------------------------------

const examples = [...document.querySelectorAll(".ex")];
const select = (button) => examples.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
for (const b of examples) b.onclick = () => { select(b); run(() => fromExample(b.dataset.example)); };

const upload = (f) => { if (f) { select(null); run(() => fromPhoto(f)); } };
$("file").onchange = (e) => { upload(e.target.files[0]); e.target.value = ""; };
for (const b of document.querySelectorAll(".pick")) b.onclick = () => usable(b) && $("file").click();
$("again").onclick = () => usable($("again")) && last && run(() => (last.example ? fromExample(last.example) : fromPhoto(last.file)));
$("notice-retry").onclick = () => { $("notice").hidden = true; examples[0].focus(); };
$("rebuild").onclick = () => usable($("rebuild")) && play();
addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("dragging"); });
addEventListener("dragleave", () => document.body.classList.remove("dragging"));
addEventListener("drop", (e) => { e.preventDefault(); document.body.classList.remove("dragging"); upload(e.dataTransfer.files[0]); });
frame.onclick = () => setComparing(!comparing);

// The buttons are always there; when one can't be used it says why.
const TIPS = {
  again: { on: "Gör om från samma foto", empty: "Välj ett foto först, så kan du göra om det", busy: "Vänta, tangentbordet byggs" },
  pick: { on: "Välj ett nytt foto", empty: "Lägg först till ett foto i rutan nedanför", busy: "Vänta, tangentbordet byggs" },
  save: { on: "Ladda ner 3D-modellen", empty: "Det finns inget tangentbord att ladda ner än", busy: "Vänta, tangentbordet byggs" },
  rebuild: { on: "Bygg tangentbordet igen", empty: "Det finns inget tangentbord än", busy: "Vänta, tangentbordet byggs" },
};
const usable = (el) => el.getAttribute("aria-disabled") !== "true";
function setActions(state) {
  const set = (el, key, on) => { el.setAttribute("aria-disabled", String(!on)); el.dataset.tip = TIPS[key][on ? "on" : state === "busy" ? "busy" : "empty"]; };
  set($("again"), "again", state === "ready" || state === "ready-photo");
  set(document.querySelector(".pill.pick"), "pick", state !== "busy" && state !== "empty");
  set($("save"), "save", state === "ready");
  set($("rebuild"), "rebuild", state === "ready");
}
setActions("empty");

// On a touch screen a tap on a button with a tip shows the tip for a moment.
let tipShown = null, tipTimer = 0;
document.addEventListener("pointerup", (e) => {
  if (e.pointerType !== "touch") return;
  const el = e.target.closest?.("[data-tip]");
  tipShown?.classList.remove("tip-open"); clearTimeout(tipTimer);
  if (!el) return;
  el.classList.add("tip-open"); tipShown = el;
  tipTimer = setTimeout(() => el.classList.remove("tip-open"), 2200);
});

const saveMenu = $("save-menu");
const openSaveMenu = (open) => { saveMenu.classList.toggle("open", open); $("save").setAttribute("aria-expanded", String(open)); };
$("save").onclick = () => usable($("save")) && openSaveMenu(!saveMenu.classList.contains("open"));
// The description: everything read from the photo, as keyboard/1, the input the builder and every
// later generator takes.
saveMenu.querySelector('[data-format="json"]').onclick = async (e) => {
  openSaveMenu(false);
  e.currentTarget.blur();
  if (!current?.description) return;
  const blob = await fetch(current.description).then((r) => r.blob());
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${current.id}.keyboard.json` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};

saveMenu.querySelector('[data-format="glb"]').onclick = async (e) => {
  openSaveMenu(false);
  e.currentTarget.blur();
  if (!current) return;
  const blob = await fetch(mv.src).then((r) => r.blob());
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${current.id}.glb` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
addEventListener("pointerdown", (e) => !saveMenu.contains(e.target) && openSaveMenu(false));
addEventListener("keydown", (e) => e.key === "Escape" && openSaveMenu(false));

function run(task) {
  task().catch((err) => {
    console.error(err);
    $("status").classList.remove("on");
    setActions(last ? "ready-photo" : "empty");
    notice("Något gick fel", "Försök igen, eller välj ett annat exempel.");
  });
}
