// SeeKopp's server side, on Cloudflare Pages: publishing/build.mjs bundles this file as the
// site's _worker.js, and _routes.json sends it only /api/*; every other request is the static
// site as before. What people send is kept in Workers KV (the REPORTS binding on the Pages
// project, namespace "seekopp-fel").
//
//   /api/fel/...       error reports, and a photo when the person sends it (reports.js)
//   /api/galleri/...   cups shared to the gallery (gallery.js)
//
// Built to be useless for abuse (guards.js): nothing can be read back here (only the owner,
// with reporting/download.mjs), so it cannot host or pass on anything; only the site's own
// pages can send; fields are whitelisted and capped; pictures must be whole JPEGs of a sane
// size, sent with the one-time token their entry got; each sender gets a few an hour, counted
// under a salted hash of the address that is itself deleted after the hour; the site takes a
// set number a day in all; nothing identifies the sender: no address, cookie or location.

import { json, sameSite } from "./guards.js";
import { reports } from "./reports.js";
import { gallery } from "./gallery.js";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) return env.ASSETS.fetch(request);
    try {
      if (request.method !== "POST") return json({ error: "method" }, 405, { allow: "POST" });
      if (!sameSite(request, url)) return json({ error: "origin" }, 403);
      return (await reports(request, env, url.pathname)) ?? (await gallery(request, env, url.pathname)) ?? json({ error: "not found" }, 404);
    } catch (err) {
      console.error(err);
      return json({ error: "server" }, 500);
    }
  },
};
