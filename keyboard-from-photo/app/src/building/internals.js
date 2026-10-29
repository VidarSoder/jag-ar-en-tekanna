// What is inside a keyboard: its mechanism's layers and every key's switch, built from
// description/mechanisms.json. The twin of eval/references/building/internals.py (the reference,
// which says what each build is made of and where its numbers come from). Three builds:
// mx-plate-pcb, rubber-dome-membrane and scissor-membrane.
//
//   const inside = internalsOf(mechanisms);   // mechanisms: description/mechanisms.json, parsed
//   inside.TRAVEL, inside.buildName(ref), inside.add(mesh, ref, keysMm, planeZ, area)
//
// Everything is placed from the key's cap down; the cap sits CAP_SEAT_MM above its switch.

import { cos, pyRound, sin } from "./python-numbers.js";
import { prism, roundedRect } from "./shapes.js";

export const CAP_SEAT_MM = 0.8;          // cap bottom above the switch housing's top (approximation)

// A table value, or the default where the table has none.
function v(o, fallback) {
  if (o !== null && typeof o === "object") return o.value != null ? o.value : fallback;
  return o != null ? o : fallback;
}

const LAYER_MATERIAL = { "layer:pcb": "int:pcb", "layer:plate": "int:plate", "layer:membrane": "int:membrane",
  "layer:domeweb": "int:dome", "layer:backplate": "int:backplate" };

const circle = (cx, cy, r, n) => Array.from({ length: n }, (_, k) => {
  const a = k * Math.PI / (n / 2);
  return [cx + r * cos(a), cy + r * sin(a)];
});
const at = (ring, z) => ring.map(([x, y]) => [x, y, z]);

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

  // How far a key goes down when pressed, per build (mm), from mechanisms.json.
  const TRAVEL = {
    "mx-plate-pcb": v(MX.travel.totalMm, 4.0),
    "rubber-dome-membrane": v(MECH.mechanisms["rubber-dome-membrane"].switch.travel.logitechMk270TotalMm, 3.66),
    "scissor-membrane": v(MECH.mechanisms.scissor.switch.travel.cherryKc6000SlimTotalMm, 2.0),
  };

  // Which build: the description's (internals.resolution.build, or its mechanism's fallback
  // build), else the default chain's form step by the keyboard's height (chiclet: scissor; else MX).
  function buildName(ref) {
    const own = ref.keyboard.internals || {};
    if (Object.hasOwn(BUILDS, own.resolution?.build ?? "")) return own.resolution.build;
    const mech = (Object.hasOwn(MECH.mechanisms, own.mechanism ?? "") && MECH.mechanisms[own.mechanism]) || {};
    if (Object.hasOwn(BUILDS, mech.fallbackBuild ?? "")) return mech.fallbackBuild;
    return ref.keyboard.form?.height === "chiclet" ? "scissor-membrane" : "mx-plate-pcb";
  }

  // The build's top above its zero, and its layers as [label, bottom, top] above zero.
  function stack(build) {
    if (build === "mx-plate-pcb") return [MX_HEIGHT, [["layer:pcb", -PCB_T, 0.0], ["layer:plate", MX_BELOW - PLATE_T, MX_BELOW]]];
    if (build === "rubber-dome-membrane") return [5.2, [["layer:membrane", 0.0, 0.21], ["layer:domeweb", 0.21, 0.71]]];
    return [2.2, [["layer:backplate", -0.5, 0.0], ["layer:membrane", 0.0, 0.21]]];
  }

  // Add the internals to mesh. keysMm: [[index, key, x0, y0, x1, y1, state]]; planeZ(y): the cap
  // base's height at y (mm); area: the key area's bbox [x0, y0, x1, y1]. Returns the build's
  // name, its layers and its zero (a function of y).
  function add(mesh, ref, keysMm, planeZ, area) {
    const build = buildName(ref);
    const [top, layers] = stack(build);
    const zero = (y) => planeZ(y) - CAP_SEAT_MM - top;
    const [x0, y0, x1, y1] = area;
    for (const [label, b, t] of layers) {
      mesh.group = label;
      const mat = LAYER_MATERIAL[label];
      const ring = roundedRect(x0, y0, x1, y1, 1.5, 2);
      prism(mesh, ring.map(([x, y]) => [x, y, zero(y) + b]), ring.map(([x, y]) => [x, y, zero(y) + t]), mat, mat, null, mat);
    }
    for (const [i, , kx0, ky0, kx1, ky1, state] of keysMm) {
      if (state === "switch-missing" || state === "empty") continue;
      const cx = (kx0 + kx1) / 2, cy = (ky0 + ky1) / 2;
      const z = zero(cy);
      mesh.group = `switch:${i}`;
      if (build === "mx-plate-pcb") {
        const h = MX_TOP / 2;
        const below = roundedRect(cx - 7.0, cy - 7.0, cx + 7.0, cy + 7.0, 0.6, 1);
        prism(mesh, at(below, z), at(below, z + MX_BELOW - PLATE_T), "int:housing", "int:housing", null, "int:housing");
        const lo = roundedRect(cx - h, cy - h, cx + h, cy + h, 0.8, 1);
        const hi = roundedRect(cx - 6.4, cy - 6.4, cx + 6.4, cy + 6.4, 1.2, 1);
        prism(mesh, at(lo, z + MX_BELOW), at(hi, z + MX_HEIGHT), "int:housing", "int:housing", null, "int:housing");
        for (const [w, d] of [[4.0, 1.31], [1.31, 4.0]]) {         // the cross stem, 3.6 mm proud
          const r = roundedRect(cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2, 0.1, 1);
          prism(mesh, at(r, z + MX_HEIGHT), at(r, z + MX_HEIGHT + 3.6), "int:stem", "int:stem", null);
        }
        const width = pyRound((kx1 - kx0) / 19.05 * 4) / 4;
        const tall = (ky1 - ky0) > (kx1 - kx0) * 1.4;
        const span = SPACING[String(width)] || ((width >= 2 || tall) ? SPACING["2"] : null);
        if (span) {
          mesh.group = `stab:${i}`;
          for (const s of [-span, span]) {
            const [sx, sy] = !tall ? [cx + s, cy] : [cx, cy + s];
            const r = !tall ? roundedRect(sx - 3.3, sy - 6.1, sx + 3.3, sy + 6.1, 0.6, 1)
              : roundedRect(sx - 6.1, sy - 3.3, sx + 6.1, sy + 3.3, 0.6, 1);
            prism(mesh, at(r, z + MX_BELOW), at(r, z + MX_HEIGHT - 1.0), "int:stab", "int:stab", null, "int:stab");
          }
          const wy = cy + 5.5;
          const wire = !tall ? roundedRect(cx - span, wy - 0.6, cx + span, wy + 0.6, 0.2, 1)
            : roundedRect(cx + 5.5 - 0.6, cy - span, cx + 5.5 + 0.6, cy + span, 0.2, 1);
          prism(mesh, at(wire, z + MX_BELOW + 0.2), at(wire, z + MX_BELOW + 1.4), "int:wire", "int:wire", null, "int:wire");
        }
      } else if (build === "rubber-dome-membrane") {
        prism(mesh, at(circle(cx, cy, 6.0, 16), z + 0.71), at(circle(cx, cy, 3.6, 16), z + 4.2), "int:dome", "int:dome", null);
        const slider = roundedRect(cx - 2.8, cy - 2.8, cx + 2.8, cy + 2.8, 0.5, 1);
        prism(mesh, at(slider, z + 4.2), at(slider, z + top), "int:housing", "int:housing", null);
      } else {
        prism(mesh, at(circle(cx, cy, 3.2, 12), z + 0.21), at(circle(cx, cy, 1.8, 12), z + 1.4), "int:dome", "int:dome", null);
        for (const ang of [32, -32]) {                              // the scissor: two crossed arms
          const a = ang * (Math.PI / 180);
          const hw = 6.0, hd = 0.9;
          const ring = [[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]].map(([px, py]) =>
            [cx + px * cos(a) - py * sin(a), cy + px * sin(a) + py * cos(a)]);
          prism(mesh, at(ring, z + 0.6), at(ring, z + 1.6), "int:scissor", "int:scissor", null, "int:scissor");
        }
      }
    }
    mesh.group = "case";
    return [build, layers, zero];
  }

  return { TRAVEL, buildName, stack, add };
}
