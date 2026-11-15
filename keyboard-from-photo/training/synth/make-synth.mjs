// Synthetic photos for the reader: every board describe.py built (data/synth/boards/, glb/) drawn
// by render.html in headless Chrome from a few views, into training/data/synth/: photos/<id>.jpg,
// masks/<id>.png (the keyboard's visible pixels, exact) and scenes.jsonl (each photo's board seed,
// its labels for the reader, the case top's corners in the photo, the camera). A board's GLB is
// removed once all its views are drawn (--keep-glb keeps it; describe.py builds it again from its
// seed). A restart carries on where it was. With --meshes, the boards are the downloaded branded
// models listed in data/meshes/boards.json (mesh-boards.py), drawn into data/meshes/ instead.
// --look v1 draws with the scene before 2026-10-31 (scene-v1.js), v2 (the default) as a phone takes
// it (scene.js); --out writes the photos, masks and scenes.jsonl into another folder (the boards are
// still read from data/synth or data/meshes), e.g. to draw the same boards in both looks.
// --purpose keys draws the second pass's boards (describe.py --variety keys, in data/keys) for reading
// their keys: 2048 px and two views by default, and each photo's row also holds every key's cap top in
// the photo with how much of it shows, and the camera's matrices (docs/pass-two-renders.md).
// --boards reads the boards (boards/, glb/) from another folder inside keyboard-from-photo/ (e.g. under data/).
//
//   node keyboard-from-photo/training/synth/make-synth.mjs [--views 3] [--size 384] [--keep-glb] [--meshes] [--look v2] [--out <folder>] [--purpose keys] [--boards <folder>]

import { spawn } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const text = (name, fallback) => (process.argv.includes(name) ? process.argv[process.argv.indexOf(name) + 1] : fallback);
const arg = (name, fallback) => Number(text(name, fallback));
const PURPOSE = text("--purpose", "photo"), FOR_KEYS = PURPOSE === "keys";
const PART = join(HERE, "..", ".."), DATA = join(HERE, "..", "data"), BOARDS = text("--boards", join(DATA, process.argv.includes("--meshes") ? "meshes" : FOR_KEYS ? "keys" : "synth")), OUT = text("--out", BOARDS);
const VIEWS = arg("--views", FOR_KEYS ? 2 : 3), SIZE = arg("--size", FOR_KEYS ? 2048 : 384), MESHES = process.argv.includes("--meshes"), KEEP = MESHES || process.argv.includes("--keep-glb");
const LOOK = text("--look", "v2");
for (const d of ["photos", "masks"]) mkdirSync(join(OUT, d), { recursive: true });

// What the scenes are made of (copied from mug-from-photo's sets, credited in training/sources/):
// table surfaces, room panoramas, background photos.
const files = (folder) => readdirSync(join(DATA, "scenery", folder)).filter((f) => f.endsWith(".jpg")).map((f) => `/training/data/scenery/${folder}/${f}`);
const scenery = { tables: files("tables"), rooms: files("rooms"), backgrounds: files("backgrounds") };

const port = 4900 + Math.floor(Math.random() * 50);
const server = spawn("python3", ["-m", "http.server", String(port), "--bind", "127.0.0.1", "--directory", PART], { stdio: "ignore" });
const profile = mkdtempSync(join(tmpdir(), "kb-synth-"));   // Chrome's own profile: over 1 GB after a run, so removed when it ends
const chrome = spawn(process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${port + 100}`,
  `--user-data-dir=${profile}`, "--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist", "about:blank"], { stdio: "ignore", detached: true });
// Chrome and its helpers (a process group of their own) killed together, then its profile removed: on the Studio its GPU
// helper still wrote into the profile after the main process died, the removal threw and every chunk was drawn again.
const stop = () => {
  try { process.kill(-chrome.pid, "SIGKILL"); } catch { chrome.kill("SIGKILL"); }
  server.kill();
  for (let attempt = 0; attempt < 3; attempt++) {
    try { rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); return; } catch (err) {
      if (attempt === 2) console.error(`could not remove Chrome's profile ${profile}: ${err.code}`);
      const until = Date.now() + 1000;
      while (Date.now() < until);                       // the exit handler cannot wait asynchronously
    }
  }
};
process.on("exit", stop);

try {
  let target;
  for (let i = 0; i < 450 && !target; i++) {
    await new Promise((r) => setTimeout(r, 200));
    target = await fetch(`http://127.0.0.1:${port + 100}/json/list`).then((r) => r.json()).then((l) => l.find((t) => t.type === "page")).catch(() => null);
  }
  if (!target) throw new Error("Chrome did not start within 90 s");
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
  await evaluate(`start(${JSON.stringify(scenery)}, ${JSON.stringify(LOOK)})`);
  console.log(`renderer: ${await evaluate("(() => { const g = document.createElement('canvas').getContext('webgl2'); const d = g.getExtension('WEBGL_debug_renderer_info'); return d ? g.getParameter(d.UNMASKED_RENDERER_WEBGL) : '?'; })()")}`);

  const name = (seed, v) => `${MESHES ? "m" : "k"}${String(seed).padStart(6, "0")}-${v}`;
  const listed = MESHES ? new Map(JSON.parse(readFileSync(join(BOARDS, "boards.json"), "utf8")).map((b) => [b.seed, b])) : null;
  const boards = MESHES ? [...listed.keys()] : readdirSync(join(BOARDS, "boards")).filter((f) => f.endsWith(".json")).map((f) => Number(f.slice(0, -5))).sort((a, b) => a - b);
  const todo = boards.filter((seed) => (MESHES || existsSync(join(BOARDS, "glb", `${seed}.glb`))) && !existsSync(join(OUT, "photos", `${name(seed, VIEWS - 1)}.jpg`)));
  const started = Date.now();
  let made = 0, skipped = 0;
  for (const [n, seed] of todo.entries()) {
    const board = MESHES ? listed.get(seed) : JSON.parse(readFileSync(join(BOARDS, "boards", `${seed}.json`), "utf8"));
    const facts = { seed, cornersGl: board.cornersGl, mesh: board.mesh, widthM: board.widthM, finish: board.keyboard?.case?.finish, split: !!board.labels?.split,
      glb: `/${relative(PART, join(BOARDS, "glb", `${seed}.glb`))}`,      // served from the part's folder: --boards must lie inside it
      ...(FOR_KEYS ? { purpose: "keys", keyTops: (board.keys ?? []).filter((k) => k.top).map((k) => [k.index, k.top]),
        controlTops: (board.controls ?? []).filter((k) => k.top).map((k) => [k.index, k.top]), finder: board.finder === true ? true : board.finder ?? false } : {}) };
    for (let v = 0; v < VIEWS; v++) {
      const file = join(OUT, "photos", `${name(seed, v)}.jpg`);
      if (existsSync(file)) continue;
      const drawn = await Promise.race([evaluate(`view(${JSON.stringify(facts)}, ${v}, ${SIZE})`), new Promise((done) => setTimeout(() => done({ skipped: "took over a minute" }), 60000))]);
      if (drawn.skipped) { skipped++; console.log(`\n${name(seed, v)} skipped: ${drawn.skipped}`); continue; }
      writeFileSync(join(OUT, "masks", `${name(seed, v)}.png`), Buffer.from(drawn.png, "base64"));
      writeFileSync(file, Buffer.from(drawn.jpg, "base64"));
      appendFileSync(join(OUT, "scenes.jsonl"), JSON.stringify({ id: name(seed, v), seed, view: v, labels: board.labels, ...drawn.meta }) + "\n");
      made++;
    }
    if (!KEEP) rmSync(join(BOARDS, "glb", `${seed}.glb`));
    process.stdout.write(`\r${n + 1}/${todo.length} boards  ${(made / ((Date.now() - started) / 1000)).toFixed(1)} photos/s  `);
  }
  console.log(`\n${made} photos made, ${skipped} skipped; ${readdirSync(join(OUT, "photos")).length} in ${OUT}`);
  ws.close();
} finally {
  stop();
}
