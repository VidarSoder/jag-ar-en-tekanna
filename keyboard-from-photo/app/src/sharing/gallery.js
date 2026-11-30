// Delade (delade.html): the shared keyboards, newest first, in tiles of one size (each photo fitted into
// its square, so a tile never changes size when its photo arrives); a click opens it on the main page
// (./?delad=<id>), where it is built. "Anmäl" reports one (three reports hide it, sharing/worker.js);
// the sharer's own browser sees "Ta bort" instead. Hovering/focusing a tile prefetches its reading and photo.
// "Visa fler" is the list's last tile, added after the tiles, so nothing already on the page moves.

import { listShared, mine, report, saveSharedList, takeBack } from "./share.js";

const $ = (id) => document.getElementById(id);
const when = (iso) => new Date(iso).toLocaleDateString("sv-SE", { day: "numeric", month: "long", year: "numeric" });
let cursor = null, loading = false;
const allItems = [];
const warmed = new Set();

function warmTile(item) {
  const id = typeof item === "string" ? item : item.id;
  if (warmed.has(id)) return;
  warmed.add(id);
  fetch(`api/delade/${encodeURIComponent(id)}`).catch(() => {});
  fetch(`api/delade/${encodeURIComponent(id)}/bild`).catch(() => {});
  if (item?.render) fetch(`api/delade/${encodeURIComponent(id)}/modell`).catch(() => {});
}

function tile(item, idx) {
  const { id, shared } = item;
  const li = document.createElement("li");
  li.className = "tile";
  const a = Object.assign(document.createElement("a"), { href: `./?delad=${encodeURIComponent(id)}` });
  a.setAttribute("aria-label", `Delat tangentbord, ${when(shared)}. Visa foto och 3D-modell sida vid sida.`);
  const img = Object.assign(document.createElement("img"), {
    src: `api/delade/${encodeURIComponent(id)}/bild`,
    alt: "",
    loading: idx < 6 ? "eager" : "lazy",
    decoding: "async",
    width: 384,
    height: 288,
  });
  if (idx < 6) img.fetchPriority = "high";
  a.append(img);
  a.addEventListener("pointerenter", () => warmTile(item), { once: true, passive: true });
  a.addEventListener("focus", () => warmTile(item), { once: true });
  const foot = document.createElement("div");
  foot.className = "tile-foot";
  const date = Object.assign(document.createElement("span"), { textContent: when(shared) });
  const own = mine(id);
  const action = Object.assign(document.createElement("button"), {
    type: "button",
    className: "tile-report",
    textContent: own ? "Ta bort" : "Anmäl",
  });
  action.setAttribute("aria-label", own ? "Ta bort ditt delade foto" : "Anmäl det här fotot");
  action.onclick = async () => {
    if (action.disabled) return;
    action.disabled = true;
    if (own) {
      action.textContent = "Tar bort …";
      if (await takeBack(id)) {
        li.remove();
        const pos = allItems.findIndex((x) => x.id === id);
        if (pos >= 0) allItems.splice(pos, 1);
        saveSharedList(allItems, cursor);
        updateStatus();
      } else {
        action.textContent = "Gick inte";
      }
    } else {
      action.textContent = (await report(id)) ? "Anmält" : "Gick inte";
    }
  };
  foot.append(date, action);
  li.append(a, foot);
  return li;
}

function updateStatus() {
  const n = $("tiles").querySelectorAll(".tile").length;
  $("gallery-status").textContent = n
    ? `${n.toLocaleString("sv-SE")} ${n === 1 ? "delat" : "delade"} tangentbord${cursor ? " hittills" : ""}`
    : "Inga delade tangentbord än. Bli först: lägg till ett foto och tryck Dela.";
}

// The first page, written into the HTML by the server (sharing/worker.js), once; null where it is not.
let first = document.getElementById("first-page")?.textContent;
function firstPage() {
  try { return first && !allItems.length ? JSON.parse(first) : null; } catch { return null; } finally { first = null; }
}

async function more() {
  if (loading) return;
  loading = true;
  document.getElementById("more")?.closest("li").remove();
  try {
    const page = firstPage() ?? await listShared(cursor);
    cursor = page.cursor;
    const base = allItems.length;
    allItems.push(...page.items);
    saveSharedList(allItems, cursor);
    $("tiles").append(...page.items.map((item, i) => tile(item, base + i)), ...(cursor ? [moreTile()] : []));
    updateStatus();
    if (base === 0) {
      const top = page.items.slice(0, 3);
      (window.requestIdleCallback ?? ((f) => setTimeout(f, 250)))(() => {
        for (const item of top) warmTile(item);
      }, { timeout: 1000 });
    }
  } catch (err) {
    console.warn("gallery:", err);
    $("gallery-status").textContent = "Det gick inte att hämta de delade tangentborden just nu.";
  }
  loading = false;
}

function moreTile() {
  const li = document.createElement("li");
  li.className = "more-tile";
  const b = Object.assign(document.createElement("button"), { type: "button", className: "pill", id: "more", textContent: "Visa fler" });
  b.onclick = more;
  li.append(b);
  return li;
}

more();
