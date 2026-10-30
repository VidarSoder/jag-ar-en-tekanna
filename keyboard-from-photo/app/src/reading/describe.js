// The reader's names and colours as a keyboard/1 description: what it names, every other field left
// to the builder's defaults. The twin of training/reader/read-photo.py describe() and vocab.py's
// size_of and standard_of (the reference); tests/reader-in-javascript.test.mjs checks they agree.

// The form size a standard layout is (products are "other").
export function sizeOf(ref) {
  for (const [part, size] of [["fullsize", "100"], ["tkl", "tkl"], ["75_", "75"], ["65_", "65"], ["60_", "60"], ["ortho_4x12", "40"]]) {
    if (ref.includes(part)) return size;
  }
  return "other";
}

export const standardOf = (ref) => (ref.includes("_iso") ? "iso"
  : ref.startsWith("qmk:") && !ref.includes("ortho") && !ref.includes("split") ? "ansi" : "none");

// picked: the name each head picked; colours: #rrggbb per colour name; mechanism: vocab.py
// MECHANISM (shipped with the model); run: the training run it came from.
export function describe(picked, colours, mechanism, run) {
  const ref = picked.ref;                                   // the layout decides the keys; standard and size follow it
  const std = standardOf(ref), size = sizeOf(ref);
  return {
    schema: "keyboard/1", name: "Läst från fotot",
    form: { size, arrangement: ref.includes("ortho") ? "ortholinear" : std !== "none" ? "row-stagger" : "unknown",
      split: picked.split, height: ["low-profile", "chiclet"].includes(picked.profile) ? "low-profile" : "standard" },
    layout: { standard: std, ref },
    keycaps: { profile: picked.profile, legends: { language: std !== "none" ? picked.language : "en-US" },
      colourway: { alpha: { cap: colours.alphaCap, legend: colours.alphaLegend },
        modifier: { cap: colours.modifierCap, legend: colours.alphaLegend } } },
    internals: { mechanism: mechanism[picked.build], resolution: { step: "cues", build: picked.build,
      note: "The reader's guess from how the board looks." } },
    case: { colour: colours.case, keyExposure: picked.exposure },
    provenanceDefault: { source: "inferred", by: "model",
      note: `Read by the reader (training/runs/${run}); key positions from the layout library, the rest the builder's defaults.` },
  };
}
