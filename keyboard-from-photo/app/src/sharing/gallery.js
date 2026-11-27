// Delade (delade.html): the shared keyboards, newest first, in tiles of one size (each photo fitted into
// its square, so a tile never changes size when its photo arrives); a click opens it on the main page
// (./?delad=<id>), where it is built. "Anmäl" reports one (three reports hide it, sharing/worker.js).

import { report } from "./share.js";

const $ = (id) => document.getElementById(id);
const when = (iso) => new Date(iso).toLocaleDateString("sv-SE", { day: "numeric", month: "long", year: "numeric" });
let cursor = null, loading = false;

function tile({ id, shared }) {
  const li = document.createElement("li");
  li.className = "tile";
  const a = Object.assign(document.createElement("a"), { href: `./?delad=${encodeURIComponent(id)}` });
  a.setAttribute("aria-label", `Delat tangentbord, ${when(shared)}. Bygg det i 3D.`);
  const img = Object.assign(document.createElement("img"), { src: `api/delade/${encodeURIComponent(id)}/bild`, alt: "", loading: "lazy", decoding: "async", width: 384, height: 288 });
  a.append(img);
  const foot = document.createElement("div");
  foot.className = "tile-foot";
  const date = Object.assign(document.createElement("span"), { textContent: when(shared) });
  const flag = Object.assign(document.createElement("button"), { type: "button", className: "tile-report", textContent: "Anmäl" });
  flag.setAttribute("aria-label", "Anmäl det här fotot");
  flag.onclick = async () => {
    if (flag.disabled) return;
    flag.disabled = true;
    flag.textContent = (await report(id)) ? "Anmält" : "Gick inte";
  };
  foot.append(date, flag);
  li.append(a, foot);
  return li;
}

async function more() {
  if (loading) return;
  loading = true;
  $("more").setAttribute("aria-disabled", "true");
  try {
    const res = await fetch(`api/delade${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
    if (!res.ok) throw new Error(`list ${res.status}`);
    const page = await res.json();
    $("tiles").append(...page.items.map(tile));
    cursor = page.cursor;
    const n = $("tiles").children.length;
    $("gallery-status").textContent = n ? `${n.toLocaleString("sv-SE")} ${n === 1 ? "delat" : "delade"} tangentbord${cursor ? " hittills" : ""}` : "Inga delade tangentbord än. Bli först: lägg till ett foto och tryck Dela.";
  } catch (err) {
    console.warn("gallery:", err);
    $("gallery-status").textContent = "Det gick inte att hämta de delade tangentborden just nu.";
  }
  $("more").setAttribute("aria-disabled", String(!cursor));
  $("more").style.visibility = cursor ? "visible" : "hidden";
  loading = false;
}

$("more").onclick = () => $("more").getAttribute("aria-disabled") !== "true" && more();
more();
