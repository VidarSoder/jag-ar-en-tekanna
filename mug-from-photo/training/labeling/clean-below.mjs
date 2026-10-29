// Cut what lies under the cup out of the two-teacher labels: the reflection in a glossy table, the
// shadow under the foot. Both teachers often take them for cup, and every cut-out model trained on
// those labels learnt to (pink-floral and a measured Moomin photo fell to the colour reader). For
// each accepted label: the app's own reading of the mask (the reading model's tilt, then the body
// fit), the fitted body's lowest point (the front of its base), and the mask's pixels more than
// a small margin below it removed, in every column. (Not the bottom edge per column: the fit
// reads the side without the handle, so on the handle's side it can end inside the cup.) A mask
// the reader turns away is left as it is.
//
//   node mug-from-photo/training/labeling/clean-below.mjs [--part i/n] [--ids a,b]
//     -> data/relabel/cleaned/<id>.png (work size) and labeling/cleaned/<i>-of-<n>.json ({ id: share removed })
//   node mug-from-photo/training/labeling/clean-below.mjs --labels
//     -> labels-teachers-clean.jsonl: labels-teachers.jsonl with the cleaned masks where there are any
// (DECODE_WITH=pil where there is no ImageMagick, as shape-check.mjs.)
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { grayResized, pageRgba, photoSize } from "../../eval/browser-decode.mjs";
import { execFileSync } from "node:child_process";
import { writeMask } from "../../eval/handmade/viewing/images.js";
import { fitToWorkSize, readWithCutout } from "../../app/src/reading/photo-reader.js";
import { createReadingNet, readingInput, readingResult, readingWeights } from "../../app/src/reading/reading-net.js";
import { drawOutline } from "../../app/src/reading/body-fit.js";

const TRAINING = join(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = join(TRAINING, "data", "relabel", "cleaned"), SHARES = join(TRAINING, "labeling", "cleaned");
const option = (k) => (process.argv.includes(k) ? process.argv[process.argv.indexOf(k) + 1] : null);
// Below the fitted base by more than this share of the cup's height (plus two pixels): not cup.
const MARGIN = 0.015;

const labels = readFileSync(join(TRAINING, "labels-teachers.jsonl"), "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));

if (process.argv.includes("--labels")) {
  const shares = Object.assign({}, ...readdirSync(SHARES).filter((f) => f.endsWith(".json")).map((f) => JSON.parse(readFileSync(join(SHARES, f), "utf8"))));
  const out = labels.map((r) => (shares[r.id] > 0 && existsSync(join(OUT, `${r.id}.png`)) ? { ...r, mask: `relabel/cleaned/${r.id}.png`, cleaned: shares[r.id] } : r));
  writeFileSync(join(TRAINING, "labels-teachers-clean.jsonl"), out.map((r) => JSON.stringify(r)).join("\n") + "\n");
  const changed = out.filter((r) => r.cleaned);
  console.log(`${changed.length} of ${out.length} masks cleaned (mean ${(100 * changed.reduce((s, r) => s + r.cleaned, 0) / Math.max(changed.length, 1)).toFixed(1)} % of their pixels removed) -> labels-teachers-clean.jsonl`);
  process.exit(0);
}

const MODEL = join(TRAINING, "..", "app", "models", "reading");
const graph = JSON.parse(readFileSync(join(MODEL, "model.json"), "utf8")), bin = readFileSync(join(MODEL, "model.bin"));
const net = createReadingNet(graph, readingWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length)));
const [part, parts] = (option("--part") ?? "1/1").split("/").map(Number);
const only = option("--ids") ? new Set(option("--ids").split(",")) : null;
const todo = labels.filter((r, i) => r.status === "accepted" && r.mask.startsWith("relabel/combined/") && (only ? only.has(r.id) : i % parts === part - 1));
mkdirSync(OUT, { recursive: true });
mkdirSync(SHARES, { recursive: true });

// A grey PNG through ImageMagick, or Pillow where there is none (DECODE_WITH=pil, the MacBook Pro).
const saveMask = (path, mask, W, H) => (process.env.DECODE_WITH === "pil"
  ? execFileSync(process.env.PIL_PYTHON ?? "python3", ["-c", "import sys;from PIL import Image;Image.frombytes('L',(int(sys.argv[1]),int(sys.argv[2])),sys.stdin.buffer.read()).save(sys.argv[3])", String(W), String(H), path], { input: Buffer.from(Uint8Array.from(mask, (v) => (v ? 255 : 0))) })
  : writeMask(path, mask, W, H));

const shares = {}, started = Date.now();
for (const [k, r] of todo.entries()) {
  const photo = join(TRAINING, "data", r.photo), [W, H] = fitToWorkSize(...photoSize(photo));
  const image = { width: W, height: H, data: pageRgba(photo, W, H) };
  const mask = Uint8Array.from(grayResized(join(TRAINING, "data", r.mask), W, H), (v) => (v > 127 ? 1 : 0));
  const hint = readingResult(graph, net.run(readingInput(graph.input, image, mask)), image);
  const read = readWithCutout(image, Uint8Array.from(mask), { hint });
  shares[r.id] = 0;
  if (read.status === "mug") {
    const c = read.camera, columns = Array.from({ length: W }, (_, x) => Math.abs(x - c.axis));
    const { bottom } = drawOutline({ tilt: Math.asin(c.sinTilt), persp: c.persp, near: c.near, baseY: c.baseY, heightPx: c.heightPx, profile: read.mug.body.profile }, [Math.round(c.baseY)], columns);
    const lowest = Math.max(...bottom.filter(Number.isFinite)), margin = MARGIN * c.heightPx + 2;
    let removed = 0, area = 0;
    for (let x = 0; x < W; x++) {
      const cut = lowest + margin;
      for (let y = 0; y < H; y++) if (mask[y * W + x]) { area++; if (y > cut) { mask[y * W + x] = 0; removed++; } }
    }
    shares[r.id] = +(removed / Math.max(area, 1)).toFixed(4);
    if (removed) saveMask(join(OUT, `${r.id}.png`), mask, W, H);
  }
  if (k % 50 === 0) console.log(`${k}/${todo.length} ${((Date.now() - started) / 1000).toFixed(0)} s`);
}
writeFileSync(join(SHARES, only ? "trial.json" : `${part}-of-${parts}.json`), JSON.stringify(shares) + "\n");
const cut = Object.values(shares).filter((v) => v > 0);
console.log(`${todo.length} masks: ${cut.length} cleaned, ${cut.filter((v) => v > 0.02).length} lost more than 2 % of their pixels`);
