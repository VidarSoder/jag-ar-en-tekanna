// Build a site for shipping: app/ -> dist/, ready for any static host (Cloudflare Pages,
// GitHub Pages). Each script entry is bundled and minified into one file (esbuild), each
// page's stylesheets are inlined (the site's own under src/, and the shared ones it links
// under shell/, from web-shell/site/), and the rest is copied as it is, with web-shell/site's
// other files (the fonts) under dist/shell/. `_headers` tells Cloudflare
// Pages how long to cache what, and sets the security headers; an optional server
// (`_worker.js`) answers only /api/* (`_routes.json`).
//
// A site calls this from its own thin build script with what is its own:
//
//   import { buildSite } from "../../web-shell/building/build-site.mjs";
//   buildSite({ app, dist, liveSite, entries, pages, copy, worker, wasm, connectBlob, cache, quietSizes });
//
//   app, dist     the site's source folder and the folder to write
//   liveSite      the live site's URL, written into the pages' share tags; `--site <url>` on
//                 the command line puts another domain there (previews need full URLs)
//   entries       script entry points under app/, each bundled to dist/<name>.js; the first
//                 is the pages' own script (app/src/main.js -> main.js)
//   pages         the HTML pages under app/
//   copy          files and folders under app/ copied as they are (a manifest.json inside is
//                 left out: it is the source's record, not the site's)
//   worker        the server (a module), bundled to _worker.js, or null for none
//   wasm          true if the pages run WebAssembly (the content security policy allows it)
//   connectBlob   true if the pages fetch blob: URLs they made themselves (a glTF viewer reads a
//                 model's embedded textures that way); the policy then allows connect-src blob:
//   cache         { "/path/*": "Cache-Control value" }, in order, before the security headers
//                 (shell/fonts/ is cached for good without asking)
//   quietSizes    path prefixes left out of the size list printed at the end
//
// A page that holds <!--shell:top <page>--> or <!--shell:foot <page>--> gets the shared header or
// footer there, filled from the site's app/site.json (chrome.mjs).
//
// The site's version (the pages' <meta name="app-version">): the commit Cloudflare Pages
// builds, or the local one.

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderChrome } from "./chrome.mjs";

const ESBUILD = "esbuild@0.28.2";
const SHARED = join(dirname(fileURLToPath(import.meta.url)), "..", "site"); // served to the sites as shell/

export function buildSite({ app, dist, liveSite, entries, pages, copy = [], worker = null, wasm = false, connectBlob = false, cache = {}, quietSizes = [] }) {
  const argv = process.argv;
  const site = argv.includes("--site") ? argv[argv.indexOf("--site") + 1] : null;
  const version = (process.env.CF_PAGES_COMMIT_SHA ?? (() => { try { return execFileSync("git", ["rev-parse", "HEAD"]).toString(); } catch { return "local"; } })()).trim().slice(0, 12);

  rmSync(dist, { recursive: true, force: true });
  mkdirSync(dist);

  // The bundles. Each finds the others at ./<name>.js beside it.
  execFileSync("npx", ["-y", ESBUILD, ...entries.map((e) => join(app, e)),
    "--bundle", "--minify", "--format=esm", "--target=es2022", "--platform=browser", "--external:node:*",
    "--legal-comments=none", "--entry-names=[name]", `--outdir=${dist}`, "--log-level=warning"], { stdio: "inherit" });

  // The pages: their stylesheets inlined, minified, with their paths made the pages' own (a
  // site's src/ one level up, the shared ones under shell/); each page script that is an entry pointed at its bundle.
  const minified = (file) => file.startsWith("shell/")
    ? execFileSync("npx", ["-y", ESBUILD, join(SHARED, file.slice(6)), "--minify", "--log-level=warning"]).toString().trim().replace(/url\((["']?)fonts\//g, "url($1shell/fonts/")
    : execFileSync("npx", ["-y", ESBUILD, join(app, file), "--minify", "--log-level=warning"]).toString().trim().replaceAll("../fonts/", "fonts/");
  const inlineScripts = new Set();
  for (const page of pages) {
    let html = renderChrome(app, readFileSync(join(app, page), "utf8"))  // the shared header and footer, if the page asks
      .replace(/^\s*<link rel="modulepreload"[^>]*>\n/gm, "")
      .replace(/<link rel="stylesheet" href="((?:src|shell)\/[a-z-]+\.css)">\n?/g, (_, file) => `<style>${minified(file)}</style>`)
      .replace(/<script type="module" src="([^"]+)"><\/script>/g, (tag, src) => (entries.includes(src) ? `<script type="module" src="${basename(src)}"></script>` : tag))
      .replace('<meta name="app-version" content="dev">', `<meta name="app-version" content="${version}">`);
    // Each inline script by its hash, for the content security policy below (JSON data is not run).
    for (const [, code] of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) inlineScripts.add(`'sha256-${createHash("sha256").update(code).digest("base64")}'`);
    if (site) html = html.replaceAll(liveSite, new URL(site).href);
    writeFileSync(join(dist, page), html);
  }

  cpSync(SHARED, join(dist, "shell"), { recursive: true, filter: (p) => !p.endsWith(".DS_Store") && !p.endsWith(".css") && !p.endsWith(".html") });
  for (const f of copy) cpSync(join(app, f), join(dist, f), { recursive: true, filter: (p) => !p.endsWith(".DS_Store") && !p.endsWith("manifest.json") });

  // The server as Cloudflare Pages' _worker.js; _routes.json sends it only /api/*, so every
  // other request is served as static files, with the headers below.
  if (worker) {
    execFileSync("npx", ["-y", ESBUILD, worker, "--bundle", "--minify", "--format=esm", "--target=es2022",
      "--legal-comments=none", `--outfile=${join(dist, "_worker.js")}`, "--log-level=warning"], { stdio: "inherit" });
    writeFileSync(join(dist, "_routes.json"), JSON.stringify({ version: 1, include: ["/api/*"], exclude: [] }) + "\n");
  }

  // Security for every page: only the site's own files run or load (inline scripts only by their
  // hash; WebAssembly if the site asks), nothing may frame it, and the browser gets no camera,
  // microphone or location.
  const CSP = [
    "default-src 'self'", `script-src 'self'${wasm ? " 'wasm-unsafe-eval'" : ""} ${[...inlineScripts].join(" ")}`, "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:", "font-src 'self'", `connect-src 'self'${connectBlob ? " blob:" : ""}`, "worker-src 'self'", "manifest-src 'self'",
    "object-src 'none'", "frame-src 'none'", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'", "upgrade-insecure-requests",
  ].join("; ");
  // The shared fonts never change under their name.
  cache = { "/shell/fonts/*": "public, max-age=31536000, immutable", ...cache };
  writeFileSync(join(dist, "_headers"), `${Object.entries(cache).map(([path, value]) => `${path}
  Cache-Control: ${value}
`).join("")}/*
  Content-Security-Policy: ${CSP}
  Strict-Transport-Security: max-age=63072000; includeSubDomains
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Cross-Origin-Opener-Policy: same-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()
`);

  const sizes = (dir) => readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? sizes(join(dir, f)) : [[join(dir, f).slice(dist.length + 1), statSync(join(dir, f)).size]]));
  for (const [f, n] of sizes(dist).filter(([f]) => !quietSizes.some((q) => f.startsWith(q)))) console.log(`${String(Math.round(n / 1024)).padStart(5)} KB  ${f}`);
}
