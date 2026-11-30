// What is inside a keyboard, as it looks opened up: its mechanism's layers and every key's switch,
// built from the description and description/mechanisms.json (each number with its source; the few
// without one marked approximation). Three builds cover the boards:
//
//   mx-plate-pcb           a PCB with the switch matrix routed in copper (rows through a diode per
//                          key, columns through the switches' pins), MX pin pads and centre-post
//                          holes, a controller chip and USB-C port where there is room, screw holes;
//                          a steel plate cut out per switch (14.0 mm) and stabilizer housing; per key
//                          an MX switch (two-part housing in its colours, cross stem, pins and post),
//                          Cherry stabilizers with their wire; a rotary encoder for a knob
//   rubber-dome-membrane   the membrane stack: a bottom circuit sheet (rows in silver, a pad per key,
//                          the controller board on its tail), a spacer holed per key, a top sheet
//                          (columns), the dome sheet; per key a rubber dome and the key's slider
//   scissor-membrane       a steel base plate with hooks per key, the same three sheets, and per key
//                          a small dome and a scissor (two frames, crossed arms)
//
// The switch matrix, the controller's place and the screws are derived from the key layout and
// returned as data (anatomy). Everything is placed from the key's cap down, so the caps stay where
// the description puts them: the cap sits CAP_SEAT_MM above its switch (an approximation).
// Triangles carry a group label ("layer:pcb", "switch:12", "stab:12") so each is a part of its own.
//
//   const inside = internalsOf(mechanisms);   // mechanisms: description/mechanisms.json, parsed
//   inside.TRAVEL, inside.buildName(ref), inside.add(mesh, ref, keysMm, planeZ, area, outline)
//   // -> { build, layers, zero, lines, subs, anatomy }

import { CHICLET } from "../reading/describe.js";
import { cos, dist, pyRound, radians, sin } from "./python-numbers.js";
import { deck, insidePolygon, outlineDeck, prism, roundedRect, walls } from "./shapes.js";

export const CAP_SEAT_MM = 0.8;          // cap bottom above the switch housing's top (approximation)

// A table value, or the default where the table has none.
function v(o, fallback) {
  if (o !== null && typeof o === "object" && !Array.isArray(o)) return o.value != null ? o.value : fallback;
  return o != null ? o : fallback;
}

// Approximations (no source in mechanisms.json yet): a SOD-123 diode's body, a 7 mm QFN controller,
// a USB-C receptacle's outline, M2 screw holes, a membrane board's controller board.
const DIODE = [2.7, 1.6, 1.1];
const CHIP = [7.0, 7.0, 0.9];
const USB_C = [8.94, 7.35, 3.26];
const SCREW = 1.1;
const MEMBRANE_BOARD = [46.0, 20.0, 1.2];

const at = (ring, z) => ring.map(([x, y]) => [x, y, z]);
const ringOf = (cx, cy, r, n) => Array.from({ length: n }, (_, k) => {
  const a = k * 2 * Math.PI / n;
  return [cx + r * cos(a), cy + r * sin(a)];
});

// --- shapes -------------------------------------------------------------------------------------

function box(mesh, x0, y0, x1, y1, z0, z1, mat, r = 0.15) {
  const ring = roundedRect(x0, y0, x1, y1, r, 1);
  prism(mesh, at(ring, z0), at(ring, z1), mat, mat, null, mat);
}

function cylinder(mesh, cx, cy, r, z0, z1, mat, n = 10) {
  const ring = ringOf(cx, cy, r, n);
  prism(mesh, at(ring, z0), at(ring, z1), mat, mat, null, mat);
}

function disc(mesh, cx, cy, r, z, mat, n = 10) {
  for (let k = 0; k < n; k++) {
    const a = k * 2 * Math.PI / n, b = (k + 1) * 2 * Math.PI / n;
    mesh.tri([cx, cy, z], [cx + r * cos(a), cy + r * sin(a), z], [cx + r * cos(b), cy + r * sin(b), z], mat);
  }
}

// A flat sheet over area from zb(y) to zt(y), less rectangular holes: its top and bottom faces
// (cut into bands at the holes' edges), its outer edges and the holes' walls. With an outline (a
// counter-clockwise ring in area), the sheet is that polygon.
function sheet(mesh, area, holes, zb, zt, mat, outline = null) {
  holes = holes.map(([a, b, c, d]) => [Math.max(a, area[0] + 0.3), Math.max(b, area[1] + 0.3), Math.min(c, area[2] - 0.3), Math.min(d, area[3] - 0.3)])
    .filter((h) => h[0] < h[2] && h[1] < h[3]);
  const wall = ([ax, ay], [bx, by]) => mesh.quad([ax, ay, zb(ay)], [bx, by, zb(by)], [bx, by, zt(by)], [ax, ay, zt(ay)], mat);
  if (outline) {
    outlineDeck(mesh, outline, holes, zt, mat);
    outlineDeck({ tri: (a, b, c, m) => mesh.tri(a, c, b, m) }, outline, holes, zb, mat);
    walls(mesh, outline, zb, zt, mat);
  } else {
    deck(mesh, area, holes, zt, mat);
    deck({ quad: (a, b, c, d, m) => mesh.quad(a, d, c, b, m) }, area, holes, zb, mat);   // the underside, facing down
    const [x0, y0, x1, y1] = area;
    for (const [a, b] of [[[x0, y0], [x1, y0]], [[x1, y0], [x1, y1]], [[x1, y1], [x0, y1]], [[x0, y1], [x0, y0]]]) wall(a, b);
  }
  for (const [hx0, hy0, hx1, hy1] of holes) {
    for (const [a, b] of [[[hx1, hy0], [hx0, hy0]], [[hx1, hy1], [hx1, hy0]], [[hx0, hy1], [hx1, hy1]], [[hx0, hy0], [hx0, hy1]]]) wall(a, b);
  }
}

// A PCB-style trace from a to b (mm): straight, then 45 degrees across, then straight.
const STEEP = 1.0;   // mm a membrane trace may rise at one height
function route([x1, y1], [x2, y2], z) {
  const dx = x2 - x1, dy = y2 - y1;
  const run = Math.min(Math.abs(dx), Math.abs(dy) * 0.8);
  const sx = dx ? Math.sign(dx) : 0, sy = dy ? Math.sign(dy) : 0;
  const p = [[x1, y1]];
  if (Math.abs(dx) > 1e-6) {
    const mid = y1 + dy / 2;
    p.push([x1, mid - sy * run / 2], [x1 + sx * run, mid + sy * run / 2]);
    if (Math.abs(Math.abs(dx) - run) > 1e-6) p.push([x2, mid + sy * run / 2]);
  }
  p.push([x2, y2]);
  return p.slice(1).map((b, i) => [[p[i][0], p[i][1], z], [b[0], b[1], z]]);
}

// --- layout -------------------------------------------------------------------------------------

// The switch matrix: a row per line of keys (by their centre's height), a column per key width
// along each row. Maps, in the Python dicts' order.
function matrix(keysMm) {
  const centres = new Map(keysMm.map(([i, , x0, y0, x1, y1]) => [i, [(x0 + x1) / 2, (y0 + y1) / 2]]));
  const ys = [...new Set([...centres.values()].map(([, y]) => pyRound(y / 4.0)))].sort((a, b) => b - a);
  const rows = new Map(), cols = new Map(), where = new Map();
  for (const [i, [x, y]] of centres) {
    const r = ys.indexOf(pyRound(y / 4.0));
    const c = Math.floor(x / 19.05);
    where.set(i, [r, c]);
    if (!rows.has(r)) rows.set(r, []);
    rows.get(r).push(i);
    if (!cols.has(c)) cols.set(c, []);
    cols.get(c).push(i);
  }
  return { where, rows, cols, centres };
}

// Places (centre x, y) in area where a size (w, d) rectangle, with 1 mm round it, misses every
// blocked rectangle (and, with an outline, lies inside it); ordered back first, then nearest the middle.
// With an outline (a body drawn as a polygon, whose case may have no border round its keys), every
// cap's whole footprint and 1 mm round it: a free spot must lie under the closed deck, not under a
// long key's hole beside its middle (a space bar's ends). Without one: nothing more (as before).
const underCaps = (keysMm, outline) => (outline ? keysMm.map(([, , x0, y0, x1, y1]) => [x0 - 1, y0 - 1, x1 + 1, y1 + 1]) : []);

function freeSpots(area, blocked, size, step = 2.0, outline = null) {
  const [x0, y0, x1, y1] = area;
  const w = size[0] / 2 + 1, d = size[1] / 2 + 1;
  const out = [];
  const inside = (x, y) => !outline || [[-w, -d], [w, -d], [w, d], [-w, d]].every(([sx, sy]) => insidePolygon(outline, x + sx, y + sy));
  for (let y = y1 - d; y >= y0 + d; y -= step) {
    for (let x = x0 + w; x <= x1 - w; x += step) {
      if (!blocked.some(([bx0, by0, bx1, by1]) => bx0 < x + w && x - w < bx1 && by0 < y + d && y - d < by1) && inside(x, y)) out.push([x, y]);
    }
  }
  const mid = (x0 + x1) / 2;
  return out.map((p, n) => [-pyRound(p[1] / 10), Math.abs(p[0] - mid), n, p])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]).map((e) => e[3]);
}

export function internalsOf(MECH) {
  const MX = MECH.mechanisms["cherry-mx"].switch;
  const MX_TOP = v(MX.housing.topOutlineMm.w, 15.6);
  const MX_HEIGHT = v(MX.housing.heightMm, 11.6);
  const MX_BELOW = v(MX.housing.belowPlateMm, 5.0);
  const BUILDS = MECH.defaults.builds;
  const PLATE_T = v(BUILDS["mx-plate-pcb"].plate.thicknessMm, 1.524);
  const PCB_T = v(BUILDS["mx-plate-pcb"].pcb.thicknessMm, 1.524);
  const SPACING = {};
  for (const [k, o] of Object.entries(MECH.stabilizers.spacingMm)) if (k !== "about") SPACING[k] = v(o, null);
  const TRAVEL = {
    "mx-plate-pcb": v(MX.travel.totalMm, 4.0),
    "rubber-dome-membrane": v(MECH.mechanisms["rubber-dome-membrane"].switch.travel.logitechMk270TotalMm, 3.66),
    "scissor-membrane": v(MECH.mechanisms.scissor.switch.travel.cherryKc6000SlimTotalMm, 2.0),
  };
  const LAYERS = MECH.mechanisms["rubber-dome-membrane"].layers;
  const SHEET = v(LAYERS.circuitSheetMm, 0.06);
  const SPACER = v(LAYERS.spacerMm, 0.09);
  const WIRE = v(MECH.stabilizers.wire.diameterMm, 1.6);
  const HOLES = MX.pcb.holes;
  const PIN1 = v(HOLES.switchPin1, [-3.81, -2.54]);           // KiCad frame: y down = toward the typist
  const PIN2 = v(HOLES.switchPin2, [2.54, -5.08]);
  const POST = v(HOLES.centrePost, [0, 0, 3.9878])[2];
  const CUT = v(MX.plate.cutoutMm.w, 14.0);
  const PLATE_CUT = MECH.stabilizers.types["cherry-plate-mount"].plateCutout;
  const STAB_CUT = [v(PLATE_CUT.housingWidthMm, 6.65), v(PLATE_CUT.housingHeightMm, 12.3)];
  const PIN_LENGTH = v(MX.housing.pinLengthBelowHousingMm, 3.3);

  // Which build: the description's (internals.resolution.build, or its mechanism's fallback
  // build), else the default chain's form step by the keyboard's height (chiclet: scissor; else MX).
  function buildName(ref) {
    const own = ref.keyboard.internals || {};
    if (Object.hasOwn(BUILDS, own.resolution?.build ?? "")) return own.resolution.build;
    const mech = (Object.hasOwn(MECH.mechanisms, own.mechanism ?? "") && MECH.mechanisms[own.mechanism]) || {};
    if (Object.hasOwn(BUILDS, mech.fallbackBuild ?? "")) return mech.fallbackBuild;
    return ref.keyboard.form?.height === "chiclet" ? "scissor-membrane" : "mx-plate-pcb";
  }

  // The build's top above its zero, and its layers as [label, bottom, top] above zero, bottom first.
  function stack(build) {
    if (build === "mx-plate-pcb") return [MX_HEIGHT, [["layer:pcb", -PCB_T, 0.0], ["layer:plate", MX_BELOW - PLATE_T, MX_BELOW]]];
    const a = SHEET, b = SHEET + SPACER, c = 2 * SHEET + SPACER;
    if (build === "rubber-dome-membrane") {
      return [5.2, [["layer:membrane-bottom", 0.0, a], ["layer:spacer", a, b], ["layer:membrane-top", b, c], ["layer:domeweb", c, c + 0.5]]];
    }
    return [2.2, [["layer:backplate", -0.5, 0.0], ["layer:membrane-bottom", 0.0, a], ["layer:spacer", a, b], ["layer:membrane-top", b, c]]];
  }

  function stabSpan(x0, y0, x1, y1) {
    const width = pyRound((x1 - x0) / 19.05 * 4) / 4;
    const tall = (y1 - y0) > (x1 - x0) * 1.4;
    return [SPACING[String(width)] || ((width >= 2 || tall) ? SPACING["2"] : null), tall];
  }

  // Add the internals to mesh. keysMm: [[index, key, x0, y0, x1, y1, state]]; planeZ(y): the cap
  // base's height at y (mm); area: the key area's bbox [x0, y0, x1, y1]; outline: the body's own
  // outline inside its walls (a counter-clockwise ring, mm, within area), which the layers then fill.
  function add(mesh, ref, keysMm, planeZ, area, outline = null) {
    const kb = ref.keyboard;
    const build = buildName(ref);
    const [top, layers] = stack(build);
    const zero = (y) => planeZ(y) - CAP_SEAT_MM - top;
    const present = keysMm.filter((k) => k[6] !== "switch-missing" && k[6] !== "empty");
    const m = matrix(keysMm.filter((k) => k[6] !== "empty"));
    const lines = new Map();
    const line = (group, mat, segs) => {
      if (!lines.has(group)) lines.set(group, []);
      lines.get(group).push([mat, segs]);
    };
    const own = kb.internals || {};
    const sw = kb.switches || {};
    const colours = { housingBottom: sw.housingBottomColour || "#1c1d20", housingTop: sw.housingTopColour || "#232428", stem: sw.stemColour || "#c42630" };
    const paint = (c) => `int:#${c.replace(/^#+/, "").toLowerCase()}`;
    const of = {};
    for (const i of [...m.where.keys()].sort((a, b) => a - b)) of[String(i)] = m.where.get(i);
    const anatomy = { build, matrix: { rows: m.rows.size, cols: m.cols.size, of } };
    const subs = [];
    const ctx = { mesh, present, zero, area, outline, layers, line, colours, paint, own, anatomy, subs,
      followSlope: kb.keycaps?.profileGeometry?.note === CHICLET.note, ...m };   // a reading's flat caps on a whole keyboard's case
    if (build === "mx-plate-pcb") mx(ctx);
    else membrane(ctx, build);
    mesh.group = "case";
    return { build, layers, zero, lines, subs, anatomy };
  }

  function mx({ mesh, present, zero, area, outline, rows, cols, centres, line, colours, paint, own, anatomy, subs }) {
    const pcbMat = own.pcb?.colour ? paint(own.pcb.colour) : "int:pcb";
    const plateMat = own.plate?.colour ? paint(own.plate.colour) : "int:plate";
    // The PCB, its pads, holes, diodes and the matrix in copper.
    mesh.group = "layer:pcb";
    if (outline) sheet(mesh, area, [], (y) => zero(y) + -PCB_T, (y) => zero(y) + 0.0, pcbMat, outline);
    else {
      const ring = roundedRect(...area, 1.5, 2);
      prism(mesh, ring.map(([x, y]) => [x, y, zero(y) + -PCB_T]), ring.map(([x, y]) => [x, y, zero(y) + 0.0]), pcbMat, pcbMat, null, pcbMat);
    }
    const pins = new Map();
    const rowOf = new Map();
    for (const [r, members] of rows) for (const i of members) rowOf.set(i, r);
    for (const [i] of present) {
      const [cx, cy] = centres.get(i);
      const z = zero(cy) + 0.02;
      mesh.group = `layer:pcb:row:${rowOf.get(i)}`;          // a row's pads and diodes, placed together
      const p1 = [cx + PIN1[0], cy - PIN1[1]], p2 = [cx + PIN2[0], cy - PIN2[1]];   // KiCad y down -> our y back
      pins.set(i, [p1, p2]);
      for (const [px, py] of [p1, p2]) {
        disc(mesh, px, py, 1.125, z, "int:copper", 10);
        disc(mesh, px, py, 0.74, z + 0.01, "int:hole", 8);
      }
      disc(mesh, cx, cy, POST / 2, z + 0.01, "int:hole", 12);
      const dx = cx, dy = cy - 5.6;                          // the row's diode, south of the post
      box(mesh, dx - DIODE[0] / 2, dy - DIODE[1] / 2, dx + DIODE[0] / 2, dy + DIODE[1] / 2, z, z + DIODE[2], "int:chip");
      for (const sx of [-1, 1]) box(mesh, dx + sx * DIODE[0] / 2 - 0.35, dy - 0.6, dx + sx * DIODE[0] / 2 + 0.35, dy + 0.6, z, z + 0.5, "int:solder", 0.05);
      line(`layer:pcb:row:${rowOf.get(i)}`, "line:copper", route(p2, [p2[0], dy], z + 0.02).concat(route([p2[0], dy], [dx + DIODE[0] / 2, dy], z + 0.02)));
    }
    mesh.group = "layer:pcb";
    for (const members of rows.values()) {                   // each row through its diodes
      const ms = members.filter((i) => pins.has(i)).map((i) => [centres.get(i)[0], centres.get(i)[1] - 5.6]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      for (let n = 0; n + 1 < ms.length; n++) {
        const [a, b] = [ms[n], ms[n + 1]];
        line("layer:pcb:traces", "line:copper", route([a[0] - DIODE[0] / 2, a[1]], [b[0] - DIODE[0] / 2, b[1]], zero(a[1]) + 0.05));
      }
    }
    for (const members of cols.values()) {                   // each column through its switches' first pins
      const ms = members.filter((i) => pins.has(i)).map((i, n) => [pins.get(i)[0], n])
        .sort((a, b) => b[0][1] - a[0][1] || a[1] - b[1]).map(([p]) => p);
      for (let n = 0; n + 1 < ms.length; n++) line("layer:pcb:traces", "line:copper", route(ms[n], ms[n + 1], zero(ms[n][1]) + 0.05));
    }
    // The controller and its USB-C port in the free space nearest the back, screw holes in the rest.
    const blocked = present.map(([i]) => {
      const [x, y] = centres.get(i);
      return [x - CUT / 2 - 0.5, y - CUT / 2 - 0.5, x + CUT / 2 + 0.5, y + CUT / 2 + 0.5];
    }).concat(underCaps(present, outline));
    const spots = freeSpots(area, blocked, CHIP.slice(0, 2), 2.0, outline);
    let mx_, my_, side, zc;
    if (spots.length) {
      [mx_, my_] = spots[0];
      side = "top";
      zc = zero(my_) + 0.02;
    } else {
      mx_ = (area[0] + area[2]) / 2;
      my_ = (area[1] + area[3]) / 2;
      side = "bottom";
      zc = zero(my_) - PCB_T - CHIP[2] - 0.02;
    }
    mesh.group = "layer:pcb:controller";                    // the chip and its port, placed last
    box(mesh, mx_ - CHIP[0] / 2, my_ - CHIP[1] / 2, mx_ + CHIP[0] / 2, my_ + CHIP[1] / 2, zc, zc + CHIP[2], "int:chip", 0.3);
    for (let k = 0; k < 7; k++) {                            // its pins, round the edge
      const t = -CHIP[0] / 2 + 0.6 + k * (CHIP[0] - 1.2) / 6;
      for (const [px, py] of [[mx_ + t, my_ - CHIP[1] / 2 - 0.4], [mx_ + t, my_ + CHIP[1] / 2 + 0.4], [mx_ - CHIP[0] / 2 - 0.4, my_ + t], [mx_ + CHIP[0] / 2 + 0.4, my_ + t]]) {
        box(mesh, px - 0.15, py - 0.15, px + 0.15, py + 0.15, zc, zc + 0.15, "int:solder", 0.02);
      }
    }
    const ux = Math.min(Math.max(mx_, area[0] + USB_C[0]), area[2] - USB_C[0]);
    let uy = area[3] - USB_C[1] / 2 + 1.0;
    if (outline) {                                           // at the outline's back edge over it
      const backs = outline.flatMap((p, k) => {
        const q = outline[(k + 1) % outline.length];
        return (p[0] - ux) * (q[0] - ux) <= 0 && p[0] !== q[0] ? [p[1] + (q[1] - p[1]) * (ux - p[0]) / (q[0] - p[0])] : [];
      });
      const above = backs.filter((y) => y >= my_);         // the nearest edge behind the chip
      if (above.length) uy = Math.min(...above) - USB_C[1] / 2 + 1.0;
    }
    const zu = zero(uy) + (side === "top" ? 0.02 : -PCB_T - USB_C[2] - 0.02);
    box(mesh, ux - USB_C[0] / 2, uy - USB_C[1] / 2, ux + USB_C[0] / 2, uy + USB_C[1] / 2, zu, zu + USB_C[2], "int:usb", 0.8);
    for (let k = 0; k < 4; k++) {                            // its lines to the chip
      const off = (k - 1.5) * 0.8;
      line("layer:pcb:controller", "line:copper", route([ux + off, uy - USB_C[1] / 2], [mx_ + off, my_ + CHIP[1] / 2 + 0.6], zero(uy) + 0.05));
    }
    mesh.group = "layer:pcb";
    const screws = freeSpots(area, blocked.concat([[mx_ - 6, my_ - 6, mx_ + 6, my_ + 6]]), [2 * SCREW + 2, 2 * SCREW + 2], 6.0, outline);
    const picked = [];
    for (const p of screws) {
      if (picked.every((q) => dist(p, q) > 60)) picked.push(p);
      if (picked.length === 6) break;
    }
    for (const [sx, sy] of picked) {
      disc(mesh, sx, sy, SCREW + 0.8, zero(sy) + 0.02, "int:copper", 12);
      disc(mesh, sx, sy, SCREW, zero(sy) + 0.03, "int:hole", 12);
    }
    anatomy.controller = { atMm: [pyRound(mx_, 2), pyRound(my_, 2)], side, package: "qfn-7mm (approximation)" };
    // The PCB's parts placed one after the other: the traces, a row of pads and diodes at a time
    // (back row first), then the controller.
    subs.push({ label: "layer:pcb:traces", parent: "layer:pcb", kind: "traces" },
      ...[...rows.keys()].sort((a, b) => a - b).map((r) => ({ label: `layer:pcb:row:${r}`, parent: "layer:pcb", kind: "row", row: r })),
      { label: "layer:pcb:controller", parent: "layer:pcb", kind: "controller" });
    anatomy.connector = { type: "usb-c", atMm: [pyRound(ux, 2), pyRound(uy, 2)] };
    anatomy.screws = picked.map(([x, y]) => [pyRound(x, 2), pyRound(y, 2)]);
    // The plate, cut out for every switch and stabilizer housing.
    mesh.group = "layer:plate";
    let cuts = [];
    const stabs = new Map();
    for (const [i, , x0, y0, x1, y1] of present) {
      const [cx, cy] = centres.get(i);
      cuts.push([cx - CUT / 2, cy - CUT / 2, cx + CUT / 2, cy + CUT / 2]);
      const [span, tall] = stabSpan(x0, y0, x1, y1);
      if (span) {
        stabs.set(i, [span, tall]);
        for (const s of [-span, span]) {
          const [w, d] = !tall ? STAB_CUT : [STAB_CUT[1], STAB_CUT[0]];
          const [sx, sy] = !tall ? [cx + s, cy] : [cx, cy + s];
          cuts.push([sx - w / 2, sy - d / 2, sx + w / 2, sy + d / 2]);
        }
      }
    }
    cuts = cuts.map(([a, b, c, d]) => [Math.max(a, area[0] + 0.5), Math.max(b, area[1] + 0.5), Math.min(c, area[2] - 0.5), Math.min(d, area[3] - 0.5)]);
    sheet(mesh, area, cuts, (y) => zero(y) + MX_BELOW - PLATE_T, (y) => zero(y) + MX_BELOW, plateMat, outline);
    // The switches and stabilizers.
    for (const [i, key] of present) {
      const [cx, cy] = centres.get(i);
      const z = zero(cy);
      mesh.group = `switch:${i}`;
      if (key.kind === "encoder") {                          // a rotary encoder (EC11-like): body on the PCB, bushing, shaft
        box(mesh, cx - 6.2, cy - 6.6, cx + 6.2, cy + 6.6, z, z + MX_BELOW - PLATE_T, "int:housing", 0.4);
        cylinder(mesh, cx, cy, 3.5, z + MX_BELOW - PLATE_T, z + MX_HEIGHT, "int:usb", 16);
        cylinder(mesh, cx, cy, 3.0, z + MX_HEIGHT, z + MX_HEIGHT + 3.6, "int:usb", 16);
        continue;
      }
      const h = CUT / 2;
      box(mesh, cx - h, cy - h, cx + h, cy + h, z, z + MX_BELOW - PLATE_T, paint(colours.housingBottom), 0.6);
      const lo = roundedRect(cx - MX_TOP / 2, cy - MX_TOP / 2, cx + MX_TOP / 2, cy + MX_TOP / 2, 0.8, 1);
      const hi = roundedRect(cx - 6.4, cy - 6.4, cx + 6.4, cy + 6.4, 1.2, 1);
      const topMat = paint(colours.housingTop);
      prism(mesh, at(lo, z + MX_BELOW), at(hi, z + MX_HEIGHT), topMat, topMat, null, topMat);
      box(mesh, cx - 2.6, cy + 4.2, cx + 2.6, cy + 6.0, z + MX_HEIGHT, z + MX_HEIGHT + 0.05, "int:hole", 0.3);   // the light window
      for (const [w, d] of [[4.0, 1.31], [1.31, 4.0]]) {     // the cross stem, 3.6 mm proud
        box(mesh, cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2, z + MX_HEIGHT, z + MX_HEIGHT + 3.6, paint(colours.stem), 0.1);
      }
      for (const [px, py] of pins.get(i) ?? []) box(mesh, px - 0.3, py - 0.75, px + 0.3, py + 0.75, z - PIN_LENGTH, z, "int:pin", 0.05);
      cylinder(mesh, cx, cy, POST / 2 - 0.1, z - 3.0, z, paint(colours.housingBottom), 12);
      if (stabs.has(i)) {
        const [span, tall] = stabs.get(i);
        mesh.group = `stab:${i}`;
        const [w, d] = !tall ? STAB_CUT : [STAB_CUT[1], STAB_CUT[0]];
        const ends = [];
        for (const s of [-span, span]) {
          const [sx, sy] = !tall ? [cx + s, cy] : [cx, cy + s];
          box(mesh, sx - w / 2 + 0.2, sy - d / 2 + 0.2, sx + w / 2 - 0.2, sy + d / 2 - 0.2, z + MX_BELOW - 2.6, z + MX_HEIGHT - 1.0, "int:stab", 0.5);
          box(mesh, sx - 1.2, sy - 1.2, sx + 1.2, sy + 1.2, z + MX_HEIGHT - 1.0, z + MX_HEIGHT + 2.6, "int:stab", 0.2);
          ends.push([sx, sy]);
        }
        const r = WIRE / 2;
        const zw = z + MX_BELOW + 0.6;
        if (!tall) {                                         // the wire: a bar along the back, its ends bent into the housings
          const [[ax], [bx]] = ends;
          box(mesh, ax, cy + 5.6 - r, bx, cy + 5.6 + r, zw, zw + WIRE, "int:wire", r);
          for (const ex of [ax, bx]) box(mesh, ex - r, cy - 1.0, ex + r, cy + 5.6 + r, zw, zw + WIRE, "int:wire", r);
        } else {
          const [[, ay], [, by]] = ends;
          box(mesh, cx + 5.6 - r, ay, cx + 5.6 + r, by, zw, zw + WIRE, "int:wire", r);
          for (const ey of [ay, by]) box(mesh, cx - 1.0, ey - r, cx + 5.6 + r, ey + r, zw, zw + WIRE, "int:wire", r);
        }
      }
    }
  }

  function membrane({ mesh, present, zero, area, outline, layers, rows, cols, centres, line, anatomy, followSlope }, build) {
    const spanOf = new Map(layers.map(([label, b, t]) => [label, [b, t]]));
    // The steel base plate (scissor boards), with a pair of hooks per key for its scissor.
    if (spanOf.has("layer:backplate")) {
      const [b, t] = spanOf.get("layer:backplate");
      mesh.group = "layer:backplate";
      if (outline) sheet(mesh, area, [], (y) => zero(y) + b, (y) => zero(y) + t, "int:backplate", outline);
      else {
        const ring = roundedRect(...area, 1.0, 2);
        prism(mesh, ring.map(([x, y]) => [x, y, zero(y) + b]), ring.map(([x, y]) => [x, y, zero(y) + t]), "int:backplate", "int:backplate", null, "int:backplate");
      }
      for (const [i, , kx0, ky0, kx1, ky1] of present) {
        const [cx, cy] = centres.get(i);
        // Kept under the cap: half-height keys pull their hooks in.
        const hx = Math.min(5.2, (kx1 - kx0) / 2 - 1.5), hy = Math.min(4.6, (ky1 - ky0) / 2 - 0.6);
        for (const sx of [-hx, hx]) box(mesh, cx + sx - 0.6, cy - hy, cx + sx + 0.6, cy - hy + 1.2, zero(cy) + t, zero(cy) + t + 1.2, "int:backplate", 0.1);
      }
    }
    // The three membrane sheets: rows printed on the bottom one, columns on the top one, a contact
    // pad per key on both, the spacer holed between them.
    for (const [label, mat] of [["layer:membrane-bottom", "int:pet"], ["layer:spacer", "int:spacer"], ["layer:membrane-top", "int:pet"]]) {
      const [b, t] = spanOf.get(label);
      mesh.group = label;
      const holes = label === "layer:spacer" ? present.map(([i]) => {
        const [x, y] = centres.get(i);
        return [x - 4.5, y - 4.5, x + 4.5, y + 4.5];
      }) : [];
      sheet(mesh, area, holes, (y) => zero(y) + b, (y) => zero(y) + t, mat, outline);
      if (label === "layer:spacer") continue;
      for (const [i] of present) {
        const [cx, cy] = centres.get(i);
        disc(mesh, cx, cy, 3.6, zero(cy) + t + 0.01, "int:silver", 12);
      }
      const bottom = label === "layer:membrane-bottom";
      for (const members of (bottom ? rows : cols).values()) {
        const ms = members.map((i, n) => [centres.get(i), n])
          .sort((p, q) => (bottom ? p[0][0] - q[0][0] : q[0][1] - p[0][1]) || p[1] - q[1]).map(([c]) => c);
        // A long one on a sloping stack follows the slope: at one height it came up through flat caps.
        const along = (p, q) => (!followSlope || Math.abs(zero(p[1]) - zero(q[1])) < STEEP ? route(p, q, zero(p[1]) + t + 0.02)
          : route(p, q, 0).map((seg) => seg.map(([x, y]) => [x, y, zero(y) + t + 0.02])));
        for (let n = 0; n + 1 < ms.length; n++) line(label, "line:silver", along(ms[n], ms[n + 1]));
      }
    }
    // The dome sheet (rubber dome boards): one silicone sheet the domes are moulded in.
    if (spanOf.has("layer:domeweb")) {
      const [b, t] = spanOf.get("layer:domeweb");
      mesh.group = "layer:domeweb";
      sheet(mesh, area, [], (y) => zero(y) + b, (y) => zero(y) + t, "int:dome", outline);
    }
    // The controller board on the bottom sheet's tail, where there is room (else under the sheets).
    const [b, t] = spanOf.get("layer:membrane-bottom");
    mesh.group = "layer:membrane-bottom";
    const blocked = present.map(([i]) => {
      const [x, y] = centres.get(i);
      return [x - 9, y - 9, x + 9, y + 9];
    }).concat(underCaps(present, outline));
    // (A scissor board's deck sits right on the sheets: its controller board goes under them, out of
    // sight through the gaps round the low caps.)
    const spots = build === "scissor-membrane" ? [] : freeSpots(area, blocked, MEMBRANE_BOARD.slice(0, 2), 2.0, outline);
    // With no free spot it goes under the sheets: in the back corner, or (a polygon outline, where that
    // corner may lie outside the case) under the middle of the keys.
    const keysMid = () => {
      const cs = present.map(([i]) => centres.get(i));
      return [cs.reduce((s, c) => s + c[0], 0) / cs.length, cs.reduce((s, c) => s + c[1], 0) / cs.length];
    };
    const [bx, by] = spots.length ? spots[0]
      : outline && present.length ? keysMid()
      : [area[2] - MEMBRANE_BOARD[0] / 2 - 2, area[3] - MEMBRANE_BOARD[1] / 2 - 2];
    const side = spots.length ? "top" : "bottom";
    const W2 = MEMBRANE_BOARD[0] / 2, D2 = MEMBRANE_BOARD[1] / 2;
    // Under the sheets it hangs below a backplate too, from the sloping stack's lowest point over it.
    const under = spanOf.get("layer:backplate")?.[0] ?? b;
    const low = build === "scissor-membrane" ? Math.min(zero(by - D2), zero(by + D2)) : zero(by);
    const zb = spots.length ? zero(by) + (t + 0.02) : low + (under - MEMBRANE_BOARD[2] - 0.02);
    box(mesh, bx - W2, by - D2, bx + W2, by + D2, zb, zb + MEMBRANE_BOARD[2], "int:pcb", 0.8);
    // Its parts on the face away from the sheets (below a board under them, so none pokes through).
    const face = (h) => (spots.length || build !== "scissor-membrane" ? [zb + MEMBRANE_BOARD[2], zb + MEMBRANE_BOARD[2] + h] : [zb - h, zb]);
    box(mesh, bx - 4, by - 4, bx + 4, by + 4, ...face(0.8), "int:chip", 0.3);
    for (let k = 0; k < 3; k++) {                            // its three lock lights
      const lx = bx + W2 - 6 - k * 6;
      box(mesh, lx - 1, by + D2 - 4, lx + 1, by + D2 - 2, ...face(0.8), "int:led", 0.2);
    }
    for (let k = 0; k < 8; k++) {                            // the sheet's traces running onto it
      const off = (k - 3.5) * 1.6;
      line("layer:membrane-bottom", "line:silver", route([bx + off, by - D2], [bx + off * 2, by - D2 - 14], zero(by) + t + 0.02));
    }
    anatomy.controller = { atMm: [pyRound(bx, 2), pyRound(by, 2)], side, package: "membrane controller board (approximation)" };
    // Per key: a rubber dome (and the key's slider) or a scissor's small dome and two frames.
    for (const [i, , kx0, ky0, kx1, ky1] of present) {
      const [cx, cy] = centres.get(i);
      const z = zero(cy);
      // a scissor no wider or deeper than its cap less 1.5 mm a side (half-height keys: Apple's F-row, arrows)
      const fit = (half, span) => Math.min(half, Math.max(1.2, span / 2 - 1.5));
      mesh.group = `switch:${i}`;
      if (build === "rubber-dome-membrane") {
        const c = spanOf.get("layer:domeweb")[1];
        const angles = Array.from({ length: 16 }, (_, k) => k * Math.PI / 8);
        prism(mesh, at(angles.map((a) => [cx + 6.0 * cos(a), cy + 6.0 * sin(a)]), z + c),
          at(angles.map((a) => [cx + 3.6 * cos(a), cy + 3.6 * sin(a)]), z + 4.2), "int:dome", "int:dome", null);
        box(mesh, cx - 2.8, cy - 2.8, cx + 2.8, cy + 2.8, z + 4.2, z + 5.2, "int:housing", 0.5);
      } else {
        const c = spanOf.get("layer:membrane-top")[1];
        const angles = Array.from({ length: 12 }, (_, k) => k * Math.PI / 6);
        prism(mesh, at(angles.map((a) => [cx + 3.2 * cos(a), cy + 3.2 * sin(a)]), z + c),
          at(angles.map((a) => [cx + 1.8 * cos(a), cy + 1.8 * sin(a)]), z + 1.4), "int:dome", "int:dome", null);
        for (const [w0, d0, z0, z1] of [[6.2, 4.8, 0.3, 1.0], [4.6, 3.4, 1.1, 1.8]]) {   // outer and inner frame
          const hw = fit(w0, kx1 - kx0), hd = fit(d0, ky1 - ky0);
          for (const [bx0, by0, bx1, by1] of [[cx - hw, cy - hd, cx + hw, cy - hd + 0.9], [cx - hw, cy + hd - 0.9, cx + hw, cy + hd],
            [cx - hw, cy - hd, cx - hw + 0.9, cy + hd], [cx + hw - 0.9, cy - hd, cx + hw, cy + hd]]) box(mesh, bx0, by0, bx1, by1, z + z0, z + z1, "int:scissor", 0.1);
        }
        for (const ang of [32, -32]) {                       // the crossed arms
          const a = radians(ang);
          const hw = Math.min(6.0, fit(4.8, ky1 - ky0) / Math.sin(radians(32))), hd = 0.6;
          const ring = [[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]].map(([px, py]) => [cx + px * cos(a) - py * sin(a), cy + px * sin(a) + py * cos(a)]);
          prism(mesh, at(ring, z + 0.6), at(ring, z + 1.6), "int:scissor", "int:scissor", null, "int:scissor");
        }
      }
    }
  }

  return { TRAVEL, buildName, stack, add };
}
