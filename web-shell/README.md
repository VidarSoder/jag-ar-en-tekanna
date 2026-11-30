# web-shell

What the project's photo-to-3D sites share, so each site keeps only what is its own.
SeeKopp (`mug-from-photo/`), SeeTangent (`keyboard-from-photo/`) and the page linking them
(`landing-page/`) use it: change a shared part here and every site changes with it.
A site calls into it from thin entry points of its own; nothing here knows about mugs
or keyboards.

## Layout

```
web-shell/
├── README.md
├── LICENSE                MIT, for the code (scope: the main README)
├── site/                  what every site's pages load, at shell/ (dev server and build alike)
│   ├── base.css           type, colours, top bar and menu, pills, tooltips, footer, phone rules;
│   │                      linked before the site's own stylesheet, which may set :root again
│   ├── stage.css          the photo-to-3D stage: photo flight and dock, compare, loading bar, stamp,
│   │                      message card, round pills, download menu, example dock, phone rules
│   │                      (and the apps' one framing rule: --frame-share, the share of the view's smaller side
│   │                      the model fills, read by each app's camera; the stage never taller than wide on desktops)
│   ├── about.css          the "Hur funkar det" page: reading column, stats, steps, parts, rail, tables
│   ├── top.html, foot.html  the header and footer markup, filled from a site's app/site.json
│   └── fonts/             Instrument Serif (OFL), cut down, with its licence
├── building/
│   ├── chrome.mjs         fills <!--shell:top page--> / <!--shell:foot page--> from site.json (build and dev)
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
<link rel="stylesheet" href="shell/stage.css">     <!-- the start page's stage -->
<link rel="stylesheet" href="shell/about.css">     <!-- the Hur funkar det page -->
<link rel="stylesheet" href="src/style.css">
```

The header and footer come from one place: put `<!--shell:top index-->` and
`<!--shell:foot index-->` where they go (the page's own name in place of `index`), and give the
site an `app/site.json` with its logo, name, motto, menu, footer facts and links (format at the
top of `building/chrome.mjs`). The base styles `.top` (`.brand`, `.logo`, `.name`, `.motto`,
`.menu`), `.pill` buttons with `data-tip` tooltips, and `.foot` (`.facts`, `.mark`, `.links`).
SeeTangent's pages use all of it; SeeKopp still has its own copies of the stage rules and the
header and footer markup until the mug session switches it over.

A site's dev-server script imports `serve` from `serving/dev_server.py` (put the folder on
`sys.path`). `mug-from-photo/publishing/build.mjs` and `mug-from-photo/dev-server.py` are the
examples; SeeKopp's build was checked byte for byte against the one before the split.

## Still to come

Moved here in steps, each checked against SeeKopp before it lands (the base stylesheet and
fonts were pixel for pixel the same on every page, wide and phone): the 3D viewer and the
step-by-step stage; the error reports' server with a prefix per site; the
licence and privacy page generator. SeeKopp's switch to stage.css, about.css and the shared
header and footer (the mug session, checked pixel for pixel).
