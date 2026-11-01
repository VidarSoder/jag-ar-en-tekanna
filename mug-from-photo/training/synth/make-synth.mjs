// Make synthetic training photos: render.html in headless Chrome (GPU when it can), batch
// after batch, into training/data/synth/: photos/<id>.jpg, masks/<id>.png (the middle mug's
// visible pixels, exact), handles/<id>.png and openings/<id>.png (the handle's part of that mask,
// and what is seen through the rim: the inner wall and the drink) and scenes.jsonl
// (each scene's mug/1, camera, what is around). Seeds are consecutive, so a run can be
// continued with --start (scenes already made are skipped). --parts-only (or --handles-only) redraws scenes already made for their part masks
// alone (the same seed draws the same scene), checking that the mask comes out the same (to
// 0.5 % of its pixels: the builder has changed a little since the early seeds were drawn); it
// skips scenes that have one, so a stopped pass carries on where it was. --step draws every
// step-th seed only. A batch that takes over two minutes (a scene the renderer hangs on) is
// written to data/synth/stuck.json and the run stops: run again (supervise.py does), and those
// seeds are left out. So are scenes whose mask no longer redraws the same (--handles-only), so
// a restart does not draw them again.
//
//   node mug-from-photo/training/synth/make-synth.mjs [--count 2000] [--start 0] [--step 1] [--size 384] [--handles-only] [--out <dir>]

import { execFileSync, spawn } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const PART = join(HERE, "..", ".."), DATA = join(HERE, "..", "data");
const arg = (name, fallback) => (process.argv.includes(name) ? Number(process.argv[process.argv.indexOf(name) + 1]) : fallback);
const COUNT = arg("--count", 2000), START = arg("--start", 0), STEP = arg("--step", 1), SIZE = arg("--size", 384), BATCH = 16;
// --parts-only (or its old name --handles-only): the part masks alone, for scenes already made.
// --out <dir>: somewhere else than data/synth (a look at new scenes before they join the training set).
const OUT = process.argv.includes("--out") ? resolve(process.argv[process.argv.indexOf("--out") + 1]) : join(DATA, "synth"), HANDLES_ONLY = process.argv.includes("--parts-only") || process.argv.includes("--handles-only");
for (const d of ["photos", "masks", "handles", "openings"]) mkdirSync(join(OUT, d), { recursive: true });

// Photos: the mug photos for printed motifs, the background set (collect-photos.py --set
// backgrounds: tables, counters, cafés, no mugs) behind the mugs.
const listed = (manifestFile, folder, background) => {
  const path = join(HERE, "..", manifestFile);
  if (!existsSync(path)) return [];
  return JSON.parse(readFileSync(path, "utf8")).filter((e) => existsSync(join(DATA, folder, `${e.id}.jpg`)))
    .map((e) => ({ url: `/training/data/${folder}/${e.id}.jpg`, background }));
};
// And from seed 70000 the table surfaces and rooms (make-assets.py, assets-manifest.json), by kind.
const assetsFile = join(HERE, "assets-manifest.json");
const assets = existsSync(assetsFile) ? JSON.parse(readFileSync(assetsFile, "utf8")).assets
  .filter((e) => existsSync(join(DATA, "synth-assets", `${e.kind}s`, `${e.id}.jpg`)))
  .map((e) => ({ url: `/training/data/synth-assets/${e.kind}s/${e.id}.jpg`, background: false, kind: e.kind })) : [];
const photos = [...listed("real-manifest.json", "real", false), ...listed("backgrounds-manifest.json", "backgrounds", true), ...assets];

// Serve the part's folder, start Chrome, open the page.
const port = 8800 + Math.floor(Math.random() * 100);
const server = spawn("python3", ["-m", "http.server", String(port), "--bind", "127.0.0.1", "--directory", PART], { stdio: "ignore" });
const profile = mkdtempSync(join(tmpdir(), "synth-"));   // Chrome's own profile, removed when the run ends
const chrome = spawn(process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${port + 100}`,
  `--user-data-dir=${profile}`, "--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist", "about:blank"], { stdio: "ignore" });
const stop = () => { chrome.kill("SIGKILL"); server.kill(); rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); };
process.on("exit", stop);

try {
  let target;
  for (let i = 0; i < 150 && !target; i++) {
    await new Promise((r) => setTimeout(r, 200));
    target = await fetch(`http://127.0.0.1:${port + 100}/json/list`).then((r) => r.json()).then((l) => l.find((t) => t.type === "page")).catch(() => null);
  }
  if (!target) throw new Error("Chrome did not start within 30 s");
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  let id = 0;
  const waiting = new Map();
  ws.addEventListener("message", ({ data }) => { const m = JSON.parse(data); waiting.get(m.id)?.(m); waiting.delete(m.id); });
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    waiting.set(++id, (m) => (m.error ? reject(new Error(m.error.message)) : resolve(m.result)));
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  await send("Page.navigate", { url: `http://127.0.0.1:${port}/training/synth/render.html` });
  for (let i = 0; !(await evaluate("window.ready === true").catch(() => false)); i++) {
    if (i > 100) throw new Error("render.html never became ready");
    await new Promise((r) => setTimeout(r, 200));
  }
  console.log(`${await evaluate(`start(${JSON.stringify(photos)})`)} photos (${photos.filter((p) => p.background).length} backgrounds); renderer: ${await evaluate("(() => { const g = document.createElement('canvas').getContext('webgl2'); const d = g.getExtension('WEBGL_debug_renderer_info'); return d ? g.getParameter(d.UNMASKED_RENDERER_WEBGL) : '?'; })()")}`);

  const started = Date.now();
  let skipped = 0, differ = 0;
  const nearlySame = (file, png) => {
  const count = (args, input) => Number(execFileSync("magick", args, { input }).toString().trim());
  const area = count([file, "-format", "%[fx:mean*w*h]", "info:"]);
  // compare writes the differing pixel count to stderr and exits 1 when there are any
  let differing;
  try { differing = Number(execFileSync("magick", ["compare", "-metric", "AE", file, "png:-", "null:"], { input: png, stdio: ["pipe", "pipe", "pipe"] }).toString() || 0); }
  catch (err) { differing = parseFloat(err.stderr.toString()); }
  return Number.isFinite(differing) && differing <= 0.005 * area;
};
const name = (seed) => `s${String(seed).padStart(6, "0")}`;
  const STUCK = join(OUT, "stuck.json"), stuck = new Set(existsSync(STUCK) ? JSON.parse(readFileSync(STUCK, "utf8")) : []);
  const todo = Array.from({ length: Math.ceil(COUNT / STEP) }, (_, i) => START + i * STEP)
    .filter((seed) => !stuck.has(seed))
    .filter((seed) => HANDLES_ONLY || !existsSync(join(OUT, "photos", `${name(seed)}.jpg`))) // a restart carries on
    .filter((seed) => !HANDLES_ONLY || (existsSync(join(OUT, "masks", `${name(seed)}.png`)) && !existsSync(join(OUT, "openings", `${name(seed)}.png`))));
  for (let at = 0; at < todo.length; at += BATCH) {
    const seeds = todo.slice(at, at + BATCH);
    const drawn = await Promise.race([evaluate(`batch(${JSON.stringify(seeds)}, ${SIZE})`), new Promise((done) => setTimeout(() => done(null), 120000))]);
    if (!drawn) {
      writeFileSync(STUCK, JSON.stringify([...new Set([...stuck, ...seeds])]) + "\n");
      console.log(`\nseeds ${seeds[0]}-${seeds.at(-1)} hung the renderer: left out from now on (${STUCK})`);
      process.exit(3);
    }
    // Most of a batch failing is the renderer broken (a lost GL context, "memory access out of
    // bounds"), not the scenes: stop, so the run restarts with a fresh Chrome.
    // (A mug the builder refuses is skipped every time, with its reason in Swedish: left out.)
    const refused = (s) => s.skipped && /[åäö]/i.test(s.skipped);
    for (const s of drawn) if (refused(s)) stuck.add(s.seed);
    if (drawn.filter((s) => s.skipped && !refused(s)).length > seeds.length / 2) {
      // the first scene that failed most likely broke it for the rest: left out from now on
      const first = drawn.find((s) => s.skipped && !refused(s));
      stuck.add(first.seed);
      writeFileSync(STUCK, JSON.stringify([...stuck]) + "\n");
      console.log(`\nseeds ${seeds[0]}-${seeds.at(-1)}: the renderer failed on most (${first.skipped}); seed ${first.seed} left out; stopping for a fresh start`);
      process.exit(4);
    }
    for (const s of drawn) {
      if (s.skipped) { skipped++; console.log(`\nseed ${s.seed} skipped: ${s.skipped}`); continue; } // the same seed is always skipped
      const id = name(s.seed);
      if (HANDLES_ONLY) {
        // Only when the redrawn mask is the one on disk, or nearly (counted by ImageMagick).
        const was = join(OUT, "masks", `${id}.png`), redrawn = Buffer.from(s.png, "base64");
        if (!readFileSync(was).equals(redrawn) && !nearlySame(was, redrawn)) { differ++; stuck.add(s.seed); continue; }
        writeFileSync(join(OUT, "handles", `${id}.png`), Buffer.from(s.handlePng, "base64"));
        writeFileSync(join(OUT, "openings", `${id}.png`), Buffer.from(s.openingPng, "base64"));
        continue;
      }
      writeFileSync(join(OUT, "photos", `${id}.jpg`), Buffer.from(s.jpg, "base64"));
      writeFileSync(join(OUT, "masks", `${id}.png`), Buffer.from(s.png, "base64"));
      writeFileSync(join(OUT, "handles", `${id}.png`), Buffer.from(s.handlePng, "base64"));
      writeFileSync(join(OUT, "openings", `${id}.png`), Buffer.from(s.openingPng, "base64"));
      appendFileSync(join(OUT, "scenes.jsonl"), JSON.stringify({ id, ...s.meta }) + "\n");
    }
    if (HANDLES_ONLY) writeFileSync(STUCK, JSON.stringify([...stuck]) + "\n");
    const done = at + seeds.length, rate = done / ((Date.now() - started) / 1000);
    process.stdout.write(`\r${done}/${todo.length}  ${rate.toFixed(1)}/s  `);
  }
  if (HANDLES_ONLY) {
    console.log(`\n${readdirSync(join(OUT, "openings")).length} part masks (handles/, openings/) in ${OUT} (${differ} scenes drew a different mask than the one made, so got none)`);
    process.exit(0);
  }
  const made = readdirSync(join(OUT, "photos")).length;
  // How many exist, in git (the photos are not), for the "Hur funkar det" page; a look elsewhere
  // (--out) is not the training set and leaves the count alone.
  if (OUT === join(DATA, "synth")) writeFileSync(join(HERE, "..", "synth-made.json"), JSON.stringify({ photos: made, size: SIZE, note: "synthetic photos in data/synth, counted by make-synth.mjs" }, null, 1) + "\n");
  console.log(`\n${made} synthetic photos in ${OUT} (${skipped} seeds skipped: mugs the builder refuses)`);
  ws.close();
} finally {
  stop();
}
