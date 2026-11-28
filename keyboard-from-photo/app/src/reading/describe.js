// The reader's names and colours as a keyboard/1 description: what it names, every other field left
// to the builder's defaults. The one describe(): the page calls it, and Python (read-photo.py)
// through the builder's command line (building/cli.mjs). Each layout's form size and standard come
// from training/reader/vocab.json's refForm, the same data the synthetic photos are labelled with.

// The accent colour, when the photo shows one. The reader always answers an accentCap, but it learnt one only from
// photos with accent caps (train-reader.py weighs it by the label's "accent"), so on a board without accents it
// answers a muddy colour near the others. The synthetic accents are strong colours (training/synth/describe.py:
// saturation 0.55-0.9, lightness 0.35-0.55), so a colour that strong and apart from both cap colours is taken as
// an accent; else none. Cream and beige boards under warm light read as a tan in between (hue 24-40, saturation
// under 0.62: IBM Model F and M, iMac G3), so that band is no accent. Set on 2026-11-27 against r7-t15's gold
// readings, counted on the descriptions (so after NO_ESC_ACCENT below): 14 of 66 boards with accents get theirs,
// 2 of 242 without get one (a Razer lit orange, a Hama); 9 of the 43 new photos in the handoff's check (every one
// real), none false. The thresholds were tuned on those same photos.
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
export function accentShown(colours) {
  if (!/^#[0-9a-f]{6}$/i.test(colours?.accentCap ?? "")) return null;
  const c = rgb(colours.accentCap), hi = Math.max(...c), lo = Math.min(...c), chroma = hi - lo;
  const light = (hi + lo) / 510, saturation = chroma === 0 ? 0 : chroma / 255 / (1 - Math.abs(2 * light - 1));
  const [r, g, b] = c;
  const sector = chroma === 0 ? 0 : hi === r ? ((g - b) / chroma) % 6 : hi === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4;
  const hue = (sector * 60 + 360) % 360;
  const tan = hue >= 24 && hue <= 40 && saturation < 0.62;
  const apart = (other) => !/^#[0-9a-f]{6}$/i.test(other ?? "") || Math.hypot(...rgb(other).map((v, i) => v - c[i])) >= ACCENT_APART;
  return chroma >= ACCENT_CHROMA && saturation >= ACCENT_SATURATION && !tan && apart(colours.alphaCap) && apart(colours.modifierCap)
    ? colours.accentCap : null;
}
const ACCENT_CHROMA = 125, ACCENT_SATURATION = 0.5, ACCENT_APART = 60;   // of 255; HSL; RGB distance of 255s

// Where the accent goes: the key at the layout's top left (Esc, or ~/Esc on a 60 % or 65 %), the accent most boards
// with one have (Keychron's orange Esc, a red Esc). Not on a catalogue board (its own colours), and not on layouts
// whose top-left key is something else or which have none there (Alice, numpads, the 3 x 5 splits, KLE presets).
const NO_ESC_ACCENT = /^catalog:|alice|numpad|split_3x5|^kle:/;

// The layout library's aliases among the Nordic languages (legends.json; chain.py SAME_LANGUAGE): a language named
// by the letters (letters.js) is another only if it is another here.
export const SAME_LANGUAGE = { "fi-FI": "sv-SE", nordic: "sv-SE" };

// picked: the name each head picked; colours: #rrggbb per colour name; vocab: vocab.json's
// mechanism and refForm (shipped with the model); run: the training run it came from.
export function describe(picked, colours, vocab, run) {
  const ref = picked.ref;                                   // the layout decides the keys; standard and size follow it
  const { size, standard: std } = vocab.refForm[ref] ?? { size: "other", standard: "none" };
  const accent = NO_ESC_ACCENT.test(ref) ? null : accentShown(colours);
  return {
    schema: "keyboard/1", name: "Läst från fotot",
    form: { size, arrangement: ref.includes("ortho") ? "ortholinear" : std !== "none" ? "row-stagger" : "unknown",
      split: picked.split, height: ["low-profile", "chiclet"].includes(picked.profile) ? "low-profile" : "standard" },
    // keyboard/1 needs a split (or bodies) section on a split board; the reader names no gap, splay or tent, so it
    // stays empty and the layout's own halves are built as drawn (without it every split board failed the schema)
    ...(picked.split === "split" ? { split: {} } : {}),
    layout: { standard: std, ref },
    ...(accent ? { keysMode: "patch", keys: [{ at: [0.5, 0.5], colour: { cap: accent } }] } : {}),
    keycaps: { profile: picked.profile, legends: { language: std !== "none" ? picked.language : "en-US" },
      colourway: { alpha: { cap: colours.alphaCap, legend: colours.alphaLegend },
        modifier: { cap: colours.modifierCap, legend: colours.alphaLegend } } },
    internals: { mechanism: vocab.mechanism[picked.build], resolution: { step: "cues", build: picked.build,
      note: "The reader's guess from how the board looks." } },
    case: { colour: colours.case, keyExposure: picked.exposure },
    provenanceDefault: { source: "inferred", by: "model",
      note: `Read by the reader (training/runs/${run}); key positions from the layout library, the rest the builder's defaults.` },
  };
}
