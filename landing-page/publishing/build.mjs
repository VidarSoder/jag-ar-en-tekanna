// Build SeeLab, the page that links the photo-to-3D tools: app/ -> dist/ with the shared builder
// (web-shell/building). No script of its own: the page is links.
//
//   node landing-page/publishing/build.mjs

import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildSite } from "../../web-shell/building/build-site.mjs";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");

buildSite({
  app: join(PART, "app"), dist: join(PART, "dist"),
  liveSite: "https://seelab.pages.dev/",
  entries: ["src/main.js"],
  pages: ["index.html", "404.html"],
  copy: ["icon.svg", "og.jpg"],
});
