# reporting

When the app can't make a cup of a photo, it reports why, so failures can be studied and fixed.
The report never holds the photo. The error card asks whether the person wants to send the photo
too; only then is a fresh JPEG of it sent, without its metadata, and Cloudflare deletes it after
90 days, as it does the reports. The privacy text (app/licenser.html, made by
publishing/make-about.mjs) says the same.

A report holds: what failed and the reason shown, the technical detail, the app's version (its
git commit), the cut-out and reading models' runs, the reading's numbers (fit error, tilt, the
fits tried), the photo's size, the timings, and the browser. No IP address, cookie or location.

| File | What it is |
|---|---|
| `worker.js` | The server side, on Cloudflare Pages: `POST /api/fel` (a report) and `POST /api/fel/<id>/foto` (its photo), stored in Workers KV with an expiry. Bundled by `publishing/build.mjs` as the site's `_worker.js`; `_routes.json` sends it only `/api/*`. |
| `download.mjs` | Fetches the reports and photos into `inbox/` (ignored by git) and lists them. |
| `inbox/` | Downloaded reports (`<id>.json`) and photos (`<id>.jpg`); never committed. |

The app side is `app/src/reporting/report.js`, called from `app/src/main.js` when a reading fails.

Cloudflare: the KV namespace `seekopp-fel` (id in `download.mjs`) is bound as `REPORTS` on the
Pages project `kopp`, for production and previews.
