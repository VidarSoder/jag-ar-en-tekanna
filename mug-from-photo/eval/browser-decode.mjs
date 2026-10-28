// Photos decoded and shrunk exactly as the page does it: the page's own loadPhoto
// (app/src/capture/load-photo.js: createImageBitmap, then drawImage onto a canvas at the work
// size) in headless Chrome. The harnesses otherwise shrink with ImageMagick, which filters
// differently, so a photo can read one way in node and another in the browser. The canvas
// asks for willReadFrequently, which keeps it on the CPU in every browser, so Chrome runs here
// without the GPU (a training on it can go on).
//
// The pixels are kept in eval/out/decoded/<photo path>.rgba (+ .json with the size); with
// --browser-decode, run-gold.mjs and handmade/scoring/score-app.mjs read them from there and
// decode any photo not yet there first.
//
//   node mug-from-photo/eval/browser-decode.mjs <photo paths, relative to mug-from-photo/...>

import { execFileSync, spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { intermediateSize, shrinkRgba } from "../app/src/capture/shrink.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const PART = join(HERE, "..");
const CACHE = join(HERE, "out", "decoded");
const cached = (path) => join(CACHE, relative(PART, path));

// The photo (an absolute path inside mug-from-photo/) as the page reads it: { width, height,
// data }, decoding every listed photo that is not yet kept.
export function browserRgba(path, all = [path]) {
  const missing = [...new Set(all)].filter((p) => !existsSync(cached(p) + ".rgba"));
  if (missing.length) {
    const { status } = spawnSync(process.execPath, [fileURLToPath(import.meta.url), ...missing.map((p) => relative(PART, p))], { stdio: "inherit" });
    if (status !== 0) throw new Error(`browser-decode failed for ${missing.length} photos`);
  }
  const { width, height } = JSON.parse(readFileSync(cached(path) + ".json", "utf8"));
  const raw = readFileSync(cached(path) + ".rgba");
  return { width, height, data: new Uint8ClampedArray(raw.buffer, raw.byteOffset, raw.length) };
}

// The photo shrunk to W×H in node as the page shrinks it: ImageMagick's bilinear sampling
// (which matches the canvas's drawImage) to the intermediate size, then shrink.js. Within a
// level or so of what browserRgba gives (the JPEG decoders differ by that much).
export function pageRgba(path, W, H) {
  const [w0, h0] = photoSize(path);
  const [w1, h1] = W > intermediateSize(w0, h0)[0] ? [w0, h0] : intermediateSize(w0, h0); // (larger work sizes than the page's: from the photo itself)
  const big = PIL ? pil(["rgba", path, w1, h1])
    : execFileSync("magick", [path, "-auto-orient", ...(w1 === w0 && h1 === h0 ? [] : ["-interpolate", "bilinear", "-interpolative-resize", `${w1}x${h1}!`]), "-depth", "8", "rgba:-"], { maxBuffer: 1 << 28 });
  return shrinkRgba(big, w1, h1, W, H);
}

// Without ImageMagick (DECODE_WITH=pil, the MacBook Pro): the same calls done by Pillow
// (pil-decode.py), within a level or so; for checks, not for recorded scores.
const PIL = process.env.DECODE_WITH === "pil" ? process.env.PIL_PYTHON ?? "python3" : null;
const pil = (args) => execFileSync(PIL, [join(HERE, "pil-decode.py"), ...args.map(String)], { maxBuffer: 1 << 28 });
// A photo's size, upright.
export const photoSize = (path) => (PIL ? pil(["size", path]) : execFileSync("magick", ["identify", "-auto-orient", "-format", "%w %h", path])).toString().trim().split(" ").map(Number);
// An image (a mask) as 8-bit grey, resized to W×H.
export const grayResized = (path, W, H) => (PIL ? pil(["gray", path, W, H]) : execFileSync("magick", [path, "-resize", `${W}x${H}!`, "-depth", "8", "gray:-"], { maxBuffer: 1 << 26 }));

async function main(paths) {
  const port = 8900 + Math.floor(Math.random() * 100);
  const server = spawn("python3", ["-m", "http.server", String(port), "--bind", "127.0.0.1", "--directory", PART], { stdio: "ignore" });
  const chrome = spawn(process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${port + 100}`,
    `--user-data-dir=${mkdtempSync(join(tmpdir(), "decode-"))}`, "--disable-gpu", "about:blank"], { stdio: "ignore" });
  const stop = () => { chrome.kill(); server.kill(); };
  process.on("exit", stop);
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
  // Any page of the server will do: the photos and the module are fetched from its origin.
  for (let i = 0; ; i++) {
    try { await send("Page.navigate", { url: `http://127.0.0.1:${port}/app/` }); if (await evaluate("location.protocol === 'http:'")) break; } catch {}
    if (i > 50) throw new Error("the page never loaded");
    await new Promise((r) => setTimeout(r, 200));
  }
  for (const path of paths) {
    const r = await evaluate(`(async () => {
      const { loadPhoto } = await import("/app/src/capture/load-photo.js");
      const { work, shown } = await loadPhoto(${JSON.stringify("/" + path)}, location.href);
      shown.close();
      let s = "";
      for (let i = 0; i < work.data.length; i += 0x8000) s += String.fromCharCode.apply(null, work.data.subarray(i, i + 0x8000));
      return { width: work.width, height: work.height, rgba: btoa(s) };
    })()`);
    const out = cached(join(PART, path));
    mkdirSync(dirname(out), { recursive: true });
    writeFileSync(out + ".rgba", Buffer.from(r.rgba, "base64"));
    writeFileSync(out + ".json", JSON.stringify({ width: r.width, height: r.height }));
  }
  console.log(`${paths.length} photos decoded as the page does -> ${relative(process.cwd(), CACHE)}`);
  stop();
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));
