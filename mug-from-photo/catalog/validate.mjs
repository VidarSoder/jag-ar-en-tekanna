// Check the catalog: every file against its schema (schema/*.schema.json), the references
// between files, and whether the types' typical sizes agree with their own proportions and
// with the sourced products. Errors make it fail; findings are listed for a look.
//
//   node mug-from-photo/catalog/validate.mjs [--quiet]
//
// The schema checker covers what the schemas use: type, enum/const/oneOf, required,
// properties, additionalProperties: false, items, prefixItems, minItems/maxItems,
// minimum/maximum, pattern and $ref (to a file in schema/ and a #/$defs/ path).

import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SCHEMAS = join(HERE, "schema");
const json = (p) => JSON.parse(readFileSync(p, "utf8"));

const loaded = {};
function resolve(ref, base) {
  const [file, path = ""] = ref.split("#");
  const name = file || base;
  loaded[name] ??= json(join(SCHEMAS, name));
  let node = loaded[name];
  for (const key of path.split("/").filter(Boolean)) node = node[key];
  return { node, base: name };
}

const typeOf = (v) => (v === null ? "null" : Array.isArray(v) ? "array" : Number.isInteger(v) ? "integer" : typeof v);
const typeMatches = (v, t) => (Array.isArray(t) ? t : [t]).some((x) => x === typeOf(v) || (x === "number" && typeof v === "number"));

// The errors of value v against schema s, each "path: what".
export function check(v, s, base, path = "") {
  if (s.$ref) { const r = resolve(s.$ref, base); return check(v, r.node, r.base, path); }
  const errors = [];
  if (s.oneOf) {
    const fits = s.oneOf.filter((o) => check(v, o, base, path).length === 0).length;
    if (fits !== 1) errors.push(`${path}: ${JSON.stringify(v)} is not one of the allowed values`);
    return errors;
  }
  if ("const" in s && v !== s.const) return [`${path}: not ${JSON.stringify(s.const)}`];
  if (s.enum && !s.enum.includes(v)) return [`${path}: ${JSON.stringify(v)} not in ${s.enum.join(", ")}`];
  if (s.type && !typeMatches(v, s.type)) return [`${path}: expected ${[].concat(s.type).join(" or ")}, got ${typeOf(v)}`];
  if (typeof v === "string" && s.pattern && !new RegExp(s.pattern).test(v)) errors.push(`${path}: "${v}" does not match ${s.pattern}`);
  if (typeof v === "number") {
    if (s.minimum !== undefined && v < s.minimum) errors.push(`${path}: ${v} below ${s.minimum}`);
    if (s.maximum !== undefined && v > s.maximum) errors.push(`${path}: ${v} above ${s.maximum}`);
  }
  if (Array.isArray(v)) {
    if (s.minItems !== undefined && v.length < s.minItems) errors.push(`${path}: fewer than ${s.minItems} items`);
    if (s.maxItems !== undefined && v.length > s.maxItems) errors.push(`${path}: more than ${s.maxItems} items`);
    v.forEach((item, i) => {
      const sub = s.prefixItems?.[i] ?? s.items;
      if (sub) errors.push(...check(item, sub, base, `${path}[${i}]`));
    });
  }
  if (typeOf(v) === "object") {
    for (const key of s.required ?? []) if (!(key in v)) errors.push(`${path}: missing ${key}`);
    for (const [key, value] of Object.entries(v)) {
      if (s.properties?.[key]) errors.push(...check(value, s.properties[key], base, `${path}.${key}`));
      else if (s.additionalProperties === false) errors.push(`${path}: unknown field ${key}`);
    }
  }
  return errors;
}

export function validate() {
  const errors = [], findings = [];
  const read = (file, key, schema) => {
    const p = join(HERE, file);
    if (!existsSync(p)) { findings.push(`${file}: not there yet`); return []; }
    const entries = json(p)[key] ?? [];
    const ids = new Set();
    for (const e of entries) {
      errors.push(...check(e, { $ref: schema }, schema, `${file}:${e.id ?? "?"}`));
      if (ids.has(e.id)) errors.push(`${file}: ${e.id} twice`);
      ids.add(e.id);
    }
    return entries;
  };
  const types = read("types.json", "types", "type.schema.json");
  const makers = read("manufacturers.json", "manufacturers", "manufacturer.schema.json");
  const products = read("products.json", "products", "product.schema.json");
  const typeById = new Map(types.map((t) => [t.id, t])), makerIds = new Set(makers.map((m) => m.id));

  const inRange = ([lo, hi], v, slack = 0) => v >= lo * (1 - slack) && v <= hi * (1 + slack);
  for (const t of types) {
    for (const k of ["heightToRim", "rimToBase", "widestAt"]) if (t.profile[k] && t.profile[k][0] > t.profile[k][1]) errors.push(`types.json:${t.id}: profile.${k} runs backwards`);
    for (const k of ["heightMm", "rimDiameterMm", "capacityMl"]) if (t.size[k][0] > t.size[k][1]) errors.push(`types.json:${t.id}: size.${k} runs backwards`);
    if (t.handle.count[0] > t.handle.count[1]) errors.push(`types.json:${t.id}: handle.count runs backwards`);
    if (t.handle.kinds.includes("none") !== (t.handle.count[0] === 0)) errors.push(`types.json:${t.id}: handle "none" and a count from 0 go together`);
    // The sizes must allow the proportions: the height/rim ratios the size ranges span must meet heightToRim.
    const [h0, h1] = t.size.heightMm, [d0, d1] = t.size.rimDiameterMm, [r0, r1] = t.profile.heightToRim;
    if (h1 / d0 < r0 || h0 / d1 > r1) errors.push(`types.json:${t.id}: sizes (${h0}–${h1} mm tall, ${d0}–${d1} mm wide) cannot have heightToRim ${r0}–${r1}`);
    if (t.size.basis !== "estimate" && !t.sources.length && t.size.basis === "source") errors.push(`types.json:${t.id}: size basis "source" without sources`);
  }
  for (const m of makers) if (!m.sources.length) errors.push(`manufacturers.json:${m.id}: no sources`);
  for (const p of products) {
    if (!makerIds.has(p.manufacturer)) errors.push(`products.json:${p.id}: unknown manufacturer ${p.manufacturer}`);
    const t = typeById.get(p.type);
    if (!t) { errors.push(`products.json:${p.id}: unknown type ${p.type}`); continue; }
    const s = p.size;
    if (s.heightMm && s.rimDiameterMm && !inRange(t.profile.heightToRim, s.heightMm / s.rimDiameterMm, 0.1)) findings.push(`${p.id}: height/rim ${(s.heightMm / s.rimDiameterMm).toFixed(2)} outside ${t.id} (${t.profile.heightToRim.join("–")})`);
    for (const [k, key] of [["heightMm", "heightMm"], ["rimDiameterMm", "rimDiameterMm"], ["capacityMl", "capacityMl"]]) {
      if (s[k] && !inRange(t.size[key], s[k], 0.1)) findings.push(`${p.id}: ${k} ${s[k]} outside ${t.id} (${t.size[key].join("–")})`);
    }
  }
  const covered = new Set(products.map((p) => p.type));
  const uncovered = types.filter((t) => !covered.has(t.id)).map((t) => t.id);
  const gaps = {};
  for (const t of types) for (const g of t.mug1.missing) gaps[g] = (gaps[g] ?? 0) + 1;
  return { errors, findings, counts: { types: types.length, manufacturers: makers.length, products: products.length }, uncovered, gaps };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const r = validate();
  console.log(`${r.counts.types} types, ${r.counts.manufacturers} manufacturers, ${r.counts.products} products`);
  if (!process.argv.includes("--quiet")) {
    for (const f of r.findings) console.log("look:", f);
    if (r.counts.products) console.log(`types without a sourced product (${r.uncovered.length}): ${r.uncovered.join(", ")}`);
    console.log("what mug/1 cannot express, by number of types:", Object.entries(r.gaps).sort((a, b) => b[1] - a[1]).map(([g, n]) => `${g} ${n}`).join(", "));
  }
  for (const e of r.errors) console.error("error:", e);
  process.exit(r.errors.length ? 1 : 0);
}
