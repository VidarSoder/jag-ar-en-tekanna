# The second pass: reading the keyboard up close, key by key

Set 2026-10-31 with the owner: the reader looks twice. The first pass finds the board in the whole
photo; the second straightens the board and reads every key at high resolution, so the model is the
owner's own keyboard cap for cap, not only the right kind of keyboard in the right colours.

## Why two passes

How many pixels a key gets (a full-size board, 22 keys across, spanning 40 % of a typical photo):

| what the model sees | px per key | cost against a 512 px whole photo |
|---|---|---|
| the whole photo at 512 | ~9 | 1x |
| the whole photo at 1024 | ~18 | 4x |
| the whole photo at 1536 | ~28 | 9x |
| the board alone, straightened, 1536 across | ~70 | ~9x |

Finding the board (mask, corners, layout, size, colours) works at 512: those are large shapes.
Reading a legend, a stain or a worn letter needs 40-70 px a key, which only a crop of the board
gives at a cost a phone can carry. Phone photos have the pixels (3000-4000 across); the first pass
just has to say where to look. The mug part reads cups the same way: the whole photo, then a crop.

## The chain

1. **First pass** (the reader, r5 on: RepViT-M0.9 at 512 px): the mask, the case top's four
   corners, the layout ref, size, standard, language, profile, build, colours.
2. **Straighten:** a homography from the four corners to a rectangle of the case top's own
   proportions (its width and depth from the layout and the builder), the long side 1536 px, taken
   from the full-resolution photo (not the 512 px copy). The layout gives where each key's cap
   top lies in that rectangle, within a key's travel; a small search refines each key's box.
3. **Second pass** (a new network, the key reader): each key's crop (its cap top and a margin, about
   96 x 96 px) in, per key out:
   - the legend: the characters printed (main, shift, AltGr, front) from a character vocabulary, or
     an icon class, or blank, and how they sit (legend.layout);
   - the cap: its colour, a colour of its own or its group's (role), and its state (complete,
     cap-missing with the switch showing, switch-missing, empty), pressed;
   - what is special: marks (stain, dirt, scratch, shine, sticker, yellowing), worn legend, a cap
     from elsewhere (capSwap), a knob in its place (kind encoder).
   Keys are read in batches, so a 104-key board is one call.
4. **Description:** the first pass's layout plus a patch per key that differs from it (keyboard/1
   `keysMode: patch`), so a board reads as "qmk:tkl_iso in Swedish, except Esc is red, the E cap is
   pulled and the space bar has a sticker". The builder builds that as today, and the special caps
   take their print from the straightened photo (model.special_cap, cap_cell).

## Training data

- **Synthetic:** the builder knows every key: its place, legend, colour, state and marks. The scenes
  are rendered large (2048 px), and the board is straightened with the true corners, the way the
  reader will do it with its own. So the crops carry real perspective, blur, light and
  compression, and every key's label is exact. A fair share is straightened with corners moved by
  the first pass's typical error, so the key reader learns to forgive a slightly misplaced crop.
- **Real:** the 3D gold boards (eval/references, 13 gold) have every key read by eye: their photos,
  straightened by their fitted cameras, are the key reader's gold, never trained on. The real
  photos (training/real) give unlabelled crops for checking how the reader does on real caps.

## Order

1. r5 (first pass at 512, RepViT, with the clean real photos), shipped if it beats r3 on gold.
2. Straightening and key boxes from the first pass's corners and layout (Python first, then the page),
   checked on the 13 gold references: every key box on its cap.
3. Synthetic crops at 1536 with per-key labels; the key reader trained; scored per key on the gold
   references (legend right, colour within a step, state and marks right).
4. The page: the second pass after the first, the patch in the description, the build as today.
