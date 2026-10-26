// The page: a click or an upload starts a generation, shown step by step on the stage.
// The photo appears, is scanned while the worker reads it, gets the fitted outline traced
// over it, and dissolves as the 3D mug prints up from the table. Everything heavy runs in
// the worker; the page only draws.

import { loadPhoto } from "./capture/load-photo.js";
import { readInWorker, buildInWorker, warm } from "./pipeline/client.js";
import { drawOutline } from "./reading/body-fit.js";
import { to3mf, toStl, toGlb } from "./building/export.js";
import { createViewer } from "./building/viewer.js";

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const num = (v, digits = 0) => v.toLocaleString("sv-SE", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const stage = $("stage"), viewEl = stage.querySelector(".view"), frame = $("frame");
let comparing = false;
let last = null;         // the last photo, { source, name }, for "Gör om"   // the photo beside the model, rather than docked in the corner
// WebGL starts when the first mug is shown, not while the page loads.
let viewer = null;
const view3d = () => (viewer ??= createViewer($("viewer"), { tint: getComputedStyle(document.body).color.match(/\d+/g).slice(0, 3).map((v) => v / 255).concat(0.9) }));
let current = null;      // { mug, solid, mesh, print, name, view }
let generation = 0;      // a newer click makes older work stale

// --- progress -------------------------------------------------------------------------

const LABELS = { read: "Läser fotot", build: "Bygger modellen", shade: "Skuggar", print: "Skriver ut" };
const SPANS = { read: [0, 0.55], build: [0.55, 0.66], shade: [0.66, 0.88], print: [0.88, 1] };
function progress(stageName, fraction) {
  const [a, b] = SPANS[stageName];
  const total = a + (b - a) * Math.min(Math.max(fraction, 0), 1);
  $("status").classList.add("on");
  $("status-text").textContent = LABELS[stageName];
  $("status-pct").textContent = `${Math.round(total * 100)} %`;
  $("status-bar").style.transform = `scaleX(${total.toFixed(3)})`;
}
const progressDone = () => { progress("print", 1); setTimeout(() => $("status").classList.remove("on"), 400); };

// --- generating -----------------------------------------------------------------------

async function fromPhoto(source, name) {
  last = { source, name };
  const gen = ++generation;
  const stale = () => gen !== generation;
  const started = performance.now();
  $("notice").hidden = true;
  stage.classList.add("busy");
  const photo = await loadPhoto(source);
  if (stale()) return;
  showPhotoOnStage(photo);
  progress("read", 0);
  const reading = await readInWorker(photo.work, (s, f) => !stale() && progress(s, f));
  if (stale()) return;
  if (reading.status !== "mug") {
    $("status").classList.remove("on");
    $("photo").hidden = true;
    setComparing(false, false);
    clearResult();
    notice(reading.message);
    return;
  }
  traceOnPhoto(reading);
  const view = { tilt: Math.asin(reading.camera.sinTilt), side: reading.camera.handleSide || 1 };
  const built = buildInWorker(reading.mug, size(), (s, f) => !stale() && progress(s, f),
    { pixels: { width: photo.full.width, height: photo.full.height, data: photo.full.data }, reading: { mug: reading.mug, camera: reading.camera } });
  const { solid, mesh, print } = await built;
  const took = performance.now() - started;
  await wait(Math.max(0, 900 - (performance.now() - started))); // let the trace finish drawing
  if (stale()) return;
  current = { mug: reading.mug, solid, mesh, print, name, view, took };
  await reveal(gen);
}

async function reveal(gen) {
  const { solid, mesh, mug, print, view } = current;
  if (!comparing) flip(() => viewEl.classList.add("docked")); // the photo shrinks into the corner
  frame.disabled = false;
  stage.classList.remove("busy");
  stage.classList.add("has-mug");
  const t0 = performance.now();
  const tick = () => {
    if (gen !== generation) return;
    const f = (performance.now() - t0) / 2600;
    progress("print", f);
    if (f < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  const done = view3d().show(mesh, solid, mug, print, view);
  showReport(solid);
  await done;
  if (gen === generation) progressDone();
  window.ready = true; // for publishing/capture.mjs
}

let sizeTimer = 0;
function rebuildAtNewSize() {
  clearTimeout(sizeTimer);
  sizeTimer = setTimeout(async () => {
    if (!current) return;
    const gen = ++generation;
    const { solid, mesh } = await buildInWorker(current.mug, size(), () => {});
    if (gen !== generation) return;
    Object.assign(current, { solid, mesh });
    view3d().show(mesh, solid, current.mug, undefined, current.view, { animate: false });
    showReport(solid);
  }, 250);
}

const size = () => Math.min(Math.max(Number($("size").value) || 80, 30), 250);
const seconds = (ms) => `${num(ms / 1000, 1)} s`;

function notice(text) {
  $("notice-text").textContent = `${text[0].toUpperCase()}${text.slice(1)}.`;
  $("notice").hidden = false;
  stage.classList.remove("busy");
}

// --- the photo on the stage -----------------------------------------------------------

function showPhotoOnStage(photo) {
  const layer = $("photo");
  layer.hidden = false;
  viewEl.classList.remove("docked");
  frame.disabled = true;
  frame.style.transform = "";
  frame.classList.remove("traced");
  frame.querySelector("canvas")?.remove();
  frame.prepend(photo.full.canvas);
  frame.style.setProperty("--ar", (photo.work.width / photo.work.height).toFixed(4));
  const svg = $("trace");
  svg.setAttribute("viewBox", `0 0 ${photo.work.width} ${photo.work.height}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.replaceChildren();
}

// Trace the fitted mug over the photo: the body's outline, the handle, the axis.
function traceOnPhoto(reading) {
  const { camera: c, mug } = reading;
  const svg = $("trace");
  const tilt = Math.asin(c.sinTilt);
  const top = Math.floor(c.baseY - c.heightPx * c.cosTilt - c.heightPx * c.sinTilt), bottom = Math.ceil(c.baseY + c.heightPx * c.sinTilt);
  const rows = []; for (let y = Math.max(top, 0); y <= bottom; y++) rows.push(y);
  const { width } = drawOutline({ tilt, persp: c.persp, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, rows, []);
  const right = [], left = [];
  rows.forEach((y, i) => { if (width[i] > 0.5) { right.push([c.axis + width[i], y]); left.push([c.axis - width[i], y]); } });
  const paths = [pathOf([...right, ...left.reverse()], true)];
  if (mug.handle) {
    const w = (y) => width[Math.min(Math.max(Math.round(y) - rows[0], 0), rows.length - 1)];
    const rimY = c.baseY - c.heightPx * c.cosTilt;
    const pts = mug.handle.path.map(([out, h]) => { const y = c.baseY - h * (c.baseY - rimY); return [c.axis + c.handleSide * (w(y) + out * c.heightPx), y]; });
    paths.push(pathOf(smoothPoints(pts), false));
  }
  const ns = "http://www.w3.org/2000/svg";
  const axis = document.createElementNS(ns, "path");
  axis.setAttribute("d", `M${c.axis},${top - 8} L${c.axis},${bottom + 8}`);
  axis.setAttribute("class", "axis");
  svg.append(axis);
  for (const d of paths) {
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", d);
    svg.append(p);
    const len = p.getTotalLength();
    p.style.strokeDasharray = `${len}`;
    p.style.strokeDashoffset = `${len}`;
    p.getBoundingClientRect(); // start the animation from the hidden state
    p.classList.add("draw");
  }
  frame.classList.add("traced");
}

const pathOf = (pts, closed) => pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ") + (closed ? " Z" : "");

function smoothPoints(pts, per = 10) {
  const out = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(i + 2, pts.length - 1)];
    for (let j = 0; j < per; j++) {
      const t = j / per, t2 = t * t, t3 = t2 * t;
      out.push([0, 1].map((k) => 0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)));
    }
  }
  out.push(pts[pts.length - 1]);
  return out;
}

// --- the photo's places: large, docked in the corner, or beside the model -------------

// Change where the photo sits, and animate it there from where it was: measure, change,
// measure, then one transform from the old box to the new (only transform is animated).
function flip(change) {
  const before = frame.getBoundingClientRect();
  change();
  const after = frame.getBoundingClientRect();
  if (!after.width || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  frame.style.transition = "none";
  frame.style.transform = `translate(${before.left - after.left}px, ${before.top - after.top}px) scale(${before.width / after.width})`;
  frame.getBoundingClientRect();
  frame.style.transition = "transform 0.6s cubic-bezier(0.2, 0.8, 0.2, 1)";
  frame.style.transform = "";
}

function setComparing(on, animate = true) {
  comparing = on;
  frame.setAttribute("aria-pressed", String(on));
  frame.setAttribute("aria-label", on ? "Lägg tillbaka fotot i hörnet" : "Jämför med fotot");
  const change = () => { viewEl.classList.toggle("compare", on); viewEl.classList.toggle("docked", !on && stage.classList.contains("has-mug")); };
  animate ? flip(change) : change();
}

// One line: the size it will print at and how long it took; a dot and a word or two for
// whether it prints as it is (the whole check on hover).
function showReport(solid) {
  const r = solid.report, { x, y, z } = r.sizeMm;
  $("dims").textContent = `${num(x)} × ${num(y)} × ${num(z)} mm`;
  $("time").textContent = current?.took ? `Klar på ${seconds(current.took)}` : "";
  $("spec").classList.add("on");
  const worst = r.checks.find((c) => c.level === "fail") ?? r.checks.find((c) => c.level === "warn");
  const verdict = $("verdict");
  verdict.className = `verdict ${worst?.level ?? "ok"}`;
  const short = worst ? worst.detail.split(": ").pop() : "redo att skriva ut";
  verdict.textContent = `${short[0].toUpperCase()}${short.slice(1)}`;
  verdict.title = [...r.checks.map((c) => c.detail), ...r.adjustments].join("\n");
  for (const id of ["dl-3mf", "dl-stl", "dl-glb", "again"]) $(id).disabled = false;
}

function clearResult() {
  $("spec").classList.remove("on");
  $("verdict").textContent = "";
  for (const id of ["dl-3mf", "dl-stl", "dl-glb"]) $(id).disabled = true;
}

// --- wiring ---------------------------------------------------------------------------

const examples = [...document.querySelectorAll(".ex")];
const select = (button) => examples.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
for (const b of examples) b.onclick = () => { select(b); run(() => fromPhoto(b.dataset.photo, b.dataset.photo.split("/").pop())); };

const upload = (f) => { if (f) { select(null); run(() => fromPhoto(f, f.name)); } };
$("file").onchange = (e) => upload(e.target.files[0]);
addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("dragging"); });
addEventListener("dragleave", () => document.body.classList.remove("dragging"));
addEventListener("drop", (e) => { e.preventDefault(); document.body.classList.remove("dragging"); upload(e.dataTransfer.files[0]); });

frame.onclick = () => setComparing(!comparing);

$("again").onclick = () => last && run(() => fromPhoto(last.source, last.name));
$("credits-open").onclick = () => $("credits").showModal();

const step = (d) => { $("size").value = size() + d; rebuildAtNewSize(); };
$("smaller").onclick = () => step(-5);
$("larger").onclick = () => step(5);
$("size").onchange = rebuildAtNewSize;

$("dl-3mf").onclick = () => save(to3mf(current.solid, current.mug), "3mf", "model/3mf");
$("dl-stl").onclick = () => save(toStl(current.solid), "stl", "model/stl");
$("dl-glb").onclick = async () => save(toGlb(current.mesh, current.mug, current.print && await png(current.print)), "glb", "model/gltf-binary");

function run(task) {
  task().catch((err) => { console.error(err); $("status").classList.remove("on"); $("photo").hidden = true; notice("något gick fel. Försök igen, eller prova ett annat foto"); });
}

function save(bytes, ext, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([bytes], { type }));
  a.download = `${(current.name || "mugg").replace(/\.[^.]+$/, "")}-${size()}mm.${ext}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function png({ width, height, data }) {
  const c = new OffscreenCanvas(width, height);
  c.getContext("2d").putImageData(new ImageData(new Uint8ClampedArray(data.buffer, data.byteOffset, data.byteLength), width, height), 0, 0);
  return new Uint8Array(await (await c.convertToBlob({ type: "image/png" })).arrayBuffer());
}

// Once the page has loaded: start the worker (it fetches the model and the geometry
// engine) and show the first example.
addEventListener("load", () => (window.requestIdleCallback ?? setTimeout)(() => { warm(); examples[0].click(); }));
