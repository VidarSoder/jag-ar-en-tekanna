# The keyboard gold set

Photos of keyboards with answers checked by eye, the measure of every change in this part.
Never used for training. What it must grow to, and which boards it must hold:
[../../docs/goal.md](../../docs/goal.md).

## Layout

```
eval/gold/
├── README.md
├── gold.json             the entries: `keyboards` (main), `wide` (hard cases, scored apart), `private` (below), `removed` (and why); a `laptop` tag scores a photo with the laptops, apart from both
├── photos/               the photos (EXIF stripped, longest side at most 1920 px)
├── teacher/              the teacher's raw masks (BiRefNet-lite), before fixes
├── masks/                the gold silhouettes (white = keyboard), after fixes, checked by eye
├── teacher-corners.json  suggested top-face corners per photo, a start for `corners`, never gold by itself
├── named-coverage.json   every board the goal names (tier 1, tier 2, Apple designs) -> the gold ids that show it, or `missing` with what was searched where and when
├── answers/<id>.json     what the reader is scored on, read off the photo by eye (below)
├── check-answers.py      checks the answers against the format and the reader's names; counts what is left
├── audit-gold.py         audits every entry (files, mask, corners, answers, near duplicates) and lists the answers the trained readers all dispute, for a look by eye; changes nothing
├── add-entry.py          adds or changes one entry under a lock: every change to gold.json goes through it
├── make-masks.py         teacher masks, the recorded fixes, suggested corners
├── review-sheet.py       photos with mask outline and corners, many per page; --grid for reading positions
├── make-gallery.py       the gold gallery (Swedish): every entry with mask, corners, licence, status
├── private               a git-ignored link to the private photos (below): photos/, teacher/, masks/
└── gallery/              what make-gallery.py writes (git-ignored); served by .claude/launch.json "keyboard-gold" (the eval/ folder)
                          at http://localhost:8771/gold/gallery/
```

## Private photos

Boards with no openly licensed photo are scored on photos we found elsewhere (a maker's or a
review's page), which we may use for our own testing but not publish. They are the `private` set:

- The photo, its teacher mask and its mask live outside git, in
  `/Users/vidar/personal/jag-ar-en-tekanna-private/keyboard-gold/{photos,teacher,masks}` (the
  internal disk: the external SSD comes and goes), reached through the git-ignored link
  `eval/gold/private` (make it in a new checkout:
  `ln -s /Users/vidar/personal/jag-ar-en-tekanna-private/keyboard-gold keyboard-from-photo/eval/gold/private`).
  The entry's `photo` is `private/photos/<id>.jpg`; its `source` is the page it came from, and it
  has `fetched` (the date) instead of `license` and `credit`.
- Committed: the entry, the answers (our reading), the teacher's suggested corners, and the 3D
  reference's layout, description and model. The model is built without the photo (no decals
  or caps printed from it), and the reference's pictures that show the photo (keys.jpg,
  overlay.jpg, compare.jpg) are git-ignored by a `.gitignore` in its board folder.
- Never shown: not in the gallery, not on the about page, never in training, never in the
  examples. Scores on them are reported apart, as the private set, since no one else can check
  them. Without the link, the tools skip them.

## An entry in gold.json

```json
{
  "id": "short-kebab-id",
  "photo": "photos/short-kebab-id.jpg",
  "background": "plain | busy",
  "view": "top | angled | side",
  "tags": [],
  "covers": "what this photo adds to the set",
  "title_sv": "the entry's name on the gallery page, in Swedish",
  "source": "the page the photo came from",
  "license": "CC BY 4.0",
  "credit": "the author, as the licence asks",
  "fixes": [],
  "review": "date: what was checked, by whom"
}
```

Answers are added as they are checked: `corners` (one quad per keyboard in the photo, left to
right, each back-left, back-right, front-right, front-left, as shares of width and height) and the
keyboard's `keyboard/1` description (../../description/) with its provenance and `checks`.

## The answers: what the reader is scored on

`answers/<id>.json`, one per photo, read off the photo by eye (zoomed) and checked:

```json
{
  "id": "the gold id",
  "corners": [[0.1, 0.2], [0.9, 0.21], [0.92, 0.8], [0.08, 0.79]],
  "reading": {
    "ref": "qmk:tkl_iso | catalog:... | null",
    "language": "sv-SE | ja-JP | … | null", "standard": "ansi | iso | jis | none", "size": "100 | tkl | 75 | 65 | 60 | 40 | other",
    "profile": "oem | cherry | sa | dsa | xda | kat | mt3 | low-profile | chiclet | null",
    "build": "mx-plate-pcb | rubber-dome-membrane | scissor-membrane | topre | buckling-spring | null",
    "exposure": "framed | floating", "split": "unibody | split",
    "colours": {"case": "#rrggbb", "alphaCap": "#rrggbb", "alphaLegend": "#rrggbb", "modifierCap": "#rrggbb", "accentCap": "#rrggbb | null"}
  },
  "notes": "what is uncertain, and why a field is null",
  "review": "date: read and checked by eye (who)"
}
```

- `corners`: the case's **top face**, back-left, back-right, front-right, front-left (the back is
  where the F-row is, wherever it lies in the photo), as shares of the photo's width and height;
  where the face has rounded corners, where its straight edges meet. Seen at an angle, the front
  corners are on the top edge of the front side, not its bottom. `measuring/corners.py` (the mask
  outline's corners) is a start, not the answer. One quad per photo; with two boards, the main one
  (the one `covers` names) and a note.
- `reading`: the names in `training/reader/vocab.py`. `ref` is the layout the board is (or is
  closest to, key for key: a 104/105-key board is `fullsize`, an 87/88-key `tkl`; with no Windows keys
  (Ctrl, a gap, Alt each side of the space bar) the `_wkl` form, and a US IBM Model M 101 `catalog:ibm-model-m-101`,
  which `score-gold.py` takes as the same keys as `qmk:fullsize_ansi_wkl`), null when none
  in the vocab fits (an Apple layout, a vintage terminal); `language` from the printed legends
  (null if they cannot be read or are not one of the six); `profile` and `build` as they look
  (`chiclet` + `scissor-membrane` for laptop-style keys; null when unsure); colours are the
  plastic's own colour (albedo), not the lit pixel: dark plastic reads lighter and bluer in a
  photo, light plastic darker; `accentCap` only when some caps are in an accent colour.
- A field the photo cannot answer is null, with the reason in `notes`; never guessed.

Rules the answers follow (settled in the 2026-11-10 audit, so like boards get like answers):

- `exposure` as the renders draw it (training/synth/describe.py): `framed` when the keys sink into
  a case or deck with a border wider than a hairline (laptops, MacBooks, office and home-computer
  boards, a Keychron Q, a keyboard cover); `floating` when they stand on a plate or top with no rim
  (Apple's aluminium and Magic Keyboards, open-plate gaming boards, a bare laptop module).
- `standard` is `jis` for a board in the JIS arrangement (半角/全角, 無変換, 変換, カナ keys, the tall
  Enter, ¥), laptops and Apple's JIS boards too; odd vintage Japanese layouts (NEC PC-8801, terminals,
  data entry, thumb-shift) stay `none`. A full-size JIS board is `qmk:fullsize_jis` (closest when it adds
  a key). The vocab gained `jis` on 2026-11-10; before that every JIS board was `none`.
- `language` is `ja-JP` for Japanese legends: kana, or JIS's own Latin ones (¥, @ beside P), also on a
  custom set over an ANSI board (kana caps). Until 2026-11-10 they were null.
- `build`: `topre` for Topre and Novatouch boards (HHKB, Realforce, Leopold FC660C) with `profile` `oem`,
  as the renders say for Topre caps; `buckling-spring` for IBM Model F and M (M2 too) and Unicomp, from
  the product. Until 2026-11-10 (the vocab gaining them) Topre was `rubber-dome-membrane` and buckling
  spring null.
- `corners` on a split board: one quad round both halves (the case's whole extent, as in the renders);
  where the halves are offset or splay in a V, the box round them.
- `corners` on a laptop: the base's top face, hinge to front edge. On a computer with the keyboard in
  its case (Apple II, ABC 80, NEC PC-8201): the deck round the keys, not the lid or screen; the mask
  still covers the whole computer.
- `profile` (settled 2026-11-12, as the renders draw it): `chiclet` for flat, thin, square laptop-style keys
  (laptops, Apple's and Logitech's slim boards, slim scissor and membrane boards with flat caps); `low-profile` for low
  sculpted caps (office boards, the iMac G3) and low mechanical caps (Keychron K3, Logitech G515). `oem` and `cherry`
  are judged as one name (training/reader/vocab.py SAME_PROFILE): a photo cannot tell their millimetre of height apart.
- A detachable wrist rest is not the keyboard: the quad leaves it out (steelseries-apex-5-wrist-rest).

## Making an entry

1. Find an openly licensed photo (Wikimedia Commons first; Openverse, museum open access).
   Check the licence on its page; record source, licence and credit.
2. Save it to `photos/<id>.jpg` with `magick <in> -auto-orient -strip -resize 1920x1920> -quality 90`
   (no EXIF or GPS in git, never HEIC).
3. `mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/make-masks.py <id>`, then
   check the mask on a review sheet (`review-sheet.py <out prefix> <id>`); fix what is wrong, record
   the fix in `fixes` and the check in `review`, and rerun with `--fixes-only`.

Every mask loses its cable and its holes first. The fixes, in the order listed:

| Fix | Does |
|---|---|
| `drop-thin:<share>` | a smaller cable radius than the default 1.2 % of the longer side (a thin rim that belongs to the case) |
| `keep-thin` | no cable removal at all |
| `keep-holes` | holes stay (a split board whose halves and cable enclose the desk) |
| `largest-component` | only the largest piece |
| `keep-box:x0,y0,x1,y1` | only what lies inside the box (shares): drops a strap, a display card, a second object |
| `convex-hull` | fills bites the teacher took out of a straight-edged case |
| `polygon:x,y,…` | replaces the mask with an outline drawn by eye on a 2.5 % grid, where the teacher cannot see the case (frosted acrylic, wood on wood) |

A photo whose outline cannot be checked (cut off by the frame, lost in a vignette) is moved to
`removed` with the reason, never kept with a guessed mask.
