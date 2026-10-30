"""The gold gallery: every gold keyboard with its checked mask, suggested corners, licence and
review status, on one page (Swedish, like all UI). Written to gallery/ (git-ignored, made again
from gold.json, the photos and the masks): index.html with all data inline and every box sized
before anything loads, and an outline overlay per photo.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/make-gallery.py
    python3 -m http.server 8771 --bind 127.0.0.1 --directory keyboard-from-photo/eval   # then /gold/gallery/
"""

from datetime import datetime
import html
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter

HERE = Path(__file__).resolve().parent
OUT = HERE / "gallery"
REFS = HERE.parent / "references" / "boards"
OVERLAY_WIDTH = 1280

VIEW = {"top": "Ovanifrån", "angled": "Snett", "side": "Från sidan"}
BACKGROUND = {"plain": "Lugn bakgrund", "busy": "Rörig bakgrund"}
TAG = {"apple": "Apple", "lid-out-of-frame": "Locket utanför bild", "nordic": "Nordisk layout",
       "keychron": "Keychron", "logitech": "Logitech", "pfu": "PFU (HHKB)", "ibm": "IBM", "leopold": "Leopold",
       "topre": "Topre", "cherry": "Cherry", "kinesis": "Kinesis", "varmilo": "Varmilo", "zsa": "ZSA",
       "razer": "Razer", "raspberry-pi": "Raspberry Pi"}
FIX = {"keep-box": "Inramad", "convex-hull": "Kanter fyllda", "polygon": "Kontur ritad för hand",
       "largest-component": "Största delen", "drop-thin": "Mindre kabelradie", "keep-thin": "Kabel kvar",
       "keep-holes": "Hål kvar"}
REMOVED = {"qwerty8-vignette": "Fodralets ändar försvinner i vinjetteringen: ingen kontur att kontrollera.",
           "powerbook-angled-black": "Locket går utanför bilden upptill och till vänster.",
           "filco-majestouch-tkl": "Fodralets främre högra hörn går utanför bilden till höger.",
           "filco-majestouch-full": "Fodralets främre högra hörn går utanför bilden till höger.",
           "razer-blackwidow-no-keycaps": "Fodralets framkant går utanför bilden nedtill till vänster.",
           "hhkb-hybrid-type-s": "Fodralets vänstra och högra kant går utanför bilden."}


def overlay(entry):
    """The mask's outline and a light tint inside it, transparent elsewhere."""
    mask = Image.open(HERE / "masks" / f"{entry['id']}.png").convert("L")
    w, h = mask.size
    size = (OVERLAY_WIDTH, round(h * OVERLAY_WIDTH / w)) if w > OVERLAY_WIDTH else (w, h)
    mask = mask.resize(size)
    edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(5)), mask.filter(ImageFilter.MinFilter(5)))
    alpha = np.maximum(np.array(mask) // 255 * 18, np.array(edge))
    rgba = np.zeros((size[1], size[0], 4), np.uint8)
    rgba[..., :3] = (60, 240, 140)
    rgba[..., 3] = alpha
    (OUT / "overlays").mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, "RGBA").save(OUT / "overlays" / f"{entry['id']}.png", optimize=True)


def card(entry, set_name, suggested):
    w, h = Image.open(HERE / entry["photo"]).size
    corners = entry.get("corners") or suggested.get(entry["id"]) or []
    gold_corners = bool(entry.get("corners"))
    polys = "".join(
        f'<polygon points="{" ".join(f"{x:.4f},{y:.4f}" for x, y in q)}"/>' for q in corners)
    fixes = [FIX.get(f.split(":")[0], f.split(":")[0]) for f in entry.get("fixes", [])]
    chips = [VIEW.get(entry.get("view"), ""), BACKGROUND.get(entry.get("background"), "")]
    chips += [TAG[t] for t in entry.get("tags", []) if t in TAG]
    checked = entry.get("review", "").startswith("20") and "mask checked" in entry.get("review", "")
    has_mask = (HERE / "masks" / f"{entry['id']}.png").exists()
    status = [("Mask granskad", "ok") if checked else (("Mask ej granskad", "todo") if has_mask else ("Mask saknas", "todo")),
              ("Hörn granskade", "ok") if gold_corners else ("Hörn: förslag", "todo"),
              ("Beskrivning klar", "ok") if entry.get("description") else ("Beskrivning: ej klar", "todo")]
    brand = "apple" if "apple" in entry.get("tags", []) else "other"
    ref = REFS / entry["id"]
    has3d = (ref / "model.glb").exists() and (ref / "check.json").exists()
    if has3d:
        iou = json.loads((ref / "check.json").read_text())["iou"]
        status.append((f"3D-guld: IoU {iou * 100:.1f} %".replace(".", ","), "ok"))
    else:
        status.append(("3D-guld: ej gjord", "todo"))
    # When the entry last changed: its photo, mask, or 3D reference (the newest of their files).
    touched = [HERE / entry["photo"], HERE / "masks" / f"{entry['id']}.png"] + ([ref / "model.glb", ref / "check.json"] if has3d else [])
    updated = max((f.stat().st_mtime for f in touched if f.exists()), default=0)
    when = datetime.fromtimestamp(updated).strftime("%-d %b %H:%M").replace("Oct", "okt").replace("May", "maj") if updated else ""
    e = html.escape
    three = (f'<button class="show3d" data-glb="../../references/boards/{e(entry["id"])}/model.glb" '
             f'data-compare="../../references/boards/{e(entry["id"])}/compare.jpg" data-title="{e(entry["title_sv"])}">Visa 3D</button>') if has3d else ""
    return f"""
<article class="card" data-set="{set_name}" data-brand="{brand}" data-has3d="{int(has3d)}" data-updated="{int(updated)}">
  <button class="figure" style="aspect-ratio:{w}/{h}" data-id="{e(entry['id'])}" aria-label="Visa {e(entry['title_sv'])} större">
    <img src="../{e(entry['photo'])}" width="{w}" height="{h}" alt="{e(entry['title_sv'])}" loading="lazy" decoding="async">
    {f'<img class="mask" src="overlays/{e(entry["id"])}.png" width="{w}" height="{h}" alt="" loading="lazy" decoding="async">' if (HERE / "masks" / f"{entry['id']}.png").exists() else ""}
    <svg class="corners{' gold' if gold_corners else ''}" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">{polys}</svg>
  </button>
  <div class="body">
    <h3>{e(entry['title_sv'])}</h3>
    <p class="id">{e(entry['id'])} · {w}×{h}{f" · uppdaterad {e(when)}" if when else ""}</p>
    <ul class="chips">{''.join(f'<li>{e(c)}</li>' for c in chips if c)}</ul>
    <ul class="status">{''.join(f'<li class="{k}">{e(t)}</li>' for t, k in status)}</ul>
    {f'<p class="fixes">Rättat: {e(", ".join(fixes))}</p>' if fixes else '<p class="fixes">Rättat: inget</p>'}
    {three}
    <p class="credit">Foto: {e(entry['credit'] or 'okänd')} · {e(entry['license'])} · <a href="{e(entry['source'])}" target="_blank" rel="noopener">Källa</a></p>
  </div>
</article>"""


PAGE = """<!doctype html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Guldtangentbord</title>
<style>
:root {{ --bg:#f6f5f2; --panel:#ffffff; --ink:#1d1d1f; --muted:#6b6b70; --line:#e2e0db; --accent:#1f8a5b;
  --ok:#1f8a5b; --todo:#b26a00; --chip:#efede8; --corner:#d23cff; --gold:#e0b000; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#141416; --panel:#1d1d21; --ink:#ececf0; --muted:#9a9aa2;
  --line:#2c2c33; --accent:#4fd18f; --ok:#4fd18f; --todo:#f0a63a; --chip:#26262c; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 -apple-system, "Segoe UI", system-ui, sans-serif; }}
header {{ padding:28px 24px 8px; max-width:1500px; margin:0 auto; }}
h1 {{ margin:0 0 6px; font-size:30px; letter-spacing:-.01em; }}
.lead {{ margin:0; color:var(--muted); }}
.stats {{ display:flex; flex-wrap:wrap; gap:8px 22px; margin:16px 0 0; padding:0; list-style:none; }}
.stats b {{ font-size:22px; display:block; }}
.stats span {{ color:var(--muted); font-size:13px; }}
.bar {{ position:sticky; top:0; z-index:5; background:color-mix(in srgb, var(--bg) 92%, transparent);
  backdrop-filter:blur(8px); border-bottom:1px solid var(--line); }}
.bar .in {{ max-width:1500px; margin:0 auto; padding:10px 24px; display:flex; flex-wrap:wrap; gap:10px 18px; align-items:center; }}
.seg {{ display:inline-flex; border:1px solid var(--line); border-radius:999px; overflow:hidden; }}
.seg button {{ border:0; background:transparent; color:var(--ink); padding:6px 12px; font:inherit; font-size:14px; cursor:pointer; }}
.seg button[aria-pressed="true"] {{ background:var(--ink); color:var(--bg); }}
label.t {{ display:inline-flex; gap:6px; align-items:center; font-size:14px; cursor:pointer; }}
main {{ max-width:1500px; margin:0 auto; padding:18px 24px 60px; }}
h2 {{ font-size:18px; margin:26px 0 12px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(320px, 1fr)); gap:18px; }}
.card {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; overflow:hidden; display:flex; flex-direction:column; }}
.figure {{ position:relative; display:block; width:100%; padding:0; border:0; background:#0e0e10; cursor:zoom-in; }}
.figure img, .figure svg {{ position:absolute; inset:0; width:100%; height:100%; display:block; }}
.figure img {{ object-fit:contain; }}
.figure .mask, .figure .corners {{ transition:opacity .2s; }}
body:not(.show-mask) .mask, body:not(.show-corners) .corners {{ opacity:0; }}
.corners polygon {{ fill:none; stroke:var(--corner); stroke-width:2; vector-effect:non-scaling-stroke; stroke-dasharray:6 4; }}
.corners.gold polygon {{ stroke:var(--gold); stroke-dasharray:none; }}
.body {{ padding:12px 14px 14px; }}
h3 {{ margin:0 0 2px; font-size:16px; }}
.id {{ margin:0 0 8px; color:var(--muted); font:12px ui-monospace, SFMono-Regular, Menlo, monospace; }}
.chips, .status {{ list-style:none; margin:0 0 8px; padding:0; display:flex; flex-wrap:wrap; gap:6px; }}
.chips li {{ background:var(--chip); border-radius:999px; padding:2px 9px; font-size:12px; }}
.status li {{ font-size:12px; padding-left:14px; position:relative; }}
.status li::before {{ content:""; position:absolute; left:2px; top:6px; width:7px; height:7px; border-radius:50%; background:var(--todo); }}
.status li.ok::before {{ background:var(--ok); }}
.fixes, .credit {{ margin:0; color:var(--muted); font-size:12px; }}
.credit a {{ color:var(--accent); }}
.removed {{ list-style:none; padding:0; margin:0; display:grid; gap:8px; }}
.removed li {{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:10px 14px; font-size:14px; }}
.removed code {{ color:var(--muted); font-size:12px; }}
.hidden {{ display:none !important; }}
.show3d {{ margin:4px 0 8px; border:1px solid var(--accent); color:var(--accent); background:transparent; border-radius:999px;
  padding:4px 12px; font:inherit; font-size:13px; cursor:pointer; }}
.show3d:hover {{ background:var(--accent); color:var(--bg); }}
#three {{ width:min(96vw, 1300px); }}
#three .pair {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; }}
#three model-viewer {{ display:block; width:100%; height:min(62vh, 560px); background:#f1efe9; border-radius:10px; --poster-color:transparent; }}
#three img {{ display:block; width:100%; height:min(62vh, 560px); object-fit:contain; background:#fff; border-radius:10px; }}
@media (max-width:760px) {{ #three .pair {{ grid-template-columns:1fr; }} }}
dialog {{ border:0; padding:0; background:transparent; max-width:96vw; max-height:94vh; }}
dialog::backdrop {{ background:rgba(0,0,0,.85); }}
dialog .figure {{ width:min(94vw, calc(90vh * var(--ar))); cursor:zoom-out; }}
.stage3d {{ position:relative; }}
.scrub {{ position:absolute; left:12px; right:12px; bottom:12px; display:flex; align-items:center; gap:8px; padding:6px 8px;
  border-radius:999px; background:rgba(20,20,22,.78); color:#fff; font-size:13px; }}
.scrub button {{ border:0; border-radius:999px; padding:5px 12px; font:inherit; font-size:13px; background:rgba(255,255,255,.14); color:#fff; cursor:pointer; white-space:nowrap; }}
.scrub button[aria-pressed="true"] {{ background:#fff; color:#111; }}
.scrub .time {{ flex:1; min-width:0; accent-color:#5ad0ff; }}
.scrub .clock {{ width:4.5em; text-align:right; font-variant-numeric:tabular-nums; }}
dialog p {{ color:#eee; text-align:center; margin:8px 0 0; font-size:14px; }}
@media (max-width:520px) {{ header, main, .bar .in {{ padding-left:16px; padding-right:16px; }} .grid {{ grid-template-columns:1fr; }} }}
</style>
</head>
<body class="show-mask show-corners">
<header>
  <h1>Guldtangentbord</h1>
  <p class="lead">Bilderna som varje ändring i tangentbordsdelen mäts mot: fritt licensierade foton med en kontrollerad siluett. Hörnen är förslag tills de granskats. 3D-guld: vår egen modell av tangentbordet, uppmätt från fotot och lagd över det.</p>
  <ul class="stats">
    <li><b>{total}</b><span>i guldsetet</span></li>
    <li><b>{main}</b><span>i huvudsetet</span></li>
    <li><b>{wide}</b><span>i det breda setet</span></li>
    <li><b>{apple}</b><span>från Apple</span></li>
    <li><b>{removed}</b><span>borttagna</span></li>
    <li><b>{refs}</b><span>med 3D-guld</span></li>
  </ul>
</header>
<div class="bar"><div class="in">
  <div class="seg" role="group" aria-label="Set">
    <button data-set="all" aria-pressed="true">Alla</button><button data-set="main" aria-pressed="false">Huvudset</button><button data-set="wide" aria-pressed="false">Brett set</button>
  </div>
  <div class="seg" role="group" aria-label="Märke">
    <button data-brand="all" aria-pressed="true">Alla märken</button><button data-brand="apple" aria-pressed="false">Apple</button><button data-brand="other" aria-pressed="false">Övriga</button>
  </div>
  <label class="t"><input type="checkbox" id="only3d" checked> Bara med 3D</label>
  <div class="seg" role="group" aria-label="Ordning">
    <button data-order="newest" aria-pressed="true">Senast uppdaterad</button><button data-order="set" aria-pressed="false">Som i setet</button>
  </div>
  <label class="t"><input type="checkbox" id="mask" checked> Visa mask</label>
  <label class="t"><input type="checkbox" id="corners" checked> Visa hörn</label>
</div></div>
<main>
  <section data-section="main"><h2>Huvudset</h2><div class="grid">{main_cards}</div></section>
  <section data-section="wide"><h2>Brett set: de svåra fallen</h2><div class="grid">{wide_cards}</div></section>
  <section><h2>Borttagna</h2><ul class="removed">{removed_items}</ul></section>
</main>
<dialog id="big"></dialog>
<dialog id="three"><div class="pair"><div class="stage3d"><model-viewer camera-controls shadow-intensity="1" exposure="1.05" camera-orbit="-10deg 58deg auto" min-camera-orbit="auto 0deg auto" max-camera-orbit="auto 180deg auto" animation-name="build" alt="3D-modell"></model-viewer><div class="scrub"><button class="playpause" type="button" aria-label="Pausa">❚❚</button><input type="range" class="time" min="0" max="1000" value="0" aria-label="Tid i bygget"><span class="clock">0,0 s</span><button class="slow" type="button" aria-pressed="false">1/4 fart</button><button class="rebuild" type="button">Bygg igen</button></div></div><img alt="Foto, vår modell genom samma kamera, och siluetterna"></div><p></p></dialog>
<script type="module" src="https://cdn.jsdelivr.net/npm/@google/model-viewer@3.5.0/dist/model-viewer.min.js"></script>
<script>
const state = {{ set: "all", brand: "all", order: "newest", only3d: true }};
// Each grid keeps its set order as written, so "Som i setet" can put it back.
document.querySelectorAll(".grid").forEach(g => [...g.children].forEach((c, i) => c.dataset.pos = i));
function apply() {{
  document.querySelectorAll(".card").forEach(c => c.classList.toggle("hidden",
    (state.set !== "all" && c.dataset.set !== state.set) || (state.brand !== "all" && c.dataset.brand !== state.brand)
    || (state.only3d && c.dataset.has3d !== "1")));
  document.querySelectorAll(".grid").forEach(g => {{
    const cards = [...g.children].sort((a, b) => state.order === "newest" ? b.dataset.updated - a.dataset.updated : a.dataset.pos - b.dataset.pos);
    cards.forEach(c => g.append(c));
  }});
  document.querySelectorAll("section[data-section]").forEach(s => s.classList.toggle("hidden",
    (state.set !== "all" && s.dataset.section !== state.set) || !s.querySelector(".card:not(.hidden)")));
}}
document.getElementById("only3d").addEventListener("change", e => {{ state.only3d = e.target.checked; apply(); }});
document.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", () => {{
  const key = b.dataset.set ? "set" : b.dataset.brand ? "brand" : "order";
  state[key] = b.dataset[key];
  b.parentElement.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b));
  apply();
}}));
document.getElementById("mask").addEventListener("change", e => document.body.classList.toggle("show-mask", e.target.checked));
document.getElementById("corners").addEventListener("change", e => document.body.classList.toggle("show-corners", e.target.checked));
apply();                                                   // the defaults: only boards with 3D, newest first
const big = document.getElementById("big");
document.querySelectorAll(".card .figure").forEach(f => f.addEventListener("click", () => {{
  const clone = f.cloneNode(true);
  clone.querySelectorAll("img").forEach(i => i.loading = "eager");
  const [w, h] = f.style.aspectRatio.split("/").map(Number);
  big.style.setProperty("--ar", w / h);
  big.replaceChildren(clone, Object.assign(document.createElement("p"), {{ textContent: f.closest(".card").querySelector("h3").textContent }}));
  clone.addEventListener("click", () => big.close());
  big.showModal();
}}));
big.addEventListener("click", e => {{ if (e.target === big) big.close(); }});
const three = document.getElementById("three");
document.querySelectorAll(".show3d").forEach(b => b.addEventListener("click", () => {{
  const mv = three.querySelector("model-viewer");
  mv.src = b.dataset.glb;
  mv.addEventListener("load", () => {{ mv.currentTime = 0; mv.play({{ repetitions: 1 }}); }}, {{ once: true }});
  three.querySelector("img").src = b.dataset.compare;
  three.querySelector("p").textContent = b.dataset.title + " · vår 3D-modell byggs upp tangent för tangent (dra för att vrida) och jämförelsen med fotot";
  three.showModal();
}}));
three.addEventListener("click", e => {{ if (e.target === three) three.close(); }});
// The build, to be looked at: play or pause it, drag through it, slow it to a quarter.
const mv3 = three.querySelector("model-viewer"), time = three.querySelector(".time"), clock = three.querySelector(".clock");
const pp = three.querySelector(".playpause"), slow = three.querySelector(".slow");
const showPlaying = () => {{ pp.textContent = mv3.paused ? "▶" : "❚❚"; pp.setAttribute("aria-label", mv3.paused ? "Spela" : "Pausa"); }};
const tick = () => {{
  if (mv3.duration) {{ time.value = String(Math.round(mv3.currentTime / mv3.duration * 1000)); clock.textContent = mv3.currentTime.toLocaleString("sv-SE", {{ minimumFractionDigits: 1, maximumFractionDigits: 1 }}) + " s"; }}
  showPlaying();
  requestAnimationFrame(tick);
}};
requestAnimationFrame(tick);
pp.addEventListener("click", () => {{
  if (mv3.paused) {{ if (mv3.currentTime >= mv3.duration - 0.02) mv3.currentTime = 0; mv3.play({{ repetitions: 1 }}); }} else mv3.pause();
}});
time.addEventListener("input", () => {{
  if (!mv3.paused) mv3.pause();
  mv3.play(); mv3.currentTime = Number(time.value) / 1000 * mv3.duration; mv3.pause();
}});
slow.addEventListener("click", () => {{
  const on = slow.getAttribute("aria-pressed") !== "true";
  slow.setAttribute("aria-pressed", String(on));
  mv3.timeScale = on ? 0.25 : 1;
}});
three.querySelector(".rebuild").addEventListener("click", () => {{
  mv3.pause(); mv3.currentTime = 0; mv3.play({{ repetitions: 1 }});
}});
</script>
</body>
</html>
"""


def main():
    gold = json.loads((HERE / "gold.json").read_text())
    suggested = json.loads((HERE / "teacher-corners.json").read_text())
    OUT.mkdir(exist_ok=True)
    for entry in gold["keyboards"] + gold["wide"]:
        if (HERE / "masks" / f"{entry['id']}.png").exists():
            overlay(entry)
    everything = gold["keyboards"] + gold["wide"]
    page = PAGE.format(
        total=len(everything), main=len(gold["keyboards"]), wide=len(gold["wide"]),
        apple=sum("apple" in e.get("tags", []) for e in everything), removed=len(gold["removed"]),
        refs=sum((REFS / e["id"] / "model.glb").exists() for e in everything),
        main_cards="".join(card(e, "main", suggested) for e in gold["keyboards"]),
        wide_cards="".join(card(e, "wide", suggested) for e in gold["wide"]),
        removed_items="".join(
            f"<li>{html.escape(REMOVED.get(k, 'Borttagen.'))} <code>{html.escape(k)}</code></li>" for k in gold["removed"]))
    (OUT / "index.html").write_text(page)
    print(OUT / "index.html")


if __name__ == "__main__":
    main()
