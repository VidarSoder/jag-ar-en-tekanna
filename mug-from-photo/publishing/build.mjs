// Build SeeKopp for shipping: app/ -> dist/ with the shared builder (web-shell/building), which
// bundles, inlines, copies and writes the headers. What is SeeKopp's own is here: three
// bundles (main.js the page, worker.js everything heavy, fit-worker.js the body fits worker.js
// runs side by side), the pages, what is copied, the error reports' server
// (reporting/worker.js) as _worker.js, and how long each kind of file is cached.
//
//   node mug-from-photo/publishing/build.mjs [--site https://example.com/]
//
// The share tags carry the live site's full URLs (previews need them); --site puts another domain there.

import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildSite } from "../../web-shell/building/build-site.mjs";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");

buildSite({
  app: join(PART, "app"), dist: join(PART, "dist"),
  liveSite: "https://kopp-e2j.pages.dev/",
  entries: ["src/main.js", "src/pipeline/worker.js", "src/pipeline/fit-worker.js"],
  pages: ["index.html", "hur-funkar-det.html", "licenser.html", "404.html"],
  // Manifold (WebAssembly) is not bundled: the worker loads it on the first print download.
  copy: ["vendor/manifold-3d@3.5.4", "models", "examples", "scene", "about", "icon.svg", "favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "og.jpg", "manifest.webmanifest"],
  worker: join(PART, "reporting", "worker.js"),
  wasm: true,
  // Long caching for files that never change under their name (vendor/; the shared fonts are
  // cached by the builder); the models
  // change under the same name, so the browser asks every time and gets a short "not modified"
  // while they have not (a phone kept the first cut-out model for days after it was replaced,
  // and turned a plain cup away with it).
  cache: {
    "/vendor/*": "public, max-age=31536000, immutable",
    "/models/*": "public, no-cache",
    // The examples and the setting's pictures may also change under the same name (a photo
    // re-encoded, the room remade by make-scene.py): asked each time, as the models are.
    "/examples/*": "public, no-cache",
    "/scene/*": "public, no-cache",
  },
  quietSizes: ["examples/"],
});
