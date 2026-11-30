// SeeTangent's page: a click on an example "reads" its photo the way SeeKopp reads a cup (the
// photo large and scanned, the keyboard's outline and then every key traced on it, the verdict
// stamped), then the photo docks in the corner and the keyboard builds itself in 3D, part by part
// (the reference model's "build" animation). The examples are the 3D gold (eval/references/):
// read and built by hand. One's own photo is read in the browser by the trained reader
// (reading/: training/runs/<run>, exported by training/reader/export-js.py), its reading built
// in the browser too, and shown the same way; where the reader fails, the standard keyboard is
// built instead and the page says so. The photo never leaves the browser.
//
// The stage, its classes and its flight of the photo are the shared ones (web-shell's stage.css,
// as SeeKopp's main.js drives them). The 3D view is model-viewer for now, until the shared viewer
// (web-shell) takes over with a keyboard material and the build as a shader hook.
//
// A keyboard/1 description (what the reader outputs) is built here, in the browser, by the Python
// builder's twin (building/build-keyboard.js) and shown as the examples are; the examples keep
// their prebuilt GLBs.
//
// On an ISO layout the letters on the keys name the language better than the reader does (it mixes up the German
// and Nordic ones): after the first build, pass 2 (reading/letters.js, in the reader's worker) reads the keys right
// of P, L and 0, and where they name another language the reading is built again in it before it is shown.

import { buildKeyboard, buildStl, loadKit, planPassTwo } from "./building/build-keyboard.js";
import { buildBytes, warmBuilder } from "./building/build-client.js";
import { expand } from "./building/from-description.js";
import { asBytes, asJson, fetchAgain } from "./fetch-again.js";
import { applyPassTwo } from "./reading/letters.js";
import { applySplit } from "./reading/split-letters.js";
import { lettersInBrowser, readInBrowser, warm } from "./reading/reader-client.js";
import { describe, SAME_LANGUAGE } from "./reading/describe.js";
import { isKeyboardReading } from "./reading/reader-net.js";
import { listShared, loadShared, prepareShare, readSharedList, saveSharedList, shareKeyboard, shareUrl, takeBack, warmSharedImages } from "./sharing/share.js";

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const num = (v) => v.toLocaleString("sv-SE");
const stage = $("stage"), viewEl = stage.querySelector(".view"), frame = $("frame"), mv = $("viewer");
const renderShot = $("render-shot"), renderFrame = $("render-frame"), renderImg = $("render-img");
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
let comparing = false;   // the photo beside the model, rather than docked in the corner
let exploded = false;    // paused at the anatomy beat so the visitor can inspect every internal layer
let last = null;         // what was shown last, for "Gör om": { example }, { file } or { description }
let current = null;      // the model on screen: { id, name, keys, build, footprintMm, description, descObj, baseDesc, tuned }
let generation = 0;      // a newer click makes older work stale
let shareable = null;    // one's own photo, read and built: { file, reading, run }, what "Dela" sends
let readNow = null;      // the reading on screen (one's own photo or a shared one): { reading, run, description, ... }
let activeSharedId = null;
let hydrateTimer = 0;
let fadeToken = 0;
const sharedModelCache = new Map();                        // id -> built GLB & metadata for instant Prev/Next switching
let viewerReady = null;
function ensureViewer() {
  if (customElements.get("model-viewer")) return Promise.resolve();
  return (viewerReady ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.type = "module";
    s.src = "vendor/model-viewer@3.5.0/model-viewer.min.js";
    s.onload = () => customElements.whenDefined("model-viewer").then(resolve, reject);
    s.onerror = (e) => { viewerReady = null; s.remove(); reject(e); };   // the next one asks again
    document.head.append(s);
  }));
}
function showRenderShot(url, ar = 4 / 3) {
  fadeToken++;
  renderShot.classList.remove("fading");
  // Another picture's shape: the frame is put in anew with it, so no box on the page is seen changing (CLS 0).
  const shape = (value) => {
    const to = value.toFixed(4);
    if (renderFrame.style.getPropertyValue("--ar") === to) return;
    const focused = document.activeElement === renderFrame;
    renderFrame.remove();
    renderFrame.style.setProperty("--ar", to);
    renderShot.append(renderFrame);
    if (focused) renderFrame.focus({ preventScroll: true });
  };
  shape(ar);
  renderShot.hidden = false;
  viewEl.classList.add("shot-only");
  renderImg.onload = () => { if (renderImg.naturalWidth && renderImg.naturalHeight) shape(renderImg.naturalWidth / renderImg.naturalHeight); };
  renderImg.src = url;
}
function hideRenderShot(fade = false) {
  viewEl.classList.remove("shot-only");
  if (renderShot.hidden) return;
  const tok = ++fadeToken;
  if (fade && !reduced) {
    renderShot.classList.add("fading");
    setTimeout(() => { if (tok === fadeToken) { renderShot.hidden = true; renderShot.classList.remove("fading"); } }, 240);
  } else {
    renderShot.hidden = true;
    renderShot.classList.remove("fading");
  }
}
let webgpuOk = null;
const hasWebGpu = () => (webgpuOk ??= Boolean(navigator.gpu) ? navigator.gpu.requestAdapter().then(Boolean).catch(() => false) : Promise.resolve(false));
const vocabulary = () => fetchAgain("models/reader/model.json", asJson);   // the reader's names (describe()'s vocab), for a shared keyboard: a photo's reading brings them
let examplesAsked = null;                                                  // the examples' list, asked for again after it failed
const examplesInfo = () => (examplesAsked ??= fetchAgain("examples/examples.json", asJson, { cache: "no-cache" }).catch((err) => { examplesAsked = null; throw err; }));
examplesInfo().catch(() => {});

// --- progress -------------------------------------------------------------------------

const LABELS = { read: "Läser fotot", keys: "Hittar tangenterna", letters: "Läser detaljer och märken", build: "Bygger tangentbordet", done: "Klart" };
const SPANS = { read: [0, 0.35], keys: [0.35, 0.7], letters: [0.7, 0.8], build: [0.8, 1], done: [1, 1] };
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
  const info = (await examplesInfo()).find((e) => e.id === id);
  if (stale()) return;
  begin();
  const [bitmap, trace, bytes] = await Promise.all([
    fetchAgain(`examples/${id}/photo.webp?v=${info.v}`, (r) => r.blob()).then(createImageBitmap),
    fetchAgain(`examples/${id}/trace.json?v=${info.v}`, asJson),
    fetchAgain(`examples/${id}/model.glb?v=${info.v}`, asBytes),   // v: its content hash
    ensureViewer(),
  ]);
  if (stale()) return;
  const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
  const model = showModel(bytes);                          // loads while the photo is read
  await showPhotoOnStage(bitmap);
  if (stale()) return;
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
              description: `examples/${id}/description.json?v=${info.v}` };
  mv.pause();
  mv.currentTime = 0;
  await wait(reduced ? 0 : 500);                           // the verdict has its moment
  if (stale()) return;
  reveal();
}

// --- a description: built here, in the browser ---------------------------------------------

// A keyboard/1 description built into the animated 3D keyboard on the desk, then shown and
// narrated as an example is (its GLB carries the build). `photo` (an ImageBitmap) is the photo it
// was read from, docked in the corner as an example's; without one the stage shows the model alone.
async function fromDescription(description, photo = null, reading = null) {
  last = { description };
  const gen = ++generation;
  const stale = () => gen !== generation;
  begin();
  readNow = reading;
  if (photo) await showPhotoOnStage(photo);
  else $("photo").hidden = true;
  if (stale()) return;
  progress("build", 0);
  await new Promise(requestAnimationFrame);                // the status shows before the work starts
  const [bytes] = await Promise.all([buildKeyboard(description, await loadKit(), { compact: true }), ensureViewer()]);
  if (stale()) return;
  const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
  const model = showModel(bytes.buffer);
  await loaded;
  if (stale()) return;
  const id = String(description.id ?? "tangentbord").replace(/[^\w-]+/g, "-");
  current = { id, name: description.name ?? "", keys: keyCount(model), build: model.build, footprintMm: model.footprintMm,
              description: descriptionUrl(description), descObj: description, baseDesc: JSON.parse(JSON.stringify(description)), tuned: false };
  mv.pause();
  mv.currentTime = 0;
  reveal();
}
// A description can be handed in from the console, to see what any keyboard/1 description builds.
window.buildFromDescription = (description) => run(() => fromDescription(description));
// The keys a built keyboard has, from its build's beats.
const keyCount = (model) => model.build.beats.find((b) => b.part === "keys")?.count ?? 0;

// A built keyboard, from its GLB's bytes. Everything the page needs to show it and narrate its
// build comes from the file itself (the scene's extras.assembly, written by building/glb.js): the beats,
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

function reveal({ animate = true, reframe = false, sideBySide = false } = {}) {
  if (sideBySide) {
    comparing = true;
    viewEl.classList.add("compare");
    viewEl.classList.remove("docked");
    frame.setAttribute("aria-pressed", "true");
    frame.setAttribute("aria-label", "Visa bara 3D-modellen");
    frame.style.transition = "none";
    frame.style.transform = "";
  } else if (!comparing) {
    place({ docked: true });                               // the photo shrinks into the corner slot
  }
  frame.disabled = false;
  stage.classList.remove("busy");
  stage.classList.add("has-mug");
  $("stamp").classList.remove("show");
  if (animate) {
    exploded = false;
    updateExplodeButton();
    play();
  } else {
    playing++;
    mv.exposure = 1;
    const end = current?.build?.durationS ?? mv.duration ?? 0;
    seekModel(exploded ? anatomyTime(current?.build, end) : end);
    if (reframe && current) {
      userMoved = false;
      const target = view(exploded ? "stack" : "rest", current);
      mv.cameraOrbit = target.orbit;
      mv.cameraTarget = target.target;
      mv.jumpCameraToGoal();
    }
    $("status").classList.remove("on");
  }
  $("speed").textContent = num(current.keys);
  $("spec-text").textContent = current.standard ? "tangenter i vårt standardtangentbord – ditt foto gick inte att läsa"
    : current.read ? (current.details ? `tangenter · ${current.details}` : current.sharedId ? "tangenter · delat tangentbord" : "tangenter, lästa från ditt foto")
    : "tangenter, var och en på sin plats";
  $("spec").classList.add("on");
  setActions("ready");
  window.ready = true;                                     // for capturing the page when it is done
}

const anatomyTime = (build, end) => {
  const beat = (build?.beats ?? []).find((b) => b.part === "anatomy");
  return beat ? Math.min(beat.at + 0.45, end) : end * 0.4;
};

function updateExplodeButton() {
  const btn = $("explode");
  btn.setAttribute("aria-pressed", String(exploded));
  btn.setAttribute("aria-label", exploded ? "Sätt ihop tangentbordet" : "Visa sprängskiss");
  if (usable(btn)) btn.dataset.tip = exploded ? "Sätt ihop tangentbordet" : "Visa sprängskiss (alla lager)";
}

function seekModel(t) {
  const d = mv.duration || current?.build?.durationS || t;
  const clamped = Math.max(0, Math.min(t, d > 0.01 ? d - 0.005 : d));
  mv.timeScale = 1;
  mv.play();
  mv.currentTime = clamped;
  mv.pause();
}

function setExploded(on) {
  if (!current) return;
  exploded = on;
  playing++;
  $("status").classList.remove("on");
  const end = current.build?.durationS ?? mv.duration ?? 0;
  seekModel(on ? anatomyTime(current.build, end) : end);
  mv.exposure = 1;
  const target = view(on ? "stack" : "rest", current);
  mv.interpolationDecay = 320;
  mv.cameraOrbit = target.orbit;
  mv.cameraTarget = target.target;
  setTimeout(() => { mv.interpolationDecay = 50; }, 1200);
  updateExplodeButton();
}

// The keyboard builds itself (the model's "build" animation, building/assembly.js): its plan drawn on the
// mat, every part grown in an exploded stack, the stack held, then assembled from the bottom up,
// powered on, and a word typed on it. The page narrates it in the status box, part by part, moves
// the camera three times, slowly (the stack, the assembly, a last settle on the board), and brings
// the room's light up as the board powers on.
// Every part the builder grows (building/internals.js's layers) has its Swedish name; one without a name here is
// shown as "Del" and named in the console, so the builder's own names never reach the page.
const PARTS = { case: "Hölje", "layer:pcb": "Kretskort", "layer:plate": "Stålplatta", "layer:membrane-bottom": "Undre membran",
  "layer:spacer": "Distansark", "layer:membrane-top": "Övre membran", "layer:domeweb": "Kupolmatta", "layer:backplate": "Bottenplatta",
  stabs: "stabilisatorer", keys: "tangenter" };
const partName = (part) => {
  if (PARTS[part]) return PARTS[part];
  console.warn("a part with no Swedish name:", part);
  return "Del";
};
const SWITCHES = { "mx-plate-pcb": "brytare", "rubber-dome-membrane": "gummikupoler", "scissor-membrane": "saxar" };
const BEATS = { plan: "Ritar planen", traces: "Kopparbanorna trycks", components: "Dioder, rad för rad", controller: "Styrkrets och USB-C",
  anatomy: "Alla delar", assemble: "Monterar", power: "Ström på", type: "Skriver SEETANGENT", texture: "Fotot läggs på", done: "Klart" };
// The views, each aimed at the keyboard (the setting centres it on the origin) from an azimuth and a
// polar angle, round what it must hold: the board's footprint and a height above the mat (h). The
// exploded stack from low at the side; the assembly with the caps still above the board; the board
// at rest. The camera's distance follows the SeeLab apps' one rule (view).
const VIEWS = {
  stack: { az: -30, polar: 66, h: (b) => (b.liftMm?.key ?? 140) / 1000 + 0.025 },
  board: { az: -18, polar: 60, h: (b) => (b.liftMm?.key ?? 140) / 2000 + 0.02 },
  rest: { az: -12, polar: 57, h: () => 0.03 },
};
// How much of the view the subject fills: the share of the view's smaller side, the same for every
// SeeLab app (web-shell's stage.css --frame-share; SeeKopp frames its cup and spouts by it), read
// from the stage so the sites cannot drift apart.
const frameShare = () => parseFloat(getComputedStyle(mv).getPropertyValue("--frame-share")) || 0.625;
// The camera for a view: the distance at which the view's box (the footprint seen from its angle,
// and its height), by its larger side, fills frameShare of the view's smaller side, as SeeKopp's
// fit does; with the view's own field of view (model-viewer widens it on screens taller than the
// scene, so it is read, not assumed).
function view(name, info) {
  const v = VIEWS[name];
  const w = (info.footprintMm?.width ?? 440) / 1000, d = (info.footprintMm?.depth ?? 140) / 1000;
  const h = v.h(info.build ?? {});
  const box = mv.getBoundingClientRect();
  const aspect = box.width / Math.max(box.height, 1);
  const a = v.az * Math.PI / 180, p = v.polar * Math.PI / 180;
  const across = w * Math.abs(Math.cos(a)) + d * Math.abs(Math.sin(a));
  const deep = d * Math.abs(Math.cos(a)) + w * Math.abs(Math.sin(a));
  const up = h * Math.sin(p) + deep * Math.cos(p);
  const tv = Math.tan((mv.getFieldOfView?.() || 32) * Math.PI / 360), th = tv * aspect;
  const r = Math.max(across, up) / 2 / (frameShare() * Math.min(tv, th)) + deep / 2 * Math.sin(p);
  const radius = Math.min(Math.max(r, 0.2), 2.4);
  return { orbit: `${v.az}deg ${v.polar}deg ${radius.toFixed(3)}m`, target: `0m ${(h / 2).toFixed(3)}m 0m` };
}

// The camera's script for a build, from its beats: three moves, each long and calm. The stack from
// the start (the plan on the mat below it); as it assembles, down to the board with the caps above;
// as it powers on, a slow settle onto the board at rest, which it keeps while it types and to the end.
// Each is [time, view, how slowly it glides (model-viewer's interpolation decay, ms)].
function script(beats, end) {
  const at = (part, fallback) => beats.find((b) => b.part === part)?.at ?? fallback;
  const assemble = at("assemble", end * 0.45);
  return [[assemble, "board", 900], [Math.max(at("power", end * 0.8) - 0.4, assemble + 1), "rest", 1800]];
}
const DIM = 0.55;                                          // the room's light while the board is built
let playing = 0;

function beatLabels(build) {
  let n = 0;
  return (build?.beats ?? []).map((b) => {
    if (BEATS[b.part]) return { ...b, label: BEATS[b.part] };
    const no = String(++n).padStart(2, "0");
    const name = b.part === "switches" ? SWITCHES[build.internals] ?? "brytare" : partName(b.part);
    return { ...b, label: `${no} · ${b.count ? `${num(b.count)} ${name}` : name}` };
  });
}

function play() {
  const run = ++playing;
  const build = current?.build;
  const beats = beatLabels(build);
  const end = build?.durationS ?? mv.duration;
  const aim = (name, decay) => {
    if (!current || userMoved) return;
    const v = view(name, current);
    if (decay) mv.interpolationDecay = decay;
    mv.cameraOrbit = v.orbit;
    mv.cameraTarget = v.target;
  };
  mv.pause();
  mv.timeScale = 1;
  mv.currentTime = 0;
  userMoved = false;
  if (reduced || !beats.length) {                           // no motion: the board as it stands
    seekModel(end);
    mv.exposure = 1;
    aim("rest");
    mv.jumpCameraToGoal();
    progressDone();
    return;
  }
  const at = (part, fallback) => beats.find((b) => b.part === part)?.at ?? fallback;
  const built = at("power", at("type", end)) + 0.6;        // the room lights up with the power
  aim("stack");
  mv.jumpCameraToGoal();
  mv.exposure = DIM;
  mv.play({ repetitions: 1 });
  const cues = script(beats, end);
  const tick = () => {
    if (run !== playing) return;
    const t = mv.currentTime;
    const beat = beats.filter((b) => b.at <= t).pop() ?? beats[0];
    $("status").classList.add("on");
    $("status-text").textContent = beat.label;
    const f = Math.min(t / end, 1);
    $("status-pct").textContent = `${Math.round(f * 100)} %`;
    $("status-bar").style.transform = `scaleX(${f.toFixed(3)})`;
    while (cues.length && t >= cues[0][0]) {               // the next view, unless the visitor took the camera
      const [, name, decay] = cues.shift();
      aim(name, decay);
    }
    const light = Math.min(Math.max((t - (built - 0.9)) / 0.9, 0), 1);
    mv.exposure = DIM + (1 - DIM) * light * light * (3 - 2 * light);
    if (t >= end - 0.02 || (t > 0.2 && mv.paused)) {     // done: the camera keeps its last, slow settle
      mv.exposure = 1;
      setTimeout(() => { if (run === playing && !userMoved) mv.interpolationDecay = 50; }, 4000);
      progressDone();
      return;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

// The visitor's own drag or zoom wins: the build stops moving the camera, which answers at once.
let userMoved = false;
mv.addEventListener("camera-change", (e) => {
  if (e.detail?.source !== "user-interaction") return;
  userMoved = true;
  mv.interpolationDecay = 50;
});

// --- one's own photo: shown and scanned, then told how it is ------------------------------

// borrowed: an example's photo, which is not the visitor's to share
async function fromPhoto(file, borrowed = false) {
  last = { file, borrowed };
  const gen = ++generation;
  const stale = () => gen !== generation;
  begin();
  let bitmap;
  try { bitmap = await createImageBitmap(file); } catch {
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));   // an earlier message is gone before this one shows
    if (stale()) return;
    last = current = null;
    clearStage();
    notice("Fotot gick inte att öppna", "Den här webbläsaren kan inte öppna bilden. Spara den som JPEG eller PNG och försök igen.");
    setActions("failed");                                  // "Nytt foto" only
    return;
  }
  if (stale()) return;
  await showPhotoOnStage(bitmap);
  if (stale()) return;
  // Start Pass 1 reading, builder kit (setting.glb + fonts + layouts) and 3D viewer in parallel!
  const read = readInBrowser(file).catch((err) => { console.warn("reading failed:", err); return null; });
  warmBuilder();
  const kitReady = loadKit().catch((err) => { console.warn("loading kit failed:", err); return null; });
  const viewerLoad = ensureViewer().catch(() => {});
  await sweep("read", reduced ? 160 : 600, stale);
  if (stale()) return;
  const reading = await creep("keys", read, stale);
  if (stale()) return;
  let bytes = null, readBuilt = false;
  if (reading) {
    console.info("read:", reading.reading, `(${reading.backend}, ${reading.ms} ms)`);   // the names and how sure, for whoever tries it
    if (!isKeyboardReading(reading.reading)) {
      frame.classList.add("traced");
      $("status").classList.remove("on");
      stamp(false);
      notice("Det ser inte ut som ett tangentbord", "Fotot ser inte ut att visa ett tangentbord. Prova ett tydligare foto ovanifrån, eller välj ett av exemplen nedanför.");
      setActions("ready-photo");
      return;
    }
    frame.classList.add("traced");
    traceOnPhoto({ outline: reading.reading.corners, keys: [] });
    stamp(true);
    const due = lettersDue(reading);                       // pass 2: language, per-key accents, media row, half row, missing caps
    progress(due ? "letters" : "build", 0);
    await new Promise(requestAnimationFrame);              // the status shows before the build starts
    const names = reading.vocab, kit = await kitReady;     // names: the reader's (describe()'s vocab)
    if (stale()) return;
    try {
      if (!kit) throw new Error("builder kit unavailable");
      let photo = null, camera = null, details = "", pass2Data = null;
      if (due) {
        const plan = await planPassTwo(reading.description, kit);
        const pass2 = await creep("letters", lettersOf(file, reading, plan)
          .catch((err) => { console.warn("pass 2 failed:", err); return null; }), stale);
        if (stale()) return;
        pass2Data = pass2;
        if (!pass2) details = "detaljerna gick inte att läsa den här gången, prova Gör om";
        const same = (l) => SAME_LANGUAGE[l] ?? l;
        if (pass2?.language && same(pass2.language) !== same(reading.reading.picked.language)) {
          reading.reading = { ...reading.reading, picked: { ...reading.reading.picked, language: pass2.language } };
          reading.description = { ...describe(reading.reading.picked, reading.reading.colours, names, reading.run), name: reading.description.name };
        }
        // On a layout that is only near, keys that look special in numbers are the layout's misses.
        if (pass2 && reading.reading.guessed && Object.keys(pass2.personal ?? {}).length > 6) pass2.personal = {};
        if (pass2) {
          const applied = applyLetters(reading.description, pass2, expand, kit.library);
          if (applied.changed) {
            reading.description = applied.description;
            details = applied.summary;
            if (applied.needsPhoto && pass2.photo && pass2.camera) {
              photo = pass2.photo;
              camera = pass2.camera;
            }
          }
        }
      }
      progress("build", 0.3);
      bytes = await buildBytes(reading.description, { compact: true, metal: isMetalFinish(reading.description.case?.finish), photo, camera });
      if (stale()) return;                                 // what this one read must not become what Dela sends
      readBuilt = true;
      if (readBuilt) {
        shareable = borrowed ? null : { file, reading: reading.reading, run: reading.run };
        readNow = { reading: reading.reading, run: reading.run, description: reading.description, vocab: names, photo, camera, details, pass2: pass2Data };
      }
    } catch (err) {
      console.warn("building the reading failed:", err);
    }
    if (stale()) return;                                   // a newer click owns the page now
  }
  let model;
  try {
    await viewerLoad;
    await ensureViewer();
    bytes ??= await fetchAgain("standard/model.glb", asBytes);
    if (stale()) return;
    const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
    model = showModel(bytes);
    progress("build", 0);
    await loaded;
  } catch {
    if (stale()) return;
    $("status").classList.remove("on");
    notice("Fotot gick inte att bygga", "Något gick fel när tangentbordet skulle byggas. Testa ett annat foto eller ett av exemplen nedanför.");
    setActions("ready-photo");
    return;
  }
  if (stale()) return;
  current = readBuilt
    ? { id: "mitt-tangentbord", read: true, name: "Ditt tangentbord", keys: keyCount(model), build: model.build, footprintMm: model.footprintMm,
        description: descriptionUrl(readNow.description), descObj: readNow.description, details: readNow.details || "", photo: readNow.photo, camera: readNow.camera }
    : { id: "standard", standard: true, name: "Standardtangentbord", keys: STANDARD_KEYS, build: model.build,
        footprintMm: model.footprintMm, description: "standard/description.json", descObj: null, details: "" };
  mv.pause();
  mv.currentTime = 0;
  reveal();
}
// Pass 2 on WebGPU for any unibody reading: aligner + key reader for ISO language, per-key personal colours,
// stickers/novelties/artisans (photo-printed), wear, rotary encoders, missing keycaps, media icons & case decals.
// The answer is waited for from when their networks (15 MB) are here, and those for a slow network's while.
const LETTERS_WAIT = 18000, LETTERS_LOAD = 45000;
const ALTERNATIVES_WAIT = 6000;   // more for a board that may be another layout (a full-size Mac is read twice), ms
const lettersDue = (reading) => reading.backend === "webgpu";
const applyLetters = (description, r, ...how) => (r.split ? applySplit : applyPassTwo)(description, r, ...how);
function lettersOf(file, reading, plan) {
  const split = reading.reading.picked.split === "split";    // split boards: per-key cap colours and missing caps only (split-letters.js)
  const job = {
    ...(split ? { split } : {}),
    corners: reading.reading.corners, keys: plan.keys,
    caseMm: plan.caseMm,
    extentU: plan.extentU ?? null,
    alternatives: plan.alternatives ?? [],
    caseColour: reading.reading.colours?.case ?? null,
    alphaCap: reading.reading.colours?.alphaCap ?? null,
    modCap: reading.reading.colours?.modifierCap ?? null,
    alphaLegend: reading.reading.colours?.alphaLegend ?? null,
    iso: reading.description.layout?.standard === "iso",
  };
  let loaded;
  const ready = new Promise((resolve) => { loaded = resolve; });
  const late = Promise.race([ready.then(() => "reading"), wait(LETTERS_LOAD)]).then((state) => state && wait(LETTERS_WAIT + (plan.alternatives?.length ? ALTERNATIVES_WAIT : 0))).then(() => null);
  const said = lettersInBrowser(file, job, loaded).then((r) => {
    console.info("pass2:", { lang: r.language, layout: r.layoutRef ?? null, accents: Object.keys(r.accents ?? {}).length, legends: Object.keys(r.legendColours ?? {}).length,
      personal: Object.keys(r.personal ?? {}).length, decals: (r.caseDecals ?? []).length, media: Object.keys(r.mediaIcons ?? {}).length,
      missing: Object.keys(r.missing ?? {}).length, halfRow: r.halfRow?.due ?? false, marks: r.marks, share: +r.share.toFixed(3), ms: r.ms, times: r.times });
    return split ? { ...r, split } : r;
  });
  return Promise.race([said, late]).catch((err) => { console.warn("pass2 failed:", err); return null; });
}

// The description as a file to download ("Ladda ner beskrivningen"), for a keyboard built here.
let descriptionBlob = null;
function descriptionUrl(description) {
  if (descriptionBlob) URL.revokeObjectURL(descriptionBlob);
  descriptionBlob = URL.createObjectURL(new Blob([JSON.stringify(description, null, 1)], { type: "application/json" }));
  return descriptionBlob;
}

const isMetalFinish = (finish) => ["anodised", "brushed", "brushed-metal", "copper"].includes(finish);
async function ensureDescription() {
  if (!current) return null;
  if (!current.descObj && current.description) {
    current.descObj = await fetch(current.description).then((r) => r.json());
  }
  return current.descObj;
}
const STANDARD_KEYS = 88;                                  // description/standard/standard-keyboard.json: a TKL ISO

// A stage's progress while waiting on something of unknown length: it creeps toward the end (half
// way in about two seconds) and runs out when the work is done. Resolves to the work's result.
async function creep(stageName, work, stale) {
  let done = false, result;
  work.then((r) => { done = true; result = r; });
  const start = performance.now();
  while (!done) {
    if (stale()) return null;
    progress(stageName, 1 - Math.exp(-(performance.now() - start) / 2800));
    await new Promise(requestAnimationFrame);
  }
  progress(stageName, 1);
  return result;
}

function begin() {
  playing++;                                               // a build still narrating stops
  clearTimeout(hydrateTimer);
  hideRenderShot(false);
  stage.classList.remove("instant-dark");
  shareable = null;
  readNow = null;
  exploded = false;
  updateExplodeButton();
  $("notice").hidden = true;
  $("stamp").classList.remove("show");
  stage.classList.add("busy");
  stage.classList.remove("has-mug");
  $("spec").classList.remove("on");
  setActions("busy");
  if (comparing) {
    $("photo").hidden = true;                               // moved while it is not drawn: nothing on the page is seen to jump
    setComparing(false);
  }
}

// The stage without a photo or a keyboard.
function clearStage() {
  $("photo").hidden = true;
  frame.querySelector("canvas")?.remove();
  frame.querySelector("img.photo-img")?.remove();
  $("trace").replaceChildren();
  viewEl.classList.remove("compare", "docked");
  stage.classList.remove("has-mug", "instant-dark", "busy");
  comparing = false;
  $("spec").classList.remove("on");
  $("status").classList.remove("on");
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

function notice(title, text, own = true) {                    // own: about the visitor's own photo
  $("notice-title").textContent = title;
  $("notice-text").textContent = text;
  $("notice-tip").hidden = !own;
  $("notice").hidden = false;
  stage.classList.remove("busy");
  frame.disabled = true;
}

// --- the photo on the stage -------------------------------------------------------------

// The new photo goes in while its layer is hidden: something appearing is not a layout shift,
// but a visible box changing its proportions would be. When a photo is already shown (docked after
// an example), the layer is hidden for a drawn frame first: hidden and shown again in one task, the
// browser would only see the box change shape.
async function showPhotoOnStage(bitmap) {
  const layer = $("photo");
  const gen = generation;
  layer.hidden = true;
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  if (gen !== generation) return;                          // a newer click shows its own photo
  viewEl.classList.remove("docked");
  frame.disabled = true;
  frame.style.transition = "none";
  frame.style.transform = "";
  frame.classList.remove("traced");
  frame.querySelector("canvas")?.remove();
  frame.querySelector("img.photo-img")?.remove();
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

function setPhotoImmediate(bitmap) {
  const layer = $("photo");
  frame.style.transition = "none";
  frame.style.transform = "";
  frame.classList.add("traced");
  frame.querySelector("canvas")?.remove();
  frame.querySelector("img.photo-img")?.remove();
  const canvas = Object.assign(document.createElement("canvas"), { width: bitmap.width, height: bitmap.height });
  canvas.getContext("bitmaprenderer").transferFromImageBitmap(bitmap);
  frame.prepend(canvas);
  frame.style.setProperty("--ar", (canvas.width / canvas.height).toFixed(4));
  $("trace").replaceChildren();
  layer.hidden = false;
}

function setPhotoUrl(url, ar = null) {
  const layer = $("photo");
  frame.style.transition = "none";
  frame.style.transform = "";
  frame.classList.add("traced");
  frame.querySelector("canvas")?.remove();
  let img = frame.querySelector("img.photo-img");
  if (!img) {
    img = Object.assign(document.createElement("img"), { className: "photo-img", alt: "", decoding: "async" });
    frame.prepend(img);
  }
  // Another photo's shape: the frame is put in anew with it, so no box on the page is seen changing (CLS 0).
  const shape = (value) => {
    const to = value.toFixed(4);
    if (frame.style.getPropertyValue("--ar") === to) return;
    const focused = document.activeElement === frame;
    frame.remove();
    frame.style.setProperty("--ar", to);
    layer.append(frame);
    if (focused) frame.focus({ preventScroll: true });
  };
  if (ar && Number.isFinite(ar) && ar > 0.2 && ar < 5) shape(ar);
  img.onload = () => { if (img.isConnected && img.naturalWidth && img.naturalHeight) shape(img.naturalWidth / img.naturalHeight); };
  img.src = url;
  $("trace").replaceChildren();
  layer.hidden = false;
  return img;
}

function setComparing(on) {
  comparing = on;
  frame.setAttribute("aria-pressed", String(on));
  frame.setAttribute("aria-label", on ? "Visa bara 3D-modellen" : "Jämför med fotot");
  place({ compare: on, docked: !on && stage.classList.contains("has-mug") });
}

// --- wiring -------------------------------------------------------------------------------

const dock = stage.querySelector(".dock");
const examples = [...dock.querySelectorAll(".ex")];
const select = (button) => examples.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
async function fromLiveExample(id) {
  const gen = ++generation;
  const blob = await fetchAgain(`examples/live/${encodeURIComponent(id)}/photo.webp`, (r) => r.blob());
  if (gen !== generation) return;                            // a newer click while the photo came
  const file = new File([blob], `${id}.webp`, { type: blob.type || "image/webp" });
  run(() => fromPhoto(file, true));                          // its own generation, so its own errors are shown
  if (last?.file === file) last.liveExample = id;
}
function openDockButton(b) {
  exitSharedMode(true);
  select(b);
  run(() => (b.dataset.liveExample ? fromLiveExample(b.dataset.liveExample) : fromExample(b.dataset.example)));
}
for (const b of examples) b.onclick = () => openDockButton(b);

const upload = (f) => { if (f) { exitSharedMode(true); select(null); run(() => fromPhoto(f)); } };
$("file").onchange = (e) => { upload(e.target.files[0]); e.target.value = ""; };
for (const b of document.querySelectorAll(".pick")) b.onclick = () => usable(b) && $("file").click();
$("again").onclick = () => usable($("again")) && last && run(() => (last.example ? fromExample(last.example)
  : last.shared ? fromShared(last.shared, { animate: true })
  : last.description ? fromDescription(last.description) : fromPhoto(last.file, last.borrowed)));
$("notice-retry").onclick = () => { $("notice").hidden = true; if (dock.classList.contains("shared-mode")) exitSharedMode(true); examples[0].focus(); };
$("rebuild").onclick = () => {
  if (!usable($("rebuild"))) return;
  if (current?.previewOnly && current.sharedId) {
    run(() => hydrateShared3d(current.sharedId, { playAnimation: true, showProgress: true }));
    return;
  }
  if (comparing) setComparing(false);
  exploded = false;
  updateExplodeButton();
  play();
};
$("explode").onclick = () => {
  if (!usable($("explode"))) return;
  if (current?.previewOnly && current.sharedId) {
    run(() => hydrateShared3d(current.sharedId, { explode: true, showProgress: true }));
    return;
  }
  setExploded(!exploded);
};
renderFrame.onclick = () => {
  if (current?.previewOnly && current.sharedId) {
    run(() => hydrateShared3d(current.sharedId, { showProgress: true }));
  }
};
addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("dragging"); });
addEventListener("dragleave", () => document.body.classList.remove("dragging"));
addEventListener("drop", (e) => { e.preventDefault(); document.body.classList.remove("dragging"); upload(e.dataTransfer.files[0]); });
addEventListener("paste", (e) => {
  const file = [...(e.clipboardData?.files ?? [])].find((f) => f.type.startsWith("image/"));
  if (file) upload(file);
});
frame.onclick = () => {
  if (current?.previewOnly && current.sharedId && comparing) {
    run(() => hydrateShared3d(current.sharedId, { uncompare: true, showProgress: true }));
    return;
  }
  setComparing(!comparing);
};

// The buttons are always there; when one can't be used it says why.
const TIPS = {
  again: { on: "Gör om från samma foto", empty: "Välj ett foto först, så kan du göra om det", busy: "Vänta, tangentbordet byggs" },
  pick: { on: "Välj ett nytt foto", empty: "Lägg först till ett foto i rutan nedanför", busy: "Vänta, tangentbordet byggs" },
  save: { on: "Ladda ner 3D-modellen", empty: "Det finns inget tangentbord att ladda ner än", busy: "Vänta, tangentbordet byggs" },
  rebuild: { on: "Spela upp bygganimationen", empty: "Det finns inget tangentbord än", busy: "Vänta, tangentbordet byggs" },
  explode: { on: "Visa sprängskiss (alla lager)", empty: "Det finns inget tangentbord än", busy: "Vänta, tangentbordet byggs" },
  share: { on: "Dela fotot och tangentbordet med andra", empty: "Lägg till ett eget foto först, så kan du dela det", busy: "Vänta, tangentbordet byggs" },
};
const usable = (el) => el.getAttribute("aria-disabled") !== "true";
function setActions(state) {
  const set = (el, key, on) => { el.setAttribute("aria-disabled", String(!on)); el.dataset.tip = TIPS[key][on ? "on" : state === "busy" ? "busy" : "empty"]; };
  set($("again"), "again", state === "ready" || state === "ready-photo");
  set(document.querySelector(".pill.pick"), "pick", state !== "busy" && state !== "empty");
  set($("save"), "save", state === "ready");
  set($("rebuild"), "rebuild", state === "ready");
  set($("explode"), "explode", state === "ready");
  set($("share"), "share", state === "ready" && Boolean(shareable));
  if (state === "ready" && exploded) updateExplodeButton();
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
async function ensureHydratedForSave() {
  if (current?.previewOnly && current.sharedId) await hydrateShared3d(current.sharedId, { showProgress: true });
  return Boolean(current && !current.previewOnly);
}
saveMenu.querySelector('[data-format="json"]').onclick = async (e) => {
  openSaveMenu(false);
  e.currentTarget.blur();
  if (!(await ensureHydratedForSave()) || !current?.description) return;
  const blob = await fetch(current.description).then((r) => r.blob());
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${current.id}.keyboard.json` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};

saveMenu.querySelector('[data-format="glb-clean"]').onclick = async (e) => {
  openSaveMenu(false);
  e.currentTarget.blur();
  if (!current) return;
  const saveBtn = $("save");
  saveBtn.setAttribute("aria-busy", "true");
  try {
    if (!(await ensureHydratedForSave())) return;
    const desc = await ensureDescription();
    const bytes = await buildKeyboard(desc, await loadKit(), { desk: false, compact: true, keep: desc.keys?.some((k) => /missing/.test(k.state ?? "")) ? [""] : ["case", "key:"], metal: isMetalFinish(desc?.case?.finish), photo: current.photo ?? null, camera: current.camera ?? null });
    const blob = new Blob([bytes], { type: "model/gltf-binary" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${current.id}-modell.glb` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } finally {
    saveBtn.removeAttribute("aria-busy");
  }
};

saveMenu.querySelector('[data-format="stl"]').onclick = async (e) => {
  openSaveMenu(false);
  e.currentTarget.blur();
  if (!current) return;
  const saveBtn = $("save");
  saveBtn.setAttribute("aria-busy", "true");
  try {
    if (!(await ensureHydratedForSave())) return;
    const desc = await ensureDescription();
    const bytes = await buildStl(desc, await loadKit());
    const blob = new Blob([bytes], { type: "model/stl" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${current.id}.stl` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } finally {
    saveBtn.removeAttribute("aria-busy");
  }
};

saveMenu.querySelector('[data-format="glb"]').onclick = async (e) => {
  openSaveMenu(false);
  e.currentTarget.blur();
  if (!(await ensureHydratedForSave()) || !mv.src) return;
  const blob = await fetch(mv.src).then((r) => r.blob());
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${current.id}.glb` });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
addEventListener("pointerdown", (e) => {
  if (!saveMenu.contains(e.target)) openSaveMenu(false);
});
addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  openSaveMenu(false);
  if (saveMenu.contains(document.activeElement)) document.activeElement.blur();   // focus inside keeps it open (stage.css)
});

// A page the browser makes ahead of a click (Speculation-Rules, publishing/build.mjs) does nothing heavy before it is shown.
const shown = document.prerendering ? new Promise((resolve) => document.addEventListener("prerenderingchange", resolve, { once: true })) : Promise.resolve();

// On the main page (not a shared gallery link), warm the 3D viewer and reader weights once idle.
// On ?delad=<id>, skip eager warming so the two printscreens load first with zero contention.
addEventListener("load", async () => {
  await shown;
  if (new URLSearchParams(location.search).has("delad")) return;
  (window.requestIdleCallback ?? ((f) => setTimeout(f, 3000)))(() => { ensureViewer().catch(() => {}); warm(); warmBuilder(); }, { timeout: 4000 });
}, { once: true });

function run(task) {
  const work = task(), gen = generation;
  work.catch((err) => {
    console.error(err);
    if (gen !== generation) return;                          // a newer click owns the page
    $("status").classList.remove("on");
    setActions(last ? "ready-photo" : "empty");
    notice("Något gick fel", "Försök igen, eller välj ett annat exempel.");
  });
}

// --- sharing (sharing/share.js; the server is keyboard-from-photo/sharing/) ---------------------------

// "Dela": one's own photo, smart-cropped and shrunk, and what was read from it go to the gallery (Delade),
// only when the visitor says yes in the dialog, and only if the server's check sees a keyboard in it.
// Opening the dialog pre-encodes the JPEG in the background so confirming sends immediately.
const dialog = $("share-dialog");
const showShareState = (state) => { dialog.dataset.state = state; };
// Snaps model-viewer to the finished, fully-lit rest frame for capturing a crisp shared 3D printscreen,
// then restores the live animation/camera right after toBlob() finishes.
async function snapViewerToRestForCapture() {
  if (!current || !customElements.get("model-viewer")) return null;
  const end = current.build?.durationS ?? mv.duration ?? 0;
  const wasPaused = mv.paused;
  const prevTime = mv.currentTime;
  const prevExposure = mv.exposure;
  const prevOrbit = mv.cameraOrbit;
  const prevTarget = mv.cameraTarget;
  const needsSnap = !wasPaused || exploded || prevExposure < 0.98 || Math.abs(prevTime - end) > 0.2;
  if (!needsSnap) return null;
  seekModel(end);
  mv.exposure = 1;
  const rest = view("rest", current);
  mv.cameraOrbit = rest.orbit;
  mv.cameraTarget = rest.target;
  mv.jumpCameraToGoal();
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  return () => {
    mv.exposure = prevExposure;
    mv.cameraOrbit = prevOrbit;
    mv.cameraTarget = prevTarget;
    mv.jumpCameraToGoal();
    if (wasPaused) seekModel(prevTime);
    else { mv.currentTime = prevTime; mv.play({ repetitions: 1 }); }
  };
}

$("share").onclick = () => {
  if (!usable($("share")) || !shareable) return;
  if (shareable.id) { $("share-link").value = shareUrl(shareable.id); showShareState("done"); }
  else {
    shareable.prepared ??= prepareShare(shareable.file, shareable.reading.corners, mv, snapViewerToRestForCapture).catch(() => null);
    showShareState("ask");
  }
  $("share-copy").textContent = "Kopiera";
  dialog.showModal();
};
$("share-yes").onclick = async () => {
  if (dialog.dataset.state !== "ask" || !shareable) return;
  const what = shareable;
  showShareState("sending");
  $("share-yes").textContent = "Delar …";
  let result;
  try {
    const prepared = what.prepared ? await what.prepared : null;
    result = await shareKeyboard({ bitmap: prepared ? null : await createImageBitmap(what.file), prepared, reading: what.reading, run: what.run, keys: current?.keys ?? null });
  } catch (err) { console.warn("share failed:", err); result = { error: "failed" }; }
  $("share-yes").textContent = "Dela";
  if (result.id) {
    what.id = result.id;
    sharedRecords = null;
    $("share-link").value = shareUrl(result.id);
    showShareState("done");
  } else showShareState(result.error);
};
$("share-copy").onclick = async () => {
  const url = $("share-link").value;
  if (navigator.share) {
    try { await navigator.share({ url, title: "Mitt tangentbord på SeeTangent" }); return; } catch (err) { if (err?.name === "AbortError") return; }
  }
  try { await navigator.clipboard.writeText(url); $("share-copy").textContent = "Kopierat"; } catch { $("share-link").select(); }
};
$("share-undo").onclick = async () => {
  const id = shareable?.id;
  if (id && (await takeBack(id))) { shareable.id = null; sharedRecords = null; sharedModelCache.delete(id); showShareState("gone"); }
  else showShareState("failed");
};
for (const b of dialog.querySelectorAll("[data-close]")) b.onclick = () => dialog.close();

// --- shared-records navigator (instant in-place switching across wide, tall & phone screens) ----------

let sharedRecords = null;          // [{ id, shared, w, h }]
let sharedCursor = null;
let sharedListPromise = null;

async function ensureSharedRecords(activeId) {
  if (!sharedRecords) {
    const cached = readSharedList();
    if (cached?.items?.length) {
      sharedRecords = cached.items;
      sharedCursor = cached.cursor ?? null;
    }
  }
  if (!sharedRecords) {
    sharedListPromise ??= listShared().then((page) => {
      sharedRecords = page.items ?? [];
      sharedCursor = page.cursor ?? null;
      saveSharedList(sharedRecords, sharedCursor);
      return sharedRecords;
    }).catch(() => []).finally(() => { sharedListPromise = null; });
    await sharedListPromise;
  }
  if (activeId && sharedRecords && !sharedRecords.some((r) => r.id === activeId)) {
    sharedRecords = [{ id: activeId, shared: new Date().toISOString() }, ...sharedRecords];
  }
  return sharedRecords ?? [];
}

async function loadMoreSharedRecords() {
  if (!sharedCursor || sharedListPromise) return;
  sharedListPromise = listShared(sharedCursor).then((page) => {
    const known = new Set((sharedRecords ?? []).map((r) => r.id));   // a link's own keyboard is put first before its page is listed
    sharedRecords = [...(sharedRecords ?? []), ...(page.items ?? []).filter((r) => !known.has(r.id))];
    sharedCursor = page.cursor ?? null;
    saveSharedList(sharedRecords, sharedCursor);
    if (activeSharedId) renderSharedDock(activeSharedId);
  }).catch(() => {}).finally(() => { sharedListPromise = null; });
  await sharedListPromise;
}

function exitSharedMode(clearUrl = false) {
  const left = activeSharedId && current?.previewOnly ? current.sharedId : null, gen = generation;
  // Its 3D was not there yet: it is made unless something else is shown instead.
  if (left) setTimeout(() => { if (gen === generation && current?.sharedId === left && current.previewOnly) hydrateShared3d(left, { showProgress: true }).catch(() => $("status").classList.remove("on")); });
  activeSharedId = null;
  clearTimeout(hydrateTimer);
  hideRenderShot(false);
  if (dock.classList.contains("shared-mode")) {
    dock.classList.remove("shared-mode");
    dock.setAttribute("aria-label", "Exempelfoton");
    dock.replaceChildren(...examples);
  }
  if (clearUrl && new URLSearchParams(location.search).has("delad")) {
    const u = new URL(location.href);
    u.searchParams.delete("delad");
    history.pushState({}, "", u.pathname + u.search);
  }
}

// The dock's strip of shared keyboards: made once per list and then only told which one is shown, so a flip
// touches a few attributes and no picture is made again.
let sharedDock = null;             // { items, cursor, buttons, prev, next, meta, strip }
function renderSharedDock(id) {
  const items = sharedRecords ?? [];
  if (!sharedDock || sharedDock.items !== items || sharedDock.cursor !== sharedCursor || !sharedDock.strip.isConnected) sharedDock = makeSharedDock(items);
  const { buttons, prev, next, meta, strip } = sharedDock;
  const idx = items.findIndex((r) => r.id === id);
  buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(i === idx)));
  prev.disabled = idx <= 0;
  next.disabled = idx < 0 || (idx >= items.length - 1 && !sharedCursor);
  if (meta) meta.textContent = idx >= 0 ? `${idx + 1} / ${items.length}${sharedCursor ? "+" : ""}` : "";
  requestAnimationFrame(() => buttons[idx]?.isConnected && strip.scrollTo({ left: buttons[idx].offsetLeft - strip.offsetLeft - (strip.clientWidth - buttons[idx].offsetWidth) / 2, behavior: reduced ? "auto" : "smooth" }));
  warmNeighbourShots(id);          // the neighbours' pictures, so a flip has them already
  if (idx >= items.length - 3 && sharedCursor) loadMoreSharedRecords();
}

function flipShared(dir) {
  if (!activeSharedId) return;                               // left for a photo or an example meanwhile
  const list = sharedRecords ?? [], to = list.findIndex((r) => r.id === activeSharedId) + dir;
  if (to >= 0 && to < list.length) run(() => fromShared(list[to].id, { push: true }));
}

function makeSharedDock(items) {
  dock.classList.add("shared-mode");
  dock.setAttribute("aria-label", "Delade tangentbord");
  const chevron = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
  const prev = Object.assign(document.createElement("button"), { type: "button", className: "dock-nav", innerHTML: chevron("M15 6l-6 6 6 6") });
  prev.setAttribute("aria-label", "Föregående delade tangentbord");
  prev.onclick = () => flipShared(-1);
  const next = Object.assign(document.createElement("button"), { type: "button", className: "dock-nav", innerHTML: chevron("M9 6l6 6-6 6") });
  next.setAttribute("aria-label", "Nästa delade tangentbord");
  next.onclick = async () => {
    const list = sharedRecords ?? [];
    const from = activeSharedId;
    if (list.findIndex((r) => r.id === from) >= list.length - 2 && sharedCursor) await loadMoreSharedRecords();
    if (from === activeSharedId) flipShared(1);
  };
  const strip = document.createElement("div");
  strip.className = "dock-strip";
  const buttons = items.map((item, i) => {
    const btn = Object.assign(document.createElement("button"), { type: "button", className: "ex" });
    btn.setAttribute("aria-label", `Delat tangentbord ${i + 1} av ${items.length}`);
    const img = Object.assign(document.createElement("img"), { src: `api/delade/${encodeURIComponent(item.id)}/bild`, alt: "", width: 48, height: 48, loading: i < 8 ? "eager" : "lazy", decoding: "async" });
    btn.append(img);
    btn.addEventListener("pointerenter", () => warmSharedImages(item.id, item.render !== false), { once: true, passive: true });
    btn.onclick = () => { if (item.id !== activeSharedId) run(() => fromShared(item.id, { push: true })); };
    return btn;
  });
  strip.append(...buttons);
  const meta = items.length > 1 ? Object.assign(document.createElement("span"), { className: "dock-meta" }) : null;
  const exit = Object.assign(document.createElement("button"), { type: "button", className: "dock-exit", textContent: "Exempel" });
  exit.setAttribute("aria-label", "Visa exempeltangentbord");
  exit.onclick = () => exitSharedMode(true);
  dock.replaceChildren(prev, strip, next, ...(meta ? [meta] : []), exit);
  return { items, cursor: sharedCursor, buttons, prev, next, meta, strip };
}

// Keyboard arrow navigation between shared records (or examples) when not typing or using a select/dialog.
addEventListener("keydown", (e) => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  if (dialog.open || e.metaKey || e.ctrlKey || e.altKey) return;
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName ?? "")) return;
  const dir = e.key === "ArrowRight" ? 1 : -1;
  if (activeSharedId && sharedRecords?.length > 1) {
    const idx = sharedRecords.findIndex((r) => r.id === activeSharedId);
    const target = idx + dir;
    if (target >= 0 && target < sharedRecords.length) {
      e.preventDefault();
      run(() => fromShared(sharedRecords[target].id, { push: true }));
    }
  } else if (last?.example || last?.liveExample) {
    const idx = examples.findIndex((b) => (b.dataset.example && b.dataset.example === last.example) || (b.dataset.liveExample && b.dataset.liveExample === last.liveExample));
    if (idx >= 0) {
      const target = (idx + dir + examples.length) % examples.length;
      e.preventDefault();
      openDockButton(examples[target]);
    }
  }
});

// A shared keyboard that is gone: nothing of it is left on the page, and the examples are back.
function sharedMissing(id) {
  last = current = null;
  sharedRecords = sharedRecords?.filter((r) => r.id !== id) ?? null;
  playing++;
  exitSharedMode(true);
  clearStage();
  notice("Det delade tangentbordet finns inte", "Det kan ha tagits bort, eller lästs av en äldre version av appen. Välj ett exempel eller lägg till ett eget foto.", false);
  setActions("failed");
}

const sharedBuildJobs = new Map();

// Builds one shared keyboard into a cached GLB + metadata (shared between active opens and background prebuild).
function buildSharedRecord(id, onProgress = null) {
  if (sharedModelCache.has(id)) return Promise.resolve(sharedModelCache.get(id));
  const running = sharedBuildJobs.get(id);
  if (running) {
    if (onProgress) { running.hear.add(onProgress); if (running.phase) onProgress(running.phase); }
    return running.job;
  }
  const mine = { hear: new Set(onProgress ? [onProgress] : []), phase: null, job: null };
  const say = (phase) => { mine.phase = phase; for (const f of mine.hear) f(phase); };
  mine.job = (async () => {
    const [shared, net, kit, gpu] = await Promise.all([
      loadShared(id),
      vocabulary().catch(() => null),
      loadKit(),
      hasWebGpu(),
    ]);
    const ref = shared?.reading?.picked?.ref;
    if (!shared || !net || !net.refForm?.[ref]) {
      shared?.bitmap?.close?.();
      return { missing: true, ref };
    }
    say("photo");
    const runName = shared.run ?? net.run;
    let description = describe({ ...shared.reading.picked }, shared.reading.colours, net, runName);
    description.name = "Delat tangentbord";
    let photo = null, camera = null, details = "", pass2Data = null;

    const canPass2 = gpu && Array.isArray(shared.reading.corners) && shared.reading.corners.length === 4 && shared.blob;
    if (canPass2) {
      say("letters");
      const fakeReading = { reading: shared.reading, description, run: runName, backend: "webgpu" };
      const pass2 = await planPassTwo(description, kit)
        .then((plan) => lettersOf(shared.blob, fakeReading, plan))
        .catch((err) => { console.warn("shared pass2 failed:", err); return null; });
      pass2Data = pass2;
      if (pass2) {
        const applied = applyLetters(description, pass2, expand, kit.library);
        if (applied.changed) {
          description = applied.description;
          details = applied.summary;
          if (applied.needsPhoto && pass2.photo && pass2.camera) {
            photo = pass2.photo;
            camera = pass2.camera;
          }
        }
      }
    }
    say("build");
    const bytes = await buildBytes(description, { compact: true, metal: isMetalFinish(description.case?.finish), photo, camera });
    const entry = { blob: shared.blob, reading: shared.reading, run: runName, description, vocab: net, bytes, photo, camera, details, pass2: pass2Data };
    if (sharedModelCache.size >= 24) sharedModelCache.delete(sharedModelCache.keys().next().value);
    sharedModelCache.set(id, entry);
    return entry;
  })().finally(() => { sharedBuildJobs.delete(id); });
  sharedBuildJobs.set(id, mine);
  return mine.job;
}

function warmNeighbourShots(id) {
  const items = sharedRecords ?? [];
  const idx = items.findIndex((r) => r.id === id);
  if (idx < 0) return;
  for (const offset of [1, -1, 2, -2]) {
    const nb = items[idx + offset];
    if (nb) warmSharedImages(nb.id, nb.render !== false);
  }
}

// Hydrates the interactive 3D engine (model-viewer.min.js) + GLB for a shared keyboard AFTER the two
// printscreens are already visible, or immediately when the visitor clicks replay / explode / 3D / download.
let activeHydration = null;
async function hydrateShared3d(id, { playAnimation = false, explode = false, uncompare = false, showProgress = false, silent = false } = {}) {
  const gen = generation;
  const stale = () => gen !== generation || (activeSharedId !== id && current?.sharedId !== id);
  if (activeHydration && activeHydration.id === id && !playAnimation && !explode && !uncompare && silent) return activeHydration.promise;

  const task = (async () => {
    // It moves on slowly within a step; how long each one takes is not known.
    let phase = "keys", part = 0;
    const tick = showProgress ? setInterval(() => { if (stale()) return clearInterval(tick); part += (0.95 - part) * 0.05; progress(phase, part); }, 200) : 0;
    if (showProgress) progress(phase, 0);
    const [built] = await Promise.all([
      buildSharedRecord(id, showProgress ? (at) => { if (at === "letters" || at === "build") { phase = at; part = 0; } } : null),
      ensureViewer(),
    ]).finally(() => clearInterval(tick));
    if (stale()) return false;
    if (!built || built.missing) {
      if (!silent) {
        if (built?.ref) console.warn("shared keyboard not buildable here:", built.ref);
        sharedMissing(id);
      }
      return false;
    }
    readNow = { reading: built.reading, run: built.run, description: built.description, vocab: built.vocab, photo: built.photo, camera: built.camera, details: built.details, pass2: built.pass2 };
    const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
    const model = showModel(built.bytes);
    await loaded;
    if (stale()) return false;
    current = {
      id: `delad-${id.slice(-6)}`, sharedId: id, previewOnly: false, read: true, name: "Delat tangentbord",
      keys: keyCount(model), build: model.build, footprintMm: model.footprintMm,
      description: descriptionUrl(built.description), descObj: built.description, details: built.details, photo: built.photo, camera: built.camera,
    };
    mv.pause();
    mv.currentTime = 0;
    const animate = playAnimation;
    const sideBySide = !animate && !uncompare && comparing;
    reveal({ animate, reframe: !animate, sideBySide });
    hideRenderShot(!animate);
    if (explode) setExploded(true);
    else if (uncompare && comparing) setComparing(false);
    return true;
  })();

  activeHydration = { id, promise: task };
  try { return await task; }
  finally { if (activeHydration?.promise === task) activeHydration = null; }
}

const waitImage = (img) => new Promise((resolve) => {
  if (img.complete) return resolve(img.naturalWidth > 0);
  const done = (ok) => { img.removeEventListener("load", onLoad); img.removeEventListener("error", onErr); resolve(ok); };
  const onLoad = () => done(true);
  const onErr = () => done(false);
  img.addEventListener("load", onLoad, { once: true });
  img.addEventListener("error", onErr, { once: true });
});

// A shared keyboard (?delad=<id>, from Delade or a link): immediately shows BOTH printscreens side by side
// (original photo + 3D render printscreen) without waiting for model-viewer or the animation engine, then
// loads the interactive 3D / animation engine in the background after the visitor settles (or on click).
async function fromShared(id, { push = false, animate = false } = {}) {
  last = { shared: id };
  activeSharedId = id;
  clearTimeout(hydrateTimer);
  if (push) history.pushState({ delad: id }, "", `./?delad=${encodeURIComponent(id)}`);
  const gen = ++generation;
  const stale = () => gen !== generation;

  playing++;
  shareable = null;
  readNow = null;
  exploded = false;
  updateExplodeButton();
  $("notice").hidden = true;

  const rec = (sharedRecords ?? []).find((r) => r.id === id) ?? null;
  const recAr = rec?.w && rec?.h ? rec.w / rec.h : null;
  const hasStoredRender = rec ? rec.render !== false : true;
  ensureSharedRecords(id).then(() => {
    if (stale() || activeSharedId !== id) return;
    renderSharedDock(id);
    warmNeighbourShots(id);
  });

  // Fast path: two instant printscreens side by side, 3D/animation engine deferred after!
  if (!animate && hasStoredRender) {
    comparing = true;
    viewEl.classList.add("compare");
    viewEl.classList.remove("docked");
    frame.disabled = false;
    frame.setAttribute("aria-pressed", "true");
    frame.setAttribute("aria-label", "Visa bara 3D-modellen");
    stage.classList.remove("busy");
    stage.classList.add("instant-dark", "has-mug");
    $("status").classList.remove("on");

    const photoEl = setPhotoUrl(`api/delade/${encodeURIComponent(id)}/bild`, recAr);
    showRenderShot(`api/delade/${encodeURIComponent(id)}/modell`);

    const cached = sharedModelCache.get(id);
    const cachedKeys = cached?.description?.keys?.length ?? rec?.keys ?? 0;
    current = {
      id: `delad-${id.slice(-6)}`, sharedId: id, previewOnly: true, read: true, name: "Delat tangentbord",
      keys: cachedKeys,
    };
    $("speed").textContent = cachedKeys ? num(cachedKeys) : "";
    $("spec-text").textContent = cached?.details ? `tangenter · ${cached.details}`
      : cachedKeys ? "tangenter · delat tangentbord" : "Delat tangentbord · klicka på 3D för att vrida";
    $("spec").classList.add("on");
    setActions("ready");

    const [photoOk, renderOk] = await Promise.all([waitImage(photoEl), waitImage(renderImg)]);
    if (stale()) return;

    if (photoOk && renderOk) {
      // Lightweight metadata fetch populates exact key count while printscreens are already painted.
      fetch(`api/delade/${encodeURIComponent(id)}`).then((r) => (r.ok ? r.json() : null)).then((meta) => {
        if (stale() || activeSharedId !== id || !current?.previewOnly || !meta) return;
        if (meta.keys) {
          current.keys = meta.keys;
          $("speed").textContent = num(meta.keys);
          $("spec-text").textContent = "tangenter · delat tangentbord";
        }
      }).catch(() => {});
      window.ready = true;
      warmNeighbourShots(id);
      // Load the 3D & animation engine quietly AFTER the visitor settles (never slowing down flips).
      await shown;
      if (stale()) return;
      hydrateTimer = setTimeout(() => {
        if (!stale() && activeSharedId === id && current?.previewOnly) {
          hydrateShared3d(id, { silent: true }).catch(() => {});
        }
      }, 500);
      return;
    }
    if (!photoOk) {
      sharedMissing(id);
      return;
    }
    // Older shared record without a stored 3D printscreen: fall through smoothly to direct 3D hydration.
    hideRenderShot(false);
  }

  // Fallback / explicit animation replay: hydrate 3D engine & GLB directly.
  await shown;
  if (stale()) return;
  if (animate) {
    begin();
    ensureSharedRecords(id).then(() => { if (!stale() && activeSharedId === id) renderSharedDock(id); });
  } else {
    comparing = true;
    viewEl.classList.add("compare");
    viewEl.classList.remove("docked");
    setPhotoUrl(`api/delade/${encodeURIComponent(id)}/bild`, recAr);
    stage.classList.add("has-mug");
    setActions("busy");
  }
  await hydrateShared3d(id, { playAnimation: animate, showProgress: true });
}

// Touch swipe left/right on phones to flip between shared keyboards in two-printscreen mode.
let swipeStart = null;
const flippable = (el) => current?.previewOnly || frame.contains(el);   // once the 3D is there a drag on it turns it; the photo still flips
viewEl.addEventListener("touchstart", (e) => {
  if (!activeSharedId || !flippable(e.target) || !(sharedRecords?.length > 1) || e.touches.length !== 1) return;
  swipeStart = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: performance.now() };
}, { passive: true });
viewEl.addEventListener("touchend", (e) => {
  if (!swipeStart || !activeSharedId || !(sharedRecords?.length > 1)) { swipeStart = null; return; }
  const touch = e.changedTouches[0];
  const dx = touch.clientX - swipeStart.x, dy = touch.clientY - swipeStart.y, dt = performance.now() - swipeStart.t;
  swipeStart = null;
  if (dt > 600 || Math.abs(dx) < 48 || Math.abs(dx) < Math.abs(dy) * 1.4) return;
  const idx = sharedRecords.findIndex((r) => r.id === activeSharedId);
  const target = idx + (dx < 0 ? 1 : -1);
  if (target >= 0 && target < sharedRecords.length) run(() => fromShared(sharedRecords[target].id, { push: true }));
}, { passive: true });

addEventListener("popstate", () => {
  const id = new URLSearchParams(location.search).get("delad");
  if (id) run(() => fromShared(id, { push: false }));
  else exitSharedMode(false);
});

const sharedId = new URLSearchParams(location.search).get("delad");
if (sharedId) run(() => fromShared(sharedId, { push: false }));
