// Screenshot a page in headless Chrome once it says it is ready (window.ready === true),
// over the DevTools protocol, with no packages. Used for the share image and icons.
//
//   node mug-from-photo/publishing/capture.mjs <url> <out.png> [width] [height] [scale]
//   (SCHEME=light or dark to pick the colour scheme; THEN="<js>" to run once ready, e.g. a click;
//   NOWAIT=1 for pages that never set window.ready: just wait for them to load)

import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [url, out, width = 1200, height = 630, scale = 1] = process.argv.slice(2);
const CHROME = process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const port = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "capture-"))}`,
  "--hide-scrollbars", "--force-color-profile=srgb", "--enable-unsafe-swiftshader", "about:blank"], { stdio: "ignore" });

try {
  let target;
  for (let i = 0; i < 150 && !target; i++) {
    await new Promise((r) => setTimeout(r, 200));
    target = await fetch(`http://127.0.0.1:${port}/json/list`).then((r) => r.json()).then((l) => l.find((t) => t.type === "page")).catch(() => null);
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
  await send("Emulation.setDeviceMetricsOverride", { width: +width, height: +height, deviceScaleFactor: +scale, mobile: false });
  if (process.env.SCHEME) await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: process.env.SCHEME }] });
  await send("Page.enable");
  await send("Page.navigate", { url });
  const started = Date.now();
  for (;;) {
    const { result } = await send("Runtime.evaluate", { expression: process.env.NOWAIT ? "document.readyState === 'complete'" : "window.ready === true", returnByValue: true });
    if (result.value) break;
    if (Date.now() - started > 300000) throw new Error("the page never became ready");
    await new Promise((r) => setTimeout(r, 500));
  }
  if (process.env.THEN) {
    await send("Runtime.evaluate", { expression: process.env.THEN, awaitPromise: true });
    await new Promise((r) => setTimeout(r, Number(process.env.THEN_WAIT ?? 1500))); // THEN_WAIT ms, to let it settle
  }
  const { data } = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(out, Buffer.from(data, "base64"));
  console.log(`${out}: ${width}×${height} @${scale}x`);
  ws.close();
} finally {
  chrome.kill();
}
