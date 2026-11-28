# The key reader (pass 2)

The second pass of [docs/second-pass.md](../../docs/second-pass.md): the board straightened through its
case top's four corners, every key cut out at 96 px, and one small network reading what is on each key:
its legends (main, shift, AltGr), state (complete, cap-missing, switch-missing, empty), pressed, kind
(key, encoder, button), a worn legend, marks, and the cap's and legend's colours. It learns from the
pass-2 renders ([docs/pass-two-renders.md](../../docs/pass-two-renders.md): 2048 px photos, every key's
cap top projected, made by `synth/describe.py --variety keys` and `make-many.sh` with `PURPOSE=keys`).

Before a key is read it is found: the first pass's corners can be half a key off, and then a crop sits on
its neighbour. The aligner (`aligner.py`) marks every cap top's centre on the straightened board and fits
the layout's keys to the marks (a placing by FFT correlation over scale along and across, a homography
grown out from the middle, each key snapped to its own mark). On set A's held-out boards, with the true
centres as marks (jittered, 5 % missed, a few false), 99.6 % of keys land within half a key and k1 reads
96.6 % of main legends (97.0 % through true corners, 72.9 % through misplaced ones without the aligner).

Straightening is done when crops are cut, not when photos are drawn: a share of photos goes through
corners moved the way the first pass misplaces them (`synth/straighten.py`), so a crop can sit off its
cap as it will on a real photo. Every 20th board (by seed) is held out and scored.

A key's legend label is what its cap shows (`keycrops.legend_of`): a layout that prints the main legend
alone (the builder's default, centre) shows no shifted sign, and a worn legend shows nothing. Sets A and B
were drawn with every legend centred; from set C's seed 212750 each board prints its legends in one of the
families real boards come in (`synth/legend_layouts.py`). From seed 220000 a share of boards carries
what people put on their own (`synth/personalise.py`): a cap with its own print where the set's legend
would be has main legend `<custom>` (`keycrops.CUSTOM`), and `keycrops.custom_of` gives what it says
(texts in reading order, icons as `:name:`) for a text reader; a picture sticker laid over the legend hides
it (`<custom>`, the sticker's picture); a set's legend with a small icon beside it stays that legend. The board's key entries carry `custom`, `font`, `stickers`, `artisan` and `profile`.

**On real photos** (`score-references.py`: the 15 reference boards, every key read by eye and fitted to its
photo by hand, cut where the fit puts it): k1 reads 42 % of main legends that are one character (letters
with one legend 55 %, keys with two legends 16 %), against 97 % on renders. The crops sit on their caps; the
renders' legends were the gap (one large centred legend in one font on every key).

**Real photos as training sets** (`training/real/pseudo-labels.py`, eval/end-to-end/README.md): where the
aligner's marks and the layout step 1 named agree on a real photo, its confirmed keys become a pass-2 set in
the same format (`keys/`), each key labelled only with what the layout and the key reader both say; a key's
`shows` (the legends its cap shows) and `unsure` (heads left unlabelled: a legend they disagree on, pressed,
worn, marks, colours) say so, and `train-keys.py` leaves the unsure heads out. Where they agree closely, every
fitted key's centre marks the photo for the aligner (`aligner/`). Both trainers take several sets and
`--share FOLDER=FRACTION` (as train-reader.py): a shared set is drawn that fraction of the time whatever its
size, and is trained on only, never held out, so the held-out score keeps its meaning.

    ... train-keys.py k4 --keys <keys-a> <keys-b> ... <real>/pseudo-r6-m11+a1+k3/keys --share <real>/pseudo-r6-m11+a1+k3/keys=0.1 --amp
    ... train-aligner.py a2 --keys <keys-a> <real>/pseudo-r6-m11+a1+k3/aligner --share <real>/pseudo-r6-m11+a1+k3/aligner=0.1 --amp

Needs `synth/straighten.py`, which comes with the look-v2 branch (`claude/wizardly-knuth-fdf4a3`).

A real set's board file lists its confirmed keys only, each with its layout `index` (the scene rows' `i`), so the
trainer looks a cut key up by `index`, never by its place in the list (a synthetic board's index is its place).

**Spellings (2026-11-13).** From seed 1,300,000 the key renders spell their keys as real boards do
(`synth/spelling_styles.py`: CTRL / ctrl, control and option, ⇧ ↵ ⇥ ⇪ alone or with the word, the nav keys' many
spellings, arrows as triangles or carets, a media F-row). `make-vocab.py` over keys-sp1 (12,000 photos) and sets D
and F grew the legend list from 198 to 412 (the JIS kana and Apple's ⌘ ⌥ came in with them, and `<custom>`, which k3
never had). A run made on a shorter list still loads (`KeyNet.load`): its rows fill the first ones, and the rest are
never chosen, so k3 read through today's vocab says what it always said. `train-keys.py --init k3` starts a run from
k3 with the new legends' rows fresh.

    ... train-keys.py k4 --init k3 --keys <keys-c> <keys-d> <keys-f> <keys-sp1-0..3> <real-keys-settled> --share <real-keys-settled>=0.1 --lr 0.0005 --steps 30000

k5 (2026-11-14) is k4 carried on with keys-sp2 (seeds 1,306,000-1,311,999: the numpad's second functions printed
small under the digits, `NUMPAD_FROM`), the styled sets drawn about 0.36 of the time. On the 5070 (23 GB) eight
workers over twelve sets ran out of memory at step 29,000: `--workers 4` (it resumed from its checkpoint).

    ... train-keys.py k5 --init k4 --keys <as k4> <keys-sp2-0..3> <real-keys-settled> --share <real-keys-settled>=0.1 --lr 0.0005 --steps 30000 --workers 4

k6 (2026-11-16, the Mac Studio, `keys-studio.sh k6`) is k5's sets and mix under another backbone: the big teacher's
ConvNeXt-Large DINOv3 from t13 (`--backbone convnext_large_dinov3 --backbone-from t13`; nothing downloaded), the
backbone learning at a tenth of the heads' rate (`--body-lr 0.1`), bfloat16 on the Studio's GPU. The legends are where
the product loses most end to end (t11: 0.047 of the 0.124 it loses, the outline 0.040, sizes 0.026, keys 0.011), and
16 % of that is a language step 1 read wrong; the rest is the key reader on real caps (0.76 of main characters on the
references' hand-fit crops against 0.97 on renders), the gap a pretrained backbone is for. One change, so what it
does is its own.

    keyboard-from-photo/training/keys/keys-studio.sh k6    # through time-tracking/bin/timelog run

`real-keys-settled` is `pseudo-t1+r6+a1+k3/keys` (586 photos, 40,834 keys) less the 6 photos gold-leak.py found to
be gold pictures (2026-11-13; its `gold-leaks.txt`).

`real-keys-plain` (`plain-real-keys.py real-keys-settled real-keys-plain`, 2026-11-21) is that set with every styled
key's legends made unsure: a word (modifiers, F-keys, nav keys) or a sign real boards spell in styles (arrows, ⟵, ⇧,
↵, the dash). Its "confirmed" legends were the layout's spelling where k3 agreed, so they taught 'F2' on Apple-style
media rows, '⟵' where caps print '←', '⇧ Shift' for '⇧'. 20,282 keys keep a main legend, 7,518 are left out; their
place, kind and cap stay. k9 = k7 with it in real-keys-settled's place:

    SETS="keys-c keys-d keys-f keys-sp1-0 ... keys-sp3-3 real-keys-plain" SHARES="real-keys-plain=0.1" \
    ARGS="--backbone repvit_m0_9 --init k7 --steps 12000 ..." keyboard-from-photo/training/keys/keys-studio.sh k9

`real-keys-styled` and `real-keys-media` (`styled-real-keys.py real-keys-settled <labels> real-keys-styled
real-keys-media`, 2026-11-21): k9 lost (0.9056 vs 0.9102; leaving the styled keys out takes real signal away), and a
pilot of Claude's style reads (`training/real/labelling/claude-reads.py --style`) found real-keys-settled's legends
right where two readers vouch (198 of 200). What they mend: a media F-row's icon as main (54 icon legends read on 6
boards, both readers putting the icon as main) and the numpad's keys labelled with their nav legend (307 keys on
110 boards, made unsure). real-keys-media holds only the boards with a read media icon, for its own share. k10:

    SETS="keys-c ... keys-sp3-3 real-keys-styled real-keys-media" SHARES="real-keys-styled=0.1 real-keys-media=0.01" \
    ARGS="--backbone repvit_m0_9 --init k7 --steps 12000 ..." keyboard-from-photo/training/keys/keys-studio.sh k10

`score-references.py` scores all 117 references where the private gold is (the owner's Macs, the 5070), private
boards reported only as a group. Words are compared without case or spacing, characters exactly; a legend outside
the vocab is counted apart, so a run is compared with another on the same vocab.

    python3 keyboard-from-photo/training/keys/make-vocab.py <set folder>      # vocab.json, append only
    keyboard-from-photo/training/keys/train-on-gpu.sh train-keys.py k1 --keys keyboard-from-photo/training/data/keys-a [more sets] --amp
    keyboard-from-photo/training/keys/train-on-gpu.sh train-aligner.py a1 --keys keyboard-from-photo/training/data/keys-a [more sets] --amp
    python keyboard-from-photo/training/keys/score-keys.py --keys <set folder> --reader k1 --find true corners ideal a1
    python keyboard-from-photo/training/keys/score-references.py --reader k1 [--sheet <out.jpg>]

## The key finder (2026-11-02)

The aligner places a layout from the library on the marks it finds, so a board outside the library gets the
wrong keys (the Northgate OmniKey 101: a whole wrong bottom row, Esc off its key). The key finder (`finder.py`)
finds every key's cap top in the **whole photo**, with no layout and no straightening: a backbone (by default the
big teacher's ConvNeXt-Large DINOv3, taken from t1-large-dinov3) and a small feature pyramid give, at stride 4, a
heat map of cap-top centres (CenterNet) and each centre's four corners; a key is a peak, its confidence the peak's
height. It learns from the pass-2 sets (every cap top exact from the builder; keys under half visible are not
judged) and from real photos' keys that are trusted (`finder-real-boxes.py`: the aligner's mark on the key, its
main legend final in the settled labels, SAM 3's keycap outline agreeing where it has judged, not marked wrong by
the owner; never a gold photo, by id or dhash). A real photo's list is partial, so only round its listed keys is
anything judged. Set G (from seed 600000, `synth/finder_variety.py`) widens the caps: whole custom, icon, blank and
rainbow sets, artisans, stickers, heavy wear, stepped Caps, split space bars, knobs, small boards in whole phone
photos, things lying on the keys, glare. From seed 606000 printed icons; from 620000 (the night sets G4 on) layouts
drawn evenly by kind, harder light, hands, close, far and low shots, and language stickers; from 660000 the
light people photograph boards in (a desk lamp, RGB backlight, a monitor, night, window light, a second light).

The same head also sits on the big teacher itself (the one model, `reader/train-reader.py --keys`, model.py's
KeyHead with the finder's names, so a finder run's head weights fit): the plan is one network for step 1 and every
key, scored head by head against t1 and a separate finder (`reader/compare-heads.py`).

Two more heads say what each found key looks like (2026-11-02): **colour**, the cap's true colour and its
legend's, as the board was made (the cap under any sticker), set against the photo's own average inside the cap
top to tell a lamp or the sun from a cap that really is another colour; and **sticker**, whether one is on the cap,
its paper's colour, how much of the top it covers (a whole-cap sticker or a small corner one) and whether text or
a picture is on it. Both are learned from the sets' board files (`finder.board_labels`), so every pass-2 set has
them without being drawn again; `key-labels.py` writes them out per set with the measured average.

Two more say what each found thing is and where it sits (2026-11-04, the one model's KeyHead; the owner: not only
"here is a key" but "this is the knob in the Esc place", "this is Caps Lock", "this cap is missing", and knobs and
other odd things recognisable): **anatomy**, its kind (`finder.KINDS`: a key; a knob, button, joystick, touch key,
blank or decal in a key's place; or a control on the case: knob, dial, roller, scroll wheel, button), its state
(complete, cap missing, switch missing, empty) and its role (keyboard/1's: alpha, modifier, function, nav...); and
**grid**, its place in the layout (keyboard/1's x, y, w, h in u). Both come from the board files too, so every set
has them. The case's controls are found as keys are: boards from seed 716000 carry them (`synth/case_controls.py`),
their tops in the board file's `controls` and the scene rows' `controls` (apart from `keys`, so the key reader and
the aligner never meet them). Scored as `kindAcc`, `stateAcc`, `roleAcc`, `oddAcc` (the things that are not plain
keys, named right), `gridErr` (median u) and `gridHalf` (within half a key). The separate finder (train-finder.py)
does not have them.

Scored (`score-finder.py`) by key recall, precision (made-up keys), box IoU and the share of photos with every
key found and none made up, on held-out fake boards and on the 117 reference boards' gold photos (every key fitted
by hand; keys under the gold entry's ignore boxes not judged; private boards reported only together). A found key
matches a true one when its centre lies within half the true cap top's short side.

    python3 keyboard-from-photo/training/keys/finder-variety.py <set> [<set> ...]          # what a set's caps and photos carry
    python keyboard-from-photo/training/keys/finder-real-boxes.py --judged <judged.jsonl> --settled <labels-settled.jsonl> \
        --photos <real-photos> --human <human-labels.jsonl> --private-hashes <private-gold-hashes.json> --out <real-photos>/finder-boxes.jsonl
    keyboard-from-photo/training/keys/train-on-gpu.sh train-finder.py f1 --keys <sets> --real <finder-boxes.jsonl> --share real=0.1 \
        --init keyboard-from-photo/training/runs/t1-large-dinov3/model.pt --amp
    python keyboard-from-photo/training/keys/score-finder.py <run folder> --references [--sets <set>] [--sheets <folder>]

| file | what |
|---|---|
| `vocab.json` | the legends seen at least 20 times, the states, kinds and marks; lists only grow at the end |
| `make-vocab.py` | vocab.json from a set's boards |
| `keycrops.py` | a photo's keys cut out through the straightening (true or misplaced corners), with a key's legend |
| `aligner.py` | the cap-top centre finder (network, heat map, peaks) and the layout's fit to its marks |
| `train-aligner.py` | its training, scored end to end on held-out boards (fitted key centres against the cap tops) |
| `keynet.py` | the network: a timm backbone (RepViT-M0.9 by default, or the big teacher's ConvNeXt-Large DINOv3 taken from a reader run: `TAPPED`, `load_backbone`), one head per question |
| `train-keys.py` | training, scored on held-out boards; runs go to `training/runs/<name>/` |
| `keys-studio.sh` | a key reader run on the Mac Studio beside Darkbloom (pushed, launched under a GPU memory cap, watched, resumed, fetched to here and the SSD (on the Studio), then checked end to end on every board) |
| `train-on-gpu.sh` | either trainer on the RTX 5070; when the run ends well it is checked end to end on the reference boards (`eval/end-to-end/check-run.sh`, `E2E=0` skips it) |
| `score-keys.py` | pass 2 end to end on a set's held-out photos, by how keys are found (true corners, misplaced ones, the fit on ideal marks, an aligner run) |
| `finder.py` | the key finder: the network, its training targets (heat and corners), decoding, matching and scores |
| `finder_data.py` | the finder's data (pass-2 sets, real boxes, the view, the held-out score, the ranks' sampler), shared with the one model's trainer (`reader/train-reader.py --keys`) |
| `train-finder.py` | its training on pass-2 sets and trusted real boxes, scored on held-out boards; `--resume`, torchrun for several GPUs, `--gpu-memory` for a test beside another run |
| `score-finder.py` | a finder run on the reference boards' gold photos and sets' held-out photos; `--sheets` draws found, missed and made-up keys |
| `finder-real-boxes.py` | the real photos' trusted key boxes for the finder (finder-boxes.jsonl) |
| `finder-variety.py` | what a pass-2 set's boards, keys and photos carry, as shares (plain Python) |
| `key-labels.py` | each key's colour (cap, legend, the photo's own average) and sticker labels for a set, as key-labels.jsonl |
| `finder-cloud.sh` | the finder's full run on a rented vast.ai box with several GPUs: machine check, upload of the sets' 1024 px copies from the Pro and the 5070, batch probe, torchrun, a copy back every 10 minutes, scoring and deleting the box |
| `shrink-set.py` | a set's copy at 1024 px (photos, scenes, boards) for training and for a rented machine's upload |
| `export-js.py` | the aligner and the key reader's main legend for the page (app/models/pass-two/, the reader's layer format) and their checks (tests/fixtures/pass-two-*.json: PyTorch's outputs on fixed inputs, pass 2 traced on public gold photos from r7-t15's readings) |
| `score-references.py` | the key reader on the reference boards' real photos, keys where their hand fit puts them |
