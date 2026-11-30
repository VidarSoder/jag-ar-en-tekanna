// The page: a click or an upload starts a generation, shown step by step on the stage.
// The photo appears, is scanned while the worker reads it, gets the fitted outline traced
// over it, and dissolves as the 3D mug prints up from the table. Everything heavy runs in
// the worker; the page only draws.

import { photoInWorker, readInWorker, buildInWorker, printInWorker, printPhotoInWorker, shadeInWorker, solidInWorker, warm } from "./pipeline/client.js";
import { drawOutline } from "./reading/body-fit.js";
import { toGlb } from "./building/export.js";
import { handleZone } from "./building/print-texture.js";
import { createViewer } from "./building/viewer.js";
import { reportFailure, sendPhoto } from "./reporting/report.js";
import { shareCup, undoShare } from "./reporting/share.js";

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const num = (v, digits = 0) => v.toLocaleString("sv-SE", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const stage = $("stage"), viewEl = stage.querySelector(".view"), frame = $("frame");
let comparing = false;   // the photo beside the model, rather than docked in the corner
let last = null;         // the last photo, { source, name }, for "Gör om"
// WebGL starts when the first mug is shown, not while the page loads.
let viewer = null;
const view3d = () => (viewer ??= createViewer($("viewer"), { tint: getComputedStyle(document.body).color.match(/\d+/g).slice(0, 3).map((v) => v / 255).concat(0.9) }));
let current = null;      // { mug, solid, mesh, print, name, view }
let generation = 0;      // a newer click makes older work stale

// --- progress -------------------------------------------------------------------------

// Two steps: reading the photo, then building the 3D mug. Done when the mug is on screen.
const LABELS = { read: "Läser fotot", build: "Bygger 3D-modellen", shade: "Bygger 3D-modellen", done: "Klar" };
const SPANS = { read: [0, 0.7], build: [0.7, 0.8], shade: [0.8, 1], done: [1, 1] };
function progress(stageName, fraction) {
  const [a, b] = SPANS[stageName];
  const total = a + (b - a) * Math.min(Math.max(fraction, 0), 1);
  $("status").classList.add("on");
  $("status-text").textContent = LABELS[stageName];
  $("status-pct").textContent = `${Math.round(total * 100)} %`;
  $("status-bar").style.transform = `scaleX(${total.toFixed(3)})`;
}
const progressDone = () => { progress("done", 1); setTimeout(() => $("status").classList.remove("on"), 200); };

// --- generating -----------------------------------------------------------------------

async function fromPhoto(source, name) {
  last = { source, name };
  const gen = ++generation;
  const stale = () => gen !== generation;
  const started = performance.now();
  $("notice").hidden = true;
  stage.classList.add("busy");
  setActions("busy");
  const photo = await photoInWorker(source);
  const decodedAt = performance.now();
  if (stale()) return;
  const image = await createImageBitmap(photo.shown); // the viewer's copy: the stage's own is handed to its canvas
  showPhotoOnStage(photo);
  progress("read", 0);
  const reading = await readInWorker(photo, (s, f) => !stale() && progress(s, f));
  if (stale()) return;
  stamp(reading.status === "mug");
  if (reading.status !== "mug") {
    $("status").classList.remove("on");
    $("photo").hidden = true;
    setComparing(false);
    clearResult();
    notice(reading.message, true, true);
    const timing = { decode: decodedAt - started, read: performance.now() - decodedAt };
    offerPhoto(reportFailure({ kind: reading.status === "error" ? "fel" : "inte-kopp", reading, photo: { width: photo.width, height: photo.height }, timing }), image, gen);
    return;
  }
  traceOnPhoto(reading);
  const readAt = performance.now();
  const view = { tilt: Math.asin(reading.camera.sinTilt), side: reading.camera.handleSide || 1 };
  const { solid, mesh } = await buildInWorker(reading.mug, SIZE_MM, (s, f) => !stale() && progress(s, f), { plain: true });
  // The photo with the background filled from the mug's edge (print-photo.js) and the handle's
  // zone from the other side, projected by the viewer, with the colours its edges carry on with.
  const prepared = await printPhotoInWorker(photo, { mug: reading.mug, camera: reading.camera, mask: reading.mask });
  const print = { image: await withoutHandle(prepared.image, reading), edges: prepared.edges, camera: reading.camera, profile: reading.mug.body.profile };
  const took = performance.now() - started;
  console.info(`photo -> 3D: decode ${Math.round(decodedAt - started)} ms, read ${Math.round(readAt - decodedAt)} ms (cut-out ${Math.round(reading.cutMs ?? 0)} ms, ${reading.cutBackend}), build ${Math.round(performance.now() - readAt)} ms`);
  await wait(Math.max(0, 400 - (performance.now() - readAt))); // the verdict's moment: the stamp, the outline drawing
  if (stale()) return;
  current = { mug: reading.mug, solid, mesh, print, name, view, took, photo, image, made: new Date().toISOString(), models: reading.models, reading: { mug: reading.mug, camera: reading.camera } };
  setShare("ask"); $("share-card").hidden = true;
  const revealed = reveal(gen);
  // The baked shading, worked out while the mug prints up, then faded in (and kept for the download).
  const light = await shadeInWorker(reading.mug, SIZE_MM);
  if (!stale()) { mesh.light = light; view3d().shade(light); }
  await revealed;
}

async function reveal(gen) {
  const { solid, mesh, mug, print, view } = current;
  if (!comparing) place({ docked: true }); // the photo shrinks into the corner slot
  frame.disabled = false;
  stage.classList.remove("busy");
  stage.classList.add("has-mug");
  $("stamp").classList.remove("show"); // the verdict has had its moment: the mug takes over
  coffeeToggle.setAttribute("aria-pressed", "false"); // a new mug arrives empty
  const done = view3d().show(mesh, solid, mug, print, view);
  progressDone(); // the mug is on screen: the bar is done
  showReport(solid);
  await done;
  window.ready = true; // for publishing/capture.mjs
}

const SIZE_MM = 80; // the model's size in millimetres (its longest side)
const seconds = (ms) => `${num(ms / 1000, 1)} s`;

// Mugg! or Inte mugg!, for a moment.
let stampTimer = 0;
function stamp(yes) {
  const el = $("stamp");
  el.className = `stamp ${yes ? "yes" : "no"}`;
  el.querySelector("b").textContent = yes ? "✓" : "✕";
  el.querySelector("span").textContent = yes ? "Kopp!" : "Inte kopp!";
  el.getBoundingClientRect();
  el.classList.add("show");
  clearTimeout(stampTimer);
  stampTimer = setTimeout(() => el.classList.remove("show"), yes ? 1600 : 2600);
}

// A failed reading says why; a photo that would not open (`opened` false) gets its own title
// and no tip about how to photograph the cup.
function notice(text, opened = true, shareable = false) {
  $("notice-title").textContent = opened ? "Ingen kopp att göra av det här fotot" : "Fotot gick inte att öppna";
  $("notice-tip").hidden = !opened;
  $("notice-text").hidden = opened; // why a photo gave no cup is for the report, not the card; a photo that won't open gets its advice
  $("notice-share").hidden = !shareable; // set before the card shows: it never grows while seen
  if (shareable) { $("share-photo").textContent = "Skicka fotot"; $("share-photo").setAttribute("aria-disabled", "true"); }
  $("notice-text").textContent = `${text[0].toUpperCase()}${text.slice(1)}.`;
  $("notice").hidden = false;
  stage.classList.remove("busy");
}

// A failed reading's report goes off at once, without the photo (reporting/report.js); the
// photo only if the person asks, once the report is in.
function offerPhoto(sent, bitmap, gen) {
  const button = $("share-photo");
  button.onclick = null;
  sent.then((ticket) => {
    if (gen !== generation) return;
    if (!ticket) { button.textContent = "Går inte nu"; return; }
    button.setAttribute("aria-disabled", "false");
    button.onclick = async () => {
      if (button.getAttribute("aria-disabled") === "true") return;
      button.setAttribute("aria-disabled", "true");
      button.textContent = "Skickar …";
      button.textContent = (await sendPhoto(ticket, bitmap)) ? "Tack!" : "Gick inte";
    };
  });
}

// --- the photo on the stage -----------------------------------------------------------

// The new photo goes in while its layer is hidden: something appearing is not a layout
// shift, but a visible box changing its proportions would be.
function showPhotoOnStage(photo) {
  const layer = $("photo");
  layer.hidden = true;
  layer.getBoundingClientRect(); // laid out as hidden now, or the change below counts as a shift
  viewEl.classList.remove("docked");
  frame.disabled = true;
  frame.style.transition = "none";
  frame.style.transform = "";
  frame.classList.remove("traced");
  frame.querySelector("canvas")?.remove();
  const canvas = Object.assign(document.createElement("canvas"), { width: photo.shown.width, height: photo.shown.height });
  canvas.getContext("bitmaprenderer").transferFromImageBitmap(photo.shown);
  frame.prepend(canvas);
  frame.style.setProperty("--ar", (photo.width / photo.height).toFixed(4));
  const svg = $("trace");
  svg.setAttribute("viewBox", `0 0 ${photo.width} ${photo.height}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.replaceChildren();
  layer.hidden = false;
}

// Trace the fitted mug over the photo: the body's outline, the handle, the axis.
function traceOnPhoto(reading) {
  const { camera: c, mug } = reading;
  const svg = $("trace");
  const tilt = Math.asin(c.sinTilt);
  const top = Math.floor(c.baseY - c.heightPx * c.cosTilt - c.heightPx * c.sinTilt), bottom = Math.ceil(c.baseY + c.heightPx * c.sinTilt);
  const rows = []; for (let y = Math.max(top, 0); y <= bottom; y++) rows.push(y);
  const { width } = drawOutline({ tilt, persp: c.persp, near: c.near || 0, baseY: c.baseY, heightPx: c.heightPx, profile: mug.body.profile }, rows, []);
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

// The photo for the print with the handle's zone (print-texture.js handleZone) filled from
// the other side of the mug, mirrored across its axis, with a soft edge: where the handle
// stands in front of the body, the body gets the same glaze in the same light, not the handle
// and its shade.
async function withoutHandle(image, reading) {
  const zone = handleZone(reading);
  if (!zone) return image;
  const k = image.width / reading.camera.width, W = image.width, H = image.height;
  const patch = new OffscreenCanvas(W, H), p = patch.getContext("2d");
  p.filter = `blur(${Math.max(2, zone.width * k * 0.15)}px)`;
  p.lineWidth = zone.width * k; p.lineJoin = p.lineCap = "round";
  p.beginPath();
  zone.points.forEach(([x, y], i) => (i ? p.lineTo(x * k, y * k) : p.moveTo(x * k, y * k)));
  p.closePath(); p.fill(); p.stroke();
  p.filter = "none";
  p.globalCompositeOperation = "source-in";
  p.setTransform(-1, 0, 0, 1, 2 * reading.camera.axis * k, 0);
  p.drawImage(image, 0, 0);
  const canvas = new OffscreenCanvas(W, H), g = canvas.getContext("2d");
  g.drawImage(image, 0, 0);
  g.drawImage(patch, 0, 0);
  return createImageBitmap(canvas);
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

// Where the photo sits. Its layout box never moves on its own: large is its place in the
// layout, docked is a transform onto the corner slot (transforms are not layout shifts).
// Comparing does move the box, but only on a click. Each change animates from where the
// photo was, as one transform.
function place({ docked = false, compare = false }) {
  const before = frame.getBoundingClientRect();
  viewEl.classList.toggle("compare", compare);
  viewEl.classList.toggle("docked", docked);
  frame.style.transition = "none";
  frame.style.transform = "";
  const natural = frame.getBoundingClientRect();
  const end = docked ? dockedTransform(natural) : "";
  if (!natural.width || matchMedia("(prefers-reduced-motion: reduce)").matches) { frame.style.transform = end; return; }
  frame.style.transform = `translate(${before.left - natural.left}px, ${before.top - natural.top}px) scale(${before.width / natural.width})`;
  frame.getBoundingClientRect();
  frame.style.transition = "transform 0.6s cubic-bezier(0.2, 0.8, 0.2, 1)";
  frame.style.transform = end;
}

// Scale the photo into the slot, against its bottom-left corner. --s lets the card's ring
// and corners stay the same on screen whatever the scale.
function dockedTransform(natural) {
  const slot = viewEl.querySelector(".slot").getBoundingClientRect();
  const s = Math.min(slot.width / natural.width, slot.height / natural.height);
  frame.style.setProperty("--s", s.toFixed(4));
  return `translate(${slot.left - natural.left}px, ${slot.bottom - natural.height * s - natural.top}px) scale(${s})`;
}

// Keep a docked photo on its slot when the stage changes size.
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

// How fast it was, large; the download, once there is something to download.
function showReport() {
  $("speed").textContent = current?.took ? seconds(current.took) : "";
  $("spec").classList.add("on");
  setActions("ready");
}

function clearResult() {
  $("spec").classList.remove("on");
  setActions(last ? "ready-photo" : "empty");
}

// --- wiring ---------------------------------------------------------------------------

const examples = [...document.querySelectorAll(".ex")];
const select = (button) => examples.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
for (const b of examples) b.onclick = () => { select(b); run(() => fromPhoto(b.dataset.photo, b.dataset.photo.split("/").pop())); };

const upload = (f) => { if (f) { select(null); run(() => fromPhoto(f, f.name)); } };
$("file").onchange = (e) => { upload(e.target.files[0]); e.target.value = ""; };
$("notice-retry").onclick = () => $("file").click(); // the same as a new photo
addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("dragging"); });
addEventListener("dragleave", () => document.body.classList.remove("dragging"));
addEventListener("drop", (e) => { e.preventDefault(); document.body.classList.remove("dragging"); upload(e.dataTransfer.files[0]); });

frame.onclick = () => setComparing(!comparing);

// The photo's buttons and the download are always there. When one can't be used it says why
// (aria-disabled keeps it hoverable and focusable, so the explanation can show).
const TIPS = {
  again: { on: "Gör om modellen från samma foto", empty: "Välj ett foto först, så kan du göra om det", busy: "Vänta, koppen byggs" },
  pick: { on: "Välj ett nytt foto att göra en kopp av", empty: "Lägg först till ett foto i rutan nedanför", busy: "Vänta, koppen byggs" },
  save: { on: "Ladda ner 3D-modellen", empty: "Det finns ingen kopp att ladda ner än", busy: "Vänta, koppen byggs" },
  print: { on: "Dölj fotots tryck: bara modellen", off: "Visa fotots tryck på koppen", empty: "Det finns ingen kopp än", busy: "Vänta, koppen byggs" },
  share: { on: "Dela koppen till galleriet", empty: "Det finns ingen kopp än", busy: "Vänta, koppen byggs" },
};
function setActions(state) {
  const set = (el, key, on) => { el.setAttribute("aria-disabled", String(!on)); el.dataset.tip = TIPS[key][on ? "on" : state === "busy" ? "busy" : "empty"]; };
  set($("again"), "again", state === "ready" || state === "ready-photo");
  set(document.querySelector(".pill.pick"), "pick", state !== "busy" && state !== "empty");
  set($("save"), "save", state === "ready");
  set($("print-toggle"), "print", state === "ready");
  set($("share"), "share", state === "ready");
  coffeeToggle.setAttribute("aria-disabled", String(state !== "ready")); // no tip: it only pours
  if (state !== "ready") $("share-card").hidden = true;
  if (state === "ready") printTip();
}
// The print on or off in the viewer (kept for the next mug; nothing is stored).
const printToggle = $("print-toggle");
const printTip = () => { printToggle.dataset.tip = TIPS.print[printToggle.getAttribute("aria-pressed") === "true" ? "on" : "off"]; };
printToggle.onclick = () => {
  if (!usable(printToggle)) return;
  const on = printToggle.getAttribute("aria-pressed") !== "true";
  printToggle.setAttribute("aria-pressed", String(on));
  view3d().setPrint(on);
  printTip();
};
// Coffee in the mug, poured on request (the mug is shown empty; kept for the next mug). The
// button says nothing on hover: the cup on it is enough, and a click pours or empties.
const coffeeToggle = $("coffee-toggle");
coffeeToggle.onclick = () => {
  if (!usable(coffeeToggle)) return;
  const on = coffeeToggle.getAttribute("aria-pressed") !== "true";
  coffeeToggle.setAttribute("aria-pressed", String(on));
  view3d().setCoffee(on);
};
const usable = (el) => el.getAttribute("aria-disabled") !== "true";
// The angle control (#stick): the knob follows the pointer up to the pad's edge, and how far it
// is pulled steers the camera; arrow keys do the same while held.
const stick = $("stick"), knob = stick.querySelector(".knob"), REACH = 22; // px from the centre
const steer = (x, y) => {
  knob.style.transform = x === null ? "" : `translate(${x * REACH}px, ${y * REACH}px)`;
  view3d().steer(x, y);
};
stick.addEventListener("pointerdown", (e) => {
  try { stick.setPointerCapture(e.pointerId); } catch {} // (a pointer the browser no longer has)
  stick.classList.add("held");
  const move = (ev) => {
    const r = stick.getBoundingClientRect(), dx = ev.clientX - (r.left + r.width / 2), dy = ev.clientY - (r.top + r.height / 2);
    const d = Math.hypot(dx, dy), k = d > REACH ? REACH / d : 1;
    steer((dx * k) / REACH, (dy * k) / REACH);
  };
  const end = () => { stick.classList.remove("held"); steer(null, null); stick.removeEventListener("pointermove", move); };
  move(e);
  stick.addEventListener("pointermove", move);
  stick.addEventListener("pointerup", end, { once: true });
  stick.addEventListener("pointercancel", end, { once: true });
});
const KEYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
stick.addEventListener("keydown", (e) => { if (KEYS[e.key]) { e.preventDefault(); steer(...KEYS[e.key]); } });
stick.addEventListener("keyup", (e) => { if (KEYS[e.key]) steer(null, null); });
// On a touch screen there is no hover: a tap on a button with a tip shows the tip for a moment
// (web-shell's base.css draws it), so an inactive button still says why.
let tipShown = null, tipTimer = 0;
document.addEventListener("pointerup", (e) => {
  if (e.pointerType !== "touch") return;
  const el = e.target.closest?.("[data-tip]");
  tipShown?.classList.remove("tip-open"); clearTimeout(tipTimer);
  if (!el) return;
  el.classList.add("tip-open"); tipShown = el;
  tipTimer = setTimeout(() => el.classList.remove("tip-open"), 2200);
});

// Sharing the cup to the gallery to come (reporting/share.js), only when asked: the card says
// what is kept; after sharing it can be undone at once. Every state has texts of about the same
// length, and the card keeps its size (no layout shift).
const SHARE = {
  ask: ["Visa upp din kopp?", "Den kan få en plats på hyllan i SeeKopps kommande galleri, bland alla andras koppar. Vi sparar en mindre bild av fotot, en bild av 3D-koppen och dagens datum.", "Dela koppen", "Inte nu"],
  sending: ["Visa upp din kopp?", "Den kan få en plats på hyllan i SeeKopps kommande galleri, bland alla andras koppar. Vi sparar en mindre bild av fotot, en bild av 3D-koppen och dagens datum.", "Delar …", "Inte nu"],
  done: ["Tack! Nu står den på hyllan.", "Din kopp kan visas i galleriet när det öppnar. Ångrar du dig går det bra nu: då tas fotot, bilden och koppen bort direkt.", "Ångra", "Stäng"],
  undone: ["Borttagen.", "Inget av det sparas längre. Vill du visa upp koppen ändå går det att dela den igen, när du vill.", "Dela igen", "Stäng"],
  failed: ["Det gick inte att dela just nu.", "Något gick fel på vägen, och inget har sparats. Försök gärna igen om en liten stund.", "Försök igen", "Stäng"],
};
let shareState = "ask", ticket = null;
function setShare(state) {
  shareState = state;
  const [title, text, yes, no] = SHARE[state];
  $("share-title").textContent = title; $("share-text").textContent = text;
  $("share-yes").textContent = yes; $("share-no").textContent = no;
  $("share-yes").setAttribute("aria-disabled", String(state === "sending"));
}
$("share").onclick = () => {
  if (!usable($("share")) || !current) return;
  $("notice").hidden = true;
  $("share-card").hidden = !$("share-card").hidden;
};
$("share-no").onclick = () => { $("share-card").hidden = true; };
$("share-yes").onclick = async () => {
  if (!current || shareState === "sending") return;
  if (shareState === "done") {
    if (ticket && (await undoShare(ticket))) { ticket = null; setShare("undone"); }
    return;
  }
  const shown = current;
  setShare("sending");
  const picture = await view3d().snapshot();
  ticket = await shareCup({ mug: shown.mug, made: shown.made, models: shown.models, photo: shown.image, picture });
  if (shown === current) setShare(ticket ? "done" : "failed");
};
setActions("empty");

$("again").onclick = () => usable($("again")) && last && run(() => fromPhoto(last.source, last.name));

for (const b of document.querySelectorAll(".pick")) b.onclick = () => usable(b) && $("file").click();

// The download: the button opens its menu (on a tap; hover and focus open it too), and each
// choice saves a GLB, with the photo's print as a texture or with the glaze colours only, or
// a print file.
const saveMenu = $("save-menu");
const openSaveMenu = (open) => { saveMenu.classList.toggle("open", open); $("save").setAttribute("aria-expanded", String(open)); };
$("save").onclick = () => usable($("save")) && openSaveMenu(!saveMenu.classList.contains("open"));
for (const choice of saveMenu.querySelectorAll("[data-texture]")) {
  choice.onclick = async () => {
    openSaveMenu(false);
    choice.blur();
    const textured = choice.dataset.texture === "yes";
    if (textured) current.texture ??= await printInWorker(current.photo, current.reading); // the print as a flat texture, made now
    save(toGlb(current.mesh, current.mug, textured ? await png(current.texture) : null), "glb", "model/gltf-binary", textured ? "" : "-utan-textur");
  };
}
// For printing: one sealed solid (the worker unions body and handle), as 3MF or STL.
for (const choice of saveMenu.querySelectorAll("[data-format]")) {
  choice.onclick = async () => {
    openSaveMenu(false);
    choice.blur();
    if (!current || $("save").hasAttribute("aria-busy")) return;
    const format = choice.dataset.format;
    $("save").setAttribute("aria-busy", "true");
    try {
      const bytes = await solidInWorker(current.mug, SIZE_MM, format);
      save(bytes, format, format === "3mf" ? "model/3mf" : "model/stl", "-utskrift");
    } finally { $("save").removeAttribute("aria-busy"); }
  };
}
addEventListener("pointerdown", (e) => !saveMenu.contains(e.target) && openSaveMenu(false));
addEventListener("keydown", (e) => e.key === "Escape" && openSaveMenu(false));

// capture/load-photo.js fails with one of these when the browser cannot decode the photo.
const HEIC_HELP = "den här webbläsaren kan inte öppna iPhones HEIC-bilder. Öppna sidan i Safari, eller spara fotot som JPEG först (på iPhone: Inställningar → Kamera → Format → Mest kompatibelt)";
const UNREADABLE_HELP = { "unreadable-heic": HEIC_HELP, "unreadable-photo": "den här webbläsaren kan inte öppna bilden. Spara den som JPEG eller PNG och försök igen" };

function run(task) {
  task().catch((err) => {
    console.error(err);
    $("status").classList.remove("on"); $("photo").hidden = true; setActions(last ? "ready-photo" : "empty");
    notice(UNREADABLE_HELP[err.message] ?? "något gick fel. Försök igen, eller prova ett annat foto", false);
    reportFailure({ kind: UNREADABLE_HELP[err.message] ? "oppnas-inte" : "fel", error: err });
  });
}

function save(bytes, ext, type, suffix = "") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([bytes], { type }));
  a.download = `${(current.name || "kopp").replace(/\.[^.]+$/, "")}${suffix}.${ext}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function png({ width, height, data }) {
  const c = new OffscreenCanvas(width, height);
  c.getContext("2d").putImageData(new ImageData(new Uint8ClampedArray(data.buffer, data.byteOffset, data.byteLength), width, height), 0, 0);
  return new Uint8Array(await (await c.convertToBlob({ type: "image/png" })).arrayBuffer());
}

// Once the page has loaded and is idle: start the worker and the viewer, then run the first
// example through the whole pipeline once, unseen (decode, cut out, read, build, print), so
// the GPU's shaders are compiled and the code is warm before anyone picks a photo. Nothing
// is shown: the page opens empty and the first mug asked for comes quickly. A photo picked
// meanwhile takes over (the warm-up stops at its next step).
async function prewarm() {
  const untouched = () => generation === 0;
  try {
    const photo = await photoInWorker(examples[0].dataset.photo);
    const reading = untouched() ? await readInWorker(photo, () => {}) : null;
    if (untouched() && reading?.status === "mug") await buildInWorker(reading.mug, SIZE_MM, () => {}, { plain: true });
    if (untouched() && reading?.status === "mug") await shadeInWorker(reading.mug, SIZE_MM);
  } catch (err) {
    console.warn("warm-up skipped", err);
  }
  window.ready = true; // for publishing/capture.mjs
}
addEventListener("load", () => (window.requestIdleCallback ?? setTimeout)(() => { warm(); view3d(); prewarm(); }));
