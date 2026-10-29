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
  const [bitmap, trace] = await Promise.all([
    fetch(`examples/${id}/photo.webp?v=${info.v}`).then((r) => r.blob()).then(createImageBitmap),
    fetch(`examples/${id}/trace.json?v=${info.v}`).then((r) => r.json()),
  ]);
  if (stale()) return;
  const loaded = new Promise((resolve) => mv.addEventListener("load", resolve, { once: true }));
  mv.src = `examples/${id}/model.glb?v=${info.v}`;         // loads while the photo is read; v: its content hash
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
  current = { id, name: info.name, keys: info.keys, build: info.build };
  mv.pause();
  mv.currentTime = 0;
  await wait(reduced ? 0 : 500);                           // the verdict has its moment
  if (stale()) return;
  reveal();
}

function reveal() {
  if (!comparing) place({ docked: true });                 // the photo shrinks into the corner slot
  frame.disabled = false;
  stage.classList.remove("busy");
  stage.classList.add("has-mug");
  $("stamp").classList.remove("show");
  play();
  $("speed").textContent = num(current.keys);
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
const BEATS = { plan: "Ritar planen", anatomy: "Alla delar", assemble: "Monterar", type: "Skriver SEETANGENT", done: "Klart" };
const CLOSE = { orbit: "-36deg 72deg 0.68m", target: "0m 0.07m -0.14m" };     // low over the plan
const DRIFT = { orbit: "-16deg 67deg 0.74m", target: "0m 0.085m -0.14m" };    // round the stack as it grows
const NEAR = { orbit: "-12deg 60deg 0.78m", target: "0m 0.045m -0.14m" };     // the board assembling and typing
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
  const home = { orbit: mv.getAttribute("camera-orbit"), target: mv.getAttribute("camera-target") };
  mv.pause();
  mv.currentTime = 0;
  if (reduced || !beats.length) {                           // no motion: the board as it stands
    mv.currentTime = end;
    mv.exposure = 1;
    progressDone();
    return;
  }
  const assemble = beats.find((b) => b.part === "assemble")?.at ?? end / 2;
  const built = beats.find((b) => b.part === "type")?.at ?? end;
  mv.interpolationDecay = 260;                              // the camera glides rather than snaps
  mv.cameraOrbit = CLOSE.orbit;
  mv.cameraTarget = CLOSE.target;
  mv.jumpCameraToGoal();
  mv.exposure = DIM;
  mv.play({ repetitions: 1 });
  let drifting = false, flown = false;
  const tick = () => {
    if (run !== playing) return;
    const t = mv.currentTime;
    const beat = beats.filter((b) => b.at <= t).pop() ?? beats[0];
    $("status").classList.add("on");
    $("status-text").textContent = beat.label;
    const f = Math.min(t / end, 1);
    $("status-pct").textContent = `${Math.round(f * 100)} %`;
    $("status-bar").style.transform = `scaleX(${f.toFixed(3)})`;
    if (!drifting && t >= 0.6) {
      drifting = true;
      mv.cameraOrbit = DRIFT.orbit;
      mv.cameraTarget = DRIFT.target;
    }
    if (!flown && t >= assemble) {                           // down to the board as it assembles
      flown = true;
      mv.cameraOrbit = NEAR.orbit;
      mv.cameraTarget = NEAR.target;
    }
    const light = Math.min(Math.max((t - (built - 0.9)) / 0.9, 0), 1);
    mv.exposure = DIM + (1 - DIM) * light * light * (3 - 2 * light);
    if (t >= end - 0.02 || (t > 0.2 && mv.paused)) {     // done: pull back to the whole desk
      mv.exposure = 1;
      mv.interpolationDecay = 420;
      mv.cameraOrbit = home.orbit;
      mv.cameraTarget = home.target;
      setTimeout(() => { if (run === playing) mv.interpolationDecay = 50; }, 2600);
      progressDone();
      return;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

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
  await sweep("read", reduced ? 200 : 1400, stale);
  if (stale()) return;
  $("status").classList.remove("on");
  notice("Egna foton kan SeeTangent inte läsa än", "Vi tränar läsningen just nu. Testa ett av exemplen nedanför så länge.");
  setActions("ready-photo");
}

function begin() {
  playing++;                                               // a build still narrating stops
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
