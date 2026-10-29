# The keyboard gold set

Photos of keyboards with answers checked by eye, the measure of every change in this part.
Never used for training. What it must grow to, and which boards it must hold:
[../../docs/goal.md](../../docs/goal.md).

## Layout

```
eval/gold/
├── README.md
├── gold.json             the entries: `keyboards` (main), `wide` (hard cases, scored apart), `removed` (and why)
├── photos/               the photos (EXIF stripped, longest side at most 1920 px)
├── teacher/              the teacher's raw masks (BiRefNet-lite), before fixes
├── masks/                the gold silhouettes (white = keyboard), after fixes, checked by eye
├── teacher-corners.json  suggested top-face corners per photo, a start for `corners`, never gold by itself
├── make-masks.py         teacher masks, the recorded fixes, suggested corners
├── review-sheet.py       photos with mask outline and corners, many per page; --grid for reading positions
├── make-gallery.py       the gold gallery (Swedish): every entry with mask, corners, licence, status
└── gallery/              what make-gallery.py writes (git-ignored); served by .claude/launch.json "keyboard-gold" (the eval/ folder)
                          at http://localhost:8771/gold/gallery/
```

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
