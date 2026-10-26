// Will it print? Checks on the built solid, at print size, for an FDM printer with a
// 0.4 mm nozzle printing the mug upright. "fail" means it must not be printed as is;
// "warn" means it prints, with the caveat stated.

export const MINIMUMS = {
  wall: 1.6,             // mm: four perimeters of 0.4 mm
  floor: 2.0,            // mm: ten layers of 0.2 mm
  handleThickness: 4.0,  // mm
  handleWidth: 5.0,      // mm
};
const FINGER_GAP = 8;    // mm: below this a finger won't go through the handle
const OVERHANG = 45;     // degrees from vertical that print without supports
const BED = 200;         // mm: fits most printers

// The texts are shown on the page, so they are Swedish (see CLAUDE.md, "Language").
const mm = (v, d = 1) => v.toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });

export function checkPrintability(report, { R, inner, H, hasHandle }) {
  const checks = [];
  const add = (id, ok, okText, problem, level = "fail") =>
    checks.push({ id, level: ok ? "ok" : level, detail: ok ? okText : problem });

  add("watertight", report.status === "NoError", "en sluten, vattentät kropp", `kroppen är inte sluten (${report.status})`);
  const genus = hasHandle ? 1 : 0;
  add("one-piece", report.genus === genus, hasHandle ? "kropp och handtag i ett stycke" : "i ett stycke",
      `oväntad form (genus ${report.genus}, väntat ${genus}): handtaget kan sitta löst eller vara vikt`);
  add("wall", report.wall >= MINIMUMS.wall, `vägg ${mm(report.wall)} mm`, `väggen ${mm(report.wall)} mm är tunnare än ${mm(MINIMUMS.wall)} mm`);
  add("floor", report.floor >= MINIMUMS.floor, `botten ${mm(report.floor)} mm`, `botten ${mm(report.floor)} mm är tunnare än ${mm(MINIMUMS.floor)} mm`);

  if (report.handle) {
    const { thickness, width, clearance } = report.handle;
    add("handle", thickness >= MINIMUMS.handleThickness && width >= MINIMUMS.handleWidth,
        `handtag ${mm(thickness)} × ${mm(width)} mm`, `handtaget ${mm(thickness)} × ${mm(width)} mm är för tunt`);
    add("finger-gap", clearance >= FINGER_GAP, `fingergrepp ${mm(clearance)} mm`,
        `fingergrepp ${mm(clearance)} mm: ett finger får inte plats, går bra för en prydnadsmugg`, "warn");
  }

  let outerAngle = 0, innerAngle = 0;
  for (let i = 1; i < 200; i++) {
    const z0 = (H * (i - 1)) / 200, z1 = (H * i) / 200;
    outerAngle = Math.max(outerAngle, angle(R(z1) - R(z0), z1 - z0));
    innerAngle = Math.max(innerAngle, angle(inner(z0) - inner(z1), z1 - z0));
  }
  const worst = Math.max(outerAngle, innerAngle);
  add("overhang", worst <= OVERHANG, `överhäng högst ${mm(worst, 0)}°, inget stöd behövs`,
      `${outerAngle >= innerAngle ? "ytterväggen" : "innerväggen"} lutar ut ${mm(worst, 0)}°: skriv ut med stöd`, "warn");

  const base = 2 * R(0), widest = 2 * Math.max(...Array.from({ length: 50 }, (_, i) => R((H * i) / 49)));
  add("stands", base >= 0.35 * widest, `basen ${mm(base, 0)} mm bred`, `basen ${mm(base, 0)} mm är smal för sin bredd på ${mm(widest, 0)} mm: den kan välta`, "warn");

  const longest = Math.max(report.sizeMm.x, report.sizeMm.y, report.sizeMm.z);
  add("bed", longest <= BED, `${mm(longest, 0)} mm på längsta sidan`, `${mm(longest, 0)} mm är större än en byggplatta på ${BED} mm`, "warn");
  return checks;
}

// Degrees from vertical of a wall that moves `outward` mm while rising `up` mm;
// only outward-leaning walls overhang.
function angle(outward, up) {
  return outward > 0 ? (Math.atan2(outward, up) * 180) / Math.PI : 0;
}
