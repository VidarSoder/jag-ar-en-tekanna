// The "Hur funkar det" page's only script, inlined at the end of the page by
// publishing/make-about.mjs. Everything it moves is moved with transform or opacity, so the
// layout never shifts; without it the page simply shows every number and leaves out the rail.
(() => {
  const root = document.documentElement;

  // Numbers roll into place (about.css .odo) the moment they come into view, so none is ever
  // seen standing at 0; the ones on screen at load roll right away.
  const seen = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { e.target.classList.add("go"); seen.unobserve(e.target); }
  });
  for (const o of document.querySelectorAll(".odo")) seen.observe(o);

  // The rail (wide screens): the page as a line, each part a segment as long as the part, a
  // window as tall as the screen, and how far into the current part you are.
  const rail = document.querySelector(".rail");
  if (!rail) return;
  const track = rail.querySelector(".rail-track"), view = rail.querySelector(".rail-view"), dot = rail.querySelector(".rail-dot");
  const read = rail.querySelector(".rail-pct"), links = [...rail.querySelectorAll(".rail-part")];
  const parts = links.map((l) => document.getElementById(l.hash.slice(1)).closest(".part"));
  const GAP = 6; // px between segments on the rail
  let H = 0, page = 1, spans = [], current = -1, shown = "";

  const measure = () => {
    H = track.clientHeight;
    page = root.scrollHeight;
    spans = parts.map((p) => { const r = p.getBoundingClientRect(); return [r.top + scrollY, r.height]; });
    links.forEach((l, i) => {
      const [top, h] = spans[i];
      l.style.transform = `translateY(${((top / page) * H).toFixed(1)}px)`;
      l.querySelector(".seg").style.transform = `scaleY(${Math.max(0, ((h / page) * H - GAP) / H).toFixed(4)})`;
    });
    view.style.transform = `scaleY(${Math.min(1, innerHeight / page).toFixed(4)})`;
    update();
  };

  const update = () => {
    if (!H) return; // the rail is not shown at this width
    // Where the eye reads: a third down the screen, sliding to the bottom over the last screenful
    // so the end of the page counts as read.
    const y = scrollY, left = Math.max(0, page - innerHeight - y);
    const line = y + innerHeight * (0.35 + 0.65 * Math.max(0, 1 - left / innerHeight));
    const done = Math.min(1, Math.max(0, y / Math.max(1, page - innerHeight)));
    view.style.translate = `0 ${((y / page) * H).toFixed(1)}px`;
    dot.style.transform = `translateY(${((Math.min(line, page) / page) * H).toFixed(1)}px)`;
    let now = -1;
    links.forEach((l, i) => {
      const [top, h] = spans[i], p = Math.min(1, Math.max(0, (line - top) / h));
      l.querySelector(".seg i").style.transform = `scaleY(${p.toFixed(4)})`;
      if (line >= top && line < top + h) now = i;
      const at = l.querySelector(".at"), text = p > 0 && p < 1 ? `${Math.round(p * 100).toLocaleString("sv-SE")} % läst` : p >= 1 ? "läst" : "";
      if (at.textContent !== text) at.textContent = text;
    });
    if (now !== current) {
      links.forEach((l, i) => l.classList.toggle("now", i === now));
      rail.dataset.part = now < 0 ? "" : String(now + 1);
      current = now;
    }
    const text = `${Math.round(done * 100).toLocaleString("sv-SE")} %`;
    if (text !== shown) read.textContent = shown = text;
  };

  let queued = false;
  addEventListener("scroll", () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; update(); }); } }, { passive: true });
  const sized = new ResizeObserver(measure); // a fold opened, a font arrived, the window changed
  sized.observe(document.body); sized.observe(track);
  measure();
  rail.classList.add("ready");
})();
