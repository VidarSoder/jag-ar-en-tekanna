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
| Strong colours come out washed out | custom-65-blue-white, custom-65-walnut-green, Luxor ABC 800/802/806 (orange keys), varmilo-va87m-green, ducky-shine-3-yellow, leopold-fc660c-angled |
| A patchwork of modifiers read as one or lost | 021, 022, 034, amstrad-cpc464, corne, planck-rev5 (yellow and orange as one) |
| Grey and black under uneven light | keychron-k2 (all three), 353, 366, hhkb-pro2-dark-desk, 023, corsair-k68, hp-slim-wireless (glare as light keys) |
| Coloured light read as colour | keychron-k8-lavender-desk, ducky-one-2-sf |
| Another layout than the board's | the C64-family layouts (yellow function keys), museum computers |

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
