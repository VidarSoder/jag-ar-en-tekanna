# web-shell

What the project's photo-to-3D sites share, so each site keeps only what is its own.
SeeKopp (`mug-from-photo/`) uses it now; SeeTangent (`keyboard-from-photo/`) will.
A site calls into it from thin entry points of its own; nothing here knows about mugs
or keyboards.

## Layout

```
web-shell/
├── README.md
├── site/                  what every site's pages load, at shell/ (dev server and build alike)
│   ├── base.css           type, colours, top bar and menu, pills, tooltips, footer, phone rules;
│   │                      linked before the site's own stylesheet, which may set :root again
│   └── fonts/             Instrument Serif (OFL), cut down, with its licence
├── building/
│   ├── build-site.mjs     buildSite(config): app/ -> dist/ for a static host (Cloudflare Pages):
│   │                      esbuild bundles, stylesheets inlined (src/ and shell/), files copied,
│   │                      site/ to dist/shell/, the server as _worker.js for /api/*, _headers
│   │                      (caching, CSP with inline-script hashes)
│   └── make-fonts.sh      the display font cut down to the characters Swedish needs -> site/fonts/
└── serving/
    └── dev_server.py      serve(...): the site locally, no caching, gzip; app/ as it is (site/
                           at /shell/), or dist/ rebuilt when the site or web-shell/ changed
```

## Using it

A site's build script passes what is its own (see the comment at the top of
`build-site.mjs` for every field):

```js
import { buildSite } from "../../web-shell/building/build-site.mjs";
buildSite({ app, dist, liveSite, entries, pages, copy, worker, wasm, cache, quietSizes });
```

A site's pages link the shared parts by the same paths in development and when built:

```html
<link rel="preload" href="shell/fonts/instrument-serif-regular.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="shell/base.css">
<link rel="stylesheet" href="src/style.css">
```

The base expects the page's own markup for the shared pieces: `.top` with `.brand` (`.logo`,
`.name`, `.motto`) and `.menu`, `.pill` buttons with `data-tip` tooltips, and `.foot` with
`.facts`, `.mark` and `.links` (SeeKopp's `app/index.html` shows each).

A site's dev-server script imports `serve` from `serving/dev_server.py` (put the folder on
`sys.path`). `mug-from-photo/publishing/build.mjs` and `mug-from-photo/dev-server.py` are the
examples; SeeKopp's build was checked byte for byte against the one before the split.

## Still to come

Moved here in steps, each checked against SeeKopp before it lands (the base stylesheet and
fonts were pixel for pixel the same on every page, wide and phone): the 3D viewer and the
step-by-step stage; the error reports' server with a prefix per site; the
licence and privacy page generator; the 3D viewer and the step-by-step stage.
