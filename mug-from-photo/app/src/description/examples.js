// Hand-written mug/1 descriptions covering the shapes the reader must handle.
// Proportions are from typical retail sizes; they are examples, not measured gold.

const line = (from, to) => Array.from({ length: 16 }, (_, i) => +(from + ((to - from) * i) / 15).toFixed(4));
const round = (values) => values.map((v) => +v.toFixed(4));

export const EXAMPLES = {
  // Arabia Moomin 0.3 l: about 8 cm tall, 8.3 cm across the rim, 7 cm at the base,
  // 11.2 cm with the handle. A gentle taper with a softened base edge.
  "moomin-0.3l": {
    schema: "mug/1",
    body: {
      profile: round(line(0.44, 0.52).map((r, i) => (i === 0 ? r - 0.03 : i === 1 ? r - 0.006 : r))),
      wall: 0.045, floor: 0.07, lip: "rounded", foot: { recess: 0.015, ring: 0.18 },
    },
    handle: { kind: "ear", path: [[0, 0.8], [0.16, 0.84], [0.3, 0.72], [0.32, 0.52], [0.23, 0.36], [0, 0.3]], thickness: 0.085, width: 0.12 },
    surface: { outside: "#f4f1ea", inside: "#f4f1ea", rim: "#f4f1ea", handle: "#f4f1ea", print: null },
  },
  latte: {
    schema: "mug/1",
    body: { profile: round(line(0.3, 0.52)), wall: 0.035, floor: 0.06, lip: "rounded", foot: { recess: 0, ring: 1 } },
    handle: { kind: "c", path: [[0, 0.78], [0.2, 0.76], [0.26, 0.55], [0.18, 0.36], [0, 0.32]], thickness: 0.07, width: 0.09 },
    surface: { outside: "#2f4f6f", inside: "#efe9df", rim: "#2f4f6f", handle: "#2f4f6f", print: null },
  },
  bellied: {
    schema: "mug/1",
    body: {
      profile: round(Array.from({ length: 16 }, (_, i) => 0.36 + 0.14 * Math.sin((Math.PI * (i / 15) * 0.9) + 0.25) - 0.04 * (i / 15))),
      wall: 0.04, floor: 0.06, lip: "rounded", foot: { recess: 0.01, ring: 0.2 },
    },
    handle: { kind: "d", path: [[0, 0.76], [0.22, 0.76], [0.26, 0.6], [0.26, 0.42], [0.18, 0.3], [0, 0.28]], thickness: 0.075, width: 0.1 },
    surface: { outside: "#a3542c", inside: "#e8dcc8", rim: "#7a3d20", handle: "#a3542c", print: null },
  },
  espresso: {
    schema: "mug/1",
    body: { profile: round(line(0.42, 0.56)), wall: 0.07, floor: 0.1, lip: "rounded", foot: { recess: 0, ring: 1 } },
    handle: { kind: "ear", path: [[0, 0.78], [0.14, 0.74], [0.18, 0.56], [0.1, 0.42], [0, 0.4]], thickness: 0.1, width: 0.12 },
    surface: { outside: "#1e1e1e", inside: "#f5f5f0", rim: "#1e1e1e", handle: "#1e1e1e", print: null },
  },
  "enamel-camp": {
    schema: "mug/1",
    body: { profile: line(0.6, 0.6), wall: 0.012, floor: 0.02, lip: "rounded", foot: { recess: 0, ring: 1 } },
    handle: { kind: "c", path: [[0, 0.86], [0.26, 0.84], [0.32, 0.6], [0.24, 0.32], [0, 0.26]], thickness: 0.05, width: 0.09 },
    surface: { outside: "#e9ecef", inside: "#e9ecef", rim: "#1d3557", handle: "#e9ecef", print: null },
  },
  "tapered-tall": {
    schema: "mug/1",
    body: { profile: round(line(0.26, 0.4)), wall: 0.03, floor: 0.05, lip: "flat", foot: { recess: 0, ring: 1 } },
    handle: { kind: "loop", path: [[0, 0.8], [0.18, 0.82], [0.28, 0.66], [0.27, 0.46], [0.16, 0.32], [0, 0.3]], thickness: 0.06, width: 0.08 },
    surface: { outside: "#6b8f71", inside: "#f2efe6", rim: "#6b8f71", handle: "#6b8f71", print: null },
  },
  footed: {
    schema: "mug/1",
    body: {
      profile: [0.3, 0.27, 0.22, 0.24, 0.3, 0.35, 0.39, 0.42, 0.44, 0.455, 0.465, 0.475, 0.48, 0.485, 0.49, 0.5],
      wall: 0.04, floor: 0.12, lip: "rounded", foot: { recess: 0, ring: 1 },
    },
    handle: { kind: "square", path: [[0, 0.82], [0.22, 0.82], [0.24, 0.6], [0.22, 0.44], [0, 0.44]], thickness: 0.07, width: 0.09 },
    surface: { outside: "#d9c6a5", inside: "#fbf8f2", rim: "#b08d57", handle: "#d9c6a5", print: null },
  },
  beaker: {
    schema: "mug/1",
    body: { profile: round(line(0.3, 0.36)), wall: 0.03, floor: 0.05, lip: "rounded", foot: { recess: 0, ring: 1 } },
    handle: null,
    surface: { outside: "#c8b8e0", inside: "#f6f3fa", rim: "#c8b8e0", handle: "#c8b8e0", print: null },
  },
};
