// A local page of everything the project learns from and measures with, to look through:
// the real photos per source and verdict (with the mask DeepSeek reviewed), the synthetic
// photos, the backgrounds, the gold sets, the app's examples and the models with their
// numbers. Everything comes from the manifests and records; nothing is typed by hand.
// The page and its thumbnails go to data/sources-gallery/ (not in git: the photos have
// mixed licences and the data folders can be fetched again).
//
//   node mug-from-photo/training/make-sources-gallery.mjs
//   python3 -m http.server 8790 --bind 127.0.0.1 --directory mug-from-photo   (launch config "mug-sources")
//   -> http://127.0.0.1:8790/training/data/sources-gallery/

import { execFile } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const run = promisify(execFile);
const TRAINING = dirname(fileURLToPath(import.meta.url));
const PART = join(TRAINING, "..");
const DATA = join(TRAINING, "data");
const OUT = join(DATA, "sources-gallery");
const THUMBS = join(OUT, "thumbs");
mkdirSync(THUMBS, { recursive: true });

const json = (p) => JSON.parse(readFileSync(p, "utf8"));
const jsonl = (p) => (existsSync(p) ? readFileSync(p, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);
const sv = (v, d = 0) => Number(v).toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (v) => `${sv(100 * v, 1)} %`;
const mb = (b) => `${sv(b / 1e6, 1)} MB`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
// Paths as the page (data/sources-gallery/index.html) sees them, served from the part's folder.
const rel = (abs) => "../../../" + abs.slice(PART.length + 1);

// --- thumbnails (made once, kept) -------------------------------------------------------

const jobs = [];
const thumb = (src, name, height = 200, mask = null) => {
  const out = join(THUMBS, name);
  if (!existsSync(out) && existsSync(src)) jobs.push(async () => {
    if (!mask || !existsSync(mask)) return run("magick", [src, "-auto-orient", "-resize", `x${height}`, "-strip", "-quality", "70", out]);
    // The photo with its mask's outline in green, as on the review sheets.
    const tmp = out + ".base.png";
    await run("magick", [src, "-auto-orient", "-resize", `x${height}`, tmp]);
    const [w, h] = (await run("magick", ["identify", "-format", "%w %h", tmp])).stdout.split(" ");
    await run("magick", [tmp, "(", mask, "-resize", `${w}x${h}!`, "-threshold", "50%", "-morphology", "EdgeIn", "Diamond:2", "-fill", "#28ff5a", "-opaque", "white", "-transparent", "black", ")", "-composite", "-strip", "-quality", "70", out]);
    await run("rm", [tmp]);
  });
  return "thumbs/" + name;
};
async function makeThumbs(parallel = 8) {
  let next = 0;
  await Promise.all(Array.from({ length: parallel }, async () => { while (next < jobs.length) await jobs[next++](); }));
}

// --- words: the records are in English, the page in Swedish ------------------------------

const STATUS = { accepted: "godkänd", rejected: "underkänd", "needs-look": "behöver en titt", unreviewed: "ej granskad" };
const OUTLINE = { exact: "exakt", "small errors": "små fel", wrong: "fel" };
const PROBLEM = {
  "includes another object": "med ett annat föremål", "includes a saucer or plate": "med fat eller tallrik", "includes background": "med bakgrund",
  "misses the handle": "missar handtaget", "misses part of the body": "missar en del av kroppen", "includes a reflection or shadow": "med spegling eller skugga",
  "the mug is cut off by the frame": "avskuren av bildkanten", "not a mug": "inte en mugg", "more than one mug outlined": "fler än en mugg",
};
const unknown = new Set();
const reasonText = (reason) => reason.split("; ").map((r) => {
  if (OUTLINE[r]) return OUTLINE[r];
  if (PROBLEM[r]) return PROBLEM[r];
  const auto = r.match(/automatic check says (\d+) objects/);
  if (auto) return `automatiska kollen ser ${auto[1]} föremål`;
  unknown.add(r);
  return "annat skäl";
}).join(", ");
const credit = (c) => (!c || c === "unknown" ? "okänd" : c.startsWith("the photographer on Flickr") ? "fotograf på Flickr (via COCO)" : c);
const licence = (l) => (l === "Public domain" ? "fri från upphovsrätt" : l);
const VIEW = { side: "från sidan", "above at an angle": "snett ovanifrån", "straight down": "rakt uppifrån", below: "underifrån" };
function screenText(a) {
  if (!a) return "inget svar";
  const why = [];
  if (a.photograph === false) why.push("inte ett foto");
  if (a.mugs === 0) why.push("ingen mugg");
  else if (a.mugs > 1) why.push(`${sv(a.mugs)} muggar`);
  if (a.main_mug && a.main_mug !== "whole") why.push("muggen syns inte hel");
  if (a.view && a.view !== "side") why.push(VIEW[a.view] ?? "annan vinkel");
  return why.join(", ") || "sållad bort";
}

// --- the records ------------------------------------------------------------------------

const labels = jsonl(join(TRAINING, "labels.jsonl"));
const reviews = jsonl(join(TRAINING, "labeling/reviews.jsonl"));
const screens = jsonl(join(TRAINING, "labeling/screens.jsonl"));
const history = jsonl(join(PART, "eval/history.jsonl"));
const latest = (series) => history.filter((h) => h.series === series).at(-1) ?? null;
const SOURCES = [
  ["real", "Wikimedia Commons", "Fritt licensierade foton från Wikimedia Commons. Masken är ritad av lärarmodellen (BiRefNet lite) och granskad av DeepSeek."],
  ["openverse", "Openverse", "Foton hittade med sökfrågor som DeepSeek skrev, sållade av DeepSeek, maskade av lärarmodellen och granskade."],
  ["lvis", "LVIS", "Muggar vars mask är ritad av människor (LVIS, CC BY 4.0) på COCO-foton från Flickr med fri licens."],
];

const tile = ({ img, ratio = "1 / 1", wide = false, title, lines = [], href = null, tone = "" }) => `<figure class="tile${wide ? " wide" : ""}${tone ? " " + tone : ""}">
  <div class="img" style="aspect-ratio:${ratio}"><img data-src="${esc(img)}" alt="${esc(title)}" decoding="async"></div>
  <figcaption><b>${esc(title)}</b>${lines.map((l) => `<span>${l}</span>`).join("")}${href ? `<a href="${esc(href)}" rel="noopener" target="_blank">källa</a>` : ""}</figcaption>
</figure>`;
// Paged: the first PAGE tiles are in the page, the rest wait inert in a <template> (no
// requests) until "Visa fler" moves the next PAGE below. Images load only near the view.
const PAGE = 48;
const grid = (tiles) => tiles.length <= PAGE ? `<div class="grid">${tiles.join("\n")}</div>`
  : `<div class="paged"><div class="grid">${tiles.slice(0, PAGE).join("\n")}</div><template>${tiles.slice(PAGE).join("\n")}</template><button class="more" type="button">Visa fler <span>${sv(tiles.length - PAGE)} kvar</span></button></div>`;
const group = (title, count, body, open = false) => `<details${open ? " open" : ""}><summary><span>${title}</span><span class="count">${sv(count)}</span></summary>${body}</details>`;

const sections = [];
const nav = [];
const section = (id, title, count, intro, body) => {
  nav.push(`<a href="#${id}">${title} <span>${sv(count)}</span></a>`);
  sections.push(`<section id="${id}"><h2>${title} <span class="count">${sv(count)}</span></h2><p class="intro">${intro}</p>${body}</section>`);
};

// Real photos, per source and verdict, each with the review image DeepSeek saw.
const counts = {};
for (const [source, name, intro] of SOURCES) {
  const rows = labels.filter((r) => r.source === source);
  const reviewed = new Map(reviews.filter((r) => r.source === source).map((r) => [r.id, r]));
  const byStatus = ["accepted", "needs-look", "rejected", "unreviewed"].map((s) => [s, rows.filter((r) => r.status === s)]).filter(([, rs]) => rs.length);
  counts[source] = Object.fromEntries(byStatus.map(([s, rs]) => [s, rs.length]));
  const body = byStatus.map(([status, rs]) => group(`${STATUS[status][0].toUpperCase()}${STATUS[status].slice(1)}`, rs.length, grid(rs.map((r) => {
    const sheet = join(DATA, "review-images", `${source}-${r.id}.jpg`);
    const img = existsSync(sheet) ? thumb(sheet, `${source}-${r.id}.jpg`, 150) : thumb(join(DATA, r.photo), `${source}-${r.id}.jpg`, 150, join(DATA, r.mask));
    const a = reviewed.get(r.id)?.answer;
    return tile({ img, ratio: "2 / 1", wide: true, title: r.id, href: r.url, tone: status,
      lines: [`${STATUS[status]}: ${esc(reasonText(r.reason ?? ""))}`, a ? `DeepSeek: kontur ${esc(OUTLINE[a.outline] ?? a.outline)}, ${esc(VIEW[a.view] ?? "–")}` : "", `${esc(licence(r.licence))}, ${esc(credit(r.credit))}`].filter(Boolean) });
  })))).join("\n");
  section(source, `Riktiga foton: ${name}`, rows.length, `${intro} Varje bild visar fotot och, till höger, masken som granskades.`, body);
}

// Openverse photos the screening turned away (never masked).
const screenedOut = screens.filter((s) => s.source === "openverse" && !s.answer?.usable);
const ovManifest = new Map(json(join(TRAINING, "openverse-manifest.json")).map((e) => [e.id, e]));
section("sallade", "Openverse: sållade bort", screenedOut.length, `DeepSeek tittade på ${sv(screens.length)} hittade foton och sållade bort dessa innan de maskades.`,
  group("Sållade bort", screenedOut.length, grid(screenedOut.map((s) => {
    const e = ovManifest.get(s.id) ?? {};
    return tile({ img: thumb(join(DATA, "openverse", `${s.id}.jpg`), `ov-${s.id}.jpg`), title: s.id, href: e.source, lines: [esc(screenText(s.answer)), esc(licence(e.license))] });
  }))));

// Synthetic photos: an even sample, with what each scene was.
const scenes = jsonl(join(DATA, "synth/scenes.jsonl"));
const sample = Array.from({ length: Math.min(120, scenes.length) }, (_, i) => scenes[Math.floor((i * scenes.length) / Math.min(120, scenes.length))]);
section("syntetiska", "Syntetiska foton", scenes.length, `Renderade muggar där svaret är exakt känt (mask, form, kamera). ${sv(scenes.length)} finns; här ${sv(sample.length)} jämnt utvalda. Från frö 6 000 är muggfamiljerna fler (konisk, tulpan, espresso, sejdel, bred).`,
  grid(sample.map((s) => tile({ img: thumb(join(DATA, "synth/photos", `${s.id}.jpg`), `syn-${s.id}.jpg`, 180), title: `frö ${sv(s.seed)}`,
    lines: [`${s.studio ? "studio" : "scen"}${s.seed >= 6000 ? ", nya familjer" : ""}`, `lutning ${sv((s.camera.tilt * 180) / Math.PI)}°, ${s.mug.handle ? "handtag" : "utan handtag"}`, `${sv(100 * (s.hidden ?? 0))} % skymd`] }))));

// Backgrounds the synthetic mugs are placed on.
const backgrounds = json(join(TRAINING, "backgrounds-manifest.json"));
section("bakgrunder", "Bakgrunder", backgrounds.length, "Riktiga foton utan muggar (bord, kök, hyllor) som de syntetiska muggarna ställs framför.",
  group("Alla bakgrunder", backgrounds.length, grid(backgrounds.map((b) => tile({ img: thumb(join(DATA, "backgrounds", `${b.id}.jpg`), `bg-${b.id}.jpg`, 160), title: b.id, href: b.source, lines: [esc(licence(b.license))] })))));

// The gold sets.
const gold = json(join(PART, "eval/gold/gold.json")).mugs;
const BG = { plain: "enkel bakgrund", real: "riktig miljö", rig: "rigg" };
const HANDLE = { left: "handtag vänster", right: "handtag höger" };
section("guld", "Guldmuggarna", gold.length, "Riktiga foton med kontrollerade masker (grön kontur): facit som varje ändring mäts mot.",
  grid(gold.map((g) => tile({ img: thumb(join(PART, "eval/gold", g.photo), `gold-${g.id}.jpg`, 200, join(PART, "eval/gold", g.mask ?? `masks/${g.id}.png`)), ratio: "3 / 4", title: g.id, href: g.source,
    lines: [`${BG[g.background] ?? "–"}, ${HANDLE[g.handle] ?? "inget handtag syns"}`, `${esc(licence(g.license))}, ${esc(credit(g.credit))}`] }))));

const ycb = json(join(PART, "eval/gold3d/ycb/gold.json"));
const EXPECT = { read: "ska läsas", refuse: "ska avvisas", edge: "gränsfall" };
const meshes = readdirSync(join(PART, "eval/gold3d")).filter((f) => f.endsWith(".json")).map((f) => json(join(PART, "eval/gold3d", f)));
section("facit3d", "3D-facit: riggfoton och skannade muggar", ycb.mugs.length + meshes.length, "Foton från YCB:s kalibrerade rigg, där kameravinkeln och formen är uppmätta, och 3D-skannade muggar (YCB, Google Scanned Objects) med uppmätt profil.",
  group("Riggfoton (YCB)", ycb.mugs.length, grid(ycb.mugs.map((g) => tile({ img: thumb(join(PART, "eval/gold3d/ycb", g.photo), `ycb-${g.id}.jpg`, 180, join(PART, "eval/gold3d/ycb", g.mask)), ratio: "4 / 3", title: g.id,
    lines: [`${EXPECT[g.expect] ?? "–"}, lutning ${sv(g.truth.tilt_deg, 1)}°`, `${esc(licence(ycb.license))}`] }))), true) +
  group("Skannade muggar", meshes.length, grid(meshes.map((m) => {
    const dir = m.source_mesh?.split("/").slice(0, -2).join("/");
    const shot = dir ? [join(PART, dir, "thumbnails/0.jpg"), join(DATA, "3d/ycb/photos")].find((p) => existsSync(p) && statSync(p).isFile()) : null;
    const img = shot ? thumb(shot, `mesh-${m.id}.jpg`) : thumb(join(PART, "eval/gold3d/ycb", ycb.mugs[0].photo), `mesh-${m.id}.jpg`);
    return tile({ img, title: m.id, href: m.source, lines: [`höjd ${sv(m.height_mm, 1)} mm, kant ⌀ ${sv(m.rim_diameter_mm, 1)} mm`, `botten ⌀ ${sv(m.base_diameter_mm, 1)} mm, med handtag ${sv(m.width_with_handle_mm, 1)} mm`, esc(licence(m.license))] });
  })), true));

// The app's example photos.
const examples = json(join(PART, "app/examples/manifest.json"));
section("exempel", "Appens exempelfoton", examples.length, "Fotona man kan välja på startsidan.",
  grid(examples.map((e) => tile({ img: rel(join(PART, "app/examples", e.thumb)), title: e.label, href: e.source, lines: [`${esc(licence(e.license))}, ${esc(credit(e.credit))}`] }))));

// The models.
const shipped = json(join(PART, "app/models/cutout/model.json")).run;
const runsDir = join(TRAINING, "runs");
const runs = readdirSync(runsDir).filter((r) => statSync(join(runsDir, r)).isDirectory()).sort();
const metric = (r) => (existsSync(join(runsDir, r, "metrics.json")) ? json(join(runsDir, r, "metrics.json")) : null);
const fileSize = (r, f) => (existsSync(join(runsDir, r, f)) ? statSync(join(runsDir, r, f)).size : null);
const card = (title, badge, rows) => `<article class="card"><h3>${esc(title)}${badge ? ` <span class="badge">${badge}</span>` : ""}</h3><dl>${rows.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl></article>`;
const scored = (h) => (h ? `${sv(h.read)}/${sv(h.mugs)} · ${pct(h.meanIou)}` : null);
const cutoutCards = runs.filter((r) => !r.startsWith("reading-")).map((r) => {
  const m = metric(r);
  const measured = latest(`cutout:cutouts-${r}`);
  return card(r, r === shipped ? "i appen" : m ? "" : measured ? "inga träningssiffror sparade" : "ingen mätning än", [
    ["Steg × batch", m ? `${sv(m.args.steps)} × ${sv(m.args.batch)}` : null],
    ["Riktiga foton", m?.trainingPhotos != null ? sv(m.trainingPhotos) : null],
    ["Syntetiska foton", m?.syntheticPhotos != null ? sv(m.syntheticPhotos) : null],
    ["Maskens IoU på guldet", m?.bestGoldIou != null ? pct(m.bestGoldIou) : null],
    ["Hela läsningen (lästa · IoU)", scored(measured)],
    ["I appen (lästa · IoU)", r === shipped ? scored(latest("app")) : null],
    ["Träningstid", m?.timings ? `${sv(m.timings.train / 60)} min` : null],
    ["Fil", fileSize(r, "model.pt") ? mb(fileSize(r, "model.pt")) : null],
  ]);
});
const readingCards = runs.filter((r) => r.startsWith("reading-")).map((r) => {
  const m = metric(r), y = existsSync(join(runsDir, r, "ycb.json")) ? json(join(runsDir, r, "ycb.json")) : null;
  const hint = history.filter((h) => (h.series ?? "").startsWith(`hint:${r}±`) && (h.series ?? "").endsWith("fit-on-gold-cutout")).at(-1);
  return card(r, y ? "" : "ingen mätning än", [
    ["Steg × batch", m ? `${sv(m.args.steps)} × ${sv(m.args.batch)}` : null],
    ["Syntetiska scener", m?.trainingScenes != null ? sv(m.trainingScenes) : null],
    ["Parametrar", m?.parameters != null ? sv(m.parameters) : null],
    ["Riggfotona: vinkelfel", y ? `±${sv(y.tiltError, 1)}°` : null],
    ["Riggfotona: profilfel", y ? pct(y.profileError) : null],
    ["Uppifrån igenkända", y ? `${sv(y.fromAboveSeenAsAbove)} av ${sv(y.fromAbove)}` : null],
    ["Ensam på facitmasken (lästa · IoU)", scored(latest(`reading:${r}:gold`))],
    ["Gissar vinkeln åt passningen (lästa · IoU)", scored(hint)],
    ["Träningstid", m?.seconds ? `${sv(m.seconds / 60)} min` : null],
    ["Fil", fileSize(r, "model.pt") ? mb(fileSize(r, "model.pt")) : null],
  ]);
});
const cost = (rs) => rs.reduce((s, r) => s + (r.cost_usd ?? 0), 0);
const helperCards = [
  card("BiRefNet lite", "lärare", [["Gör", "ritar masker på riktiga foton"], ["Masker", sv(["real-masks", "openverse-masks"].reduce((s, d) => s + (existsSync(join(DATA, d)) ? readdirSync(join(DATA, d)).length : 0), 0))], ["Licens", "MIT"]]),
  card("DeepSeek v4.1 flash", "granskare", [["Granskningar", sv(reviews.length)], ["Sållningar", sv(screens.length)], ["Kostnad", `${sv(cost(reviews) + cost(screens), 2)} USD`]]),
];
section("modeller", "Modeller", runs.length + helperCards.length, "Utskärningsmodellerna (MobileNetV3-Small med lätt avkodare) markerar muggens pixlar; läsmodellerna (MobileNetV3-Small) gissar form och kamera. Siffrorna kommer från träningskörningarna och mätningarna mot guldmuggarna: lästa av ${sv(gold.length)} och överlapp med facit (IoU).",
  `<h3 class="sub">Utskärning</h3><div class="cards">${cutoutCards.join("")}</div><h3 class="sub">Läsning</h3><div class="cards">${readingCards.join("")}</div><h3 class="sub">Lärare och granskare</h3><div class="cards">${helperCards.join("")}</div>`);

await makeThumbs();
if (unknown.size) console.log("reasons without a Swedish text:", [...unknown]);

const made = new Date().toLocaleString("sv-SE", { dateStyle: "long", timeStyle: "short", timeZone: "Europe/Stockholm" });
writeFileSync(join(OUT, "index.html"), `<!doctype html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Källorna – SeeMugg</title>
<meta name="color-scheme" content="light dark">
<style>
:root { --bg: #f6f3ee; --panel: #fffdf9; --ink: #1f1b16; --muted: #6d655b; --line: #e3ddd3; --accent: #b4532a;
  --ok: #2f7d4f; --bad: #b23a3a; --look: #a36b00; }
@media (prefers-color-scheme: dark) { :root { --bg: #16130f; --panel: #1f1b16; --ink: #f1ebe2; --muted: #a59b8e; --line: #2f2a23; --accent: #e08a5b;
  --ok: #6cc08b; --bad: #e07a7a; --look: #e0b04a; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { padding: 28px 16px 8px; max-width: 1280px; margin: 0 auto; }
h1 { margin: 0 0 4px; font-size: 28px; font-weight: 600; }
header p { margin: 0; color: var(--muted); }
nav { position: sticky; top: 0; z-index: 2; background: var(--bg); border-bottom: 1px solid var(--line); }
nav div { max-width: 1280px; margin: 0 auto; padding: 8px 16px; display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; }
nav a { flex: none; padding: 4px 10px; border: 1px solid var(--line); border-radius: 99px; color: var(--ink); text-decoration: none; font-size: 13px; background: var(--panel); }
nav a span, .count { color: var(--muted); font-variant-numeric: tabular-nums; }
main { max-width: 1280px; margin: 0 auto; padding: 0 16px 48px; }
section { padding-top: 28px; scroll-margin-top: 48px; }
h2 { font-size: 22px; font-weight: 600; margin: 0 0 4px; }
h3.sub { font-size: 15px; margin: 20px 0 8px; color: var(--muted); font-weight: 600; }
.intro { margin: 0 0 12px; color: var(--muted); max-width: 72ch; }
details { border: 1px solid var(--line); border-radius: 10px; background: var(--panel); margin: 8px 0; }
summary { cursor: pointer; padding: 10px 14px; display: flex; justify-content: space-between; gap: 12px; font-weight: 600; }
details .grid { padding: 0 12px 12px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.tile { margin: 0; min-width: 0; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
details .tile { background: var(--bg); }
.tile.wide { grid-column: span 2; }
.tile .img { width: 100%; background: #0000000d; display: flex; }
.tile img { width: 100%; height: 100%; object-fit: contain; display: block; }
.paged { display: grid; gap: 10px; }
.more { justify-self: center; font: inherit; font-size: 14px; padding: 8px 18px; border-radius: 99px; border: 1px solid var(--line); background: var(--panel); color: var(--ink); cursor: pointer; }
.more span { color: var(--muted); }
.tile figcaption { padding: 6px 8px 8px; font-size: 12px; display: grid; gap: 1px; color: var(--muted); overflow-wrap: anywhere; }
.tile figcaption b { color: var(--ink); font-weight: 600; }
.tile figcaption a { color: var(--accent); }
.tile.accepted { border-color: color-mix(in srgb, var(--ok) 45%, var(--line)); }
.tile.rejected { border-color: color-mix(in srgb, var(--bad) 45%, var(--line)); }
.tile.needs-look { border-color: color-mix(in srgb, var(--look) 55%, var(--line)); }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 10px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; min-width: 0; }
.card h3 { margin: 0 0 8px; font-size: 16px; }
.badge { font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 99px; background: color-mix(in srgb, var(--accent) 18%, transparent); color: var(--accent); vertical-align: 2px; }
dl { margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 3px 12px; font-size: 13px; }
dt { color: var(--muted); }
dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
@media (max-width: 520px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .tile.wide { grid-column: span 2; } }
</style>
</head>
<body>
<header><h1>Källorna</h1><p>Allt SeeMugg lär sig av och mäts mot, ur manifesten och protokollen. Uppdaterad ${esc(made)}.</p></header>
<nav><div>${nav.join("")}</div></nav>
<main>
${sections.join("\n")}
</main>
<script>
// Images load only when their box comes near the view, at most six at a time; a box that
// leaves the view before its turn gives up its place in the queue.
const queue = [], MAX = 6;
let busy = 0;
const pump = () => {
  while (busy < MAX && queue.length) {
    const img = queue.shift();
    io.unobserve(img);
    busy++;
    img.onload = img.onerror = () => { busy--; pump(); };
    img.src = img.dataset.src;
  }
};
const io = new IntersectionObserver((entries) => {
  for (const e of entries) {
    const i = queue.indexOf(e.target);
    if (e.isIntersecting && i < 0) queue.push(e.target);
    else if (!e.isIntersecting && i >= 0) queue.splice(i, 1);
  }
  pump();
}, { rootMargin: "300px 0px" });
const watch = (root) => root.querySelectorAll("img[data-src]:not([src])").forEach((img) => io.observe(img));
watch(document);
document.addEventListener("click", (event) => {
  const button = event.target.closest("button.more");
  if (!button) return;
  const rest = button.previousElementSibling.content, grid = button.parentElement.querySelector(".grid");
  const next = [...rest.children].slice(0, ${PAGE});
  grid.append(...next);
  next.forEach(watch);
  if (rest.children.length) button.querySelector("span").textContent = rest.children.length.toLocaleString("sv-SE") + " kvar";
  else button.remove();
});
</script>
</body>
</html>
`);
console.log(join(OUT, "index.html"), counts, `${jobs.length} new thumbnails`);
