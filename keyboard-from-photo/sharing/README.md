# sharing

What SeeTangent keeps of what people choose to share: a keyboard photo, smart-cropped around the
keyboard and shrunk in the browser to at most 768 px (a JPEG of about 35–85 kB, no metadata), and
what the reader read from it (layout names, colours, and normalised corners so recipients run Pass 2
directly). The site's server on Cloudflare Pages; the page side is `app/src/sharing/` (the Dela
button and dialog, and the gallery page `app/delade.html`).

A photo becomes public only when Workers AI's image classifier sees a keyboard in it. Nothing a
visitor types is shown anywhere: a share carries only names from the reader's vocabulary and
`#rrggbb` colours, each checked by the server.

| File | What it does |
|---|---|
| `worker.js` | The server, bundled as the site's `_worker.js` (`publishing/build.mjs`); only `/api/*` reaches it. Its header lists the routes. |
| `share-input.js` | What a share may carry: the photo's size and the reading's names and colours, each checked. |
| `keyboard-check.js` | Whether a photo shows a keyboard: `@cf/microsoft/resnet-50`, the keyboard classes' summed score against `THRESHOLD`. |
| `guards.js` | Same-site only, bounded bodies, whole JPEGs, tries per sender and hour (a salted hash of the address that expires with the hour), a day cap, token hashes. Taken from SeeKopp's `mug-from-photo/reporting/guards.js`. |

Tests: `tests/sharing.test.mjs` (`node --test keyboard-from-photo/tests/`).

## Storage and limits

Cloudflare (the Pages project `tangent`, configured by `publishing/wrangler.toml`):

- `DELADE`: Workers KV. Live: namespace `e106ef299bf647288841161d5fc80fde` ("worker-seetangent-delade").
  Preview deploys: `3c5f02ad22e14ebb83051a0fe73120cd` (titled "kbcheck-local-seetangent-delade-preview"
  by accident of how it was made; wrangler 3.114 cannot rename it), so test shares never reach the
  live gallery.
- `AI`: Workers AI.
- `RATE_SALT`: a secret (production), the salt of the per-sender counts.

One key per share, `delad/<id>`: the JPEG as the value, the reading, time, size, reports and the
token's hash as its metadata. Ids count down from 10^13 ms, so KV's key order is newest first.
The free plan allows about 1,000 KV writes a day for the whole account (shared with SeeKopp), so
a try costs at most three (the sender's hour count, the site's day count, the share) and the site
takes at most 250 tries a day, counted before the classifier runs. The list and the photos are
kept in Cloudflare's edge cache (60 s and 10 min), so views cost few list calls and reads.

Three reports from three senders hide a share from the list and its pages; it stays in KV for the
owner to look at. The sharer can take it back with the token their browser kept.

## How the keyboard check was chosen (2026-11-27)

Photos shrunk as the site shrinks them (384 px, JPEG quality 75), sent through the same code to
Workers AI from a local `wrangler dev`. Only public photos: the openly licensed keyboards of
`eval/gold/` (317), SeeKopp's gold mugs, teapots and bowls (102), and 151 openly licensed
Wikimedia Commons photos picked to be hard: portraits and selfies 38, phones 14, monitors and
screens 22, calculators 11, pianos and music keyboards 12, handwriting and menus 9, tablets 12,
cats, cars, bicycles, gamepads and food 33.

First set of hard photos (the first 85):

| Classes counted | at | keyboards pass | mugs etc. pass | hard photos pass |
|---|---|---|---|---|
| keyboard, keypad, space bar, typewriter, laptop, notebook, desktop computer, hand-held computer | 0.1 | 316 / 317 | 0 / 102 | 16 / 85 (phones, monitors, calculators) |
| the same without hand-held and desktop computer | 0.2 | 307 / 317 | 0 / 102 | 1 / 85 (a phone screen, as "notebook") |
| **keyboard, keypad, space bar, typewriter, laptop (shipped)** | **0.2** | **300 / 317** | **0 / 102** | **0 / 85** |
| keyboard, space bar, typewriter only | 0.1 | 298 / 317 | 0 / 102 | 0 / 85 |

Letting a sure "notebook" (0.6 or more) count too would bring in five laptops (305 / 317), but
it let in a photo of two children holding a tablet (notebook 0.97), so it was dropped. On all 151
hard photos the shipped check passes 3, each with keys in it: a music studio with a computer
keyboard, a BBC Master computer beside a music keyboard, and a tablet showing a grid of buttons.
No portrait passed under any setting.

The 17 keyboards it turns away are laptops ("notebook": four MacBooks and iBooks, a Lenovo, a Data
General One), 1980s computers ("desktop computer": four Luxor ABCs, IBM 5150, Ericsson PC, Lisa 2), two
palmtops ("hand-held computer") and two boards on a desk; their owners can still build them, only not share them.
