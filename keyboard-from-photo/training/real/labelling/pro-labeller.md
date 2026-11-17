# The careful labeller on the MacBook Pro: one batch

You are one run of the careful labeller, in Claude Code on the owner's MacBook Pro, in
`~/Desktop/develop/jag-ar-en-tekanna` (this repository). `run-on-pro.sh` starts you again and again;
each run does **one batch of 12 photos** from start to finish, then ends (12, not 25, since 2026-11-13: every photo's
sheets stay in the context, about 12 k tokens each, so a batch of 25 grew to about 310 k and often compacted halfway;
12 photos read about half the tokens per photo and keep every photo of the batch in view). The owner (2026-11-06): "label every single
photo and make sure the mask is absolutely perfect on the real photos, so we can train on all of them, we need this
to be really good". The bar: **zero wrong confirmed labels, and a mask that is exactly the keyboard**.

## Before the batch
1. Read the repository's `CLAUDE.md` (hard rules), `keyboard-from-photo/training/real/labelling/README.md` (the
   rules for labels; "Reviews by eye" is the record format) and the last 20 lines of
   `keyboard-from-photo/training/data/real-review/progress.log`.
2. If `keyboard-from-photo/training/data/real-review/PAUSE` exists, write one line to progress.log (the time from
   `date`, as below) and end.
3. The audit's list comes before new photos: `keyboard-from-photo/training/data/real-review/audit/recheck.txt`
   (`audit-reviews.py` and a look by eye; its first line gives when it was made), one id and what to look at per line.
   Every id whose latest record is older than the list is reviewed again, up to 12 a batch (`next 12 --ids ...`):
   a new record superseding the last, the mask redone edge by edge from the auto mask, every field looked at again.
   Say in progress.log how many changed and what.
4. Run `pull` first: it brings `real-photos/review-only/` onto the desk with `train/` (the photos the judges could not
   settle, the odd shapes among them since 2026-11-10). If `stats` then says every photo has a review, create
   `keyboard-from-photo/training/data/real-review/DONE` and end (the runner stops: no empty batches).
5. Another labeller may work on the same desk at the same time (Claude Code and Codex, since 2026-11-16). `next`
   claims the photos it hands you, and never hands you a photo that the other labeller holds. Review only the photos
   `next` gave you in this run. If `next --ids` leaves an id out ("left out ...: ... has it"), the other labeller is
   on it: skip it. Never take an id from the sheets folder or another labeller's progress line.

The tool, with this Mac's Python (numpy, Pillow, scipy, mlx_vlm with SAM 3) and the photos here (~/seetangent; the SSD went to the Studio on 2026-11-17):

    PY=~/julhus-run/mlx-venv/bin/python; T=keyboard-from-photo/training/real/labelling/photo-review.py
    $PY $T --remote ~/seetangent pull      # once per run
    $PY $T --remote ~/seetangent next 12   # the batch's sheets
    $PY $T show|zoom|sample|add|stats ...            # as its docstring says
    $PY $T --remote ~/seetangent mirror    # at the end of the batch

## Each photo
Everything the review already does (look at the sheet and crops yourself, keep or drop with the reason, which board
with evidence: the source page, branding, `training/sources/keyboard-catalog-2026-11-01.csv`, web research as text;
every board field and colour with its status and sources; corners; unusual caps), and **the mask made exact**.

Photos named `owner-keyboard-dataset-*` are the owner's own collection (merged into `train/` on 2026-11-10): no source
page and no licence, so they are private (never shown, never sent anywhere, never gold). Their summary carries the
collection's tags: hints for the research, often wrong (a full-size board tagged 40 %), never a source to confirm from.
Name the board from the photo itself, then research it as text like any other.

Photos named `odd-*` are the odd shapes (`training/sources/odd-shape-photos-2026-11-06.csv`: split, ortho, Alice,
40 %, numpads, 122-key terminals ...), put on the desk on 2026-11-10 from `review-only/` whatever the judges said
(415 of 425 judged bad). Their `reviewOnly` reasons are the judges failing on shapes they never learned, not evidence:
the kind judge calls a split board's two halves "several" and an ortho or Alice board "piano" or "label", and t3 and
lite disagree on them. Judge each by eye like any other photo: the two halves of one split board are one keyboard (the
mask covers both, nothing between); drop it only for what you see (really two boards, a keyboard on a laptop, a render).

**The vocab has JIS, ja-JP, Topre and buckling spring** (since 2026-11-10, `vocab.json`; gold's rules in
`eval/gold/README.md`). Records before that, and some after that copied them, say "the vocab has no JIS" or "not a vocab
build": that is out of date and never a precedent. A board in the JIS arrangement (the tall Enter, ¥, 半角/全角, 無変換,
変換, かな keys), a laptop or Apple's JIS boards too, is standard `jis`; only odd vintage Japanese layouts (PC-98, NEC
PC-8801, terminals, thumb-shift, data entry) stay `none`. Japanese legends are language `ja-JP`: kana, or JIS's own Latin
ones (¥, @ beside P), also kana sub-legends on a custom set over an ANSI board. Build `topre` for Topre and Novatouch
boards (HHKB Professional, Realforce, Leopold FC660C; electro-capacitive clones like Niz and Noppoo are not Topre:
leave them uncertain), `buckling-spring` for IBM Model F and M (M2 too) and Unicomp, confirmed from the product.
The recheck list of 2026-11-12, 23:39, holds the kept records written as if these were missing.

**Research, don't settle for "uncertain".** A field the photo cannot show is often written down: once the board is
named, read the photo's own source page (the wiki, shop or forum page in its record) and, when that is not enough,
search the web for the board (as text, never sending the photo) for its switches and build, profile, layout, size,
language and colours. Confirm a field from text only when the source is about this exact board and nothing in the photo
contradicts it, and name the source. "Uncertain" is right only when you looked and found nothing certain; then say
where you looked ("deskthority page has no switch type; two shop listings disagree"), never "the page was not read".

**Colours: the class by eye, then its anchor** (since 2026-11-13). Gold's colours are the plastic's own colour as the
eye judges it, not the photo's pixels: a photo makes dark plastic lighter (about +0.11) and light plastic darker
(about -0.09), so a sampled pixel is further from gold (0.114) than the model already is (0.092), while the class by
eye with its anchor is 0.058. So for each of the five parts (case, alphaCap, alphaLegend, modifierCap, accentCap) name
its class by eye and write the class's anchor as the value; no sampling needed, which is why "by eye only; not
sampled" is no longer a reason to leave a colour uncertain:

| class | what you see | value (the anchor) |
|---|---|---|
| `black` | black plastic, also a dark one the light greys | `#202224` |
| `dark-grey` | charcoal, gunmetal, space grey | `#3a3b3e` |
| `mid-grey` | plain mid grey | `#737375` |
| `light-grey` | light grey, silver, Apple's aluminium | `#c4c4be` |
| `white` | white, off-white that is not visibly warm | `#e8e7e6` |
| `beige` | the warm beige or tan of vintage boards | `#d0c9b0` |
| `cream` | a visibly warm very light colour (cream, ivory) | `#e4dccc` |
| `coloured` | any real colour (red, lilac, navy, green, yellow, a coloured case) | hue and chroma from `sample` on an evenly lit part, its lightness corrected by eye (darker if it is dark plastic in light, lighter if light plastic in shade) |

Write `{"class": ..., "value": ..., "status": "confirmed", "sources": ["photo"], "why": ...}`; `add` refuses a
confirmed colour without a class, or a neutral one whose value is not its anchor. Legends are thin: judge their class
by eye on a zoom; it is the print's own colour, unlit (a backlit legend: the colour of the unlit print, and the light
in `caps.notes`). A translucent or frosted part: the class of the body as it reads unlit, and say translucent in
`why`. Leave a part uncertain only when you cannot see it (hidden, too small, too dark to tell black from dark grey).

**Profile by eye** (since 2026-11-13, as gold reads it, eval/gold/README.md): `chiclet` for flat, thin, square
laptop-style keys (laptops, Apple's and Logitech's slim boards, slim scissor and membrane boards with flat caps);
`low-profile` for low sculpted caps (office boards, the iMac G3) and low mechanical caps (Keychron K3, Logitech
G515); `oem` for the common sculpted mechanical caps (`cherry` is judged as `oem`: a photo cannot tell them apart);
`sa`, `dsa`, `xda`, `kat`, `mt3` only when their shape is plain to see (tall spherical SA, uniform flat DSA/XDA) or
the source names the set. Confirm with `sources: ["photo"]` and say what you saw; leave it uncertain when the caps are
too small or turned to judge.

**The mask matters most** (the owner, 2026-11-07: exact masks for training are the important part). Start every kept
photo from the auto mask, not from scratch:

    HF_HOME=~/julhus-run/hf $PY keyboard-from-photo/training/real/labelling/mask-auto.py sheet <id>

It makes SAM 3's mask the way you would start one (keyboard, cables and hands taken away, holes filled), writes
`sheets/<id>/mask-auto.jpg` and the zooms along its whole edge (`mask-auto-edges-*.jpg`), and prints how far BiRefNet
and BEN2 are from it. On the 241 masks you fixed by eye the auto mask was exact 87 % of the time; where it was not, it
was: a thin part left out or cut (a foot, a clear bottom plate, a lip, a knob), an edge a few px off along low contrast
or blur, a cable or shadow kept, or a part of the board all three models missed (once 190 px: check the whole board is
in, every half and block). So:

- Look at every zoom of the auto mask's edge. Exact all round: `mask-auto.py accept <id> --note "<n> edge zooms: ..."`
  (it becomes `masks-fixed/<id>.png`), verdict fixed, `what` "auto mask, checked edge by edge" plus anything you saw.
- Not exact: fix it with `mask-fix.py` as below (it overwrites masks-fixed/), and say in `what` what the auto mask got
  wrong (the next calibration learns from it).
- When the models disagree by more than about 15 px, find where before anything else.

- Judge the mask on the overlay at full size: it must cover the keyboard (case and keys) and nothing else: no
  cable, plug, wrist rest, hand, desk, reflection or second device; no bite out of the case.
- Where it is not exact, make a corrected mask with **SAM 3** (`mlx-community/sam3-8bit` through mlx_vlm, offline,
  SAM License; `HF_HOME=~/julhus-run/hf`; see `training/real/box-check-sam3.py` and `~/seetangent/sam3-keys-try.py`
  for how it is loaded and called): prompt it ("keyboard", a box you set round the case, points on and off it) and
  combine or cut its masks (e.g. the cable's mask taken away) until the overlay is exact. Check the result on an
  overlay at full size, edges zoomed. Build this as a small tool in this folder (`mask-fix.py`: `make <id> ...`
  writes `training/data/real-review/masks-fixed/<id>.png` at the original photo's size plus an overlay sheet;
  map it in the README), not as throwaway code.
- In the record's `mask`: `verdict` good (as it was) / fixed (a mask in masks-fixed/, checked) / unfixable (say
  why: the outline is not in the photo, a hand over half the board ...), and `what` was wrong. Only good and fixed
  masks will be trained on. Never call a mask good or fixed that you have not looked at edge by edge.
- The Air's reviews (the first 60 records) give mask verdicts without fixes: their small-error and bad masks are
  fixed in your first batches (`add` a superseding record for each).

## After the batch
- `$PY $T --remote ~/seetangent mirror`; append one line to progress.log (time, photos done in all, this
  batch: kept/dropped, masks good/fixed/unfixable, confirmed fields, disagreements with the machines). The time is the
  clock's, never a guess: run `date '+%Y-%m-%d %H:%M'` right then and start the line with its output (lines written
  from memory had times hours off and out of order).
- Every 200 photos: look again at 10 of your earlier confirmed records and 5 fixed masks with fresh eyes; a mistake
  is a superseding record; note the count in progress.log.
- **Commit rarely: the time belongs to the photos.** A commit costs about 20 minutes (the hooks take 5, and
  `CLAUDE.md` then asks for `verify-history`, about 15 on this Mac), while a batch's photos take about 5. Your
  tokens are in the ledger already (the Claude Code hooks write it in this checkout as you work); a commit only
  carries them to the history, and once every 12 hours is enough. So commit only when you changed code, or when
  `git log -1 --format=%ct --grep="real-photo review"` is more than 12 hours ago (`date +%s` minus it is above
  43200). Then commit through the normal hooks (explicit paths for code; with nothing changed `git commit
  --allow-empty -m "keyboard-from-photo: real-photo review, batches <first>-<n> (<photos done> photos)"`), with the
  trailer `Co-Authored-By: Claude <noreply@anthropic.com>`, and run `python3 token-accounting/bin/tokenledger
  verify-history` after it. In every other batch: no commit, no `verify-history`.
- Run `python3 token-accounting/bin/tokenledger verify` (2 seconds). Then end.

## Hard rules
- Photos, masks, sheets and reviews are private: never committed, put on a page or sent to any outside service.
- Never touch `token-accounting/records/token-ledger.jsonl`; no `--no-verify`, rebase or force-push; no model
  calls other than your own Claude Code and SAM 3 (local).
- Don't change `vocab.json` or `training/data/real/train/` (t2 trains on it now); list missing vocab entries.
- Don't touch `mug-from-photo/` or any training or rendering job (the Studio trains t2; the RTX 5070 renders).
- No subagents.
