// Build SeeTangent for shipping: app/ -> dist/ with the shared builder (web-shell/building), which
// bundles, inlines, copies and writes the headers. What is SeeTangent's own is here: two bundles
// (main.js, the page and the builder; reader-worker.js, the reader; gallery.js, Delade), the four pages and 404.html (without one Cloudflare answers a missing file with the front page, as if it were there), the server (sharing/worker.js), what is copied
// (the examples, the standard keyboard, the reader's model, the vendored 3D viewer, the icons, and
// what the in-browser builder fetches: the desk, its tables, layouts and legend fonts) and how long
// each kind of file is cached.
//
//   node keyboard-from-photo/publishing/build.mjs [--site https://example.com/]

import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildSite } from "../../web-shell/building/build-site.mjs";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");

buildSite({
  app: join(PART, "app"), dist: join(PART, "dist"),
  liveSite: "https://tangent-xgm.pages.dev/",
  entries: ["src/main.js", "src/reading/reader-worker.js", "src/building/build-worker.js", "src/sharing/gallery.js"],
  pages: ["index.html", "delade.html", "hur-funkar-det.html", "licenser.html", "404.html"],
  // the server: shared keyboards (sharing/README.md); only /api/* reaches it
  worker: join(PART, "sharing", "worker.js"),
  // model-viewer is not bundled: it is loaded as it is, from its pinned folder (SHA256SUMS).
  copy: ["vendor/model-viewer@3.5.0", "examples", "standard", "models", "about", "scene/environment.hdr", "scene/setting.glb", "src/building/data", "icon.svg", "favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "og.jpg", "manifest.webmanifest"],
  // model-viewer reads the models' embedded legend textures through blob: URLs it makes itself.
  connectBlob: true,
  cache: {
    "/vendor/*": "public, max-age=31536000, immutable",
    // Rebuilt with the references under the same names: asked again each time (a 304 when unchanged).
    "/examples/*": "public, max-age=0, must-revalidate",
    // The reader's layers are asked for again each time; its weights are named by their content
    // (below), so a name never changes what it holds.
    "/models/reader/model.json": "public, max-age=0, must-revalidate",
    "/models/reader/weights/*": "public, max-age=31536000, immutable",
    // pass 2's two networks for the letters (reading/letters.js), the same way
    "/models/pass-two/*.json": "public, max-age=0, must-revalidate",
    "/models/pass-two/weights/*": "public, max-age=31536000, immutable",
    "/about/*": "public, max-age=0, must-revalidate",
    "/standard/*": "public, max-age=0, must-revalidate",
  },
  quietSizes: ["examples/", "standard/", "about/"],
});

// Route /api/* and / (for dynamic OG previews on /?delad=<id>) through _worker.js, while keeping all static
// assets (.js, .bin, .glb, .webp, .woff2, other HTML pages) on Cloudflare Pages' direct static edge.
writeFileSync(join(PART, "dist", "_routes.json"), JSON.stringify({ version: 1, include: ["/api/*", "/", "/delade"], exclude: [] }) + "\n");

// The networks' weights under a name made from their content (each <name>.json names its own, the worker reads
// that), so the site keeps them for a year and a new model is a new name: the reader's, and pass 2's two.
for (const [folder, name] of [["reader", "model"], ["pass-two", "aligner"], ["pass-two", "keys"]]) {
  const at = join(PART, "dist", "models", folder);
  const bin = readFileSync(join(at, `${name}.bin`));
  const weights = `weights/${name}-${createHash("sha256").update(bin).digest("hex").slice(0, 12)}.bin`;
  mkdirSync(join(at, "weights"), { recursive: true });
  renameSync(join(at, `${name}.bin`), join(at, weights));
  writeFileSync(join(at, `${name}.json`), JSON.stringify({ ...JSON.parse(readFileSync(join(at, `${name}.json`), "utf8")), weights }));
  console.log(`${folder} weights: models/${folder}/${weights}`);
}

// The pages' own scripts under a name made from their content, kept for good: a visit asks the network for the page alone.
// (The workers keep their names, main.js finds them beside itself.)
const dist = join(PART, "dist"), pages = ["index.html", "delade.html", "hur-funkar-det.html", "licenser.html"];
for (const name of ["main", "gallery"]) {
  const to = `${name}-${createHash("sha256").update(readFileSync(join(dist, `${name}.js`))).digest("hex").slice(0, 12)}.js`;
  renameSync(join(dist, `${name}.js`), join(dist, to));
  for (const page of pages) {
    const at = join(dist, page), html = readFileSync(at, "utf8");
    if (html.includes(`src="${name}.js"`)) writeFileSync(at, html.replaceAll(`src="${name}.js"`, `src="${to}"`).replace("</head>", `<link rel="modulepreload" href="${to}"></head>`));
  }
}
// Links to the pages' clean addresses: Cloudflare sends /delade.html on to /delade, one more round trip.
for (const page of pages) {
  const at = join(dist, page);
  writeFileSync(at, readFileSync(at, "utf8").replace(/<a href="(delade|hur-funkar-det|licenser)\.html/g, '<a href="$1'));
}
// Chrome makes the page a pointer rests on ready before the click (Speculation-Rules); the others ignore it.
writeFileSync(join(dist, "ahead.json"), JSON.stringify({ prerender: [{ where: { and: [{ href_matches: "/*" }, { not: { href_matches: "/api/*" } }] }, eagerness: "moderate" }] }) + "\n");
const headers = readFileSync(join(dist, "_headers"), "utf8");
writeFileSync(join(dist, "_headers"), `/main-*
  Cache-Control: public, max-age=31536000, immutable
/gallery-*
  Cache-Control: public, max-age=31536000, immutable
/ahead.json
  Content-Type: application/speculationrules+json
` + headers.replace("  X-Frame-Options: DENY\n", "  X-Frame-Options: DENY\n  Speculation-Rules: \"/ahead.json\"\n"));
