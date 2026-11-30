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

// The profile table has no measures for chiclet caps (keycap-profiles.json: unknown, so the builder draws OEM caps), and
// the default case is a mechanical board's (18 to 26 mm, the caps sunk 3 mm). A scissor board read as chiclet gets the
// flat caps the references with scissors are drawn with, and a loose one whose keys float over a slab (Apple's Magic, Wireless
// and aluminium keyboards) a thin case, between the references' (4-8 mm in front, 11-18 at the back); a laptop's deck is
// framed and keeps its height. Assumed, not measured. The rim is left as it is: pass 2 straightens the photo by it.
export const CHICLET = { basis: "approximation", note: "Flat chiclet caps as the references' scissor boards have; assumed from the profile the reader named.",
  dishDepthMm: 0, bottomMm: { w: 15.6, d: 15.6 }, topMm: { w: 15.2, d: 15.2 }, rows: { uniform: { heightMm: 2.2, topTiltDeg: 0 } } };
const SLAB = { keySinkMm: 1, heightMm: { front: 5, back: 11 } };
const chicletOf = (profile, build) => profile === "chiclet" && build === "scissor-membrane";
const chicletCase = (exposure) => (exposure === "floating" ? SLAB : { keySinkMm: SLAB.keySinkMm });

// picked: the name each head picked; colours: #rrggbb per colour name; vocab: vocab.json's
// mechanism and refForm (shipped with the model); run: the training run it came from.
export function describe(picked, colours, vocab, run) {
  const ref = picked.ref;                                   // the layout decides the keys; standard and size follow it
  const { size, standard: std } = vocab.refForm[ref] ?? { size: "other", standard: "none" };
  const accent = NO_ESC_ACCENT.test(ref) ? null : accentShown(colours);
  const chiclet = chicletOf(picked.profile, picked.build);
  return {
    schema: "keyboard/1", name: "Läst från fotot",
    form: { size, arrangement: ref.includes("ortho") ? "ortholinear" : std !== "none" ? "row-stagger" : "unknown",
      split: picked.split, height: ["low-profile", "chiclet"].includes(picked.profile) ? "low-profile" : "standard" },
    // keyboard/1 needs a split (or bodies) section on a split board; the reader names no gap, splay or tent, so it
    // stays empty and the layout's own halves are built as drawn (without it every split board failed the schema)
    ...(picked.split === "split" ? { split: {} } : {}),
    layout: { standard: std, ref },
    ...(accent ? { keysMode: "patch", keys: [{ at: [0.5, 0.5], colour: { cap: accent } }] } : {}),
    keycaps: { profile: picked.profile, ...(chiclet ? { profileGeometry: structuredClone(CHICLET) } : {}), legends: { language: std !== "none" ? picked.language : "en-US" },
      colourway: { alpha: { cap: colours.alphaCap, legend: colours.alphaLegend },
        modifier: { cap: colours.modifierCap, legend: colours.alphaLegend } } },
    internals: { mechanism: vocab.mechanism[picked.build], resolution: { step: "cues", build: picked.build,
      note: "The reader's guess from how the board looks." } },
    case: { colour: colours.case, keyExposure: picked.exposure, ...(chiclet ? structuredClone(chicletCase(picked.exposure)) : {}) },
    provenanceDefault: { source: "inferred", by: "model",
      note: `Read by the reader (training/runs/${run}); key positions from the layout library, the rest the builder's defaults.` },
  };
}

// --- interactive 3D modeling kit config (reading <-> editing a keyboard/1 description) --------

const normalizeHex = (value, fallback) => {
  if (typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value.trim())) return value.trim().toLowerCase();
  if (typeof value === "string" && /^#[0-9a-f]{3}$/i.test(value.trim())) {
    const [, r, g, b] = value.trim().toLowerCase();
    return `#${r}${r}${g}${g}${b}${b}`;
  }
  return fallback;
};

const KIT_FORMS = {
  "qmk:fullsize_iso": { size: "100", standard: "iso" }, "qmk:fullsize_ansi": { size: "100", standard: "ansi" },
  "qmk:96_iso": { size: "other", standard: "iso" }, "qmk:96_ansi": { size: "other", standard: "ansi" },
  "qmk:tkl_iso": { size: "tkl", standard: "iso" }, "qmk:tkl_ansi": { size: "tkl", standard: "ansi" },
  "qmk:75_iso": { size: "75", standard: "iso" }, "qmk:75_ansi": { size: "75", standard: "ansi" },
  "qmk:65_iso": { size: "65", standard: "iso" }, "qmk:65_ansi": { size: "65", standard: "ansi" },
  "qmk:60_iso": { size: "60", standard: "iso" }, "qmk:60_ansi": { size: "60", standard: "ansi" },
  "qmk:60_hhkb": { size: "60", standard: "ansi" }, "qmk:ortho_4x12": { size: "40", standard: "none" },
  "qmk:alice": { size: "other", standard: "none" },
  "catalog:corne": { size: "other", standard: "none", split: true },
  "catalog:lily58": { size: "other", standard: "none", split: true },
  "catalog:sofle": { size: "other", standard: "none", split: true },
  "kle:preset/ErgoDox": { size: "other", standard: "none", split: true },
  "catalog:zsa-moonlander": { size: "other", standard: "none", split: true },
  "catalog:zsa-voyager": { size: "other", standard: "none", split: true },
  "catalog:kinesis-advantage-360": { size: "other", standard: "none", split: true },
};
const SPLIT_REFS = /split|corne|lily58|sofle|ergodox|moonlander|voyager|kinesis-advantage-360/i;
const BUILD_FOR_MECH = { "cherry-mx": "mx-plate-pcb", "rubber-dome-membrane": "rubber-dome-membrane", scissor: "scissor-membrane" };
const MECH_FOR_BUILD = { "mx-plate-pcb": "cherry-mx", "rubber-dome-membrane": "rubber-dome-membrane", "scissor-membrane": "scissor" };

export function kitConfigOf(desc) {
  const cw = desc?.keycaps?.colourway ?? {};
  const alpha = cw.alpha ?? {};
  const mod = cw.modifier ?? alpha;
  const patchAccent = (desc?.keysMode === "patch" ? desc?.keys : [])?.find(
    (k) => Array.isArray(k.at) && k.at[0] === 0.5 && k.at[1] === 0.5 && k.colour?.cap,
  );
  const escKey = (desc?.keys ?? []).find((k) => (k.id === "esc" || k.legend?.main === "Esc") && k.colour?.cap);
  const accentRaw = patchAccent?.colour?.cap ?? escKey?.colour?.cap ?? cw.accent?.cap ?? null;
  const build = desc?.internals?.resolution?.build;
  const rawMech = MECH_FOR_BUILD[build] ?? desc?.internals?.mechanism ?? "cherry-mx";
  const mechanism = BUILD_FOR_MECH[rawMech] ? rawMech : "cherry-mx";
  return {
    ref: desc?.layout?.ref ?? "qmk:tkl_iso",
    language: desc?.keycaps?.legends?.language ?? "sv-SE",
    profile: desc?.keycaps?.profile ?? "cherry",
    mechanism,
    switchStem: normalizeHex(desc?.switches?.stemColour, "#c42630"),
    exposure: desc?.case?.keyExposure === "floating" ? "floating" : "framed",
    finish: desc?.case?.finish ?? "matte",
    caseColour: normalizeHex(desc?.case?.colour, "#2b2d30"),
    alphaCap: normalizeHex(alpha.cap, "#e6e2d8"),
    modifierCap: normalizeHex(mod.cap, "#c8c4ba"),
    alphaLegend: normalizeHex(alpha.legend, "#1d1a16"),
    accentOn: Boolean(accentRaw && /^#[0-9a-f]{3,6}$/i.test(accentRaw)),
    accentCap: normalizeHex(accentRaw, "#e05a2b"),
  };
}

export function applyKitConfig(baseDesc, config, refForm = {}) {
  const next = JSON.parse(JSON.stringify(baseDesc ?? { schema: "keyboard/1", name: "Anpassat tangentbord" }));
  const prevRef = next.layout?.ref ?? null;
  const prevLang = next.keycaps?.legends?.language ?? null;
  const ref = config.ref || prevRef || "qmk:tkl_iso";
  const formInfo = refForm[ref] ?? KIT_FORMS[ref] ?? { size: next.form?.size ?? "other", standard: next.layout?.standard ?? "none" };
  const structureChanged = ref !== prevRef || config.language !== prevLang;

  next.form = {
    ...(next.form ?? {}),
    size: formInfo.size,
    arrangement: ref.includes("ortho") ? "ortholinear" : formInfo.standard !== "none" ? "row-stagger" : (next.form?.arrangement ?? "unknown"),
    height: ["low-profile", "chiclet"].includes(config.profile) ? "low-profile" : "standard",
  };
  if (ref !== prevRef) {
    next.form.split = (formInfo.split || SPLIT_REFS.test(ref)) ? "split" : "unibody";
    if (next.form.split === "split") next.split = next.split ?? {};
    else delete next.split;
    delete next.bodies;
    delete next.features;
  }
  next.layout = { ...(next.layout ?? {}), ref, standard: formInfo.standard };

  const usePatch = structureChanged || !next.keys?.length || next.keysMode === "patch";
  if (usePatch) {
    if (config.accentOn && !NO_ESC_ACCENT.test(ref)) {
      next.keysMode = "patch";
      next.keys = [{ at: [0.5, 0.5], colour: { cap: config.accentCap } }];
    } else {
      delete next.keysMode;
      delete next.keys;
    }
  } else if (Array.isArray(next.keys)) {
    const esc = next.keys.find((k) => k.id === "esc" || k.legend?.main === "Esc" || (k.x <= 0.6 && k.y <= 0.6));
    if (esc) {
      if (config.accentOn) esc.colour = { ...(esc.colour ?? {}), cap: config.accentCap };
      else if (esc.colour) {
        delete esc.colour.cap;
        if (!Object.keys(esc.colour).length) delete esc.colour;
      }
    }
  }

  next.keycaps = {
    ...(next.keycaps ?? {}),
    profile: config.profile,
    legends: { ...(next.keycaps?.legends ?? {}), language: formInfo.standard !== "none" ? config.language : "en-US" },
    colourway: {
      alpha: { cap: config.alphaCap, legend: config.alphaLegend },
      modifier: { cap: config.modifierCap, legend: config.alphaLegend },
    },
  };
  const build = BUILD_FOR_MECH[config.mechanism] ?? "mx-plate-pcb";
  next.internals = {
    ...(next.internals ?? {}),
    mechanism: config.mechanism,
    resolution: { step: "manual", build, note: "Chosen in the in-browser 3D kit." },
  };
  const chiclet = chicletOf(config.profile, build), was = next.keycaps.profileGeometry?.note === CHICLET.note;   // the reading's chiclet sizes go with the profile
  if (chiclet) next.keycaps.profileGeometry = structuredClone(CHICLET);
  else if (was) delete next.keycaps.profileGeometry;
  if (chiclet || was) for (const field of ["keySinkMm", "heightMm"]) delete next.case?.[field];
  if (config.switchStem) next.switches = { ...(next.switches ?? {}), stemColour: config.switchStem };
  next.case = {
    ...(next.case ?? {}),
    colour: config.caseColour,
    keyExposure: config.exposure,
    finish: config.finish,
    ...(chiclet ? structuredClone(chicletCase(config.exposure)) : {}),
  };
  return next;
}
