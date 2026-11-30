# landing-page

**SeeLab**: the plain page that links the project's photo-to-3D tools, SeeKopp (`mug-from-photo/`,
https://kopp-e2j.pages.dev/) and SeeTangent (`keyboard-from-photo/`, https://tangent-xgm.pages.dev/).
It lives at https://seelab.pages.dev/ (Cloudflare Pages project `seelab`) until the project has a
domain of its own, when it becomes the bare domain and the tools its subdomains.

It is built on the shared shell (`web-shell/`): the same header, footer, type and colours as the
tools, so a change there reaches all three.

## Layout

```
landing-page/
├── README.md
├── LICENSE                MIT, for the code (scope: the main README)
├── dev-server.py          the page locally (port 4820), or --dist the built one
├── app/
│   ├── index.html         two cards, one per tool; the shared header and footer
│   ├── 404.html           a missing address (without one Cloudflare answers with the front page)
│   ├── og.jpg             the share image, from publishing/share-card.html
│   ├── site.json          the shared header and footer's contents (web-shell/building/chrome.mjs)
│   ├── icon.svg           SeeLab's mark: an eye
│   └── src/
│       ├── style.css      the two cards
│       └── main.js        empty: the page is links (the shared builder wants one entry)
└── publishing/
    ├── share-card.html    the share image as a page, from the two tools' own (1200x630; served from the repository's root)
    └── build.mjs          app/ -> dist/ (web-shell's builder)
```

    node landing-page/publishing/build.mjs
    npx wrangler@3.114.0 pages deploy landing-page/dist --project-name seelab --branch main   # by hand

It is deployed by hand only, also when `web-shell/` changes.
