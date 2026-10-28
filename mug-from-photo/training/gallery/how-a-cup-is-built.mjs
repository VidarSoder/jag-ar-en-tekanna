// The gallery's "Så blir fotot en kopp" tab: the app's path from photo to 3D cup, step by step,
// with the functions and files each step runs, why it is done that way and what could be used
// instead, then the other ways to build a cup from one photo. The text is Swedish (it is read
// on a page); the code names are left as they are. Numbers come from the records.

import { readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const sv = (v, d = 0) => Number(v).toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (v) => `${sv(100 * v, 1)} %`;
const kb = (bytes) => `${sv(bytes / 1024)} kB`;
const code = (s) => `<code>${s}</code>`;

// part: mug-from-photo/. Returns { title, intro, body, count } for the gallery's section().
export function howACupIsBuilt(part) {
  const size = (p) => statSync(join(part, p)).size;
  const history = readFileSync(join(part, "eval/history.jsonl"), "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const last = (series) => history.filter((h) => h.series === series).at(-1);
  const gold = last("app+learned"), ycb = last("app+learned@ycb");
  const refs = JSON.parse(readFileSync(join(part, "eval/handmade/scoring/baseline.json"), "utf8")).summary;

  const steps = [
    {
      title: "Fotot läses in",
      what: "Fotot avkodas i en bakgrundstråd, vänds rätt och görs i två storlekar: en liten (högst 512 pixlar på längden) som läses, och en större som trycket på koppen tas från.",
      calls: [
        ["app/src/main.js", "fromPhoto", "sidans start: allt nedan beställs härifrån"],
        ["app/src/pipeline/client.js", "photoInWorker", "skickar jobbet \"photo\" till bakgrundstråden"],
        ["app/src/pipeline/worker.js", "jobb \"photo\"", "bakgrundstråden (en web worker)"],
        ["app/src/capture/load-photo.js", "loadPhoto", "createImageBitmap, ritar till högst 2048 pixlar"],
        ["app/src/capture/shrink.js", "shrinkRgba", "förminskar till 512 med samma filter som träningsfotona (PIL:s bilinjära)"],
      ],
      why: "Sidan själv gör nästan inget, så den hackar aldrig. Samma förminskning som vid träningen gör att modellerna ser fotot som de lärt sig se det; med webbläsarens egen förminskning läste sidan sämre på guldmuggarna.",
      instead: "Läsa i full upplösning (långsammare, modellerna är tränade på 224–384 pixlar), eller WebCodecs för avkodningen (ingen skillnad i resultat).",
    },
    {
      title: "Utskärningen: vilka pixlar är koppen",
      what: `En liten tränad modell ger ett ja eller nej per pixel: koppen (med handtaget) eller inte. Den körs på grafikkortet (WebGPU), annars i JavaScript; svaret är detsamma.`,
      calls: [
        ["app/src/pipeline/worker.js", "jobb \"read\"", ""],
        ["app/src/reading/cutout-gpu.js", "createCutoutGpu", "modellen som WebGPU-program"],
        ["app/src/reading/cutout-net.js", "cutOutAsync / cutOut", "kör modellen, tröskel på 0,5"],
        ["app/models/cutout/model.bin, model.json", "", `vikterna (${kb(size("app/models/cutout/model.bin"))}): MobileNetV3-Small:s första del och en egen lätt avkodare`],
        ["training/train-cutout.py", "", "tränar den på riktiga foton med granskade masker och syntetiska scener (training/synth/)"],
      ],
      why: "Allt som följer mäter koppens kontur, så den måste vara rätt. En liten modell räcker och körs på några tiotal millisekunder.",
      instead: "Större allmänna modeller som SAM eller BiRefNet (vår lärarmodell, ~180 MB) ritar bättre kanter men är 50–200 gånger större. MobileNetV4-Conv-Small som grund i stället för V3-Small: bättre på ImageNet men ungefär tre gånger så mycket räknande per bild och en och en halv gånger så stor; värt ett försök, inte självklart bättre för just koppar. Färgtrösklar (sidans gamla väg, readPhoto i photo-reader.js) finns kvar som reserv men missar vitt på vitt. Svagheten i dag: skuggor och speglingar som rör koppen tas med (den gröna Mumin-muggen); därför tränas nu scener med just det.",
    },
    {
      title: "Läsmodellen: en första gissning",
      what: "En andra tränad modell tittar på fotot och utskärningen och gissar kamerans vinkel, var botten och kanten sitter, profilen och handtaget. Appen använder bara vinkeln: passningen putsar sedan inom ±8° från den. Ser modellen koppen rakt uppifrån (över 65°) avvisas fotot.",
      calls: [
        ["app/src/reading/reading-net.js", "readingInput, readingResult", "bilden in, siffrorna ut"],
        ["app/src/reading/cutout-gpu.js", "createReadingGpu", "samma modell på WebGPU"],
        ["app/models/reading/model.bin, model.json", "", `vikterna (${kb(size("app/models/reading/model.bin"))}): MobileNetV3-Small`],
        ["training/train-reading.py", "", "tränas på syntetiska scener där svaret är känt exakt"],
      ],
      why: "Att söka vinkeln från noll i alla foton tar tid och fastnar ibland i fel dal; en gissning gör sökningen kort och stadig.",
      instead: `Att låta modellens profil bli formen direkt (snabbare, men sämre än passningen på referensmuggarna: den läser höga raka muggar som låga). En större modell, eller en djupmodell (t.ex. Depth Anything V2 small, ~100 MB) som extra ledtråd till vinkeln.`,
    },
    {
      title: "Konturen mäts",
      what: "Utskärningen blir ett fåtal mått: koppens bredd rad för rad på sidan utan handtag, botten kolumn för kolumn, toppens rad, axeln, vilken sida handtaget sitter på, rader som något framför döljer, och kantens framsida inne i konturen.",
      calls: [
        ["app/src/reading/photo-reader.js", "readWithCutoutAsync → interpretSteps", "allt mätande"],
        ["", "mainComponent, close3", "den största sammanhängande biten, små hål fyllda"],
        ["", "holeAxis", "axeln ur hålet genom handtaget; läses också med axeln från kant- och bottenraderna, och den läsning vars kopp täcker minst bakgrund vinner"],
        ["", "hiddenRows, hiddenColumns", "rader och kolumner där något står framför koppen"],
        ["app/src/reading/rim-edge.js", "rimFront", "kantens framsida: läppen mot insidan, som låser vinkeln vid kanten"],
      ],
      why: "Passningen jämför sin ritade kopp med de här måtten tusentals gånger; få och rena mått gör det snabbt.",
      instead: "Att jämföra hela masker pixel för pixel (långsammare, känsligare för en trasig utskärning).",
    },
    {
      title: "Formen passas: analys genom syntes",
      what: "En kopp är en rotationskropp: en profil av 16 radier vriden runt en axel. Passningen gissar profil och kamera, ritar konturen den skulle ge (som en union av ellipser, en per höjd), jämför med fotots och rättar radierna efter hur för bred eller smal ritningen är på varje höjd. Vinkeln och kantens rad söks med gyllene snittet. Fem passningar körs sida vid sida: en fri form och en rak vägg sedd från fyra kameraavstånd (perspektiv); den raka väggen vinner om den förklarar konturen nästan lika bra.",
      calls: [
        ["app/src/reading/body-fit.js", "fitBody", "sökningen över vinkel och kantens rad"],
        ["", "drawOutline", "konturen en gissning ger, med perspektiv"],
        ["", "correctProfile, smooth", "rättar radierna och jämnar ut dem"],
        ["", "outlineError", "hur långt den ritade konturen är från fotots"],
        ["app/src/reading/photo-reader.js", "fitJobs, straightWalls", "de fem passningarna och valet mellan dem"],
        ["app/src/pipeline/fit-worker.js", "", "passningarna i egna trådar, samtidigt"],
      ],
      why: "Geometrin är exakt för rotationskroppar och kräver ingen träning för formen, så den fungerar på koppar ingen modell sett. Den ger alltid en kopp som går att bygga.",
      instead: "Samma sak med en deriverbar renderare (gradienter i stället för sökning, på WebGPU): snabbare och kan passa fler saker samtidigt, t.ex. kamerans avstånd. Eller att hämta närmaste av 302 uppmätta riktiga koppväggar (training/synth/profile-bank.json) och bara justera den. Svagheten i dag: konturen ensam skiljer dåligt en hög kopp rakt från sidan från en låg sedd uppifrån; kantens framsida hjälper, men profilfelet på referensmuggarna är fortfarande " + pct(refs.meanProfileError) + ".",
    },
    {
      title: "Handtaget",
      what: "Det som sticker ut utanför den passade kroppen på handtagssidan är handtaget. En kurva med fästen upptill och nedtill, utsträckning, form, lutning och tjocklek passas mot de pixlarna.",
      calls: [
        ["app/src/reading/photo-reader.js", "readHandle", "pixlarna utanför kroppen, och om det är ett handtag alls"],
        ["app/src/reading/handle-fit.js", "fitHandle, handleCurve", "passar kurvan"],
      ],
      why: "Ett handtag är ett rör längs en kurva; några få tal räcker för att bygga det.",
      instead: "Att skelettera handtagets pixlar till en mittlinje direkt, eller låta läsmodellen ge kurvan. Ett handtag som pekar mot kameran syns knappt och går inte att mäta bra ur ett enda foto.",
    },
    {
      title: "Färgerna",
      what: "Glasyrens färg tas ur fotot för utsidan, insidan, kanten och handtaget. Trycket på utsidan (mönster, bilder) tas inte som färg: fotot projiceras på koppen när den visas.",
      calls: [["app/src/reading/photo-reader.js", "readColours, handleColour", ""]],
      why: "Fyra färger räcker för att rita koppen; trycket kommer från fotot självt.",
      instead: "En textur bakad i förväg (print-texture.js gör det för nedladdningen). Svagheten i dag: ett smalt mörkt band vid kanten (den vita emaljmuggen) blir inte en egen färg.",
    },
    {
      title: "Grindarna",
      what: "Läsningen avvisas hellre än att bli fel: om den passade koppen missar konturen med mer än 2 % av höjden, om den är för bred och platt för att vara sedd från sidan, eller om läsmodellen ser den uppifrån.",
      calls: [["app/src/reading/photo-reader.js", "choose, MAX_FIT_RMS, FROM_ABOVE", "meddelandet på svenska går till sidan"]],
      why: "Ett ärligt \"inte en kopp\" är bättre än en konstig kopp.",
      instead: "Mjukare grindar som bygger ändå och säger hur säker läsningen är.",
    },
    {
      title: "Beskrivningen: mug/1",
      what: "Allt som lästs blir en liten beskrivning: 16 radier, väggens och golvets tjocklek, läppen, foten, handtagets kurva, tjocklek och bredd, och fyra färger. Den kontrolleras innan något byggs.",
      calls: [["app/src/description/mug.js", "validate, radiusAt", "formatet och dess gränser"]],
      why: "Läsning och bygge talar bara genom den: varje del kan bytas utan den andra, och en beskrivning är några hundra byte.",
      instead: "Ett nät eller en volym direkt ur fotot (se nedan): fritt i form, men inte redigerbart och svårt att skriva ut.",
    },
    {
      title: "Bygget: från beskrivning till 3D",
      what: "Kroppens tvärsnitt (yttervägg, rundad läpp, innervägg, golv med hålkäl) ritas i 2D och vrids runt axeln i 96 steg. Handtaget blir ett rör med superellipsformat snitt längs en mjuk kurva genom dess punkter, med ändarna nedsänkta i väggen. Skalan sätts så att längsta sidan blir 80 mm. Sedan bakas skuggningen (ambient occlusion) och en mjuk skugga under koppen.",
      calls: [
        ["app/src/pipeline/client.js", "buildInWorker, shadeInWorker", "jobben \"build\" och \"shade\""],
        ["app/src/building/mesh.js", "buildMesh → geometry", "kropp och handtag till ett nät, utan boolesk union (millisekunder)"],
        ["app/src/building/solid.js", "bodyProfile, handleTube, printScale", "tvärsnittet, röret, skalan"],
        ["app/src/building/occlusion.js", "occlusionAt", "den bakade skuggningen"],
        ["app/src/building/render-mesh.js", "renderMesh", "normaler och skuggan under"],
      ],
      why: "Allt är räknat ur beskrivningen på ett par millisekunder, utan bibliotek. Kropp och handtag som möts inne i väggen ser ut som en kropp när de ritas.",
      instead: "En riktig union till en enda tät kropp (solid.js buildSolid med manifold, som träningen använder): rätt för 3D-utskrift men ~1 s och ett WebAssembly-bibliotek på sidan. Eller en volym (signed distance field) som görs om till nät med marching cubes: fria former och mjuka hålkälar, men tyngre.",
    },
    {
      title: "Visningen och nedladdningen",
      what: "Koppen ritas med egna WebGL2-program: glaserad keramik, den bakade skuggningen och fotots tryck projicerat på utsidan per pixel. Den \"skrivs ut\" upp från bordet, visas först från fotots vinkel och vrids mot handtaget. Nedladdningen är en GLB, med eller utan fotots tryck som textur, eller en 3MF eller STL för 3D-utskrift.",
      calls: [
        ["app/src/building/viewer.js", "createViewer, show", "ritningen och vridningen"],
        ["app/src/building/print-texture.js", "projectPrint", "trycket som textur för nedladdningen"],
        ["app/src/building/export.js", "toGlb, to3mf, toStl", "GLB att titta på; 3MF och STL för utskrift"],
        ["app/src/building/solid.js", "buildSolid", "för utskriften: kropp och handtag förenade till en tät kropp med manifold (WebAssembly, laddas först vid utskriftsnedladdningen)"],
      ],
      why: "Tre små program i stället för ett 3D-bibliotek på ~700 kB.",
      instead: "three.js eller model-viewer: färdiga och rika, men större.",
    },
  ];

  const alternatives = [
    ["Det appen gör: läsa en rotationskropp och bygga den", "Exakt för runda koppar, liten (beskrivningen är några hundra byte), alltid byggbar och utskrivbar, allt i webbläsaren", "Bara runda koppar; formen hänger på en ren kontur och rätt vinkel", "~3 MB totalt"],
    ["Läsmodellens profil direkt", "En enda körning, inget sökande", "Sämre än passningen på riktiga foton i dag: läser höga raka muggar som låga", "redan i appen"],
    ["Närmaste riktiga koppvägg ur en bank (302 uppmätta)", "Alltid en verklig form, stadig när konturen är dålig", "Bara former som finns i banken; behöver ändå vinkel och skala", "~50 kB"],
    ["Deriverbar rendering", "Passar profil, kamera, avstånd och handtag samtidigt med gradienter; snabbare och mer exakt sökning", "Mer kod att skriva och testa; kräver WebGPU för fart", "ingen modell"],
    ["Djupmodell (t.ex. Depth Anything V2 small) plus rotationssymmetri", "Djupet ger vinkel och avstånd direkt, även när konturen är tvetydig", "~100 MB att ladda, långsam utan grafikkort; ser bara framsidan", "~100 MB"],
    ["Allmän 3D-från-ett-foto (TripoSR, InstantMesh, Hunyuan3D)", "Vilken form som helst, även fyrkantiga och skeva koppar", "Hundratals MB till flera GB, behöver en server med grafikkort, så fotot lämnar datorn; baksidan gissas; näten är grova och sällan utskrivbara utan lagning", "0,5–5 GB"],
    ["Flera foton eller en film (fotogrammetri)", "Den riktiga formen, även baksidan", "Mer jobb för användaren, långsammare", "beror på"],
  ];

  const body = `
<p class="lead">Kort svar på om det här är det bästa sättet: för koppar, ja i grunden. Nästan alla koppar är rotationskroppar, och då räcker en profil och en kamera för att beskriva dem exakt, i några hundra byte, så att resultatet alltid går att bygga och skriva ut, helt i webbläsaren. Det som brister i dag är inte bygget utan läsningen före: utskärningen (skuggor och speglingar) och att konturen ensam inte skiljer höjd från vinkel. Där finns bättre verktyg att lägga till (se längst ner), inte att byta till.</p>
<p class="lead">Läget nu: guldmuggarna ${gold ? `${sv(gold.read)} av ${sv(gold.mugs)} lästa, överlapp ${pct(gold.meanIou)}` : "–"}; riggfotona med exakt 3D-facit (YCB) ${ycb ? `vinkelfel ±${sv(ycb.meanTiltErr, 1)}°, profilfel ${pct(ycb.meanProfileErr)}` : "–"}; referensmuggarna vinkelfel ±${sv(refs.meanTiltError, 1)}°, profilfel ${pct(refs.meanProfileError)}.</p>
<ol class="steps">
${steps.map((s) => `<li><h3>${s.title}</h3><p>${s.what}</p>
<div class="scroll"><table class="calls"><tr><th>Fil</th><th>Funktion</th><th>Vad</th></tr>${s.calls.map(([file, fn, note]) => `<tr><td>${file ? code(file) : ""}</td><td>${fn ? code(fn) : ""}</td><td>${note}</td></tr>`).join("")}</table></div>
<p><b>Varför:</b> ${s.why}</p><p><b>I stället:</b> ${s.instead}</p></li>`).join("\n")}
</ol>
<h3 class="sub">Andra sätt att bygga en kopp ur ett foto</h3>
<div class="scroll"><table class="alts"><tr><th>Sätt</th><th>Bra</th><th>Dåligt</th><th>Storlek</th></tr>
${alternatives.map((a) => `<tr>${a.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("\n")}</table></div>
<p class="lead">Det som troligen lyfter mest, i ordning: utskärning som inte tar med skuggor och speglingar (tränas nu), en deriverbar passning som också passar kamerans avstånd (nära telefonfoton), och banken av riktiga koppväggar som stöd när konturen är tvetydig. En allmän 3D-modell skulle göra appen tusen gånger större och skicka fotot till en server, för en form som för koppar oftast blir sämre.</p>`;

  return { title: "Så blir fotot en kopp", intro: "Steg för steg vad som händer från att ett foto väljs till att koppen syns, vilka funktioner och filer som gör det, varför, och vad som kunde användas i stället.", body, count: steps.length };
}
