// The page: a click or an upload starts a generation, shown step by step on the stage.
// The photo appears, is scanned while the worker reads it, gets the fitted outline traced
// over it, and dissolves as the 3D mug prints up from the table.

import { EXAMPLES } from "./description/examples.js";
import { radiusAt } from "./description/mug.js";
import { loadPhoto } from "./capture/load-photo.js";
import { readInWorker, buildInWorker } from "./pipeline/client.js";
import { drawOutline } from "./reading/body-fit.js";
import { projectPrint } from "./building/print-texture.js";
import { to3mf, toStl } from "./building/export.js";
import { createViewer } from "./building/viewer.js";

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const viewer = createViewer($("viewer"));
let current = null;      // { mug, solid, name, print, view }
let generation = 0;      // a newer click makes older work stale

// --- progress -------------------------------------------------------------------------

const LABELS = { read: "Läser fotot", build: "Bygger en utskrivbar modell", shade: "Skuggar", print: "Skriver ut" };
const SHAPE_NAMES = { "moomin-0.3l": "Mumin 0,3 l", latte: "Latte", bellied: "Bukig", espresso: "Espresso", "enamel-camp": "Emalj", "tapered-tall": "Hög och smal", footed: "På fot", beaker: "Bägare" };
const num = (v, digits = 0) => v.toLocaleString("sv-SE", { minimumFractionDigits: digits, maximumFractionDigits: digits });
let spans = {};
function progressStart(withPhoto) {
  spans = withPhoto
    ? { read: [0, 0.55], build: [0.55, 0.66], shade: [0.66, 0.88], print: [0.88, 1] }
    : { build: [0, 0.2], shade: [0.2, 0.75], print: [0.75, 1] };
  for (const li of $("steps").children) {
    li.hidden = !(li.dataset.step in spans);
    li.className = "";
  }
  $("progress").hidden = false;
  progressSet(Object.keys(spans)[0], 0);
}
function progressSet(stage, fraction) {
  const [a, b] = spans[stage] ?? [0, 1];
  const total = a + (b - a) * Math.min(Math.max(fraction, 0), 1);
  $("progress-fill").style.width = `${(total * 100).toFixed(1)}%`;
  $("progress-pct").textContent = `${Math.round(total * 100)} %`;
  $("progress-label").textContent = LABELS[stage];
  const order = Object.keys(spans);
  for (const li of $("steps").children) {
    const i = order.indexOf(li.dataset.step), at = order.indexOf(stage);
    li.className = i < at ? "done" : i === at ? "active" : "";
  }
}
function progressEnd() {
  $("progress-fill").style.width = "100%";
  $("progress-pct").textContent = "100 %";
  for (const li of $("steps").children) li.className = "done";
  setTimeout(() => { $("progress").hidden = true; }, 500);
}

// --- generating -----------------------------------------------------------------------

async function fromPhoto(source, name) {
  const gen = ++generation;
  const stale = () => gen !== generation;
  $("notice").hidden = true;
  $("stage").classList.add("busy");
  const photo = await loadPhoto(source);
  if (stale()) return;
  showPhotoOnStage(photo);
  progressStart(true);
  const reading = await readInWorker(photo.work, (stage, f) => !stale() && progressSet(stage, f));
  if (stale()) return;
  describeReading(photo, reading);
  if (reading.status !== "mug") {
    $("progress").hidden = true;
    notice(reading.message);
    return;
  }

  traceOnPhoto(reading);
  const view = { tilt: Math.asin(reading.camera.sinTilt), side: reading.camera.handleSide || 1 };
  const print = projectPrint(photo, reading);
  const [solid] = await Promise.all([
    buildInWorker(reading.mug, size(), (stage, f) => !stale() && progressSet(stage, f)),
    wait(1100), // let the trace finish drawing
  ]);
  if (stale()) return;
  await reveal(solid, reading.mug, print, view, name, gen);
}

async function fromShape(name) {
  const gen = ++generation;
  $("notice").hidden = true;
  $("photo-layer").hidden = true;
  $("stage").classList.add("busy");
  const mug = EXAMPLES[name];
  $("overlay").getContext("2d").clearRect(0, 0, $("overlay").width, $("overlay").height);
  $("message").className = "reading";
  $("message").textContent = "En exempelform, inte läst från ett foto.";
  $("facts").replaceChildren();
  progressStart(false);
  const solid = await buildInWorker(mug, size(), (stage, f) => gen === generation && progressSet(stage, f));
  if (gen !== generation) return;
  await reveal(solid, mug, null, { tilt: 0.3, side: 1 }, name, gen);
}

async function reveal(solid, mug, print, view, name, gen) {
  current = { mug, solid, name, print, view };
  $("photo-layer").classList.add("leaving");
  $("stage").classList.remove("busy");
  const started = performance.now();
  const tick = () => {
    if (gen !== generation || $("progress").hidden) return;
    progressSet("print", (performance.now() - started) / 2600);
    if (performance.now() - started < 2600) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  const done = viewer.show(solid, mug, print, view);
  setTimeout(() => { if (gen === generation) { $("photo-layer").hidden = true; $("photo-layer").classList.remove("leaving"); } }, 900);
  showReport(solid);
  await done;
  if (gen === generation) progressEnd();
}

async function rebuildAtNewSize() {
  if (!current) return;
  const gen = ++generation;
  const solid = await buildInWorker(current.mug, size(), () => {});
  if (gen !== generation) return;
  current.solid = solid;
  viewer.show(solid, current.mug, current.print, current.view, { animate: false });
  showReport(solid);
}

const size = () => Number($("size").value) || 80;

function notice(text) {
  const n = $("notice");
  n.innerHTML = "";
  n.append(Object.assign(document.createElement("strong"), { textContent: "Kunde inte göra en mugg av det här fotot" }), text,
    Object.assign(document.createElement("div"), { className: "tip", textContent: "Fungerar bäst med muggen från sidan, handtaget åt vänster eller höger, mot en enfärgad bakgrund." }));
  n.hidden = false;
  $("stage").classList.remove("busy");
}

// --- the photo on the stage -----------------------------------------------------------

function showPhotoOnStage(photo) {
  const layer = $("photo-layer"), frame = $("photo-frame");
  layer.hidden = false;
  layer.classList.remove("leaving");
  frame.classList.remove("traced");
  frame.querySelector("canvas")?.remove();
  const c = photo.full.canvas;
  frame.prepend(c);
  frame.style.aspectRatio = `${photo.work.width} / ${photo.work.height}`;
  const box = layer.getBoundingClientRect(), pad = 28, bottom = 110;
  const scale = Math.min((box.width - 2 * pad) / photo.work.width, (box.height - pad - bottom) / photo.work.height);
  frame.style.width = `${photo.work.width * scale}px`;
  frame.style.height = `${photo.work.height * scale}px`;
  const svg = $("trace");
  svg.setAttribute("viewBox", `0 0 ${photo.work.width} ${photo.work.height}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.replaceChildren();
}

// Trace the fitted mug over the photo: the body's outline, the handle, the axis.
function traceOnPhoto(reading) {
  const { camera: c, mug } = reading;
  const svg = $("trace"), frame = $("photo-frame");
  const tilt = Math.asin(c.sinTilt);
  const top = Math.floor(c.baseY - c.heightPx * c.cosTilt - c.heightPx * c.sinTilt), bottom = Math.ceil(c.baseY + c.heightPx * c.sinTilt);
  const rows = []; for (let y = Math.max(top, 0); y <= bottom; y++) rows.push(y);
  const { width } = drawOutline({ tilt, persp: c.persp, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, rows, []);
  const right = [], left = [];
  rows.forEach((y, i) => { if (width[i] > 0.5) { right.push([c.axis + width[i], y]); left.push([c.axis - width[i], y]); } });
  const body = [...right, ...left.reverse()];
  const paths = [pathOf(body, true)];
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

// --- the side panel -------------------------------------------------------------------

function describeReading(photo, reading) {
  const canvas = $("overlay"), { width: W, height: H } = photo.work;
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(photo.work.canvas, 0, 0);
  if (reading.mask) {
    const img = ctx.getImageData(0, 0, W, H), m = reading.mask;
    const colour = reading.status === "mug" ? [60, 210, 160, 255] : [235, 90, 80, 255];
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      const i = y * W + x;
      if (m[i] && (!m[i - 1] || !m[i + 1] || !m[i - W] || !m[i + W])) img.data.set(colour, i * 4);
    }
    ctx.putImageData(img, 0, 0);
  }
  const msg = $("message");
  msg.className = `reading ${reading.status}`;
  msg.textContent = reading.status === "mug" ? `Läst som en mugg, ${reading.message}.` : `${reading.message[0].toUpperCase()}${reading.message.slice(1)}.`;
  const facts = reading.status === "mug" ? [
    ["Kameravinkel", `${num((Math.asin(reading.camera.sinTilt) * 180) / Math.PI, 1)}°`],
    ["Handtag", reading.mug.handle ? `${reading.mug.handle.kind.toUpperCase()}-format, ${reading.camera.handleSide > 0 ? "höger" : "vänster"}` : "syns inte"],
    ["Formpassning", `inom ${num(100 * reading.fitRms, 1)} % av höjden`],
    ["Läst på", `${num(reading.readMs)} ms (${reading.method === "colour" ? "färg" : "kanter"})`],
  ] : [["Läst på", `${num(reading.readMs)} ms`]];
  $("facts").replaceChildren(...facts.flatMap(([k, v]) => [Object.assign(document.createElement("dt"), { textContent: k }), Object.assign(document.createElement("dd"), { textContent: v })]));
}

function showReport(solid) {
  const r = solid.report, { x, y, z } = r.sizeMm;
  const items = [
    ...r.checks.map((c) => [c.level, c.detail]),
    ["note", `${num(x)} × ${num(y)} × ${num(z)} mm, ${num(r.volumeMm3 / 1000, 1)} cm³ material`],
    ...r.adjustments.map((a) => ["note", a]),
  ];
  $("checks").replaceChildren(...items.map(([level, text]) => Object.assign(document.createElement("li"), { className: level, textContent: text })));
  $("json").textContent = JSON.stringify(current.mug, null, 1);
  for (const id of ["dl-3mf", "dl-stl", "dl-glb"]) $(id).disabled = false;
}

// --- wiring ---------------------------------------------------------------------------

function select(button) {
  for (const b of document.querySelectorAll(".photos button, .shapes button")) b.setAttribute("aria-pressed", String(b === button));
}

async function init() {
  const manifest = await (await fetch("examples/manifest.json")).json();
  $("photos").replaceChildren(...manifest.map((p) => {
    const b = document.createElement("button");
    b.title = `${p.label} (${p.expect})`;
    if (!p.expect.startsWith("läses")) b.classList.add("dim");
    b.append(Object.assign(document.createElement("img"), { src: `examples/${p.file}`, alt: p.label }));
    b.onclick = () => { select(b); run(() => fromPhoto(`examples/${p.file}`, p.id)); };
    return b;
  }));
  $("shapes").replaceChildren(...Object.keys(EXAMPLES).map((name) => {
    const b = Object.assign(document.createElement("button"), { textContent: SHAPE_NAMES[name] ?? name });
    b.onclick = () => { select(b); run(() => fromShape(name)); };
    return b;
  }));
  $("credits").innerHTML = "<p>Exempelfoton från Wikimedia Commons:</p><ul>" + manifest.map((p) =>
    `<li><a href="${p.source}" target="_blank" rel="noopener">${escape(p.label)}</a>: ${escape(p.credit)}, ${escape(p.license)}</li>`).join("") +
    "</ul><p>Mumin-illustrationer © Moomin Characters; visas här bara för lokal testning.</p>";

  const upload = (f) => { if (f) { select(null); run(() => fromPhoto(f, f.name)); } };
  $("file").onchange = (e) => upload(e.target.files[0]);
  addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("dragging"); });
  addEventListener("dragleave", () => document.body.classList.remove("dragging"));
  addEventListener("drop", (e) => { e.preventDefault(); document.body.classList.remove("dragging"); upload(e.dataTransfer.files[0]); });
  $("size").onchange = () => run(rebuildAtNewSize);
  $("dl-3mf").onclick = () => save(to3mf(current.solid, current.mug), "3mf", "model/3mf");
  $("dl-stl").onclick = () => save(toStl(current.solid), "stl", "model/stl");
  $("dl-glb").onclick = async () => save(new Uint8Array(await viewer.glb()), "glb", "model/gltf-binary");

  $("photos").querySelector("button")?.click();
}

function run(task) {
  task().catch((err) => { console.error(err); $("progress").hidden = true; notice("Något gick fel. Försök igen, eller prova ett annat foto."); });
}

function save(bytes, ext, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([bytes], { type }));
  a.download = `${(current.name || "mug").replace(/\.[^.]+$/, "")}-${size()}mm.${ext}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

const escape = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

init().catch((err) => { console.error(err); notice("Sidan kunde inte starta."); });
