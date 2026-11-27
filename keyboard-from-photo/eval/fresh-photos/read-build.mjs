// The site's chain on CPU in Node for a folder of photos decoded to raw RGBA (<n>.rgba + <n>.json {width,height}):
// readPhoto -> describe -> buildKeyboard. Writes <out>/<n>.reading.json, <n>.description.json, <n>.glb.
//   node keyboard-from-photo/eval/fresh-photos/read-build.mjs <raw folder> <out folder> [model folder]
import { readFileSync, writeFileSync, readdirSync, existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";
const PART = new URL("../..", import.meta.url).pathname;           // keyboard-from-photo/
const { buildKeyboard, makeKit } = await import(`${PART}/app/src/building/build-keyboard.js`);
const { describe } = await import(`${PART}/app/src/reading/describe.js`);
const { createReaderNet, modelWeights, readPhoto } = await import(`${PART}/app/src/reading/reader-net.js`);
const [raw, out, modelDir = `${PART}/app/models/reader`] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const json = (p) => JSON.parse(readFileSync(p, "utf8"));
const graph = json(join(modelDir, "model.json"));
const bin = readFileSync(join(modelDir, graph.weights ?? "model.bin"));
const net0 = createReaderNet(graph, modelWeights(graph, bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.length)));
const net = { ...net0, forward: async (rgb, h, w) => net0.forward(rgb, h, w) };
const L = join(PART, "description", "layouts");
const kit = await makeKit({ profiles: json(join(PART, "description", "keycap-profiles.json")), mechanisms: json(join(PART, "description", "mechanisms.json")),
  layouts: json(join(L, "layouts.json")), legends: json(join(L, "legends.json")), products: json(join(L, "products.json")) });
for (const f of readdirSync(raw).filter((f) => f.endsWith(".json")).sort()) {
  const n = f.slice(0, -5);
  if (existsSync(join(out, `${n}.glb`))) continue;
  const { width, height } = json(join(raw, f));
  const data = new Uint8ClampedArray(readFileSync(join(raw, `${n}.rgba`)));
  try {
    const reading = await readPhoto(net, { width, height, data });
    const description = describe(reading.picked, reading.colours, net, graph.run);
    writeFileSync(join(out, `${n}.reading.json`), JSON.stringify(reading));
    writeFileSync(join(out, `${n}.description.json`), JSON.stringify(description, null, 1));
    writeFileSync(join(out, `${n}.glb`), Buffer.from(await buildKeyboard(description, kit)));
    console.log(n, JSON.stringify(reading.picked));
  } catch (err) { console.log(n, "ERROR", String(err?.message ?? err)); }
}
