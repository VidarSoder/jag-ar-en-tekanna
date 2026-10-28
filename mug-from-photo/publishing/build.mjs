// Build the site for shipping: app/ -> dist/, ready for any static host (Cloudflare Pages,
// GitHub Pages). The page and the worker are each bundled and minified into one file
// (esbuild), the stylesheet is inlined into the page, and the rest is copied as it is.
// `_headers` tells Cloudflare Pages to cache the big, rarely changing files for a long time.
//
//   node mug-from-photo/publishing/build.mjs [--site https://example.com/]
//
// The share tags carry the live site's full URLs (previews need them); --site puts another domain there.

import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const APP = join(HERE, "..", "app"), DIST = join(HERE, "..", "dist");
const ESBUILD = "esbuild@0.28.2";
const site = process.argv.includes("--site") ? process.argv[process.argv.indexOf("--site") + 1] : null;
const SITE = "https://kopp-e2j.pages.dev/"; // the live site, written into the pages' share tags

rmSync(DIST, { recursive: true, force: true });
mkdirSync(DIST);

// Three bundles: main.js (the page), worker.js (everything heavy) and fit-worker.js (the body
// fits worker.js runs side by side). Each finds the next at ./<name>.js beside it.
execFileSync("npx", ["-y", ESBUILD, join(APP, "src/main.js"), join(APP, "src/pipeline/worker.js"), join(APP, "src/pipeline/fit-worker.js"),
  "--bundle", "--minify", "--format=esm", "--target=es2022", "--platform=browser", "--external:node:*",
  "--legal-comments=none", "--entry-names=[name]", `--outdir=${DIST}`, "--log-level=warning"], { stdio: "inherit" });

// Both pages: their stylesheets inlined (minified), the page script pointed at its bundle.
const minified = (file) => execFileSync("npx", ["-y", ESBUILD, join(APP, file), "--minify", "--log-level=warning"]).toString().trim().replaceAll("../fonts/", "fonts/");
for (const page of ["index.html", "hur-funkar-det.html", "licenser.html"]) {
  let html = readFileSync(join(APP, page), "utf8")
    .replace(/^\s*<link rel="modulepreload"[^>]*>\n/gm, "")
    .replace(/<link rel="stylesheet" href="(src\/[a-z]+\.css)">\n?/g, (_, file) => `<style>${minified(file)}</style>`)
    .replace('<script type="module" src="src/main.js"></script>', '<script type="module" src="main.js"></script>');
  if (site) html = html.replaceAll(SITE, new URL(site).href); // the share tags' absolute URLs, on another domain
  writeFileSync(join(DIST, page), html);
}

// Manifold (WebAssembly) is not bundled: the worker loads it on the first print download.
cpSync(join(APP, "vendor/manifold-3d@3.5.4"), join(DIST, "vendor/manifold-3d@3.5.4"), { recursive: true, filter: (p) => !p.endsWith(".DS_Store") });
for (const f of ["models", "examples", "about", "fonts", "icon.svg", "favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "og.jpg", "manifest.webmanifest"]) {
  cpSync(join(APP, f), join(DIST, f), { recursive: true, filter: (p) => !p.endsWith(".DS_Store") && !p.endsWith("manifest.json") });
}
writeFileSync(join(DIST, "_headers"), `/vendor/*
  Cache-Control: public, max-age=31536000, immutable
/models/*
  Cache-Control: public, max-age=604800
/fonts/*
  Cache-Control: public, max-age=31536000, immutable
/examples/*
  Cache-Control: public, max-age=604800
/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
`);

const sizes = (dir) => readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? sizes(join(dir, f)) : [[join(dir, f).slice(DIST.length + 1), statSync(join(dir, f)).size]]));
for (const [f, n] of sizes(DIST).filter(([f]) => !f.startsWith("examples/"))) console.log(`${String(Math.round(n / 1024)).padStart(5)} KB  ${f}`);
