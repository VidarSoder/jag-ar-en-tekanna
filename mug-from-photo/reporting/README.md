# reporting

What people send to SeeKopp, and the server that takes it. When the app can't make a cup of a
photo, it reports why, so failures can be studied and fixed. When someone shares a cup to the
gallery, its photo (smaller), a picture of the 3D cup, its description and the date are kept for
a gallery to come.
The report never holds the photo. The error card asks whether the person wants to send the photo
too; only then is a fresh JPEG of it sent, without its metadata, and Cloudflare deletes it after
90 days, as it does the reports. The privacy text (app/licenser.html, made by
publishing/make-about.mjs) says the same.

A report holds: what failed and the reason shown, the technical detail, the app's version (its
git commit), the cut-out and reading models' runs, the reading's numbers (fit error, tilt, the
fits tried), the photo's size, the timings, and the browser. No IP address, cookie or location.

| File | What it is |
|---|---|
| `worker.js` | The server on Cloudflare Pages, bundled by `publishing/build.mjs` as the site's `_worker.js`; `_routes.json` sends it only `/api/*`. Routes to the two below. |
| `guards.js` | What every upload goes through: same-site only, bounded bodies, real JPEGs, per-sender and per-day limits, one-time tokens, JSON answers. |
| `reports.js` | `POST /api/fel` (a report) and `POST /api/fel/<id>/foto` (its photo), kept 90 days. |
| `gallery.js` | `POST /api/galleri` (a shared cup), `/api/galleri/<id>/foto` and `/bild` (its pictures, at most 1024 px), `/ta-bort` (undo). Kept for the gallery, no expiry. |
| `download.mjs` | Fetches everything into `inbox/` (ignored by git) and lists it. |
| `inbox/` | Downloaded reports and photos (`<id>.json`, `<id>.jpg`), gallery shares in `inbox/galleri/`; never committed. |

The app side is `app/src/reporting/report.js` (a failed reading) and `app/src/reporting/share.js` (the share button), called from `app/src/main.js`.

Cloudflare: the KV namespace `seekopp-fel` (id in `download.mjs`) is bound as `REPORTS` on the
Pages project `kopp`, for production and previews.
