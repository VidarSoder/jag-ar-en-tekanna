// The reader's names and colours as a keyboard/1 description: what it names, every other field left
// to the builder's defaults. The one describe(): the page calls it, and Python (read-photo.py)
// through the builder's command line (building/cli.mjs). Each layout's form size and standard come
// from training/reader/vocab.json's refForm, the same data the synthetic photos are labelled with.

// picked: the name each head picked; colours: #rrggbb per colour name; vocab: vocab.json's
// mechanism and refForm (shipped with the model); run: the training run it came from.
export function describe(picked, colours, vocab, run) {
  const ref = picked.ref;                                   // the layout decides the keys; standard and size follow it
  const { size, standard: std } = vocab.refForm[ref] ?? { size: "other", standard: "none" };
  return {
    schema: "keyboard/1", name: "Läst från fotot",
    form: { size, arrangement: ref.includes("ortho") ? "ortholinear" : std !== "none" ? "row-stagger" : "unknown",
      split: picked.split, height: ["low-profile", "chiclet"].includes(picked.profile) ? "low-profile" : "standard" },
    // keyboard/1 needs a split (or bodies) section on a split board; the reader names no gap, splay or tent, so it
    // stays empty and the layout's own halves are built as drawn (without it every split board failed the schema)
    ...(picked.split === "split" ? { split: {} } : {}),
    layout: { standard: std, ref },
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
