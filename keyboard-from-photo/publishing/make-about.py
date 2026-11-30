"""SeeTangent's "Hur funkar det" page and its sources-and-licences page, made from the records:
the gold set (eval/gold/gold.json), the 3D gold (eval/references/boards/*/check.json, keys.json),
the description (description/: corpus, examples, mechanisms), the training sources
(training/sources/models3d.json), the token ledger (the keyboard part's usage, by its tag) and
the time log. No number on either page is typed by hand; run this again when the records change.
It also writes the step pictures (app/about/) from the office example's reference.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/publishing/make-about.py
"""

import datetime
import html
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter

PART = Path(__file__).resolve().parent.parent
ROOT = PART.parent
APP = PART / "app"
GOLD = PART / "eval" / "gold"
REFS = PART / "eval" / "references" / "boards"
DESC = PART / "description"
SITE = "https://tangent-xgm.pages.dev/"
STEP_BOARD = "office-black-100"
e = html.escape


def sv(n, digits=0):
    """A number the Swedish way: non-breaking space for thousands, decimal comma."""
    s = f"{n:,.{digits}f}".replace(",", " ").replace(".", ",")
    return s


def tokens():
    out = subprocess.run([str(ROOT / "token-accounting" / "bin" / "tokenledger"), "report", "--part", "keyboard", "--format", "json"],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def hours():
    total = 0.0
    for line in (ROOT / "time-tracking" / "records" / "time-log.jsonl").read_text().splitlines():
        if line.strip():
            entry = json.loads(line)
            if entry.get("activity", "").startswith("keyboard-from-photo") and entry.get("kind") == "agent-turn":
                total += entry["seconds"]
    return total / 3600


def reader_facts():
    """The reader the site ships (app/models/reader/model.json's run): its size, its teacher and its gold scores
    (training/runs/<run>/gold-scores.json); and pass 2's networks for the letters (app/models/pass-two/: their runs
    and their size together)."""
    model = json.loads((APP / "models" / "reader" / "model.json").read_text())
    run = model["run"]
    summary = json.loads((PART / "training" / "runs" / run / "gold-scores.json").read_text())["summary"]
    args = json.loads((PART / "training" / "runs" / run / "metrics.json").read_text())["args"]
    two = APP / "models" / "pass-two"
    teacher_raw = args.get("teacher") or "ingen"
    teachers = [t.strip() for t in teacher_raw.split(",") if t.strip()]
    teacher_sv = (", ".join(teachers[:-1]) + " och " + teachers[-1]) if len(teachers) > 1 else teacher_raw
    return {"run": run, "teacher": teacher_sv, "mb": (APP / "models" / "reader" / "model.bin").stat().st_size / 1e6,
            "letters": [json.loads((two / f"{n}.json").read_text())["run"] for n in ("aligner", "keys")],
            "lettersMb": sum((two / f"{n}.bin").stat().st_size for n in ("aligner", "keys")) / 1e6,
            **{k: summary[k]["mean"] for k in ("ref", "language", "size")}}


def square(img, side=520, fill=(29, 25, 22)):
    img = img.convert("RGB")
    img.thumbnail((side, side))
    canvas = Image.new("RGB", (side, side), fill)
    canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    return canvas


def step_pictures():
    """The office example at each step, square, for the steps' fixed boxes."""
    (APP / "about").mkdir(exist_ok=True)
    gold = json.loads((GOLD / "gold.json").read_text())
    entry = next(x for x in gold["keyboards"] if x["id"] == STEP_BOARD)
    photo = Image.open(GOLD / entry["photo"]).convert("RGB")
    mask = Image.open(GOLD / "masks" / f"{STEP_BOARD}.png").convert("L").resize(photo.size)
    dim = Image.blend(photo, Image.new("RGB", photo.size, (0, 0, 0)), 0.6)
    cut = Image.composite(photo, dim, mask)
    edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(7)), mask.filter(ImageFilter.MinFilter(7)))
    cut.paste(Image.new("RGB", photo.size, (60, 240, 140)), mask=edge)
    keys = Image.open(REFS / STEP_BOARD / "keys.jpg")
    compare = Image.open(REFS / STEP_BOARD / "compare.jpg")
    w = compare.width
    tile = compare.height // 3
    render = compare.crop((0, tile, w, 2 * tile))
    turntable = Image.open(REFS / STEP_BOARD / "turntable.jpg")
    tw, th = turntable.width // 3, turntable.height // 2
    view = turntable.crop((tw, 0, 2 * tw, th))
    pics = {"1-photo": photo, "2-outline": cut, "3-keys": keys, "4-model": render, "5-build": view}
    for name, img in pics.items():
        square(img, fill=(29, 25, 22) if name != "5-build" else (246, 245, 242)).save(APP / "about" / f"{name}.webp", quality=84, method=6)
    return entry


def head(title, description, path, extra_css=""):
    return f"""<!doctype html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} – SeeTangent</title>
<meta name="description" content="{description}">
<meta name="color-scheme" content="light">
<link rel="icon" href="favicon.ico" sizes="32x32">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="canonical" href="{SITE}{path}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="SeeTangent">
<meta property="og:url" content="{SITE}{path}">
<meta property="og:title" content="{title} – SeeTangent">
<meta property="og:description" content="{description}">
<meta property="og:image" content="{SITE}og.jpg">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:locale" content="sv_SE">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{SITE}og.jpg">
<link rel="preload" href="shell/fonts/instrument-serif-regular.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="shell/fonts/instrument-serif-italic.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="shell/base.css">
<link rel="stylesheet" href="shell/about.css">
<link rel="stylesheet" href="src/style.css">{extra_css}
"""


def stat(value, label):
    return f'<div class="stat"><b>{value}</b><span>{label}</span></div>'


def about(made):
    gold = json.loads((GOLD / "gold.json").read_text())
    everything = gold["keyboards"] + gold["wide"]
    nordic = sum("nordic" in x.get("tags", []) for x in everything) + sum(
        1 for x in everything if "nordic" not in x.get("tags", []) and ("swedish" in x["id"] or "norwegian" in x["id"]))
    apple = sum("apple" in x.get("tags", []) for x in everything)
    polygons = sum(any(f.startswith("polygon") for f in x.get("fixes", [])) for x in everything)
    refs = []
    private = {x["id"] for x in gold.get("private", [])}     # scored on photos only we have: not on the page
    for board in sorted(REFS.iterdir()):
        if (board / "check.json").exists() and board.name not in private:
            check = json.loads((board / "check.json").read_text())
            name = next((x["title_sv"] for x in everything if x["id"] == board.name), board.name)
            refs.append((board.name, name, check))
    mean_iou = sum(c["iou"] for _, _, c in refs) / len(refs)
    corpus = len(list((DESC / "corpus").glob("*.json")))
    corpus_apple = len(list((DESC / "corpus").glob("apple-*.json")))
    mechanisms = json.loads((DESC / "mechanisms.json").read_text())
    mech_count = len(mechanisms.get("mechanisms", mechanisms))
    sourced = 0
    def count(o):
        nonlocal sourced
        if isinstance(o, dict):
            if o.get("basis") in ("datasheet", "standard", "patent") and "value" in o:
                sourced += 1
            for v in o.values():
                count(v)
        elif isinstance(o, list):
            for v in o:
                count(v)
    count(mechanisms)
    models3d = json.loads((PART / "training" / "sources" / "models3d.json").read_text())
    reader = reader_facts()
    led = tokens()
    total_tokens = led["total"]["total"]
    by_model = [(r["model"], r["total"], r["requests"]) for r in led["rows"]]
    step_entry = step_pictures()
    office = next(c for i, _, c in refs if i == STEP_BOARD)
    office_fit = json.loads((REFS / STEP_BOARD / "keys.json").read_text())

    rows = "\n".join(
        f'<tr><th scope="row">{e(name)}</th><td>{sv(c["keys"])}</td><td>{sv(c["footprintMm"]["width"])} × {sv(c["footprintMm"]["depth"])} mm</td><td>{sv(c["iou"] * 100, 1)} %</td></tr>'
        for _, name, c in refs)
    token_rows = "\n".join(f'<tr><th scope="row">{e(m)}</th><td>{sv(n)}</td><td>{sv(t)}</td></tr>' for m, t, n in by_model)

    numbers = {"gold": len(everything), "main": len(gold["keyboards"]), "wide": len(gold["wide"]), "references": len(refs),
               "meanIou": round(mean_iou, 4), "corpus": corpus, "mechanisms": mech_count, "tokens": total_tokens}
    page = head("Hur funkar det", "Hur SeeTangent gör ett 3D-tangentbord av ett foto, tangent för tangent: guldet, läsningen, bygget och siffrorna.",
                "hur-funkar-det.html")
    page += f"""<script type="application/json" id="numbers" data-made="{made}">{json.dumps(numbers)}</script>
</head>
<body class="about">
<!--shell:top hur-funkar-det-->

<main class="doc">
  <section class="hero">
    <p class="kicker">Hur funkar det</p>
    <h1>Från ett foto till ett 3D-tangentbord, tangent för tangent.</h1>
    <p class="lede">SeeTangent läser ditt tangentbord direkt i webbläsaren, tangent för tangent: layout, språk, färgschema, enskilda accenttangenter, RGB-belysning, vred och specialtangenter. Exemplen på startsidan är byggda för hand som facit. Dina egna foton läses direkt i din webbläsare.</p>
    <div class="stats">
      {stat(sv(len(everything)), "tangentbord i guldsetet, fritt licensierade foton")}
      {stat(sv(len(refs)), "byggda i 3D från sina foton, tangent för tangent")}
      {stat(f"{sv(mean_iou * 100, 1)} %", "av konturen träffar fotot, i snitt")}
      {stat(sv(corpus), "riktiga tangentbord som beskrivningen klarar")}
    </div>
  </section>

  <nav class="chapters" aria-label="Delar">
    <a href="#sa-funkar-det" class="c1"><b>1</b> Så funkar det</a>
    <a href="#guldet" class="c2"><b>2</b> Guldet</a>
    <a href="#beskrivningen" class="c3"><b>3</b> Vägen framåt</a>
  </nav>

  <section class="part p1">
    <header class="chapter c1" id="sa-funkar-det"><span class="big">1</span><div><p class="kicker">Del 1 av 3</p><h2>Så funkar det</h2><p>Fem steg från ett foto till ett tangentbord du kan vrida på. Här med ett svart kontorstangentbord.</p></div></header>
    <ol class="steps">
      <li class="step"><figure class="shot"><img src="about/1-photo.webp" alt="Exempelfotot: ett svart kontorstangentbord på ett bord" width="520" height="520" decoding="async"></figure><div><h3><span class="no">1</span>Fotot</h3><p class="sum">Ett vanligt foto av ett tangentbord, ovanifrån eller snett.</p><p class="fact">{e(step_entry["credit"])}, {e(step_entry["license"])}.</p></div></li>
      <li class="step"><figure class="shot"><img src="about/2-outline.webp" alt="Samma foto där allt utom tangentbordet är nedtonat, med konturen inritad" width="520" height="520" decoding="async"></figure><div><h3><span class="no">2</span>Konturen</h3><p class="sum">Tangentbordet skärs ut ur fotot, utan sladd.</p><p class="fact">I guldsetet granskas varje kontur för hand; {sv(polygons)} av {sv(len(everything))} fick ritas om där fotot lurade ögat (vitt mot vitt, trä mot trä).</p></div></li>
      <li class="step"><figure class="shot"><img src="about/3-keys.webp" alt="Varje tangent inritad över fotot" width="520" height="520" decoding="async"></figure><div><h3><span class="no">3</span>Tangenterna</h3><p class="sum">Layouten passas in på fotot så att varje tangent hamnar på sin knapp och glipan mellan dem på mörka fogar.</p><p class="fact">{sv(office["keys"])} tangenter, {sv(office_fit["pxPerU"], 1)} pixlar per tangentbredd.</p></div></li>
      <li class="step"><figure class="shot"><img src="about/4-model.webp" alt="Det byggda tangentbordet sett genom samma kamera som fotot" width="520" height="520" decoding="async"></figure><div><h3><span class="no">4</span>3D-modellen</h3><p class="sum">Varje tangent byggs med sin profil, sin färg och sitt tryck, på sin brytare, i ett hölje i rätt storlek.</p><p class="fact">{sv(office["footprintMm"]["width"])} × {sv(office["footprintMm"]["depth"])} mm, {sv(office["triangles"])} trianglar. Konturen träffar fotot till {sv(office["iou"] * 100, 1)} %.</p></div></li>
      <li class="step"><figure class="shot"><img src="about/5-build.webp" alt="Tangentbordet i 3D, snett ovanifrån" width="520" height="520" decoding="async"></figure><div><h3><span class="no">5</span>Bygget</h3><p class="sum">Först ritas tangentbordets plan på skrivbordsmattan. Sedan växer varje del fram i en sprängskiss: höljet, lagren, brytarna (eller gummikupolerna) och tangenterna överst. Så monteras det nerifrån och upp: lagren faller på plats, brytarna klickar ner i plattan och varje tangent landar på sin brytare. Det skriver SEETANGENT, och har en tangent något eget, som en fläck, en dekal eller slitet tryck, läggs fotots eget tryck på just den. Ett eget foto byggs, också det i webbläsaren, av det läsaren läste; går det inte att läsa, får det vårt standardtangentbord.</p><p class="fact">Höljet, varje lager och varje tangents brytare och tangent är egna delar i modellen. Det inre syns sällan på ett foto; då byggs det som sådana tangentbord brukar vara byggda, och det står att det är antaget.</p></div></li>
    </ol>
  </section>

  <section class="part p2">
    <header class="chapter c2" id="guldet"><span class="big">2</span><div><p class="kicker">Del 2 av 3</p><h2>Guldet</h2><p>Facit som varje ändring mäts mot: foton med granskade svar, och tangentbord byggda för hand.</p></div></header>
    <div class="stats">
      {stat(sv(len(gold["keyboards"])), "i huvudsetet")}
      {stat(sv(len(gold["wide"])), "svåra fall i det breda setet")}
      {stat(sv(apple), "från Apple")}
      {stat(sv(nordic), "med nordisk layout")}
    </div>
    <p>Alla foton är fritt licensierade, och inget av dem används någonsin i träningen. Varje kontur är granskad för hand. De tangentbord som byggts i 3D är lästa tangent för tangent från sina foton, med det som faktiskt står på varje tangent, också slitna och utbytta.</p>
    <table>
      <tr><th>Tangentbord</th><th>Tangenter</th><th>Storlek</th><th>Kontur mot fotot</th></tr>
{rows}
    </table>
  </section>

  <section class="part p3">
    <header class="chapter c3" id="beskrivningen"><span class="big">3</span><div><p class="kicker">Del 3 av 3</p><h2>Beskrivningen och vägen framåt</h2><p>Ett språk för vilket tangentbord som helst, och modeller som ska lära sig läsa dem.</p></div></header>
    <div class="stats">
      {stat(sv(corpus), "riktiga tangentbord provade mot beskrivningen")}
      {stat(sv(corpus_apple), "av dem från Apple")}
      {stat(sv(mech_count), "sorters mekanik, med mått från datablad")}
      {stat(sv(len(models3d["models"])), "fria 3D-modeller att träna på")}
    </div>
    <p>Beskrivningen säger allt som behövs för att bygga ett tangentbord: storlek och layout, varje tangent med sin plats, sin form, sitt tryck och sin färg, tangenternas profil, höljet och det som sitter inuti. Varje värde säger varifrån det kommer: sett på fotot, uppmätt, från tillverkaren eller antaget. Kan något inte ses används en rimlig standard, och det står att den är antagen.</p>
    <p>Läsaren i webbläsaren ({e(reader["run"])}, {sv(reader["mb"], 1)} MB) säger vilket tangentbord fotot visar, var det ligger och hur det ser ut. Den är en liten modell som har lärt sig av en stor: lärarmodellen ({e(reader["teacher"])}) är för stor för en webbläsare, så den lilla tränades att svara som den på varje träningsfoto. På guldfotona, som ingen av dem tränats på, känner den igen layouten i {sv(reader["ref"] * 100)} %, språket i {sv(reader["language"] * 100)} % och storleken i {sv(reader["size"] * 100)} % av fallen. Känner den inte igen tangentbordet väljer den den layout det liknar mest i stället för ett rutnät. Ovanpå den kör två modeller till i steg 2 ({e(" och ".join(reader["letters"]))}, {sv(reader["lettersMb"], 1)} MB): den ena rätar ut tangentbordet och passar in varje enskild tangent, och den andra läser varje tangent för sig – språkspecifika bokstäver som Å, Ä, Ö, Ø, Æ, Ü och ß, egna tangentfärger, regnbågs- och RGB-belysning, vred, klistermärken, logotyper och tryck på höljet, specialtangenter, saknade tangenter, slitet tryck och extra breda höljeskanter. Tangenternas färger avgörs av tre röster tillsammans: läsarens färger för bokstäver och övriga tangenter, tangentläsarens svar för varje tangent och den vanligaste färgen på tangentens ovansida i själva fotot. Trycket på höljet är fotots egna bildpunkter, där de skiljer sig från höljets färg; på mörka höljen sorteras ljusa prickar från blank plast bort, och fotots egna F-tangenter får inte följa med. Apples stora tangentbord har läsaren inget namn för utan tar dem för vanliga fullstora; där avgör knapparnas platser på fotot om det är ett Mac-tangentbord. Det är inte rätt på alla tangentbord; ojämnt ljus, reflexer och färgat ljus lurar den ibland. På delade tangentbord passas varje halva in för sig, och där läses bara tangenternas färger och saknade tangenter, när halvan passar tydligt nog. På dina egna foton kan du också öppna en sprängskiss över alla lager och ladda ner modellen som GLB, STL i millimeter för 3D-skrivare eller JSON. Delade tangentbord visas direkt som två förhandsvisningsbilder sida vid sida, medan 3D- och animationsmotorn laddas i bakgrunden så att du kan bläddra utan fördröjning. En ny modell tas i bruk först när den är bättre på våra mätpunkter.</p>
  </section>

  <section>
    <h2>Siffrorna</h2>
    <p>Allt arbete med SeeTangent hittills, räknat ur projektets egna loggar.</p>
    <div class="stats">
      {stat(sv(total_tokens), "tokens, varje anrop loggat")}
      {stat(f"{sv(hours(), 1)} h", "arbetstid")}
    </div>
    <table>
      <tr><th>Modell</th><th>Anrop</th><th>Tokens</th></tr>
{token_rows}
    </table>
  </section>
</main>
<!--shell:foot hur-funkar-det-->
</body>
</html>
"""
    (APP / "hur-funkar-det.html").write_text(page)


def licences(made):
    examples = json.loads((APP / "examples" / "examples.json").read_text())
    live_path = APP / "examples" / "live.json"
    if live_path.exists():
        examples = examples + json.loads(live_path.read_text())
    rows = "\n".join(
        f'<tr><th scope="row">{e(x["name"].removesuffix(" (provas direkt)"))}<small>{e(x["credit"])}</small></th><td>{e({"Public domain": "Allmän egendom"}.get(x["license"], x["license"]))}</td><td><a href="{e(x["source"])}" rel="noopener" target="_blank">Källa</a></td></tr>'
        for x in examples)
    page = head("Källor och licenser", "Varifrån SeeTangents foton, typsnitt och verktyg kommer, deras licenser, och hur ditt foto hanteras.", "licenser.html")
    page += f"""<meta name="made" content="{made}">
</head>
<body class="about">
<!--shell:top licenser-->

<main class="doc">
  <section class="hero">
    <p class="kicker">Källor och licenser</p>
    <h1>Varifrån allt kommer.</h1>
    <p class="lede">SeeTangent bygger på andras fria arbete. Här står vem som gjort vad och på vilka villkor.</p>
  </section>

  <section id="integritet">
    <h2>Ditt foto</h2>
    <p>Fotot du väljer läses i din webbläsare och lämnar inte din dator, om du inte själv trycker Dela. Då skickas en beskuren och förminskad kopia (768 pixlar, utan platsuppgifter), en förhandsvisningsbild av 3D-modellen och det appen läste av till Delade, där alla kan se dem, efter att vi har kollat att fotot visar ett tangentbord. Du kan ta bort det igen från samma webbläsare. Inget annat sparas och inget spåras. Sidan hämtas från Cloudflare, som för vanliga loggar över besök.</p>
  </section>

  <section>
    <h2>Exemplen</h2>
    <p>Exempelfotona är fritt licensierade. Deras 3D-modeller är byggda från fotona och får samma licens som sitt foto.</p>
    <table>
      <tr><th>Tangentbord</th><th>Licens</th><th></th></tr>
{rows}
    </table>
  </section>

  <section>
    <h2>Typsnitt, verktyg och skrivbordet</h2>
    <table>
      <tr><th>Vad</th><th>Licens</th><th></th></tr>
      <tr><th scope="row">Instrument Serif<small>Rubrikernas typsnitt</small></th><td>SIL Open Font License 1.1</td><td><a href="https://github.com/Instrument/instrument-serif" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">Noto Sans, Noto Sans Symbols 2, Noto Sans Math, Noto Sans JP<small>Trycket på tangenterna (Noto Sans JP: japanska tecken)</small></th><td>SIL Open Font License 1.1</td><td><a href="https://github.com/notofonts" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">DM Serif Display, Space Mono, Varela Round, Bebas Neue, Pacifico, Press Start 2P, UnifrakturMaguntia, Gochi Hand<small>Egna tryck på tangenter</small></th><td>SIL Open Font License 1.1</td><td><a href="https://github.com/google/fonts" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">Font Awesome Free 6.7.2, Fonticons<small>Ikoner på tangenter och klistermärken</small></th><td>SIL Open Font License 1.1 (typsnitten), CC BY 4.0 (ikonerna)</td><td><a href="https://fontawesome.com" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">model-viewer 3.5.0<small>Visar 3D-modellen (med three.js, MIT)</small></th><td>Apache 2.0</td><td><a href="https://github.com/google/model-viewer" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">Walnut Veneer, Poly Haven<small>Skrivbordets valnöt</small></th><td>CC0</td><td><a href="https://polyhaven.com/a/walnut_veneer" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">Poly Wool Herringbone, Poly Haven<small>Skrivbordsmattans ylle</small></th><td>CC0</td><td><a href="https://polyhaven.com/a/poly_wool_herringbone" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">QMK Firmware<small>Tangentlägen och standardtryck för delade och ergonomiska tangentbord</small></th><td>GPL 2.0</td><td><a href="https://github.com/qmk/qmk_firmware" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">ZMK Firmware, Kinesis Adv360 ZMK<small>Tangentlägen för Glove80 och Advantage360</small></th><td>MIT</td><td><a href="https://github.com/zmkfirmware/zmk" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">Bazecor, Dygma<small>Tangentläget för Dygma Defy</small></th><td>GPL 3.0</td><td><a href="https://github.com/Dygmalab/Bazecor" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">Dactyl keyboard, Tom Short<small>Tangenternas lägen på Dactyl-ManuForm</small></th><td>AGPL 3.0</td><td><a href="https://github.com/tshort/dactyl-keyboard" rel="noopener" target="_blank">Källa</a></td></tr>
      <tr><th scope="row">keyboard-layout-editor<small>Space-cadet och Commodore</small></th><td>MIT</td><td><a href="https://github.com/ijprest/keyboard-layout-editor" rel="noopener" target="_blank">Källa</a></td></tr>
    </table>
  </section>
</main>
<!--shell:foot licenser-->
</body>
</html>
"""
    (APP / "licenser.html").write_text(page)


if __name__ == "__main__":
    made = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    about(made)
    licences(made)
    print("hur-funkar-det.html, licenser.html, about/ written", made)
