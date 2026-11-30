// The "Hur funkar det" page (app/hur-funkar-det.html): how SeeKopp works, with every number
// taken from the repository's own records, never typed by hand: the shipped model and its
// training run, the labels and their reviews, the harness history, the shipped files'
// sizes, the token ledger. Static HTML, no script. CLAUDE.md requires it to be at most
// twelve hours behind, and tests/about.test.mjs fails when it is older and out of date.
//
//   node mug-from-photo/publishing/make-about.mjs

import { readFileSync, readdirSync, statSync, writeFileSync, existsSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const APP = join(PART, "app"), TRAINING = join(PART, "training"), EVAL = join(PART, "eval");
const LEDGER_DIR = join(PART, "..", "token-accounting", "records"); // read only
const LEDGER = join(LEDGER_DIR, "token-ledger.jsonl");

function ledgerFiles() {
  if (!existsSync(LEDGER_DIR)) return [];
  const sealed = readdirSync(LEDGER_DIR)
    .map((name) => [/^token-ledger-(\d+)\.jsonl$/.exec(name), name])
    .filter(([m]) => m)
    .sort((a, b) => Number(a[0][1]) - Number(b[0][1]))
    .map(([, name]) => join(LEDGER_DIR, name));
  return existsSync(LEDGER) ? [...sealed, LEDGER] : sealed;
}

// What each DeepSeek call was for, from the purpose its caller recorded (labeling/deepseek.py).
const TASKS = [[/: review /, "Granska masker"], [/: screen /, "Sålla nya foton"], [/suggest/, "Skriva sökfrågor"]];
const MODEL_NAMES = { "claude-opus-5-5": "Claude Opus 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5", "deepseek-v4.1-flash": "DeepSeek v4.1 flash" };

// Every request in the token ledger (the newest entry per request is the one in force), per
// model and, for DeepSeek, per task. Counts exactly as the providers reported them.
function tokenUse() {
  const inForce = new Map();
  for (const file of ledgerFiles()) {
    for (const e of jsonl(file)) if (e.kind === "usage" || e.kind === "amend") inForce.set(e.key, e);
  }
  const all = [...inForce.values()];
  const sum = (entries) => entries.reduce((s, e) => {
    const t = e.tokens;
    return { requests: s.requests + 1, fresh: s.fresh + t.input + t.cache_creation_input, reread: s.reread + t.cache_read_input,
      written: s.written + t.output, thinking: s.thinking + t.reasoning, total: s.total + t.input + t.cache_creation_input + t.cache_read_input + t.output };
  }, { requests: 0, fresh: 0, reread: 0, written: 0, thinking: 0, total: 0 });
  const models = [...new Set(all.map((e) => e.model))].map((id) => ({ id, name: MODEL_NAMES[id] ?? id, ...sum(all.filter((e) => e.model === id)) }))
    .sort((a, b) => b.total - a.total);
  const deepseek = all.filter((e) => e.provider === "opencode-go");
  const task = (e) => TASKS.find(([re]) => re.test(e.source?.tool ?? ""))?.[1] ?? "Prov av uppkopplingen";
  const tasks = [...new Set(deepseek.map(task))].map((name) => { const es = deepseek.filter((e) => task(e) === name); return { name, requests: es.length, total: sum(es).total }; })
    .sort((a, b) => b.total - a.total);
  return { since: all.map((e) => e.occurred_at).sort()[0]?.slice(0, 10) ?? null, ...sum(all), models, tasks };
}
// Every way of reading the gold photos that the harness has scored (eval/history.jsonl), in
// Swedish, in the order shown: the latest run of each series.
// The encoders a model may be trained from (training/model.py and train-reading.py BACKBONES).
const BACKBONES = { mnv3l: "MobileNetV3-Large", mnv4s: "MobileNetV4-Conv-Small", repvit_m0_9: "RepViT-M0.9" };
const VARIANTS = [
  [/^app$/, "Appens första version: utskärningsmodellen, sedan passningen"],
  [/^cutout:cutouts-(.+)$/, "Utskärningsmodell $1, sedan passningen"],
  [/^hint:(.+)±(\d+):cutout:cutouts-(.+)$/, "Utskärning $3, läsmodellen $1 gissar vinkeln, passningen putsar (±$2°)"],
  [/^fit-on-gold-cutout$/, "Passningen på facitmasken"],
  [/^hint:(.+)±(\d+):fit-on-gold-cutout$/, "Facitmasken, läsmodellen $1 gissar vinkeln, passningen putsar (±$2°)"],
  [/^reading:(.+):gold$/, "Facitmasken, läsmodellen $1 ensam (ingen passning)"],
  [/^full$/, "Utan modell: egna utskärningar efter färg och kanter"],
];

const json = (p) => JSON.parse(readFileSync(p, "utf8"));
const jsonl = (p) => (existsSync(p) ? readFileSync(p, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);
const files = (dir) => readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? files(join(dir, f)) : [join(dir, f)])).filter((f) => !f.endsWith(".DS_Store"));
const size = (paths) => paths.reduce((s, p) => ({ raw: s.raw + statSync(p).size, gz: s.gz + gzipSync(readFileSync(p), { level: 9 }).length }), { raw: 0, gz: 0 });

// The models' names on the page, versioned like any model: the cut-out model is Koppsax
// (scissors only for cups), the reading model Koppkik (a peek at the cup's angle and shape);
// the run's own name (training/runs/) stays in small print.
export const nick = (run) => {
  const cut = /^v(\d+)/.exec(run), read = /^reading-r(\d+)/.exec(run);
  return cut ? `Koppsax-${cut[1]}` : read ? `Koppkik-${read[1]}` : run;
};

// What each step of the climb was, in Swedish (from the run's note in eval/history.jsonl).
const CLIMB = [
  [/^app path/, "Första versionen"], [/hidden rows/, "Skymda rader räknas bort"], [/bottom columns/, "Hack i botten räknas bort"],
  [/handle thickness along/, "Handtaget mäts längs hela sin längd"], [/tilt grid/, "Vinkeln prövas i hela fönstret"], [/two-teacher/, "Koppsax-12 lär av två lärares masker"], [/back to cut-out v5/, "Tillbaka till Koppsax-5"], [/smooth heel/, "Rundad botten i stället för fot"], [/v5-occlude/, "Koppsax-5 ser förbi saker framför"], [/photos shrunk/, "Fotot förminskas som i träningen"],
  [/rim front edge/, "Kantens framsida"], [/handle's hole/, "Axeln från handtagets hål"],
  [/spills clearly less onto background wins either way/, "Axeln som täcker minst bakgrund vinner"], [/cut-out in two passes/, "Utskärningen i två steg"],
  [/^Koppsax-26/, "Koppsax-26 på RepViT, med tryckta koppar"], [/^Koppkik-9/, "Koppkik-9, och passning som klarar koppar sedda uppifrån"], [/^Koppkik-8 with the learned tilt as a pull/, "Gissad vinkel drar i passningen i stället för att stänga in den"], [/^Koppkik-8/, "Koppkik-8, och fri sökning när gissningen är fel"],
];

export function compute() {
  const model = json(join(APP, "models/cutout/model.json"));
  const modelBytes = statSync(join(APP, "models/cutout/model.bin")).size;
  const run = json(join(TRAINING, "runs", model.run, "metrics.json"));
  // The training that went into the shipped weights: an averaged model (average-steps.py) is its
  // runs' steps averaged, a run may go on (--init) from another, and a copied checkpoint
  // (copyOf) is its run's. Every run on the way counts once, with all its steps and time.
  const lineage = (name, seen = new Map()) => {
    const file = join(TRAINING, "runs", name, "metrics.json");
    if (!existsSync(file)) return seen; // started from a run whose record was not kept
    const m = json(file);
    if (m.copyOf) return lineage(m.copyOf.run, seen);
    const from = m.averaged ? (m.averaged.runs ?? [{ run: m.averaged.run }]).map((r) => r.run) : [];
    if (!m.averaged && !seen.has(m.name ?? name)) seen.set(m.name ?? name, m);
    for (const r of [...from, ...(m.args?.init && !m.averaged ? [m.args.init] : [])]) lineage(r, seen);
    return seen;
  };
  const runs = [...lineage(model.run).values()], newest = runs[0]; // the (first) run the shipped weights came out of
  const steps = runs.reduce((a, r) => a + r.args.steps, 0), batch = run.args.batch, share = run.args.synth_share ?? 0;
  const real = newest.trainingPhotos, synth = newest.syntheticPhotos ?? 0;
  const labels = jsonl(join(TRAINING, "labels.jsonl"));
  const count = (source, status) => labels.filter((r) => r.source === source && (!status || r.status === status)).length;
  // The label pool the cut-out models train on now: two teachers per photo (SAM 3 and
  // BiRefNet-lite), kept where they agree and the reader sees a cup (labels-teachers.jsonl).
  const teach = jsonl(join(TRAINING, "labels-teachers.jsonl")).filter((r) => r.status === "accepted");
  const tried = existsSync(join(TRAINING, "teachers-labels.json")) ? Object.values(json(join(TRAINING, "teachers-labels.json"))) : [];
  const pooled = (source) => teach.filter((r) => r.source === source).length;
  const reviews = jsonl(join(TRAINING, "labeling/reviews.jsonl"));
  const history = jsonl(join(EVAL, "history.jsonl"));
  const timeLog = jsonl(join(PART, "..", "time-tracking", "records", "time-log.jsonl")); // read only
  const latest = (series) => history.filter((h) => h.series === series).at(-1) ?? null;
  // What the page runs: the cut-out model and the reading model's tilt ("app+learned").
  const app = latest("app+learned") ?? latest("app"), ycb = latest("app+learned@ycb") ?? latest("app@ycb");
  // The wide set (gold.json's wide: saucers, glass, odd shapes and handles), scored apart.
  const wide = latest("app+learned@wide");
  const readingMetricsPath = join(TRAINING, "runs", json(join(APP, "models/reading/model.json")).run, "metrics.json");
  const readingMetrics = existsSync(readingMetricsPath) ? json(readingMetricsPath) : null;
  const synthMade = existsSync(join(TRAINING, "synth-made.json")) ? json(join(TRAINING, "synth-made.json")).photos : 0;
  return {
    // The encoder the shipped cut-out model was trained from (training/model.py BACKBONES).
    model: { run: model.run, input: model.input, parameters: Math.round(modelBytes / (model.dtype === "float16" ? 2 : 4)), bytes: modelBytes,
      backbone: BACKBONES[run.args.backbone] ?? "MobileNetV3-Small",
      parts: run.args.openings ? 3 : run.args.handles ? 2 : 1 },
    training: { steps, batch, learningRate: run.args.lr, realPhotos: real, syntheticPhotos: synth, syntheticShare: share,
      realPasses: real ? +((steps * batch * (1 - share)) / real).toFixed(0) : 0, syntheticPasses: synth ? +((steps * batch * share) / synth).toFixed(1) : 0,
      seconds: Math.round(runs.reduce((a, r) => a + r.timings.train, 0)), device: [...new Set(runs.map((r) => r.device))].join(" och "),
      goldIou: run.bestGoldIou ?? newest.bestGoldIou, runs: runs.map((r) => r.name), averaged: run.averaged?.runs?.length ?? 0 },
    labels: { commons: { all: count("real"), accepted: count("real", "accepted"), rejected: count("real", "rejected") },
      lvis: { all: count("lvis"), accepted: count("lvis", "accepted"), rejected: count("lvis", "rejected") },
      openverse: { all: count("openverse"), accepted: count("openverse", "accepted"), rejected: count("openverse", "rejected") } },
    pool: { real: teach.length, synthetic: synthMade },
    teachers: { commons: { all: count("real"), accepted: pooled("real") }, openverse: { all: count("openverse"), accepted: pooled("openverse") },
      lvis: { all: count("lvis"), accepted: pooled("lvis") }, mugdata: { all: tried.filter((t) => t.source === "mugdata").length, accepted: pooled("mugdata") },
      openimages: { all: tried.filter((t) => t.source === "openimages").length, accepted: pooled("openimages") } },
    readingRun: json(join(APP, "models/reading/model.json")).run,
    readingBackbone: BACKBONES[readingMetrics?.args.backbone] ?? "MobileNetV3-Small", // reading-r1 left no metrics: MobileNetV3-Small
    reading: readdirSync(join(TRAINING, "runs")).filter((r) => r.startsWith("reading-") && existsSync(join(TRAINING, "runs", r, "ycb.json"))).sort().map((r) => {
      const y = json(join(TRAINING, "runs", r, "ycb.json")), mp = join(TRAINING, "runs", r, "metrics.json"), m = existsSync(mp) ? json(mp) : null;
      // A run that left no metrics (stopped early) has only its wall time, from the time log.
      const logged = timeLog.filter((t) => t.kind === "run" && (t.command ?? []).some((c) => c.endsWith("train-reading.py")) && t.command[t.command.indexOf("--name") + 1] === r).at(-1);
      const tilts = m?.args.real_tilts ? join(TRAINING, m.args.real_tilts) : null; // real photos whose tilt a sure fit read (label-tilts.mjs)
      return { run: r, steps: m?.args.steps ?? null, batch: m?.args.batch ?? null, scenes: m?.trainingScenes ?? null, init: m?.args.init ?? null,
        realTilts: tilts && existsSync(tilts) ? Object.keys(json(tilts)).length : null,
        seconds: m?.seconds ?? logged?.seconds ?? null, tilt: y.tiltError, profile: y.profileError, above: y.fromAboveSeenAsAbove, aboveOf: y.fromAbove };
    }),
    variants: VARIANTS.flatMap(([pattern, label]) => [...new Set(history.map((r) => r.series ?? "full").filter((s) => pattern.test(s)))].map((series) => {
      const h = history.filter((r) => (r.series ?? "full") === series).at(-1);
      return { series, label: series.replace(pattern, label), read: h.read, of: h.mugs, iou: h.meanIou };
    })),
    reviews: { count: reviews.length, model: "DeepSeek v4.1 flash" },
    steps: json(join(APP, "about/steps.json")),
    backbone: json(join(TRAINING, "backbone.json")),
    tokens: tokenUse(),
    gold: { photos: json(join(EVAL, "gold/gold.json")).mugs.length, wide: (json(join(EVAL, "gold/gold.json")).wide ?? []).length, rig: json(join(EVAL, "gold3d/ycb/gold.json")).mugs.length,
      meshes: readdirSync(join(EVAL, "gold3d")).filter((f) => f.endsWith(".json")).length },
    results: app && { read: app.read, of: app.mugs, iou: app.meanIou, ms: app.meanMs },
    // How the score climbed: each shipped change that set a new best on the test photos.
    climb: (() => {
      let best = 0;
      return history.filter((h) => ["app", "app+learned"].includes(h.series) && !/^trial/.test(h.note ?? ""))
        .filter((h) => h.meanIou > best && (best = h.meanIou))
        .map((h) => ({ date: h.run.slice(0, 10), iou: h.meanIou, label: CLIMB.find(([re]) => re.test(h.note ?? ""))?.[1] ?? "" }));
    })(),
    wide: wide && { read: wide.read, of: wide.mugs, iou: wide.meanIou },
    rig: ycb && { read: ycb.read, of: ycb.mugs, // (mugs already leaves out the photos to refuse)
      refused: ycb.refusalsRight ?? 0, refusals: ycb.refusals ?? 0 },
    sizes: {
      code: size(files(join(APP, "src"))),
      model: size([join(APP, "models/cutout/model.bin"), join(APP, "models/cutout/model.json")]),
      reading: size([join(APP, "models/reading/model.bin"), join(APP, "models/reading/model.json")]),
      fonts: size(files(join(PART, "..", "web-shell", "site", "fonts")).filter((f) => f.endsWith(".woff2"))),
      examples: size(files(join(APP, "examples/photos"))),
      scene: size(files(join(APP, "scene"))), // the 3D view's photographed room and table
    },
  };
}

const sv = (v, d = 0) => v.toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });
const kb = (b) => `${sv(b / 1024)}\u00a0kB`; // a number and its unit never part
const pct = (v) => `${sv(100 * v, 1)} %`;
const word = (v) => ["noll", "en", "två", "tre", "fyra", "fem", "sex", "sju", "åtta", "nio", "tio"][v] ?? sv(v); // small counts in prose
const many = (v) => (v >= 1e6 ? `${sv(v / 1e6, 1)}\u00a0milj.` : sv(v));
const when = (d) => d.toLocaleString("sv-SE", { dateStyle: "long", timeStyle: "short", timeZone: "Europe/Stockholm" });
const ROLES = { "claude-opus-5-5": "Skrev appen, träningen och den här sidan", "deepseek-v4.1-flash": "Sållade och granskade träningsbilderna" };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
// A number that rolls into place like an odometer when it comes into view (about.css .odo,
// app/src/about.js): each digit a column of 0–9 twice over, moved only with transform, over an
// invisible copy of the final digit that gives it its width. The plain text is there for screen
// readers and copying; without script or with reduced motion the number simply shows.
const ROLL = Array.from({ length: 20 }, (_, i) => i % 10).join("\n");
const odo = (text) => {
  let k = 0;
  const chars = [...text].map((ch) => (/\d/.test(ch) ? `<span class="dg" style="--i:${10 + Number(ch)};--k:${k++}"><span class="ph">${ch}</span><span class="st">${ROLL}</span></span>` : esc(ch))).join("");
  return `<span class="odo"><span class="sr">${esc(text)}</span><span aria-hidden="true">${chars}</span></span>`;
};

export function render(n, made = new Date()) {
  const examples = json(join(APP, "examples/manifest.json"));
  const minutes = Math.round(n.training.seconds / 60);
  const stat = (value, label) => `<div class="stat"><b>${odo(value)}</b><span>${label}</span></div>`;
  const row = (cells, head) => `<tr>${cells.map((c, i) => (head || i === 0 ? `<th${head ? ' scope="col"' : ' scope="row"'}>${c}</th>` : `<td>${c}</td>`)).join("")}</tr>`;
  // Each step: its picture (from publishing/make-about-images.mjs, one example read as the app
  // reads it), what happens, and that example's numbers at this step.
  const pic = (file, alt) => { const [w, h] = /^[1-4]-/.test(file) ? n.steps.photo.read : [520, 520]; return `<img src="about/${file}" alt="${esc(alt)}" width="${w}" height="${h}" decoding="async">`; };
  const step = (no, title, summary, more, chips, image, fact, extra = "") => `<li class="step reveal"><figure class="shot">${image}</figure><div><h3><span class="no">${no}</span>${title}</h3><p class="sum">${summary}</p>${fact ? `<p class="fact">${fact}</p>` : ""}<div class="chips">${chips.map((c) => `<span>${c}</span>`).join("")}</div>${more ? `<details><summary>Så går det till</summary><p>${more}</p>${extra}</details>` : extra}</div></li>`;
  // A horizontal bar for each item, its length a share of the largest (set in the HTML, so it
  // takes its place before anything loads; only its growing in is animated).
  const bars = (items, unit = (v) => sv(v)) => { const max = Math.max(...items.map((i) => i.value)); return `<div class="bars">${items.map((i) => `<div class="bar reveal"><span class="label">${i.label}${i.note ? `<small>${i.note}</small>` : ""}</span><span class="track"><span class="fill" style="width:${(100 * i.value / max).toFixed(1)}%"></span></span><b>${odo(unit(i.value))}</b></div>`).join("")}</div>`; };
  // Two bars per row, one per measure (kinds: { key, name, unit }), each scaled to its own
  // largest value; the row marked `in` is the one the app uses.
  // How much a reading model was trained: pictures seen (steps × batch) and hours, the rendered
  // scenes it learned from, and the version it went on from.
  const trained = (r) => [
    [r.steps && r.batch ? `${sv(r.steps * r.batch)} bilder sedda` : "", r.seconds ? `${sv(r.seconds / 3600, 1)} h träning` : ""].filter(Boolean).join(" · "),
    [r.scenes ? `ur ${sv(r.scenes)} renderade scener` : "", r.realTilts ? `vinkeln på ${sv(r.realTilts)} riktiga foton` : "", r.init ? `vidare från ${esc(nick(r.init))}` : ""].filter(Boolean).join(", "),
  ].filter(Boolean);
  const pairs = (items, kinds) => { const max = Object.fromEntries(kinds.map((k) => [k.key, Math.max(...items.map((i) => i[k.key]))])); return `<div class="bars">${items.map((i) => `<div class="pair reveal${i.in ? " in" : ""}"><span class="label">${i.label}${i.in ? ` <em>i appen</em>` : ""}${(i.notes ?? []).map((t) => `<small>${t}</small>`).join("")}</span><div class="two">${kinds.map((k) => `<span class="what">${k.name}</span><span class="track"><span class="fill" style="width:${(100 * i[k.key] / max[k.key]).toFixed(1)}%"></span></span><b>${odo(k.unit(i[k.key]))}</b>`).join("")}</div></div>`).join("")}</div>`; };
  // A stacked bar: each part's width its share of the whole, with a legend.
  const stack = (parts) => { const all = parts.reduce((a, p) => a + p.value, 0); return `<div class="stack reveal" role="img" aria-label="${parts.map((p) => `${p.label}: ${sv(p.value)}`).join(", ")}"><div class="segments">${parts.map((p, i) => `<span class="seg s${i}" style="width:${(100 * p.value / all).toFixed(2)}%"></span>`).join("")}</div><ul class="legend">${parts.map((p, i) => `<li><i class="s${i}"></i><b>${odo(p.text ?? sv(p.value))}</b> ${p.label}</li>`).join("")}</ul></div>`; };
  const chapter = (no, id, title, line) => `<header class="chapter c${no} reveal" id="${id}"><span class="big">${no}</span><div><p class="kicker">Del ${no} av 3</p><h2>${title}</h2><p>${line}</p></div></header>`;
  // What the cut-out answers for each pixel: the cup, and with more planes its handle and what is
  // seen through the rim (training/model.py parts).
  const answers = n.model.parts === 3 ? "kopp, handtag eller det som syns genom öppningen" : n.model.parts === 2 ? "kopp eller handtag" : "kopp eller inte";
  const st = n.steps, bb = n.backbone, HANDLES = { c: "C-format", d: "D-format", ear: "öra", loop: "ögla", square: "kantigt" };
  const versus = `<table class="versus">
        ${row(["", "Originalet", "Vår modell"], true)}
        ${row(["Parametrar", sv(bb.original.parameters), `${sv(n.model.parameters)} <small>${pct(n.model.parameters / bb.original.parameters)} av originalet</small>`])}
        ${row(["Storlek", `${sv(bb.original.fileMB, 1)}\u00a0MB`, kb(n.model.bytes)])}
        ${row(["Svarar på", `vilken av ${sv(bb.original.classes)} saker ett foto visar`, `${answers}, för varje pixel`])}
        ${row(["Bild in", `${sv(bb.original.input)} × ${sv(bb.original.input)}`, `${sv(bb.cutout.input)} × ${sv(bb.cutout.input)}`])}
        ${row(["Lager", `${sv(bb.original.stages)} steg och en klassificerare`, `de ${sv(bb.cutout.stagesKept)} första stegen och en egen avkodare (${sv(bb.cutout.decoderParameters)} parametrar)`])}
      </table>`;
  const page = `<!doctype html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Hur funkar det – SeeKopp</title>
<meta name="description" content="Hur SeeKopp gör en 3D-kopp av ett foto på ett par sekunder: modellerna, träningen, siffrorna och källorna.">
<meta name="color-scheme" content="light">
<link rel="icon" href="favicon.ico" sizes="32x32">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="canonical" href="https://kopp-e2j.pages.dev/hur-funkar-det.html">
<meta property="og:type" content="article">
<meta property="og:site_name" content="SeeKopp">
<meta property="og:url" content="https://kopp-e2j.pages.dev/hur-funkar-det.html">
<meta property="og:title" content="Hur funkar det – SeeKopp">
<meta property="og:description" content="Hur SeeKopp gör en 3D-kopp av ett foto på ett par sekunder: modellerna, träningen och siffrorna.">
<meta property="og:image" content="https://kopp-e2j.pages.dev/og.jpg">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="SeeKopp: en emaljmugg gjord till en 3D-modell från ett foto, stämplad Kopp!">
<meta property="og:locale" content="sv_SE">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="https://kopp-e2j.pages.dev/og.jpg">
<link rel="preload" href="shell/fonts/instrument-serif-regular.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="shell/fonts/instrument-serif-italic.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="shell/base.css">
<link rel="stylesheet" href="shell/stage.css">
<link rel="stylesheet" href="src/style.css">
<link rel="stylesheet" href="shell/about.css">
<script>document.documentElement.classList.add("js")</script>
<script type="application/json" id="numbers" data-made="${made.toISOString()}">${JSON.stringify(n)}</script>
</head>
<body class="about">
<!--shell:top hur-funkar-det-->

<main class="doc">
  <div class="progress" aria-hidden="true"></div>
  <section class="hero">
    <p class="kicker">Hur funkar det</p>
    <h1>Från ett foto till en 3D-kopp på ett par sekunder, utan att fotot lämnar datorn.</h1>
    <p class="lede">Allt sker i webbläsaren: en liten tränad modell skär ut koppen, en passning läser formen och vinkeln, och koppen byggs och ritas i 3D med fotots tryck runt om.</p>
    <div class="stats">
      ${stat(sv(n.pool.real), "riktiga foton med kontrollerade masker")}
      ${stat(sv(n.pool.synthetic), "renderade foton med exakta masker")}
      ${stat(kb(n.model.bytes), `${esc(nick(n.model.run))}, utskärningsmodellen`)}
      ${n.results ? stat(pct(n.results.iou), "av koppens kontur rätt på våra testfoton") : ""}
    </div>
  </section>

  <nav class="chapters" aria-label="Delar">
    <a href="#sa-funkar-det" class="c1"><b>1</b> Så funkar det</a>
    <a href="#sa-tranas-den" class="c2"><b>2</b> Så tränas den</a>
    <a href="#hur-bra" class="c3"><b>3</b> Hur bra den är</a>
  </nav>

  <section class="part p1">
    ${chapter(1, "sa-funkar-det", "Så funkar det", "Sex steg från ett foto till en kopp du kan vrida på, allt i din webbläsare.")}
    <ol class="steps">
      ${step(1, "Fotot", "Fotot avkodas i en bakgrundstråd och förminskas med samma filter som modellernas träningsfoton.", "Fotot avkodas i en bakgrundstråd (en web worker), rätt vänt, i två storlekar: en liten att läsa och en större för trycket. Den lilla förminskas med samma filter som modellernas träningsfoton, så att de ser fotot som de lärt sig se det. Sidan själv gör nästan inget, så den hackar aldrig.", ["web worker", "ImageBitmap", "bilinjärt filter"],
        pic("1-photo.webp", "Exempelfotot: en metallmugg med handtaget till höger"), `${sv(st.photo.original[0])} × ${sv(st.photo.original[1])} pixlar in, läses i ${sv(st.photo.read[0])} × ${sv(st.photo.read[1])}.`)}
      ${step(2, "Utskärningen", `${esc(nick(n.model.run))}, vår egen lilla modell, säger för varje pixel om den är ${answers}.`, `Den börjar som ${n.model.backbone}, ett nätverk som lärt sig känna igen ${sv(bb.original.classes)} sorters saker på foton. Vi behåller bara dess första steg, sätter på en egen lätt avkodare och tränar om alltihop på koppar: från ${sv(bb.original.classes)} svar till ${n.model.parts === 1 ? "ett enda" : sv(n.model.parts)} för varje pixel: ${answers}. Den körs i två steg: först på hela fotot, för att hitta koppen, sedan en gång till på ett utsnitt runt koppen, så att den ser koppen, handtaget och kanten med två till tre gånger fler pixlar. Står koppen redan nästan kant i kant räcker det första steget. Den körs på grafikkortet med WebGPU där webbläsaren har det, på några tiondels sekunder, och annars i vanlig JavaScript med samma svar. Utan något ramverk, och den funkar offline.`, [n.model.backbone, "två steg", `${sv(n.model.parameters)} parametrar`, `${kb(n.model.bytes)}`, "WebGPU"],
        pic("2-cutout.webp", "Samma foto där allt utom koppen är nedtonat, med utskärningens kant inritad"), `${sv(st.cutout.pixels)} av ${sv(st.cutout.of)} pixlar är kopp (${pct(st.cutout.pixels / st.cutout.of)}).`, versus)}
      ${step(3, "Formen", "Koppkik gissar vinkeln. Sedan ritas en kopp, jämförs med fotots kontur och rättas tills de stämmer.", "Formen läses genom att rita: en gissad profil och kameravinkel ger en kontur, som jämförs med fotots och rättas tills de stämmer (analys genom syntes). Profilen är 16 radier från botten till kanten. En tränad läsmodell (" + n.readingBackbone + ", på grafikkortet) gissar först kamerans vinkel i ett svep, både som ett tal och som en fördelning över vinklar i steg om 5°: ju säkrare den är, desto hårdare drar gissningen i passningen. Den känner igen foton tagna uppifrån och säger om det alls är en kopp, så att en vas eller en burk inte blir en mugg. Passningen prövar alla vinklar, men en vinkel långt från gissningen måste förklara konturen klart bättre för att vinna: då var gissningen fel. Hittar den ingen kopp så prövas vinklarna nära gissningen en gång till, som förut. Passningen prövar både en fri form och en rak vägg sedd genom en kamera nära koppen, där kanten ser större ut än botten. De körs sida vid sida, och den raka väggen vinner när den förklarar konturen nästan lika bra. Konturen ensam skiljer dåligt en hög kopp sedd rakt från sidan från en låg sedd lite uppifrån, så läsaren letar också upp kantens framsida inne i konturen, där läppen går framför insidan, och den avgör när vinklar nära gissningen förklarar konturen nästan lika bra. Ser utskärningen öppningen, det som syns genom kanten, så vet läsaren var kanten är vid alla vinklar: öppningens nedre kant är läppens framsida, och dess bredd är kantens insida, så att kanten inte kan slutas ihop. Utan det kan en kopp ritas som ett ägg med ett litet hål, vars kontur ser lika rätt ut. Sedd uppifrån ritar kantens ellips det mesta av koppens sida, så där rättar varje rad i konturen den del av koppen som faktiskt ritar den, och varje rättning tas försiktigt i små steg. Har fotot kamerans egna uppgifter används de: brännvidden (som nästan alla telefoner sparar) ger hur nära kameran var, så perspektivet mäts i stället för att gissas, och från en iPhone ger telefonens lutning vinkeln. På koppar uppmätta med måttband minskade det felet i hur koppen smalnar mot botten till en tredjedel. Koppens mittaxel läses på två sätt, från raderna nära kanten och botten och från hålet genom handtaget, och den läsning vars kopp inte täcker bakgrund vinner.", ["analys genom syntes", "16 profilpunkter", "kantens framsida", "passningar sida vid sida"],
        pic("3-shape.webp", "Den passade konturen, kanten och botten som ellipser, axeln och de 16 profilpunkterna över fotot"), `Kameran lutar ${sv(st.shape.tiltDeg, 1)}°. Den passade koppens kontur ligger i snitt ${sv(100 * st.shape.fitRms, 1)} % av höjden från fotots.`)}
      ${step(4, "Handtaget", "Handtaget passas som en jämn kurva med tjocklek mot pixlarna bredvid kroppen.", "Det som sticker ut utanför den passade kroppen på handtagssidan är handtaget. En kurva med fästen upptill och nedtill, utsträckning, form, lutning och tjocklek passas mot de pixlarna, så att också tunna och vikta handtag blir hela. Sedan mäts handtagets tjocklek längs hela dess längd, tvärs över kurvan, så att röret blir tjockare där det möter koppen och smalare ute i bågen, som riktiga handtag. Sett lite uppifrån visar fotot också handtagets ovansida, och det räknas bort med kamerans vinkel.", ["parametrisk kurva"],
        pic("4-handle.webp", "Handtagets pixlar och kurvan som passats till dem"), st.handle ? `Ett handtag format som ${HANDLES[st.handle.kind] ?? st.handle.kind}, beskrivet med ${sv(st.handle.points)} punkter.` : "")}
      ${step(5, "3D-modellen", "Tvärsnittet svarvas runt axeln och handtaget sveps som ett rör, på några hundradels sekunder.", "Kroppens tvärsnitt svarvas runt axeln och handtaget sveps som ett rör längs sin kurva, direkt till det som ritas. Skuggningen räknas en gång längs profilen (kroppen är rund) och delas runt om. Handtagets ändar lämnar väggen rakt ut och sjunker in till mitten av godset, så att röret aldrig sticker in i koppen. Den går att ladda ner som GLB att titta på, eller som 3MF eller STL för 3D-utskrift: då förenas kropp och handtag till en enda tät kropp (manifold, som laddas först när den behövs).", ["svarvad yta", "GLB, 3MF, STL"],
        pic("5-model.webp", "Den byggda 3D-koppen utan glasyr och tryck, sedd från fotots vinkel"), `${sv(st.model.triangles)} trianglar, ${sv(st.model.sizeMm.x)} × ${sv(st.model.sizeMm.y)} × ${sv(st.model.sizeMm.z)} mm.`)}
      ${step(6, "Visningen", "Koppen ritas med egna WebGL-program: en lugn, matt yta där fotots tryck får synas som på fotot.", "Muggen ritas med WebGL direkt. Ljuset kommer snett bakifrån betraktaren och följer med när du vrider, så att sidan du tittar på visar trycket och färgerna ungefär som på fotot; formen syns bara som en mjuk skuggning mot kanterna. Glasyren speglar rummet svagt, mest där väggen ses snett, så att trycket syns som på fotot. Trycket läggs på genom samma kamera som tog fotot. Först fylls allt runt koppen i fotot med koppens egna färger, så att bordet och väggen aldrig hamnar på glasyren. Baksidan får samma tryck vänt ett halvt varv, som på en kopp med tryck på båda sidor, så att text läses rätt. Mot sidorna, där fotot ser väggen snett, går trycket mjukt över i sin egen kantfärg, så att ränder och bakgrund fortsätter runt koppen. Insidan är lite mörkare mot botten och får kantens mjuka skugga. Skuggningen bakas in med strålar mot koppens exakta form, även där handtaget möter kroppen, och en mjuk skugga faller på bordet. Koppen står på droppbrickans galler under en espressomaskin, som byggs i koden av enkla former: krom och borstat stål, en grupp med spak, en portafilter med trähandtag, ångrör, vattenrör, en tryckmätare och små koppar på kopphyllan. Maskinen följer koppens höjd: pipen hamnar alltid strax över kanten, så en hög mugg lyfter gruppen och toppen i stället för att krocka med dem. När du drar i sidled vrids koppen på brickan; maskinen, lampan och rummet står still. Vill du se den från ett annat håll drar du i den genomskinliga spaken till höger, så flyttar kameran runt maskinen och upp eller ner. En ny kopp kommer alltid tom. Bakom står en restaurang en kväll, ett riktigt fotograferat panorama suddat som av ett objektiv med full bländare, så att lamporna blir runda ljusfläckar som speglas i kromen, och disken går ur fokus längre bort. En varm lampa snett framifrån lyser upp koppen, och koppens skugga, med handtaget, faller på gallret. Rummet och disken är tillsammans " + kb(n.sizes.scene.raw) + " och hämtas medan sidan startar; maskinen kostar ingenting att ladda, den byggs på plats. Koppen visas tom. Trycker du på kaffeknappen rinner nybryggt kaffe ur maskinens två pipar ner i koppen, med lite crema mot kanten, och en tunn ånga stiger över det. Kameran står lågt, som när man fotograferar en produkt. Koppens egen yta mörknar varsamt där den vänder sig bort, så att trycket vid sidorna, där fotot ser väggen snett, träder tillbaka. Inget 3D-bibliotek, så sidan är liten och snabb.", ["WebGL 2", "egna shaders", "espressomaskin i kod", "skuggkarta"],
        pic("6-view.webp", "Den färdiga koppen i appen, med glasyr, skugga och fotots tryck"), "")}
    </ol>
    <p class="note">Exempelfoto: <a href="${esc(st.example.source)}" rel="noopener" target="_blank">${esc(st.example.label)}</a>, ${esc(st.example.credit)}, ${esc(st.example.license)}.</p>
  </section>

  <section class="part p2">
    ${chapter(2, "sa-tranas-den", "Så tränas den", "Två små modeller lär sig av riktiga foton och av tusentals renderade koppar där svaret är känt.")}
    <h3>Vad den lär sig av</h3>
    ${stack([
      { label: "riktiga foton med kontrollerade masker", value: n.pool.real },
      { label: "renderade foton med exakta masker", value: n.pool.synthetic },
    ])}
    <div class="flow reveal" aria-label="Så blir ett riktigt foto en träningsbild">
      <div><b>Foto</b><span>med licens, från Commons, Openverse, LVIS, COCO, Open Images m.fl.</span></div>
      <div><b>Två lärare</b><span>SAM 3 och BiRefNet ritar masken var för sig</span></div>
      <div><b>Kontroll</b><span>de ska vara överens, och vår läsare ska se en kopp i masken</span></div>
      <div><b>Träning</b><span>bara godkända bilder</span></div>
    </div>
    ${bars([
      { label: "COCO, PD12M, ABO m.fl.", note: `${sv(n.teachers.mugdata.all)} prövade`, value: n.teachers.mugdata.accepted },
      { label: "Open Images", note: `${sv(n.teachers.openimages.all)} prövade`, value: n.teachers.openimages.accepted },
      { label: "Wikimedia Commons", note: `${sv(n.teachers.commons.all)} prövade`, value: n.teachers.commons.accepted },
      { label: "LVIS", note: `${sv(n.teachers.lvis.all)} prövade`, value: n.teachers.lvis.accepted },
      { label: "Openverse", note: `${sv(n.teachers.openverse.all)} prövade`, value: n.teachers.openverse.accepted },
    ])}
    <p class="note">De renderade koppfotona har allt det riktiga foton är svåra på: saker framför koppen, skuggor, speglingar, fat, kaffe och händer, nära telefonbilder och riktiga koppväggar uppmätta på 3D-modeller.</p>
    <h3>${esc(nick(n.model.run))}, utskärningen i appen <small class="run">${esc(n.model.run)}</small></h3>
    <div class="stats">
      ${stat(sv(n.training.realPhotos), "riktiga foton")}
      ${n.training.syntheticPhotos ? stat(sv(n.training.syntheticPhotos), "renderade foton") : ""}
      ${stat(`${sv(n.training.steps)} × ${sv(n.training.batch)}`, "träningssteg × bilder per steg")}
      ${stat(`${sv(minutes)} min`, `träningstid på ${esc(n.training.device.toUpperCase())}`)}
    </div>
    <p class="note">${esc(nick(n.model.run))} tränades i ${word(n.training.runs.length)} körningar som byggde vidare på varandra, ${sv(n.training.steps)} steg i allt, på poolen ovan: hela koppen, handtagets egna pixlar och det som syns genom öppningen.${n.training.averaged ? ` De sista ${word(n.training.averaged)} körningarna, finjusterade på renderade koppar med tryck, slogs till sist ihop till en modell genom att deras vikter medelvärdesbildades.` : ""} En ny version tas in först när den läser koppar bättre än den här i snitt och inte slutar läsa någon kopp som den här läser.</p>
    <h3>${esc(nick(n.readingRun))}, läsmodellen i appen <small class="run">${esc(n.readingRun)}</small></h3>
    <p>Koppkik gissar kamerans vinkel och koppens form i ett svep, så att passningen bara behöver putsa. Den lär sig ur de renderade fotona, där svaret är exakt, och ur riktiga foton vars vinkel passningen kunnat läsa säkert, och prövas på foton av koppar som skannats i 3D, där både vinkel och form är uppmätta.</p>
    <p class="note">Två mått per version, och kortare stapel är bättre. <b>Vinkel</b>: hur många grader gissningen av kamerans vinkel missar, i snitt. <b>Form</b>: hur mycket koppens kontur, radien från botten till kanten, avviker från den skannade, i snitt.</p>
    ${pairs(n.reading.map((r) => ({ label: esc(nick(r.run)), notes: trained(r), in: r.run === n.readingRun, tilt: r.tilt, profile: r.profile })),
      [{ key: "tilt", name: "Vinkel", unit: (v) => `±${sv(v, 1)}°` }, { key: "profile", name: "Form", unit: (v) => pct(v) }])}
  </section>

  <section class="part p3">
    ${chapter(3, "hur-bra", "Hur bra den är", "Hur stor del av koppens kontur som hamnar rätt, och hur det har gått uppåt.")}
    ${n.results ? `<div class="score reveal"><b>${odo(pct(n.results.iou))}</b><span>av koppens kontur hamnar rätt på våra testfoton, och ${sv(n.results.read)} av ${sv(n.results.of)} blir en kopp.${n.rig ? ` På foton där formen är uppmätt blir ${sv(n.rig.read)} av ${sv(n.rig.of)} en kopp.` : ""}</span></div>` : ""}
    ${n.wide ? `<p class="note reveal">På ett svårare testset, ${sv(n.wide.of)} koppar av sorter de vanliga testfotona saknar (på fat, i glas, med ovanliga former och handtag, uppifrån, i handen), hamnar ${pct(n.wide.iou)} rätt och ${sv(n.wide.read)} av ${sv(n.wide.of)} blir en kopp. Kopparna på fat är svårast: fatet följer ofta med i utskärningen.</p>` : ""}
    <div class="climb reveal" role="img" aria-label="${n.climb.map((c) => `${c.label || c.date}: ${pct(c.iou)}`).join(", ")}">
      ${n.climb.map((c) => { const lo = Math.min(...n.climb.map((x) => x.iou)) - 0.04, hi = Math.max(...n.climb.map((x) => x.iou)); return `<div class="col"><span class="v">${odo(pct(c.iou))}</span><span class="track"><span class="fill" style="height:${(100 * (c.iou - lo) / (hi - lo)).toFixed(1)}%"></span></span><span class="t">${esc(c.label)}<small>${esc(new Date(c.date).toLocaleDateString("sv-SE", { day: "numeric", month: "short" }))}</small></span></div>`; }).join("")}
    </div>
    <details class="more"><summary>Hur mäter vi?</summary>
    <p>Vi har ${sv(n.gold.photos)} riktiga testfoton där koppens kontur är ritad och kontrollerad för hand, ${sv(n.gold.wide)} svårare som mäts för sig, och ${sv(n.gold.rig)} foton från en kalibrerad rigg där koppens form och kamerans vinkel är exakt uppmätta (${sv(n.gold.meshes)} 3D-skannade muggar). Procenten är överlappet mellan konturen appen ritar och den kontrollerade (IoU): hur mycket som är rätt av allt som någon av dem säger är kopp. En ny modell eller ett nytt sätt tas bara in om siffrorna blir bättre.</p>
    <p>Alla sätt vi prövat att läsa testfotona, senaste mätningen av varje:</p>
    ${bars(n.variants.map((v) => ({ label: esc(v.label), note: `${sv(v.read)} av ${sv(v.of)} blev en kopp`, value: v.iou })), pct)}
    </details>
    <h3>Vad som laddas</h3>
    ${stack([
      { label: "Koppkik", value: n.sizes.reading.gz, text: kb(n.sizes.reading.gz) },
      { label: "Koppsax", value: n.sizes.model.gz, text: kb(n.sizes.model.gz) },
      { label: "kod", value: n.sizes.code.gz, text: kb(n.sizes.code.gz) },
      { label: "typsnitt", value: n.sizes.fonts.gz, text: kb(n.sizes.fonts.gz) },
    ])}
    <p class="note">Komprimerat, ${kb(["code", "model", "reading", "fonts"].reduce((a, k) => a + n.sizes[k].gz, 0))} allt som behövs för att göra en kopp. Exempelfotona (${kb(n.sizes.examples.gz)}) laddas bara när du klickar på dem, och rummet och bordet i 3D-vyn (${kb(n.sizes.scene.gz)}) först när sidan har startat.</p>
    <h3 id="tokens">Vad det har kostat i tokens</h3>
    <p>Varje anrop till en språkmodell bokförs med exakt de siffror leverantören skickade tillbaka, i en hashkedjad liggare som bara kan växa. Inget är uppskattat. Från ${esc(new Date(n.tokens.since).toLocaleDateString("sv-SE", { dateStyle: "long" }))} till ${esc(when(made))}:</p>
    <div class="stats">
      ${stat(many(n.tokens.total), "tokens totalt")}
      ${stat(sv(n.tokens.requests), "anrop")}
    </div>
    ${bars(n.tokens.models.map((m) => ({ label: esc(m.name), note: [ROLES[m.id] && esc(ROLES[m.id]), `${sv(m.requests)} anrop`].filter(Boolean).join(", "), value: m.total })), many)}
    <details class="more"><summary>Tokens i detalj</summary>
    ${n.tokens.models.filter((m) => m.id.startsWith("claude")).map((m) => `<p>Nästan allt ${esc(m.name)} läser är samtalet hittills: varje anrop läser om det från en cache, vilket är snabbare och billigare än att läsa det på nytt. Det som faktiskt skrevs är en liten del.</p>
    <table>
      ${row(["Slag", "Tokens"], true)}
      ${row(["Nytt in (frågor, filer, svar från verktyg)", many(m.fresh)])}
      ${row(["Återläst ur cachen", many(m.reread)])}
      ${row(["Skrivet (kod, text, verktygsanrop)", many(m.written)])}
      ${row(["– varav tänkande", many(m.thinking)])}
    </table>`).join("\n    ")}
    <p>DeepSeek per uppgift:</p>
    <table>
      ${row(["Uppgift", "Anrop", "Tokens"], true)}
      ${n.tokens.tasks.map((t) => row([esc(t.name), sv(t.requests), many(t.total)])).join("\n      ")}
    </table>
    </details>
  </section>

</main>
<!--rail-->
${FOOTER}
<script>${readFileSync(join(APP, "src/about.js"), "utf8").trim()}</script>
</body>
</html>
`;
  // The rail beside the page on wide screens (placed by about.js): the parts, drawn as long as
  // they are, and where you are. Length is shown, never stated as reading time.
  const parts = [...page.matchAll(/<section class="part p(\d)">([\s\S]*?)<\/section>/g)].map(([, no, body]) => {
    const [, id, title] = body.match(/id="([^"]+)"><span class="big">\d<\/span><div><p class="kicker">[^<]*<\/p><h2>([^<]*)<\/h2>/);
    return { no, id, title };
  });
  const rail = `<nav class="rail" aria-label="Delar på sidan">
  <p class="rail-head"><b class="rail-pct">0 %</b><span>av sidan läst</span></p>
  <div class="rail-track">
    <span class="rail-view"></span>
    ${parts.map((p) => `<a class="rail-part c${p.no}" href="#${p.id}"><span class="seg"><i></i></span><span class="lbl"><span class="no">${p.no}</span>${esc(p.title)}<small class="at"></small></span></a>`).join("\n    ")}
    <span class="rail-dot"></span>
  </div>
</nav>`;
  return page.replace("<!--rail-->", rail);
}

// The licences page (app/licenser.html, reached from the footer): privacy, and where every
// photo, model, typeface and library comes from, with its licence. Built from the about page's
// head, header and footer.
export function renderLicences(n, made = new Date()) {
  const examples = json(join(APP, "examples/manifest.json"));
  const main = `<main class="doc">
  <section class="hero">
    <p class="kicker">Källor och licenser</p>
    <h1>Vad SeeKopp bygger på, och vad som händer med ditt foto.</h1>
  </section>

  <section id="integritet">
    <h2>Integritet</h2>
    <p>Fotot du väljer läses och blir en 3D-kopp i din egen webbläsare, och skickas inte någonstans. Sidan sparar inga kakor, ingen statistik och inga konton, och hämtar bara sina egna filer (koden, modellerna, typsnittet och exempelfotot du klickar på) från samma adress. Sidan ligger hos Cloudflare Pages, som likt alla webbvärdar kan se att en sida hämtas.</p>
    <p>När det inte blir någon kopp skickas en felrapport till oss, så att vi kan göra SeeKopp bättre. Den säger vad som gick fel och varför, vilken version av sidan och av modellerna som användes, mätvärden från läsningen, fotots storlek i pixlar, hur lång tid stegen tog och vilken webbläsare du använder. Den innehåller aldrig fotot, ingen IP-adress och inget annat som pekar ut dig, och raderas automatiskt efter 90 dagar.</p>
    <p>Fotot skickas bara om du själv trycker på <i>Skicka fotot till oss</i>. Då skickas en ny bild av det, högst 1&nbsp;600 pixlar och utan den ursprungliga filens uppgifter om plats och kamera. Bara vi kan se det, vi använder det enbart för att förstå varför läsningen misslyckades, och det raderas automatiskt efter 90 dagar.</p>
    <p>Delar du din kopp till galleriet (knappen bredvid tryckknappen när koppen är klar) sparar vi en mindre bild av fotot (högst 800 pixlar, utan filens uppgifter om plats och kamera), en bild av 3D-koppen, koppens form och dagens datum. Det sparas för ett galleri som kommer senare; inget visas någonstans förrän det öppnar, och vi tittar igenom bidragen innan dess. Du kan ångra direkt efter att du delat, så tas allt bort på en gång. Vill du ha bort en delad kopp senare, skriv till oss på GitHub.</p>
    <p>För att stoppa missbruk räknas hur många rapporter, foton och delade koppar som kommer från samma avsändare under en timme, under ett saltat hashvärde av adressen som raderas efter timmen. Själva adressen sparas aldrig. Allt lagras hos Cloudflare (Workers KV) och går inte att hämta från sidan.</p>
    <p>SeeKopp är gratis och tjänar inga pengar. Därför används också material vars licens bara tillåter icke-kommersiell användning; allt anges här nedan.</p>
  </section>

  <section id="kallor">
    <h2>Källor och licenser</h2>
    <h3>Exempelfotona</h3>
    <ul class="sources">
      ${examples.map((p) => `<li>${p.source ? `<a href="${esc(p.source)}" rel="noopener" target="_blank">${esc(p.label)}</a>` : esc(p.label)}: ${esc(p.credit)}, ${esc(/^(public domain|allmän egendom)$/i.test(p.license) ? "allmän egendom" : p.license)}</li>`).join("\n      ")}
    </ul>
    <h3>Rummet och bordet i 3D-vyn</h3>
    <ul class="sources">
      <li><a href="https://polyhaven.com/a/warm_restaurant_night" rel="noopener" target="_blank">Warm Restaurant (Night)</a> och <a href="https://polyhaven.com/a/wood_table_001" rel="noopener" target="_blank">Wood Table 001</a> från <a href="https://polyhaven.com" rel="noopener" target="_blank">Poly Haven</a>, CC0.</li>
    </ul>
    <h3>Träning och mätning</h3>
    <ul class="sources">
      <li>Foton från <a href="https://commons.wikimedia.org" rel="noopener" target="_blank">Wikimedia Commons</a> (CC0, allmän egendom, CC BY, CC BY-SA), med källa per foto.</li>
      <li>Foton via <a href="https://openverse.org" rel="noopener" target="_blank">Openverse</a>, med licens och källa per foto.</li>
      <li><a href="https://www.lvisdataset.org" rel="noopener" target="_blank">LVIS</a> (CC BY 4.0) på <a href="https://cocodataset.org" rel="noopener" target="_blank">COCO</a>-foton från Flickr med fri licens.</li>
      <li>Fler foton från COCO och Open Images, med Flickr-licens per foto (några bara för icke-kommersiellt bruk), där maskerna ritats av SAM 3 och BiRefNet.</li>
      <li><a href="https://storage.googleapis.com/openimages/web/index.html" rel="noopener" target="_blank">Open Images</a> (masker CC BY 4.0, foton CC BY 2.0 från Flickr, med fotograf per foto).</li>
      <li>Foton från <a href="https://huggingface.co/datasets/Spawning/PD12M" rel="noopener" target="_blank">PD12M</a> och Megalith (CC0 och allmän egendom), CommonCatalog (CC BY) och <a href="https://amazon-berkeley-objects.s3.amazonaws.com/index.html" rel="noopener" target="_blank">Amazon Berkeley Objects</a> (CC BY 4.0, © Amazon.com).</li>
      <li>Bordsytor och rumspanoramor i de renderade koppfotona från <a href="https://polyhaven.com" rel="noopener" target="_blank">Poly Haven</a> (CC0).</li>
      <li>Koppväggar uppmätta på 3D-modeller från Objaverse (CC BY), <a href="https://sketchfab.com" rel="noopener" target="_blank">Sketchfab</a> (CC BY, CC BY-SA och CC BY-NC, med upphovsperson och länk per modell i träningens förteckning), Toys4K (Stojanov m.fl. 2021; bara i träningen, mätningarna delas inte vidare) och Google Scanned Objects (CC BY 4.0).</li>
      <li><a href="https://www.ycbbenchmarks.com" rel="noopener" target="_blank">YCB</a> och <a href="https://research.google/blog/scanned-objects-by-google-research-a-dataset-of-3d-scanned-common-household-items/" rel="noopener" target="_blank">Google Scanned Objects</a> (CC BY 4.0): 3D-skannade muggar och riggfoton.</li>
    </ul>
    <h3>Byggt med</h3>
    <ul class="sources">
      <li>I sidan: <a href="https://github.com/Instrument/instrument-serif" rel="noopener" target="_blank">Instrument Serif</a> (SIL OFL 1.1), <a href="https://github.com/elalish/manifold" rel="noopener" target="_blank">manifold</a> (Apache 2.0, för utskriftsfilerna) utskärningsmodellen, byggd på ${n.backbone.name} (ImageNet-vikter, ${n.backbone.licence === "apache-2.0" ? "Apache 2.0" : "BSD-3"}), och läsmodellen, byggd på ${n.readingBackbone} (ImageNet-vikter, ${n.readingBackbone.startsWith("RepViT") ? "Apache 2.0" : "BSD-3"}).</li>
      <li>För träningen: PyTorch och torchvision (BSD-3), timm (Apache 2.0), BiRefNet (MIT) och SAM 3 (Metas SAM-licens) som lärare för maskerna, och DeepSeek som granskar dem.</li>
      <li>Allt med licens och länk samlas också i <code>mug-from-photo/LICENSES.md</code> i källkoden.</li>
    </ul>
  </section>
</main>`;
  return render(n, made)
    .replace(/<title>[^<]*<\/title>/, "<title>Källor och licenser – SeeKopp</title>")
    .replace(/<meta name="description" content="[^"]*">/, '<meta name="description" content="Integritet och licenser för SeeKopp: vad som händer med ditt foto och felrapporterna, och varifrån fotona, modellerna och typsnittet kommer.">')
    .replaceAll("hur-funkar-det.html\">", "licenser.html\">").replace(/(og:url" content="[^"]*)hur-funkar-det\.html/, "$1licenser.html").replace(/(rel="canonical" href="[^"]*)hur-funkar-det\.html/, "$1licenser.html")
    .replace(/<meta property="og:title" content="[^"]*">/, '<meta property="og:title" content="Källor och licenser – SeeKopp">')
    .replace(/<script type="application\/json" id="numbers"[^>]*>[\s\S]*?<\/script>\n/, "")
    .replace("<!--shell:top hur-funkar-det-->", "<!--shell:top licenser-->").replace(FOOTER, "<!--shell:foot licenser-->")
    .replace(/<nav class="rail"[\s\S]*?<\/nav>\n/, "") // the rail and its script are the about page's own
    .replace(/<script>\/\/ The "Hur funkar det" page's only script[\s\S]*?<\/script>\n/, "")
    .replace(/<main class="doc">[\s\S]*<\/main>/, main);
}

// The footer the pages share: web-shell's, filled from app/site.json when the page is served or
// built (web-shell/building/chrome.mjs).
export const FOOTER = "<!--shell:foot hur-funkar-det-->";

if (import.meta.url === `file://${process.argv[1]}`) {
  const n = compute(), made = new Date();
  writeFileSync(join(APP, "hur-funkar-det.html"), render(n, made));
  writeFileSync(join(APP, "licenser.html"), renderLicences(n, made));
  console.log("app/hur-funkar-det.html, app/licenser.html");
}
