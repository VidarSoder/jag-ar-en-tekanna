# Cap colours: what is wrong and how to fix it

Written 2026-11-30 after looking at all 373 photos beside the colours the page builds. The numbers: on 56 reference
boards, 93.9 % of the caps lie within 0.12 (mean of the three channels, 0..1) of the colour measured for them.

## How a cap gets its colour

1. Pass 1 (the reader) names one colour for the letters, one for the modifiers, one accent.
2. Pass 2 (the key reader) answers a colour per key; `letters.js` personalColours uses it to refine the two groups and to
   find caps of their own. Its answers are 0.04 (letters) to 0.05 (modifiers) further from the truth than pass 1's on the
   references, so a group is only refined where pass 2 clearly tells another colour.

## What is wrong

| Kind | Boards |
| --- | --- |
| Strong colours come out washed out | Luxor ABC 800/802/806 (orange keys), varmilo-va87m-green, ducky-shine-3-yellow (no keys trusted), leopold-fc660c-angled |
| A patchwork of modifiers read as one or lost | 022 (two of its orange keys by the arrows, in wrong places), 034, amstrad-cpc464, corne |
| Grey and black under uneven light | keychron-k2 (all three), 353, 366, hhkb-pro2-dark-desk, 023, corsair-k68, hp-slim-wireless (glare as light keys) |
| Coloured light read as colour | keychron-k8-lavender-desk, ducky-one-2-sf |
| Another layout than the board's | the C64-family layouts (yellow function keys), museum computers |

## Fixed on 2026-11-30 with the photo's own faces

`letters.js` faceColour takes the commonest colour on a trusted key's top, and personalColours uses it three ways. All
373 photos compared: eleven boards change by it or by the split, each the same or nearer its photo by eye; the references' numbers do not
move (62 boards offline, both 0.8802 and 0.0590).

- A group's colour where the key reader and the photo agree on a strong one (blue-white #80a7ba -> #108ad4, walnut-green).
- Clusters that chain from one colour to the next are split (021's browns no longer green, planck-rev5's yellow and orange,
  Bloomberg's amber and red).
- Three keys or more with one strong face colour under neutral letters become caps (022's orange keys).

Later the same night, the same faces decide between the two groups and find a third (references 62 boards offline: 0.8802 -> 0.8831 within
0.12, error 0.0590 -> 0.0584; Keychron Q6 0.796 -> 0.903, K8 0.517 -> 0.575; 22 of 373 boards change; all 22 looked at on the live site: 21 the same or nearer, the Olivetti's End and PgDn worse, its layout off the photo's keys; on Q6, F8 blue and F4 and F12 not, the F-row a key off):

- A key read nearer the other group whose face is clearly that group's is its (Q6's navy space bar, K8's arrows). Letters only where the groups
  lie far apart (0.25): in closer ones uneven light takes one for the other (352's digits, the Toshiba).
- Six keys or more taken for the letters' whose faces share a hue of their own become a third colour (Q6's blue numpad).

- A cap of its own whose face lies with its group's is dropped (a Danish board's white space bar read black, glare, shadows).
  References 0.8831 -> 0.8844; 20 of 373 boards change, all looked at, each right or no worse. Caps in the other group's colour
  are kept: without that, IBM's and NEC's light keys went dark.

- The two tones by the photo (`twoTones`): the numpad's digits, the F-row's fours, the arrows, the block above them and the space
  bar take one tone each, told by their faces' lightness against the letters' round them (so a lamp over half the board is no
  colour); an F-row in two colours by turns (realforce-87u-orange) and keys with a colour of their own are left. Black keys
  among white letters by a threefold lightness (hhkb-pro-white-alphas-black).
- The groups and the case beside the photo (`asInPhoto`, last in `readPassTwo`): the photo's bright part that is not burnt out is its
  white; the hue and saturation are the photo's where that white is near neutral, a tint the photo does not have goes, and the shade is
  the photo's where it is well lit (darker by at most 20 L, light neutrals lighter by at most 10). A case a little tinted round caps of
  no tint is left. 51 references in the browser with both changes (before the rule on tinted cases): mean cap error 0.0532 -> 0.0519, caps within 0.12 91.6 -> 90.9 %
  (macbook-white-2006 and macintosh-plus cross the line by 0.003); ibm-model-m-uk 0.085 -> 0.056, macbook-pro-thai 0.092 -> 0.053.
- A row none of whose keys lies on a key found in the photo (Cherry G83's and Acer 6312's F-rows) gives no faces, no
  artisans by looks and no dull caps of its own.
- Any cap of its own whose face lies with its group's is dropped (the 0.2 floor is gone), and near-alike ones become one (`samePalette`).
  24 boards compared offline, and 40 photos in the real page (nine change, all the same or nearer their photo by eye).

## How to fix each

- **Washed-out colours:** take the cap's face from the photo. The colour most common on the cap's top, over a group, is a
  second opinion; where it is clearly more colourful than both passes and of the same hue, and the photo's white is white
  (a neutral group or case on the same photo), the group takes the photo's saturation. Needs no training.
- **Patchwork modifiers:** per key, not per group, where the modifiers' own spread is wide; the snap to a group colour
  (`shiftA`, nearAlpha) is what loses them. Needs the photo's face per key too.
- **Uneven light:** divide by a smooth light field fitted to the keys of one group before comparing keys; only the rest is
  colour. The glare rule in personalColours is the first step of this, for letters only.
- **The key reader itself:** train its colour head on the references' measured colours and the synthetic boards' true ones,
  with more strong colours and coloured light: this is the only fix that helps all the kinds. It needs a training run.
- **Ship rule as ever:** better on the 56 references on average, no board worse, and all photos compared.
