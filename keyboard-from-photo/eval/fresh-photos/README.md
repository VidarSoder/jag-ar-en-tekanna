# fresh-photos: the shipped reader tried on photos it has never seen

Public keyboard photos that no list of ours (training/real's photo lists, gold) held, read by the site's reader
through the site's own chain and judged by eye against the built model. A check of how the reader does in the wild,
beside gold's checked answers: no answers are written for these, only a verdict per photo.

- `manifest.json`: each photo's source page, title, licence and author (credit them when showing one), what the reader
  read (`ref`, `language`, `profile`, `build`), and the verdict on layout, colours and language (`right`, `partly`,
  `wrong`; language `left out` where the legends cannot be read or are in a script the reader has no name for, `out of
  vocabulary` for Spanish and Greek boards).
- `read-build.mjs`: the site's chain (reader-net.js -> describe.js -> build-keyboard.js) on CPU in Node, for photos
  decoded to raw RGBA; writes each reading, description and GLB.
- `photos/` (git-ignored): the 43 photos, named by the manifest's `photo`.

How the 43 were found (2026-11-27): 463 candidates from Wikimedia Commons (recent keyboard files) and Openverse
(Flickr, Europeana; searches like "swedish keyboard", "norwegian keyboard", "keychron", "logitech keyboard"), minus
everything in our lists; looked at on contact sheets and kept where a whole keyboard is the subject. About 35
different boards (four photos of one Keychron K6, two of one Corsair K70, two of one Logitech K750). Judged with
r7-t15. The accent thresholds in describe.js were tuned on these same photos, so they are no test of that rule.
The findings are in docs/handoff.md (2026-11-27, 23:30).
