// The "Hur funkar det" page (app/hur-funkar-det.html): how SeeKopp works, with every number
// taken from the repository's own records, never typed by hand: the shipped model and its
// training run, the labels and their reviews, the harness history, the shipped files'
// sizes, the token ledger. Static HTML, no script. CLAUDE.md requires it to be at most
// twelve hours behind, and tests/about.test.mjs fails when it is older and out of date.
//
//   node mug-from-photo/publishing/make-about.mjs

import { readFileSync, readdirSync, statSync, writeFileSync, existsSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const PART = join(dirname(fileURLToPath(import.meta.url)), "..");
const APP = join(PART, "app"), TRAINING = join(PART, "training"), EVAL = join(PART, "eval");
const LEDGER = join(PART, "..", "token-accounting", "records", "token-ledger.jsonl"); // read only

// What each DeepSeek call was for, from the purpose its caller recorded (labeling/deepseek.py).
const TASKS = [[/: review /, "Granska masker"], [/: screen /, "Sålla nya foton"], [/suggest/, "Skriva sökfrågor"]];
const MODEL_NAMES = { "claude-opus-5-5": "Claude Opus 5.5", "deepseek-v4.1-flash": "DeepSeek v4.1 flash" };

// Every request in the token ledger (the newest entry per request is the one in force), per
// model and, for DeepSeek, per task. Counts exactly as the providers reported them.
function tokenUse() {
  const inForce = new Map();
  for (const e of jsonl(LEDGER)) if (e.kind === "usage" || e.kind === "amend") inForce.set(e.key, e);
  const all = [...inForce.values()];
  const sum = (entries) => entries.reduce((s, e) => {
    const t = e.tokens;
    return { requests: s.requests + 1, fresh: s.fresh + t.input + t.cache_creation_input, reread: s.reread + t.cache_read_input,
      written: s.written + t.output, thinking: s.thinking + t.reasoning, total: s.total + t.input + t.cache_creation_input + t.cache_read_input + t.output };
  }, { requests: 0, fresh: 0, reread: 0, written: 0, thinking: 0, total: 0 });
  const models = [...new Set(all.map((e) => e.model))].map((id) => ({ id, name: MODEL_NAMES[id] ?? id, ...sum(all.filter((e) => e.model === id)) }))
    .sort((a, b) => b.total - a.total);
  const deepseek = all.filter((e) => e.provider === "opencode-go");
  const task = (e) => TASKS.find(([re]) => re.test(e.source?.tool ?? ""))?.[1] ?? "Prov av uppkopplingen";
  const tasks = [...new Set(deepseek.map(task))].map((name) => { const es = deepseek.filter((e) => task(e) === name); return { name, requests: es.length, total: sum(es).total }; })
    .sort((a, b) => b.total - a.total);
  return { since: all.map((e) => e.occurred_at).sort()[0]?.slice(0, 10) ?? null, ...sum(all), models, tasks };
}
// Every way of reading the gold photos that the harness has scored (eval/history.jsonl), in
// Swedish, in the order shown: the latest run of each series.
const VARIANTS = [
  [/^app$/, "Appen idag: utskärningsmodellen, sedan passningen"],
  [/^cutout:cutouts-(.+)$/, "Utskärningsmodell $1, sedan passningen"],
  [/^hint:(.+)±(\d+):cutout:cutouts-(.+)$/, "Utskärning $3, läsmodellen $1 gissar vinkeln, passningen putsar (±$2°)"],
  [/^fit-on-gold-cutout$/, "Passningen på facitmasken"],
  [/^hint:(.+)±(\d+):fit-on-gold-cutout$/, "Facitmasken, läsmodellen $1 gissar vinkeln, passningen putsar (±$2°)"],
  [/^reading:(.+):gold$/, "Facitmasken, läsmodellen $1 ensam (ingen passning)"],
  [/^full$/, "Utan modell: egna utskärningar efter färg och kanter"],
];

const json = (p) => JSON.parse(readFileSync(p, "utf8"));
const jsonl = (p) => (existsSync(p) ? readFileSync(p, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);
const files = (dir) => readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? files(join(dir, f)) : [join(dir, f)])).filter((f) => !f.endsWith(".DS_Store"));
const size = (paths) => paths.reduce((s, p) => ({ raw: s.raw + statSync(p).size, gz: s.gz + gzipSync(readFileSync(p), { level: 9 }).length }), { raw: 0, gz: 0 });

export function compute() {
  const model = json(join(APP, "models/cutout/model.json"));
  const modelBytes = statSync(join(APP, "models/cutout/model.bin")).size;
  const run = json(join(TRAINING, "runs", model.run, "metrics.json"));
  const steps = run.args.steps, batch = run.args.batch, share = run.args.synth_share ?? 0;
  const real = run.trainingPhotos, synth = run.syntheticPhotos ?? 0;
  const labels = jsonl(join(TRAINING, "labels.jsonl"));
  const count = (source, status) => labels.filter((r) => r.source === source && (!status || r.status === status)).length;
  const reviews = jsonl(join(TRAINING, "labeling/reviews.jsonl"));
  const history = jsonl(join(EVAL, "history.jsonl"));
  const latest = (series) => history.filter((h) => h.series === series).at(-1) ?? null;
  // What the page runs: the cut-out model and the reading model's tilt ("app+learned").
  const app = latest("app+learned") ?? latest("app"), ycb = latest("app+learned@ycb") ?? latest("app@ycb");
  const synthMade = existsSync(join(TRAINING, "synth-made.json")) ? json(join(TRAINING, "synth-made.json")).photos : 0;
  return {
    model: { run: model.run, input: model.input, parameters: Math.round(modelBytes / 4), bytes: modelBytes },
    training: { steps, batch, learningRate: run.args.lr, realPhotos: real, syntheticPhotos: synth, syntheticShare: share,
      realPasses: real ? +((steps * batch * (1 - share)) / real).toFixed(0) : 0, syntheticPasses: synth ? +((steps * batch * share) / synth).toFixed(1) : 0,
      seconds: Math.round(run.timings.train), device: run.device, goldIou: run.bestGoldIou },
    labels: { commons: { all: count("real"), accepted: count("real", "accepted"), rejected: count("real", "rejected") },
      lvis: { all: count("lvis"), accepted: count("lvis", "accepted"), rejected: count("lvis", "rejected") },
      openverse: { all: count("openverse"), accepted: count("openverse", "accepted"), rejected: count("openverse", "rejected") } },
    pool: { real: count("real", "accepted") + count("lvis", "accepted") + count("openverse", "accepted"), synthetic: synthMade },
    reading: readdirSync(join(TRAINING, "runs")).filter((r) => r.startsWith("reading-") && existsSync(join(TRAINING, "runs", r, "ycb.json"))).sort().map((r) => {
      const y = json(join(TRAINING, "runs", r, "ycb.json")), m = join(TRAINING, "runs", r, "metrics.json");
      return { run: r, steps: existsSync(m) ? json(m).args.steps : null, tilt: y.tiltError, profile: y.profileError, above: y.fromAboveSeenAsAbove, aboveOf: y.fromAbove };
    }),
    variants: VARIANTS.flatMap(([pattern, label]) => [...new Set(history.map((r) => r.series ?? "full").filter((s) => pattern.test(s)))].map((series) => {
      const h = history.filter((r) => (r.series ?? "full") === series).at(-1);
      return { series, label: series.replace(pattern, label), read: h.read, of: h.mugs, iou: h.meanIou };
    })),
    reviews: { count: reviews.length, model: "DeepSeek v4.1 flash" },
    steps: json(join(APP, "about/steps.json")),
    backbone: json(join(TRAINING, "backbone.json")),
    tokens: tokenUse(),
    gold: { photos: json(join(EVAL, "gold/gold.json")).mugs.length, rig: json(join(EVAL, "gold3d/ycb/gold.json")).mugs.length,
      meshes: readdirSync(join(EVAL, "gold3d")).filter((f) => f.endsWith(".json")).length },
    results: app && { read: app.read, of: app.mugs, iou: app.meanIou, ms: app.meanMs },
    rig: ycb && { read: ycb.read, of: ycb.mugs, // (mugs already leaves out the photos to refuse)
      refused: ycb.refusalsRight ?? 0, refusals: ycb.refusals ?? 0 },
    sizes: {
      code: size(files(join(APP, "src"))),
      model: size([join(APP, "models/cutout/model.bin"), join(APP, "models/cutout/model.json")]),
      reading: size([join(APP, "models/reading/model.bin"), join(APP, "models/reading/model.json")]),
      fonts: size(files(join(APP, "fonts")).filter((f) => f.endsWith(".woff2"))),
      examples: size(files(join(APP, "examples/photos"))),
    },
  };
}

const sv = (v, d = 0) => v.toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });
const kb = (b) => `${sv(b / 1024)}\u00a0kB`; // a number and its unit never part
const pct = (v) => `${sv(100 * v, 1)} %`;
const many = (v) => (v >= 1e6 ? `${sv(v / 1e6, 1)}\u00a0milj.` : sv(v));
const when = (d) => d.toLocaleString("sv-SE", { dateStyle: "long", timeStyle: "short", timeZone: "Europe/Stockholm" });
const ROLES = { "claude-opus-5-5": "Skrev appen, träningen och den här sidan", "deepseek-v4.1-flash": "Sållade och granskade träningsbilderna" };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export function render(n, made = new Date()) {
  const examples = json(join(APP, "examples/manifest.json"));
  const minutes = Math.round(n.training.seconds / 60);
  const stat = (value, label) => `<div class="stat"><b>${value}</b><span>${label}</span></div>`;
  const row = (cells, head) => `<tr>${cells.map((c, i) => (head || i === 0 ? `<th${head ? ' scope="col"' : ' scope="row"'}>${c}</th>` : `<td>${c}</td>`)).join("")}</tr>`;
  // Each step: its picture (from publishing/make-about-images.mjs, one example read as the app
  // reads it), what happens, and that example's numbers at this step.
  const pic = (file, alt) => { const [w, h] = /^[1-4]-/.test(file) ? n.steps.photo.read : [520, 520]; return `<img src="about/${file}" alt="${esc(alt)}" width="${w}" height="${h}" decoding="async">`; };
  const step = (no, title, body, chips, image, fact, extra = "") => `<li class="step"><figure class="shot">${image}</figure><div><h3><span class="no">${no}</span>${title}</h3><p>${body}</p>${fact ? `<p class="fact">${fact}</p>` : ""}${extra}<p class="chips">${chips.map((c) => `<span>${c}</span>`).join("")}</p></div></li>`;
  const st = n.steps, bb = n.backbone, HANDLES = { c: "C-format", d: "D-format", ear: "öra", loop: "ögla", square: "kantigt" };
  const versus = `<table class="versus">
        ${row(["", "Originalet", "Vår modell"], true)}
        ${row(["Parametrar", sv(bb.original.parameters), `${sv(n.model.parameters)} <small>${pct(n.model.parameters / bb.original.parameters)} av originalet</small>`])}
        ${row(["Storlek", `${sv(bb.original.fileMB, 1)}\u00a0MB`, kb(n.model.bytes)])}
        ${row(["Svarar på", `vilken av ${sv(bb.original.classes)} saker ett foto visar`, "kopp eller inte, för varje pixel"])}
        ${row(["Bild in", `${sv(bb.original.input)} × ${sv(bb.original.input)}`, `${sv(bb.cutout.input)} × ${sv(bb.cutout.input)}`])}
        ${row(["Lager", `${sv(bb.original.stages)} steg och en klassificerare`, `de ${sv(bb.cutout.stagesKept)} första stegen och en egen avkodare (${sv(bb.cutout.decoderParameters)} parametrar)`])}
      </table>`;
  return `<!doctype html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Hur funkar det – SeeKopp</title>
<meta name="description" content="Hur SeeKopp gör en 3D-kopp av ett foto på ett par sekunder: modellerna, träningen, siffrorna och källorna.">
<meta name="color-scheme" content="light">
<link rel="icon" href="favicon.ico" sizes="32x32">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="canonical" href="https://kopp-e2j.pages.dev/hur-funkar-det.html">
<meta property="og:type" content="article">
<meta property="og:site_name" content="SeeKopp">
<meta property="og:url" content="https://kopp-e2j.pages.dev/hur-funkar-det.html">
<meta property="og:title" content="Hur funkar det – SeeKopp">
<meta property="og:description" content="Hur SeeKopp gör en 3D-kopp av ett foto på ett par sekunder: modellerna, träningen och siffrorna.">
<meta property="og:image" content="https://kopp-e2j.pages.dev/og.jpg">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="SeeKopp: en emaljmugg gjord till en 3D-modell från ett foto, stämplad Kopp!">
<meta property="og:locale" content="sv_SE">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="https://kopp-e2j.pages.dev/og.jpg">
<link rel="preload" href="fonts/instrument-serif-regular.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="fonts/instrument-serif-italic.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="src/style.css">
<link rel="stylesheet" href="src/about.css">
<script type="application/json" id="numbers" data-made="${made.toISOString()}">${JSON.stringify(n)}</script>
</head>
<body class="about">
<header class="top">
  <a class="brand" href="./">
    <svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#e5432f"/><path d="M21.3 14.6h1.2a3.3 3.3 0 0 1 0 6.6h-1.9" fill="none" stroke="#ffd447" stroke-width="2.4" stroke-linecap="round"/><path d="M7.3 11.8l1.3 10.6a2.9 2.9 0 0 0 2.9 2.6h6a2.9 2.9 0 0 0 2.9-2.6l1.3-10.6z" fill="#ffd447"/><ellipse cx="14.5" cy="11.8" rx="7.4" ry="3.4" fill="#fffaf0"/><g class="look"><circle cx="16.6" cy="12.1" r="2" fill="#1d1916"/><circle cx="17.3" cy="11.4" r="0.6" fill="#fffaf0"/></g></svg>
    <div>
      <span class="name">See<em>Kopp</em></span>
      <p class="motto">Kopp eller inte kopp – det är frågan.</p>
    </div>
  </a>
  <nav class="menu" aria-label="Meny">
    <a href="./">Gör en kopp</a>
    <a href="hur-funkar-det.html" aria-current="page">Hur funkar det</a>
  </nav>
</header>

<main class="doc">
  <section class="hero">
    <p class="kicker">Hur funkar det</p>
    <h1>Från ett foto till en 3D-kopp på ett par sekunder, utan att fotot lämnar datorn.</h1>
    <p class="lede">Allt sker i webbläsaren: en liten tränad modell skär ut koppen, en passning läser formen och kameravinkeln, och koppen byggs och ritas i 3D med fotots tryck runt om. Här är hur, och med vilka siffror.</p>
    <div class="stats">
      ${stat(sv(n.pool.real), "riktiga foton med granskade masker")}
      ${stat(sv(n.pool.synthetic), "renderade foton med exakta masker")}
      ${stat(sv(n.training.steps), "träningssteg")}
      ${stat(kb(n.model.bytes), "modellens storlek")}
      ${n.results ? stat(pct(n.results.iou), "träffsäkerhet på guldmuggarna") : ""}
    </div>
  </section>

  <section>
    <h2>Steg för steg</h2>
    <ol class="steps">
      ${step(1, "Fotot", "Fotot avkodas i en bakgrundstråd (en web worker), rätt vänt, i två storlekar: en liten att läsa och en större för trycket. Den lilla förminskas med samma filter som modellernas träningsfoton, så att de ser fotot som de lärt sig se det. Sidan själv gör nästan inget, så den hackar aldrig.", ["web worker", "ImageBitmap", "bilinjärt filter"],
        pic("1-photo.webp", "Exempelfotot: en metallmugg med handtaget till höger"), `${sv(st.photo.original[0])} × ${sv(st.photo.original[1])} pixlar in, läses i ${sv(st.photo.read[0])} × ${sv(st.photo.read[1])}.`)}
      ${step(2, "Utskärningen", `En egen liten modell markerar koppens pixlar. Den börjar som MobileNetV3-Small, ett nätverk som lärt sig känna igen ${sv(bb.original.classes)} sorters saker på foton. Vi behåller bara dess första steg, sätter på en egen lätt avkodare och tränar om alltihop på koppar: från ${sv(bb.original.classes)} svar till ett enda, kopp eller inte, för varje pixel. Den körs på grafikkortet med WebGPU där webbläsaren har det, på några hundradels sekunder, och annars i vanlig JavaScript med exakt samma svar. Utan något ramverk, och den funkar offline.`, ["MobileNetV3-Small", `${sv(n.model.parameters)} parametrar`, `${kb(n.model.bytes)}`, "WebGPU", "JavaScript som reserv"],
        pic("2-cutout.webp", "Samma foto där allt utom koppen är nedtonat, med utskärningens kant inritad"), `${sv(st.cutout.pixels)} av ${sv(st.cutout.of)} pixlar är kopp (${pct(st.cutout.pixels / st.cutout.of)}).`, versus)}
      ${step(3, "Formen", "Formen läses genom att rita: en gissad profil och kameravinkel ger en kontur, som jämförs med fotots och rättas tills de stämmer (analys genom syntes). Profilen är 16 radier från botten till kanten. En tränad läsmodell (MobileNetV3-Small, på grafikkortet) gissar först kamerans vinkel i ett svep, så passningen bara behöver putsa runt den, och den känner igen foton tagna uppifrån. Passningen prövar både en fri form och en rak vägg sedd genom en kamera nära koppen, där kanten ser större ut än botten. De körs sida vid sida, och den raka väggen vinner när den förklarar konturen nästan lika bra: de flesta koppar böjer inte in mot botten. Konturen ensam skiljer dåligt en hög kopp sedd rakt från sidan från en låg sedd lite uppifrån. Därför letar läsaren också upp kantens framsida inne i konturen, där läppen går framför insidan: avståndet ner till den från konturens topp ger vinkeln vid kanten, och passningen dras mot den. Koppens mittaxel läses på två sätt, från raderna nära kanten och botten och från hålet genom handtaget, och den läsning vars kopp inte täcker bakgrund vinner: ett fyrkantigt handtag drar annars axeln mot sig.", ["analys genom syntes", "16 profilpunkter", "läsmodell på WebGPU", "raka väggar", "perspektiv", "kantens framsida", "axeln från handtagets hål", "passningar sida vid sida"],
        pic("3-shape.webp", "Den passade konturen, kanten och botten som ellipser, axeln och de 16 profilpunkterna över fotot"), `Kameran lutar ${sv(st.shape.tiltDeg, 1)}°. Den passade koppens kontur ligger i snitt ${sv(100 * st.shape.fitRms, 1)} % av höjden från fotots.`)}
      ${step(4, "Handtaget", "Handtaget passas som en jämn kurva med tjocklek, mot pixlarna bredvid kroppen, så att också tunna och vikta handtag blir hela.", ["parametrisk kurva"],
        pic("4-handle.webp", "Handtagets pixlar och kurvan som passats till dem"), st.handle ? `Ett handtag format som ${HANDLES[st.handle.kind] ?? st.handle.kind}, beskrivet med ${sv(st.handle.points)} punkter.` : "")}
      ${step(5, "3D-modellen", "Kroppens tvärsnitt svarvas runt axeln och handtaget sveps som ett rör längs sin kurva, direkt till det som ritas, på några hundradels sekunder. Skuggningen räknas en gång längs profilen (kroppen är rund) och delas runt om. Den går att ladda ner som GLB att titta på, eller som 3MF eller STL för 3D-utskrift: då förenas kropp och handtag till en enda tät kropp (manifold, som laddas först när den behövs).", ["svarvad yta", "skuggning längs profilen", "GLB"],
        pic("5-model.webp", "Den byggda 3D-koppen utan glasyr och tryck, sedd från fotots vinkel"), `${sv(st.model.triangles)} trianglar, ${sv(st.model.sizeMm.x)} × ${sv(st.model.sizeMm.y)} × ${sv(st.model.sizeMm.z)} mm.`)}
      ${step(6, "Visningen", "Muggen ritas med WebGL direkt: glasyr, inbakad skuggning (strålar mot koppens exakta form), en mjuk skugga på bordet och fotots tryck runt om. Inget 3D-bibliotek, så sidan är liten och snabb.", ["WebGL 2", "inbakad skuggning", "egna shaders"],
        pic("6-view.webp", "Den färdiga koppen i appen, med glasyr, skugga och fotots tryck"), "")}
    </ol>
    <p class="note">Exempelfoto: <a href="${esc(st.example.source)}" rel="noopener" target="_blank">${esc(st.example.label)}</a>, ${esc(st.example.credit)}, ${esc(st.example.license)}.</p>
  </section>

  <section>
    <h2>Träningen</h2>
    <p>Det här finns att träna på, och modellen tränas här, på en Mac (Apple M3, PyTorch på ${esc(n.training.device.toUpperCase())}). Varje bild som används är granskad, och varje körning loggas med tid.</p>
    <table>
      ${row(["", "Antal", "Om"], true)}
      ${row(["Riktiga foton, Wikimedia Commons", `${sv(n.labels.commons.accepted)} av ${sv(n.labels.commons.all)}`, "Fritt licensierade. En lärarmodell (BiRefNet) ritar masken; sedan granskas den."])}
      ${row(["Riktiga foton, Openverse", `${sv(n.labels.openverse.accepted)} av ${sv(n.labels.openverse.all)}`, "Hittade med sökfrågor som DeepSeek skrev, sållade och maskade som ovan; licens per foto."])}
      ${row(["Riktiga foton, LVIS", `${sv(n.labels.lvis.accepted)} av ${sv(n.labels.lvis.all)}`, "Muggar ritade av människor (LVIS, CC BY 4.0) på foton med fri licens."])}
      ${row(["Syntetiska foton", sv(n.pool.synthetic), "Renderade koppar med exakta masker, bland saker och delvis skymda, mot riktiga bakgrunder och i studio."])}
      ${row(["Granskningar", sv(n.reviews.count), `${esc(n.reviews.model)} tittar på varje mask och säger ja eller nej; alla anrop bokförs.`])}
    </table>
    <p>Modellen som appen använder nu, och vad just den tränades på:</p>
    <table>
      ${row(["Inställning", "Värde"], true)}
      ${row(["Modell i appen", esc(n.model.run)])}
      ${row(["Tränad på", `${sv(n.training.realPhotos)} riktiga${n.training.syntheticPhotos ? ` och ${sv(n.training.syntheticPhotos)} syntetiska` : ""} foton`])}
      ${row(["Träningssteg × batch", `${sv(n.training.steps)} × ${sv(n.training.batch)}`])}
      ${row(["Varv genom de riktiga fotona", sv(n.training.realPasses)])}
      ${n.training.syntheticPhotos ? row(["Varv genom de syntetiska", sv(n.training.syntheticPasses, 1)]) : ""}
      ${row(["Inlärningstakt", sv(n.training.learningRate, 3)])}
      ${row(["Träningstid", `${sv(minutes)} min`])}
      ${row(["Förstärkning", "skala, beskärning, spegling, färg, oskärpa, brus, kopp på ny bakgrund"])}
    </table>
    <h3>Läsmodellen</h3>
    <p>Läsmodellen lär sig formen och kameran ur de syntetiska fotona, där svaret är exakt känt: vinkeln, var botten och kanten hamnar i bilden, profilen och handtagets kurva. Masken den får skadas med flit under träningen, så att den klarar en ofullständig utskärning. Den prövas på riggfotona, där vinkel och form är uppmätta. Som jämförelse missar passningen vinkeln med ±9,2° och profilen med 9,3 % där, och känner inte igen något foto taget uppifrån.</p>
    <table>
      ${row(["Körning", "Vinkelfel", "Profilfel", "Uppifrån"], true)}
      ${n.reading.map((r) => row([`${esc(r.run.replace(/^reading-/, ""))}${r.steps ? `<small>${sv(r.steps)} steg</small>` : ""}`, `±${sv(r.tilt, 1)}°`, pct(r.profile), `${sv(r.above)} av ${sv(r.aboveOf)}`])).join("\n      ")}
    </table>
  </section>

  <section>
    <h2>Hur bra är det?</h2>
    <p>Vi mäter mot guldmuggar: ${sv(n.gold.photos)} riktiga foton med kontrollerade masker, och ${sv(n.gold.rig)} foton från en kalibrerad rigg där formen och kameravinkeln är exakt kända (${sv(n.gold.meshes)} 3D-skannade muggar). En ny modell tas bara in om den blir bättre.</p>
    <div class="stats">
      ${n.results ? stat(`${sv(n.results.read)} av ${sv(n.results.of)}`, "guldmuggar lästa") : ""}
      ${n.results ? stat(pct(n.results.iou), "överlapp med facit (IoU)") : ""}
      ${n.rig ? stat(`${sv(n.rig.read)} av ${sv(n.rig.of)}`, "riggfoton från sidan lästa") : ""}
    </div>
    <p>Allt vi har prövat på guldmuggarna, senaste mätningen av varje. Facitmasken visar hur bra formläsningen är när utskärningen är perfekt; skillnaden mot appen är vad utskärningen kostar.</p>
    <table>
      ${row(["Sätt att läsa", "Lästa", "IoU"], true)}
      ${n.variants.map((v) => row([esc(v.label), `${sv(v.read)} av ${sv(v.of)}`, pct(v.iou)])).join("\n      ")}
    </table>
  </section>

  <section id="tokens">
    <h2>Vad det har kostat i tokens</h2>
    <p>Varje anrop till en språkmodell bokförs med exakt de siffror leverantören skickade tillbaka, i en hashkedjad liggare som bara kan växa. Inget är uppskattat. Från ${esc(new Date(n.tokens.since).toLocaleDateString("sv-SE", { dateStyle: "long" }))} till ${esc(when(made))}:</p>
    <div class="stats">
      ${stat(many(n.tokens.total), "tokens totalt")}
      ${stat(sv(n.tokens.requests), "anrop")}
    </div>
    <table>
      ${row(["Modell", "Anrop", "Tokens"], true)}
      ${n.tokens.models.map((m) => row([`${esc(m.name)}<small>${esc(ROLES[m.id] ?? "")}</small>`, sv(m.requests), many(m.total)])).join("\n      ")}
    </table>
    ${n.tokens.models.filter((m) => m.id.startsWith("claude")).map((m) => `<p>Nästan allt ${esc(m.name)} läser är samtalet hittills: varje anrop läser om det från en cache, vilket är snabbare och billigare än att läsa det på nytt. Det som faktiskt skrevs är en liten del.</p>
    <table>
      ${row(["Slag", "Tokens"], true)}
      ${row(["Nytt in (frågor, filer, svar från verktyg)", many(m.fresh)])}
      ${row(["Återläst ur cachen", many(m.reread)])}
      ${row(["Skrivet (kod, text, verktygsanrop)", many(m.written)])}
      ${row(["– varav tänkande", many(m.thinking)])}
    </table>`).join("\n    ")}
    <p>DeepSeek per uppgift:</p>
    <table>
      ${row(["Uppgift", "Anrop", "Tokens"], true)}
      ${n.tokens.tasks.map((t) => row([esc(t.name), sv(t.requests), many(t.total)])).join("\n      ")}
    </table>
  </section>

  <section>
    <h2>Storlek</h2>
    <table>
      ${row(["Del", "På disk", "Komprimerad"], true)}
      ${row(["All kod (sidan, bakgrundstråden och 3D-byggaren)", kb(n.sizes.code.raw), kb(n.sizes.code.gz)])}
      ${row(["Utskärningsmodellen", kb(n.sizes.model.raw), kb(n.sizes.model.gz)])}
      ${row(["Läsmodellen (vinkel och form)", kb(n.sizes.reading.raw), kb(n.sizes.reading.gz)])}
      ${row(["Typsnitt (Instrument Serif)", kb(n.sizes.fonts.raw), kb(n.sizes.fonts.gz)])}
      ${row(["Allt som laddas för att göra en kopp", kb(["code", "model", "reading", "fonts"].reduce((a, k) => a + n.sizes[k].raw, 0)), kb(["code", "model", "reading", "fonts"].reduce((a, k) => a + n.sizes[k].gz, 0))])}
      ${row(["Exempelfoton (bara det du klickar på)", kb(n.sizes.examples.raw), kb(n.sizes.examples.gz)])}
    </table>
  </section>

</main>
${FOOTER}
</body>
</html>
`;
}

// The licences page (app/licenser.html, reached from the footer): privacy, and where every
// photo, model, typeface and library comes from, with its licence. Built from the about page's
// head, header and footer.
export function renderLicences(n, made = new Date()) {
  const examples = json(join(APP, "examples/manifest.json"));
  const main = `<main class="doc">
  <section class="hero">
    <p class="kicker">Källor och licenser</p>
    <h1>Vad SeeKopp bygger på, och vad som händer med ditt foto.</h1>
  </section>

  <section id="integritet">
    <h2>Integritet</h2>
    <p>Fotot du väljer läses och blir en 3D-kopp i din egen webbläsare. Det skickas aldrig någonstans, och sidan sparar ingenting: inga kakor, ingen statistik, inga konton. Det enda sidan hämtar är sina egna filer (koden, modellerna, typsnittet och exempelfotot du klickar på), från samma adress. Sidan ligger hos Cloudflare Pages, som likt alla webbvärdar kan se att en sida hämtas, men aldrig ditt foto.</p>
    <p>SeeKopp är gratis och tjänar inga pengar. Därför används också material vars licens bara tillåter icke-kommersiell användning; allt anges här nedan.</p>
  </section>

  <section id="kallor">
    <h2>Källor och licenser</h2>
    <h3>Exempelfotona</h3>
    <ul class="sources">
      ${examples.map((p) => `<li><a href="${esc(p.source)}" rel="noopener" target="_blank">${esc(p.label)}</a>: ${esc(p.credit)}, ${esc(p.license)}</li>`).join("\n      ")}
    </ul>
    <p class="note">Mumin-illustrationer © Moomin Characters; visas här bara för lokal testning.</p>
    <h3>Träning och mätning</h3>
    <ul class="sources">
      <li>Foton från <a href="https://commons.wikimedia.org" rel="noopener" target="_blank">Wikimedia Commons</a> (CC0, public domain, CC BY, CC BY-SA), med källa per foto.</li>
      <li>Foton via <a href="https://openverse.org" rel="noopener" target="_blank">Openverse</a>, med licens och källa per foto.</li>
      <li><a href="https://www.lvisdataset.org" rel="noopener" target="_blank">LVIS</a> (CC BY 4.0) på <a href="https://cocodataset.org" rel="noopener" target="_blank">COCO</a>-foton från Flickr med fri licens.</li>
      <li><a href="https://storage.googleapis.com/openimages/web/index.html" rel="noopener" target="_blank">Open Images</a> (masker CC BY 4.0, foton CC BY 2.0 från Flickr, med fotograf per foto).</li>
      <li>Foton från <a href="https://huggingface.co/datasets/Spawning/PD12M" rel="noopener" target="_blank">PD12M</a> och Megalith (CC0 och public domain), CommonCatalog (CC BY) och <a href="https://amazon-berkeley-objects.s3.amazonaws.com/index.html" rel="noopener" target="_blank">Amazon Berkeley Objects</a> (CC BY 4.0, © Amazon.com).</li>
      <li>Koppväggar uppmätta på 3D-modeller från Objaverse (CC BY), Toys4K (MIT) och Google Scanned Objects (CC BY 4.0).</li>
      <li><a href="https://www.ycbbenchmarks.com" rel="noopener" target="_blank">YCB</a> och <a href="https://research.google/blog/scanned-objects-by-google-research-a-dataset-of-3d-scanned-common-household-items/" rel="noopener" target="_blank">Google Scanned Objects</a> (CC BY 4.0): 3D-skannade muggar och riggfoton.</li>
    </ul>
    <h3>Byggt med</h3>
    <ul class="sources">
      <li>I sidan: <a href="https://github.com/Instrument/instrument-serif" rel="noopener" target="_blank">Instrument Serif</a> (SIL OFL 1.1), <a href="https://github.com/elalish/manifold" rel="noopener" target="_blank">manifold</a> (Apache 2.0, för utskriftsfilerna) och modellerna, byggda på MobileNetV3-Small (ImageNet-vikter, BSD-3).</li>
      <li>För träningen: PyTorch och torchvision (BSD-3), timm (Apache 2.0), BiRefNet (MIT) som lärare för maskerna, och DeepSeek som granskar dem.</li>
      <li>Allt med licens och länk samlas också i <code>mug-from-photo/LICENSES.md</code> i källkoden.</li>
    </ul>
  </section>
</main>`;
  return render(n, made)
    .replace(/<title>[^<]*<\/title>/, "<title>Källor och licenser – SeeKopp</title>")
    .replace(/<meta name="description" content="[^"]*">/, '<meta name="description" content="Integritet och licenser för SeeKopp: vad som händer med ditt foto, och varifrån fotona, modellerna och typsnittet kommer.">')
    .replaceAll("hur-funkar-det.html\">", "licenser.html\">").replace(/(og:url" content="[^"]*)hur-funkar-det\.html/, "$1licenser.html").replace(/(rel="canonical" href="[^"]*)hur-funkar-det\.html/, "$1licenser.html")
    .replace(/<meta property="og:title" content="[^"]*">/, '<meta property="og:title" content="Källor och licenser – SeeKopp">')
    .replace(/<script type="application\/json" id="numbers"[^>]*>[\s\S]*?<\/script>\n/, "")
    .replace(' aria-current="page"', "")
    .replace(/<main class="doc">[\s\S]*<\/main>/, main);
}

// The footer the pages share.
export const FOOTER = `<footer class="foot">
  <ul class="facts">
    <li><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5l7.5 4.2v8.6L12 20.5l-7.5-4.2V7.7zM12 12l7.5-4.3M12 12v8.5M12 12L4.5 7.7"/></svg>Från foto till 3D på under 3,5&nbsp;MB</li>
    <li><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 6c2.8-1.2 5.6-1 8.5 1 2.9-2 5.7-2.2 8.5-1v12.5c-2.8-1.2-5.6-1-8.5 1-2.9-2-5.7-2.2-8.5-1zM12 7v12.5"/></svg>Tränad på öppen data</li>
    <li><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5.5" y="11" width="13" height="9" rx="2"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/></svg>Fotot lämnar aldrig din dator</li>
  </ul>
  <p class="mark" aria-hidden="true"><svg viewBox="0 0 32 28"><path d="M22.3 12.6h1.2a3.3 3.3 0 0 1 0 6.6h-1.9" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M8.3 9.8l1.3 10.6a2.9 2.9 0 0 0 2.9 2.6h6a2.9 2.9 0 0 0 2.9-2.6l1.3-10.6z" fill="currentColor"/><ellipse cx="15.5" cy="9.8" rx="7.4" ry="3.4" style="fill: var(--bg)" stroke="currentColor" stroke-width="1.4"/><circle cx="17.6" cy="10.1" r="1.8" fill="currentColor"/></svg><span>SeeKopp</span></p>
  <nav class="links" aria-label="Mer">
    <a href="https://github.com/VidarSoder/jag-ar-en-tekanna" rel="noopener" target="_blank">Källkod på GitHub<svg class="gh" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg></a>
    <a href="licenser.html">Källor och licenser<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3.5h7l4 4v13H7zM14 3.5v4h4M9.5 12h6M9.5 15.5h6"/></svg></a>
  </nav>
</footer>`;

if (import.meta.url === `file://${process.argv[1]}`) {
  const n = compute(), made = new Date();
  writeFileSync(join(APP, "hur-funkar-det.html"), render(n, made));
  writeFileSync(join(APP, "licenser.html"), renderLicences(n, made));
  console.log("app/hur-funkar-det.html, app/licenser.html");
}
