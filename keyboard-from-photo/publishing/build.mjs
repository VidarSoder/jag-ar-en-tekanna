// Build SeeTangent for shipping: app/ -> dist/ with the shared builder (web-shell/building), which
// bundles, inlines, copies and writes the headers. What is SeeTangent's own is here: two bundles
// (main.js, the page and the builder; reader-worker.js, the reader), the three pages, what is copied
// (the examples, the standard keyboard, the reader's model, the vendored 3D viewer, the icons, and
// what the in-browser builder fetches: the desk, its tables, layouts and legend fonts) and how long
// each kind of file is cached.
//
//   node keyboard-from-photo/publishing/build.mjs [--site https://example.com/]

import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildSite } from "../../web-shell/building/build-site.mjs";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");

buildSite({
  app: join(PART, "app"), dist: join(PART, "dist"),
  liveSite: "https://tangent-xgm.pages.dev/",
  entries: ["src/main.js", "src/reading/reader-worker.js"],
  pages: ["index.html", "hur-funkar-det.html", "licenser.html"],
  // model-viewer is not bundled: it is loaded as it is, from its pinned folder (SHA256SUMS).
  copy: ["vendor/model-viewer@3.5.0", "examples", "standard", "models", "about", "scene/environment.hdr", "scene/setting.glb", "src/building/data", "icon.svg", "favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "og.jpg", "manifest.webmanifest"],
  // model-viewer reads the models' embedded legend textures through blob: URLs it makes itself.
  connectBlob: true,
  cache: {
    "/vendor/*": "public, max-age=31536000, immutable",
    // Rebuilt with the references under the same names: asked again each time (a 304 when unchanged).
    "/examples/*": "public, max-age=0, must-revalidate",
    "/models/*": "public, max-age=0, must-revalidate",
    "/about/*": "public, max-age=0, must-revalidate",
    "/standard/*": "public, max-age=0, must-revalidate",
  },
  quietSizes: ["examples/", "standard/", "about/"],
});
